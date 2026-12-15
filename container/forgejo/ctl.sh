#!/usr/bin/env bash
# Forgejo's host-side jobs (design §86). Run by the installer's Stack.Forgejo step and by the update agent
# (action `forgejo`, from Admin -> Forgejo), as the service user, in the stack's checkout.
#
#   ctl.sh oidc         sign-in through the stack's provider: the OIDC client in Authentik (the one installed with
#                       LABaPe; elsewhere an OIDC client you made, LABAPE_FORGEJO_OIDC_CLIENT_ID in .env and its
#                       secret stored with `labape forgejo-secret put oidc_secret`), Forgejo's authentication source,
#                       and the password form off (LABAPE_FORGEJO_PASSWORD_SIGNIN=false). Safe to run again.
#   ctl.sh admin-store  the break-glass administrator's password from the Forgejo volume into the platform store
#   ctl.sh reset-admin  a new break-glass password, set in Forgejo and kept in the platform store
#
# The client secret and the passwords live in the platform store (OpenBao by default) and pass through pipes and
# the environment by name only: never a command line on the host. One line on success is the last thing printed.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
C="$(cd "$HERE/.." && pwd)"
REPO="$(cd "$C/.." && pwd)"
if command -v docker >/dev/null 2>&1; then COMPOSE=(docker compose); else COMPOSE=(podman compose); fi
ADMIN_USER=labape-breakglass
ADMIN_GROUP=forgejo-admins
USER_GROUP=forgejo-users
SOURCE=authentik
CLIENT=forgejo

say() { echo "forgejo: $*"; }
die() { echo "forgejo: $*" >&2; exit 1; }
envget() { grep -m1 "^$1=" "$C/.env" 2>/dev/null | cut -d= -f2- || true; }
envset() { if grep -q "^$1=" "$C/.env"; then sed -i "s|^$1=.*|$1=$2|" "$C/.env"; else echo "$1=$2" >> "$C/.env"; fi; }
dc() { (cd "$C" && "${COMPOSE[@]}" "$@"); }
fj() { dc exec -T labape-forgejo "$@"; }
store_put() { dc exec -T labape-api labape forgejo-secret put "$1" >/dev/null; }     # the value on stdin

oidc() {
  local host issuer ext client secret ak="$REPO/tools/authentik-test" req out id verb
  host="$(envget LABAPE_FORGEJO_HOSTNAME)"
  [ -n "$host" ] || die "LABAPE_FORGEJO_HOSTNAME isn't set in container/.env"
  issuer="$(envget LABAPE_OIDC_ISSUER)"
  [ -n "$issuer" ] || { say "the stack has no sign-in provider yet (LABAPE_OIDC_ISSUER): Forgejo keeps its password form"; return 0; }
  client="$CLIENT"
  ext="$(envget LABAPE_FORGEJO_OIDC_CLIENT_ID)"
  if [ -n "$ext" ]; then
    client="$ext"; issuer="$(envget LABAPE_FORGEJO_OIDC_ISSUER)"; issuer="${issuer:-$(envget LABAPE_OIDC_ISSUER)}"
    secret="$(dc exec -T labape-api labape forgejo-secret get oidc_secret)" \
      || die "no client secret for $client: store it with  labape forgejo-secret put oidc_secret  (value on stdin)"
  else
    [ -f "$ak/.env" ] || die "no Authentik installed with LABaPe here: make an OIDC client by hand (redirect https://$host/user/oauth2/$SOURCE/callback, a groups claim) and set LABAPE_FORGEJO_OIDC_CLIENT_ID in container/.env"
    secret="$(dc exec -T labape-api labape forgejo-secret get oidc_secret --create)" || die "couldn't read or make the client secret in the platform store"
    req="$(umask 077; mktemp)"
    FJ_SECRET="$secret" python3 - "$CLIENT" "https://$host/user/oauth2/$SOURCE/callback" "https://$host/user/oauth2/$SOURCE" "$ADMIN_GROUP
$USER_GROUP" > "$req" <<'PY'
import json, os, sys
print(json.dumps({"op": "client_add", "client_id": sys.argv[1], "name": "LABaPe: Forgejo",
                  "client_secret": os.environ["FJ_SECRET"], "redirect_uris": sys.argv[2],
                  "launch_url": sys.argv[3], "access_groups": sys.argv[4]}))
PY
    if ! out="$(cd "$ak" && bash ./sso.sh "$req" 2>&1)"; then rm -f "$req"; die "making Forgejo's client in Authentik failed: ${out##*$'\n'}"; fi
    rm -f "$req"
    say "Authentik: ${out##*sso: }"
    # Authentik gives each application its own issuer: .../application/o/<slug>/.
    issuer="${issuer%/application/o/*}/application/o/$CLIENT/"
  fi
  issuer="${issuer%/}/"
  id="$(fj forgejo admin auth list 2>/dev/null | awk -F'\t' -v n="$SOURCE" 'NR > 1 && $2 == n { print $1 }' | head -n 1)"
  verb=add-oauth; [ -z "$id" ] || verb=update-oauth
  local args=(--name "$SOURCE" --provider openidConnect --key "$client" --auto-discover-url "${issuer}.well-known/openid-configuration"
              --scopes openid --scopes profile --scopes email --group-claim-name groups --admin-group "$ADMIN_GROUP")
  [ -z "$id" ] || args=(--id "$id" "${args[@]}")
  # The secret goes in by name (-e FJ_SECRET); inside the container it is on the forgejo process's command line for a moment.
  (cd "$C" && FJ_SECRET="$secret" "${COMPOSE[@]}" exec -T -e FJ_SECRET labape-forgejo \
      sh -c 'exec forgejo admin auth "$@" --secret "$FJ_SECRET"' sh "$verb" "${args[@]}" >/dev/null) \
    || die "Forgejo didn't accept the authentication source ($verb)"
  envset LABAPE_FORGEJO_PASSWORD_SIGNIN false
  dc up -d labape-forgejo >/dev/null 2>&1 || die "couldn't restart Forgejo with the password form off"
  say "people sign in to https://$host/ through $issuer (admins: group $ADMIN_GROUP; users: $USER_GROUP); the password form is off, $ADMIN_USER keeps the API"
}

admin_store() {
  fj sh -c 'test -s /conf/admin_password' >/dev/null 2>&1 || { say "no password file to move (it is in the platform store, or there is no break-glass administrator)"; return 0; }
  fj cat /conf/admin_password | store_put admin_password
  fj rm -f /conf/admin_password
  say "the break-glass password for $ADMIN_USER is in the platform store (Admin -> Forgejo shows it)"
}

reset_admin() {
  local pw
  if fj forgejo admin user list --admin 2>/dev/null | awk 'NR > 1 { print $2 }' | grep -qx "$ADMIN_USER"; then
    pw="$(fj sh /labape/bootstrap.sh reset)"
    [ -n "$pw" ] || die "Forgejo gave no new password"
    printf '%s\n' "$pw" | store_put admin_password
    say "$ADMIN_USER has a new password (in the platform store)"
  else
    fj sh /labape/bootstrap.sh >/dev/null
    admin_store
  fi
}

case "${1:-}" in
  oidc) oidc ;;
  admin-store) admin_store ;;
  reset-admin) reset_admin ;;
  *) echo "usage: ctl.sh oidc | admin-store | reset-admin" >&2; exit 1 ;;
esac

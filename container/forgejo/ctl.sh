#!/usr/bin/env bash
# Forgejo's host-side jobs (design §86). Run by the installer's Stack.Forgejo step and by the update agent
# (action `forgejo`, from Admin -> Forgejo), as the service user, in the stack's checkout.
#
#   ctl.sh oidc         sign-in through the stack's provider: the OIDC client in Authentik (the one installed with
#                       LABaPe; elsewhere an OIDC client you made, LABAPE_FORGEJO_OIDC_CLIENT_ID in .env and its
#                       secret stored with `labape forgejo-secret put oidc_secret`), Forgejo's authentication source,
#                       and the password form off (LABAPE_FORGEJO_PASSWORD_SIGNIN=false). Safe to run again.
#   ctl.sh mirror [URL [NAME]]  a private pull mirror of LABaPe (this checkout's origin) in the organization `labape`
#   ctl.sh envrepo      the repository labape/environments for environment definitions, and the API's token for it
#   ctl.sh runner       a Forgejo Actions runner (the `runner` profile), registered and started
#   ctl.sh admin-store  the break-glass administrator's password from the Forgejo volume into the platform store
#   ctl.sh reset-admin  a new break-glass password, set in Forgejo and kept in the platform store
#
#   ctl.sh ensure [NAME]   set Forgejo up on a stack that has none yet: the name (git.<domain of the web name> unless
#                       given), its certificate name, the container, the break-glass account and sign-in
#   ctl.sh post-update  nothing: an update never sets Forgejo up by itself (container/post-update.sh leaves a note for
#                       Admin -> What's new, and Admin -> Forgejo -> Set up Forgejo runs `ensure`)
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

# Forgejo's HTTP API from the host (design §89, §90). A token is made for the break-glass account with
# `forgejo admin user generate-access-token`, passed into the container by name (-e FJ_TOKEN) and removed again
# (drop_token, a row in Forgejo's database); it never reaches a command line on the host.
TOK=""
new_token() {   # NAME SCOPES: sets TOK
  TOK="$(fj forgejo admin user generate-access-token --username "$ADMIN_USER" --token-name "$1" --scopes "$2" --raw 2>/dev/null | tail -n 1)" \
    || die "couldn't make an access token for $ADMIN_USER (is the break-glass account there? run ctl.sh reset-admin)"
  [ -n "$TOK" ] || die "Forgejo gave no access token"
}
drop_token() { dc exec -T postgres psql -U labape -d forgejo -qc "delete from access_token where name = '$1'" >/dev/null 2>&1 || true; }
fjapi() {   # METHOD PATH [JSON]: the HTTP status on the first line, then the answer
  (cd "$C" && FJ_TOKEN="$TOK" "${COMPOSE[@]}" exec -T -e FJ_TOKEN labape-forgejo sh -c \
    'curl -s -o /tmp/fj.out -w "%{http_code}" -X "$1" -H "Authorization: token $FJ_TOKEN" -H "Content-Type: application/json" ${3:+-d "$3"} "http://127.0.0.1:3000/api/v1$2"; echo; cat /tmp/fj.out; rm -f /tmp/fj.out' sh "$@")
}
ORG=labape
ensure_org() {
  local body code
  body="$(fjapi GET "/orgs/$ORG")"; code="${body%%$'\n'*}"
  if [ "$code" = 404 ]; then
    body="$(fjapi POST /orgs "{\"username\":\"$ORG\",\"visibility\":\"private\",\"full_name\":\"LABaPe\"}")"; code="${body%%$'\n'*}"
    [ "$code" = 201 ] || return 1
  fi
}

# A mirror of the LABaPe repository (design §89): a pull mirror of this checkout's origin (or the URL given) in the
# organization `labape`, which Forgejo refreshes on its own every 8 hours.
mirror() {
  local url="${1:-}" name="${2:-LABaPe}" tname="labape-mirror-$$" code body
  [ -n "$url" ] || url="$(git -C "$REPO" remote get-url origin 2>/dev/null || true)"
  [[ "$url" =~ ^https?://[^@[:space:]]+$ ]] || die "no public https address to mirror (this checkout's origin is '${url:-none}'): ctl.sh mirror <https-url> [name]"
  [[ "$name" =~ ^[A-Za-z0-9._-]+$ ]] || die "the repository name '$name' isn't valid"
  new_token "$tname" write:organization,write:repository
  ensure_org || { drop_token "$tname"; die "couldn't make the organization $ORG"; }
  body="$(fjapi GET "/repos/$ORG/$name")"; code="${body%%$'\n'*}"
  if [ "$code" = 200 ]; then
    body="$(fjapi POST "/repos/$ORG/$name/mirror-sync")"; code="${body%%$'\n'*}"
    say "the mirror https://$(envget LABAPE_FORGEJO_HOSTNAME)/$ORG/$name exists; asked it to fetch now (HTTP $code)"
  else
    body="$(fjapi POST /repos/migrate "{\"clone_addr\":\"$url\",\"repo_name\":\"$name\",\"repo_owner\":\"$ORG\",\"service\":\"git\",\"mirror\":true,\"mirror_interval\":\"8h0m0s\",\"private\":true}")"; code="${body%%$'\n'*}"
    [ "$code" = 201 ] || { drop_token "$tname"; die "Forgejo wouldn't mirror $url (HTTP $code: $(printf '%s' "${body#*$'\n'}" | head -c 200))"; }
    say "mirroring $url into https://$(envget LABAPE_FORGEJO_HOSTNAME)/$ORG/$name (private, every 8 hours; the first copy can take a minute)"
  fi
  drop_token "$tname"
}

# The repository of environment definitions (design §90): `labape/environments`, where LABaPe commits each
# environment's definition when it changes, and the token LABaPe's API uses to do it (kept in the platform store,
# scope: repositories only, held by the break-glass account). Safe to run again: it makes a new token.
envrepo() {
  local body code tname=labape-envrepo
  new_token "$tname.tmp.$$" write:organization,write:repository
  ensure_org || { drop_token "$tname.tmp.$$"; die "couldn't make the organization $ORG"; }
  body="$(fjapi GET "/repos/$ORG/environments")"; code="${body%%$'\n'*}"
  if [ "$code" = 404 ]; then
    body="$(fjapi POST "/orgs/$ORG/repos" '{"name":"environments","private":true,"auto_init":true,"default_branch":"main","description":"Environment definitions, committed by LABaPe"}')"; code="${body%%$'\n'*}"
    [ "$code" = 201 ] || { drop_token "$tname.tmp.$$"; die "couldn't make the repository (HTTP $code)"; }
  fi
  drop_token "$tname.tmp.$$"
  drop_token "$tname"
  new_token "$tname" write:repository,read:repository
  printf '%s\n' "$TOK" | store_put api_token
  say "environment definitions are committed to https://$(envget LABAPE_FORGEJO_HOSTNAME)/$ORG/environments; the API's token is in the platform store"
}

# A Forgejo Actions runner (design §91): the `runner` profile's container, registered with a token Forgejo makes. It
# runs jobs in itself (label `host`), without the Docker socket. Safe to run again: an already registered runner stays.
runner() {
  local uid gid
  uid="$(envget LABAPE_UID)"; gid="$(envget LABAPE_GID)"; uid="${uid:-1000}"; gid="${gid:-1000}"
  fj wget -q -O /dev/null http://127.0.0.1:3000/api/healthz >/dev/null 2>&1 || die "Forgejo isn't running"
  # An empty volume gets the image's owner again at every start, so a file goes in first: then the owner stays.
  dc --profile runner run --rm --no-deps -T --user 0 --entrypoint sh labape-forgejo-runner -c "touch /data/.labape && chown $uid:$gid /data /data/.labape" >/dev/null 2>&1 || die "couldn't prepare the runner's volume"
  if ! dc --profile runner run --rm --no-deps -T --entrypoint sh labape-forgejo-runner -c 'test -s /data/.runner' >/dev/null 2>&1; then
    local token
    token="$(fj forgejo actions generate-runner-token | tail -n 1)"
    [ -n "$token" ] || die "Forgejo gave no runner token"
    (cd "$C" && FJ_RUNNER_TOKEN="$token" "${COMPOSE[@]}" --profile runner run --rm --no-deps -T -e FJ_RUNNER_TOKEN --entrypoint sh labape-forgejo-runner -c \
      'forgejo-runner register --no-interactive --instance http://labape-forgejo:3000 --token "$FJ_RUNNER_TOKEN" --name labape-runner --labels host:host >/dev/null') \
      || die "the runner couldn't register with Forgejo"
  fi
  dc --profile runner up -d labape-forgejo-runner >/dev/null 2>&1 || die "couldn't start the runner"
  say "the CI runner labape-runner is running (label: host; jobs run inside its container, with no Docker socket); put workflows in .forgejo/workflows/ and use runs-on: host"
}

wait_up() {
  local i
  for i in $(seq 60); do
    fj wget -q -O /dev/null http://127.0.0.1:3000/api/healthz >/dev/null 2>&1 && return 0
    sleep 5
  done
  return 1
}

ensure() {
  local host="${1:-}" web mem
  dc config --services 2>/dev/null | grep -qx labape-forgejo || { say "Forgejo isn't part of this stack (parked by the installer)"; return 0; }
  [ -n "$host" ] || host="$(envget LABAPE_FORGEJO_HOSTNAME)"
  if [ -z "$host" ]; then
    web="$(envget LABAPE_HOSTNAME)"
    if [[ "$web" =~ ^[0-9.]+$ ]] || [[ "$web" != *.* ]]; then
      say "no domain to build Forgejo's name from ($web); to enable it: bash container/forgejo/ctl.sh ensure <name>"; return 0
    fi
    mem="$(awk '/^MemTotal:/ { print int($2 / 1024) }' "${FORGEJO_MEMINFO:-/proc/meminfo}" 2>/dev/null || echo 0)"
    [ "${mem:-0}" -ge 2000 ] || { say "this host has under 2 GB of memory, so Forgejo isn't enabled; to enable it: bash container/forgejo/ctl.sh ensure <name>"; return 0; }
    host="git.${web#*.}"
  fi
  host="$(printf '%s' "$host" | tr 'A-Z' 'a-z')"
  envset LABAPE_FORGEJO_HOSTNAME "$host"
  [ -n "$(envget LABAPE_FORGEJO_SSH_PORT)" ] || envset LABAPE_FORGEJO_SSH_PORT 2222
  # The name joins the web certificate; the API and Caddy learn it from .env.
  if [ "$(envget LABAPE_CADDYFILE)" = Caddyfile.names ]; then bash "$C/caddy/web-tls.sh" renew; fi
  dc up -d labape-api caddy labape-forgejo-init labape-forgejo >/dev/null 2>&1 || die "couldn't start Forgejo"
  wait_up || die "Forgejo didn't answer within 5 minutes (docker compose logs labape-forgejo)"
  fj sh /labape/bootstrap.sh >/dev/null
  admin_store
  oidc
}

case "${1:-}" in
  ensure) shift; ensure "$@" ;;
  post-update)
    say "nothing to do: an update never sets Forgejo up by itself (Admin -> Forgejo -> Set up Forgejo does)" ;;
  oidc) oidc ;;
  mirror) shift; mirror "$@" ;;
  envrepo) envrepo ;;
  runner) runner ;;
  admin-store) admin_store ;;
  reset-admin) reset_admin ;;
  *) echo "usage: ctl.sh oidc | mirror [url [name]] | envrepo | runner | admin-store | reset-admin | ensure [name] | post-update" >&2; exit 1 ;;
esac

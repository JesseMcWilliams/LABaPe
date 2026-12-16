#!/usr/bin/env bash
# What a stack needs after an update, whichever update agent ran it (plan Planning_Upgrade-Catch-Up.md).
# The update agent that runs an update is the one installed on the host, which can be older than the release
# it installs, so the release brings its own catch-up here: ordered steps that are safe to run again, each
# able to leave a note for Admin -> What's new (update/whatsnew.json).
#
#   post-update.sh run [FROM [TARGET]]   run every step (the agent does this after a successful update, and for
#                                        the `post_update` request the bridge queues)
#   post-update.sh bridge                for an agent that predates this script: bring the agent up to date and
#                                        ask it to run `run` (called from stores.sh unseal, which every agent runs
#                                        from the new release while it starts it)
#
# A step must never fail the update: errors are printed and the next step runs.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
C="$HERE"
REPO="$(cd "$C/.." && pwd)"
U="$C/update"
MODE="${1:-run}"; FROM="${2:-}"; TARGET="${3:-$(git -C "$REPO" describe --tags --always 2>/dev/null || echo unknown)}"
NEW_AGENT="$REPO/deploy/update-agent/labape-update.sh"
MINE="$HOME/.local/libexec/labape-update.sh"
if command -v docker >/dev/null 2>&1; then COMPOSE=(docker compose); else COMPOSE=(podman compose); fi
say() { echo "labape-post-update: $*"; }
envget() { grep -m1 "^$1=" "$C/.env" 2>/dev/null | cut -d= -f2- || true; }
dc() { (cd "$C" && "${COMPOSE[@]}" "$@"); }

# note KEY LEVEL TITLE BODY [LINK]: one entry on the What's new page; the same key replaces its earlier entry. LINK is
# a page of the web interface without its leading slash (a slash-first argument is rewritten by Git Bash on Windows).
note() {
  mkdir -p "$U"
  python3 - "$U/whatsnew.json" "$1" "$2" "$3" "$4" "${5:-}" "$TARGET" <<'PY'
import datetime, json, os, sys
path, key, level, title, body, link, release = sys.argv[1:8]
try:
    data = json.load(open(path))
except (OSError, ValueError):
    data = {}
notes = [n for n in data.get("notes", []) if n.get("id") != key]
notes.append({"id": key, "level": level, "title": title, "body": body, "link": link, "release": release,
              "at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "notified": False})
data["notes"] = notes[-50:]
tmp = path + ".tmp"
json.dump(data, open(tmp, "w"), indent=2)
os.replace(tmp, path)
PY
}
# drop KEY: remove a note whose cause is gone.
drop() {
  [ -f "$U/whatsnew.json" ] || return 0
  python3 - "$U/whatsnew.json" "$1" <<'PY'
import json, os, sys
path, key = sys.argv[1:3]
try:
    data = json.load(open(path))
except (OSError, ValueError):
    sys.exit(0)
data["notes"] = [n for n in data.get("notes", []) if n.get("id") != key]
json.dump(data, open(path + ".tmp", "w"), indent=2)
os.replace(path + ".tmp", path)
PY
}
installed_agent_is_current() { [ -f "$NEW_AGENT" ] && [ -f "$MINE" ] && cmp -s "$NEW_AGENT" "$MINE"; }
# A new file in the agent's place: a running agent keeps reading the old one.
install_agent() {
  [ -f "$NEW_AGENT" ] && [ -f "$MINE" ] || return 1
  install -m 0755 "$NEW_AGENT" "$MINE.new" && mv -f "$MINE.new" "$MINE"
}
record_agent() {   # agent.json keeps the installed file's hash, so the web interface can tell when it is behind
  [ -f "$U/agent.json" ] && [ -f "$MINE" ] || return 0
  python3 - "$U/agent.json" "$MINE" "$TARGET" <<'PY'
import datetime, hashlib, json, sys
path, mine, release = sys.argv[1:4]
d = json.load(open(path))
d.update(sha256=hashlib.sha256(open(mine, "rb").read()).hexdigest(), release=release,
         synced_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
json.dump(d, open(path, "w"), indent=2)
PY
}

# --- the steps ----------------------------------------------------------------------------------------------------
step_agent() {
  if installed_agent_is_current; then record_agent; return 0; fi
  if install_agent; then
    record_agent
    say "the update agent is now $TARGET's"
    note agent-refreshed info "The update agent was brought up to date" \
      "The update agent on this host was older than $TARGET and lacked what newer releases need (the Web proxy, Forgejo, DNS and mail actions, this catch-up). It now matches the release." ""
  else
    say "couldn't install the release's update agent"
  fi
}
step_forgejo() {
  # Forgejo on a stack that had none: offered, never started by an update (it adds containers and a DNS name).
  local web name
  if dc config --services 2>/dev/null | grep -qx labape-forgejo && [ -z "$(envget LABAPE_FORGEJO_HOSTNAME)" ]; then
    web="$(envget LABAPE_HOSTNAME)"; name=""
    if [[ "$web" == *.* ]] && ! [[ "$web" =~ ^[0-9.]+$ ]]; then name="git.${web#*.}"; fi
    note forgejo-offer info "Forgejo (git hosting) is available" \
      "This release can host git repositories in the stack, behind the platform CA and the stack's sign-in. It is not set up here. Admin -> Forgejo -> Set up Forgejo asks for a name${name:+ (suggested: $name)} that must resolve to this host, then does the rest. It needs about 1 GB of memory more." "admin/forgejo"
  else
    drop forgejo-offer
  fi
}
STEPS=(agent forgejo)

case "$MODE" in
  run)
    for s in "${STEPS[@]}"; do "step_$s" || say "step $s did not finish"; done
    mkdir -p "$U"; echo "{\"release\": \"$TARGET\", \"from\": \"$FROM\", \"at\": \"$(date -u +%FT%TZ)\"}" > "$U/catchup.json"
    ;;
  bridge)
    # An agent with this script's `run` call after updates carries a marker; one without it never will, so bring it up
    # to date and have it run the catch-up as its next request (the path unit fires again when this run ends).
    if [ -f "$MINE" ] && ! grep -q 'post-update.sh' "$MINE"; then
      if install_agent && [ ! -e "$U/request.json" ]; then
        printf '{"id": "catchup-%s", "action": "post_update", "target": "%s", "requested_by": "update", "requested_at": "%s"}\n' \
          "$(date +%s)" "$TARGET" "$(date -u +%FT%TZ)" > "$U/request.json.tmp" && mv "$U/request.json.tmp" "$U/request.json"
        say "an older update agent was replaced; the catch-up is queued"
      fi
    fi
    ;;
  *) echo "usage: post-update.sh run [FROM [TARGET]] | bridge" >&2; exit 2 ;;
esac
exit 0

#!/bin/sh
# Prepares Forgejo's database and folders (design §85). Run by the labape-forgejo-init service on every start,
# before Forgejo: idempotent. Creates the `forgejo` role and database in the stack's PostgreSQL, keeps the role's
# password in /conf/db_password (a volume only Forgejo and this script see), and hands the volumes to Forgejo's user.
set -eu
umask 077
PW=/conf/db_password
[ -s "$PW" ] || tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 40 > "$PW"
pw="$(cat "$PW")"
export PGPASSWORD="$(cat /run/secrets/postgres_password)"
sql() { psql -h postgres -U labape -d labape -v ON_ERROR_STOP=1 -q -tA "$@"; }
if [ "$(sql -c "SELECT 1 FROM pg_roles WHERE rolname = 'forgejo'")" = 1 ]; then
  sql -c "ALTER ROLE forgejo WITH LOGIN PASSWORD '$pw'"          # the password follows the file
else
  sql -c "CREATE ROLE forgejo WITH LOGIN PASSWORD '$pw'"
fi
[ "$(sql -c "SELECT 1 FROM pg_database WHERE datname = 'forgejo'")" = 1 ] \
  || sql -c "CREATE DATABASE forgejo OWNER forgejo ENCODING 'UTF8'"
u="${FORGEJO_UID:-1000}:${FORGEJO_GID:-1000}"; chown -R "$u" /conf
for d in /var/lib/gitea /etc/gitea; do [ "$(stat -c %u:%g "$d")" = "$u" ] || chown -R "$u" "$d"; done   # repositories can be many: only when the top folder is not Forgejo's yet
chmod 0750 /conf
echo "labape-forgejo-init: database forgejo ready"

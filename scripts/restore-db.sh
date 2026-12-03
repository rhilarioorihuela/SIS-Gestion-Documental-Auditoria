#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 2 || ! $2 =~ ^sigeda_restore_[a-z0-9_]{1,35}$ ]]; then
  printf 'Uso: %s archivo.dump sigeda_restore_NOMBRE\n' "$0" >&2
  exit 2
fi
backup="$(realpath "$1")"
target="$2"
cd "$(dirname "$0")/.."
if [[ -f "$backup.sha256" ]]; then
  (cd "$(dirname "$backup")"; sha256sum -c - <<< "$(awk -v f="$(basename "$backup")" '{print $1 "  " f}' "$backup.sha256")")
fi
docker compose exec -T db pg_restore --list < "$backup" >/dev/null
docker compose exec -T db createdb -U sigeda_admin "$target"
docker compose exec -T db pg_restore -U sigeda_admin -d "$target" --single-transaction --exit-on-error < "$backup"
docker compose exec -T db psql -X -U sigeda_admin -d "$target" -v ON_ERROR_STOP=1 \
  -c 'SELECT version_num FROM alembic_version;' \
  -c "SELECT extversion FROM pg_extension WHERE extname = 'vector';" \
  -c 'SELECT count(*) AS auditorias FROM audits;'

#!/usr/bin/env bash
# Respaldo completo: base de datos (pg_dump) + archivos originales preservados (/storage).
# Uso: scripts/backup.sh [días de retención, por defecto 30]
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
keep="${1:-30}"
mkdir -p backups
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
db="backups/sigeda-${stamp}.dump"
files="backups/sigeda-storage-${stamp}.tar.gz"
trap 'rm -f "$db.part" "$files.part"' EXIT
docker compose exec -T db pg_dump -U sigeda_admin -d sigeda --format=custom > "$db.part"
docker compose exec -T db pg_restore --list < "$db.part" >/dev/null
docker compose exec -T backend tar -C /storage -czf - . > "$files.part"
gzip -t "$files.part"
mv "$db.part" "$db"
mv "$files.part" "$files"
sha256sum "$db" > "$db.sha256"
sha256sum "$files" > "$files.sha256"
find backups -maxdepth 1 -type f -name 'sigeda-*' -mtime "+${keep}" -delete
printf '%s\n%s\n' "$db" "$files"
printf 'Copie la carpeta backups/ a un medio externo cifrado: un respaldo en el mismo disco no protege ante su falla.\n'

#!/usr/bin/env bash
# Restaura los archivos preservados en /storage desde un respaldo de scripts/backup.sh.
# No borra archivos existentes: los objetos son inmutables y se nombran por su SHA-256.
set -euo pipefail
if [[ $# != 1 ]]; then
  printf 'Uso: %s backups/sigeda-storage-AAAAMMDDTHHMMSSZ.tar.gz\n' "$0" >&2
  exit 2
fi
archive="$(realpath "$1")"
cd "$(dirname "$0")/.."
if [[ -f "$archive.sha256" ]]; then
  (cd "$(dirname "$archive")"; sha256sum -c - <<< "$(awk -v f="$(basename "$archive")" '{print $1 "  " f}' "$archive.sha256")")
fi
gzip -t "$archive"
docker compose exec -T backend tar -C /storage -xzf - --keep-old-files < "$archive" 2>&1 | grep -v 'Cannot open: File exists' || true
printf 'Archivos restaurados en /storage.\n'

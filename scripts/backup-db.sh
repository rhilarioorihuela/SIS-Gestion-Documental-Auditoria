#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
mkdir -p backups
target="backups/sigeda-$(date -u +%Y%m%dT%H%M%SZ)-$$.dump"
temporary="$(mktemp "${target}.XXXXXXXX")"
trap 'rm -f "$temporary"' EXIT
docker compose exec -T db pg_dump -U sigeda_admin -d sigeda --format=custom > "$temporary"
docker compose exec -T db pg_restore --list < "$temporary" >/dev/null
mv "$temporary" "$target"
sha256sum "$target" > "$target.sha256"
printf '%s\n' "$target"

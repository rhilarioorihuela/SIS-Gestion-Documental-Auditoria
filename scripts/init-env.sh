#!/usr/bin/env bash
# Genera un .env para operar con la comisión (sin modo demo) con secretos aleatorios.
# Uso: scripts/init-env.sh [SIGEDA_HOST]
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
if [[ -e .env ]]; then
  printf '.env ya existe: no se sobrescribe. Elimínelo o edítelo manualmente.\n' >&2
  exit 1
fi
secret() { head -c 48 /dev/urandom | base64 | tr -d '/+=\n' | head -c "$1"; }
host="${1:-sigeda.local}"
cat > .env <<EOF
# Generado por scripts/init-env.sh el $(date -u +%Y-%m-%dT%H:%M:%SZ). No versionar ni compartir.
POSTGRES_PASSWORD=$(secret 32)
APP_DB_PASSWORD=$(secret 32)
JWT_SECRET=$(secret 64)
DEMO_MODE=false
AUTH_MODE=local
SESSION_HOURS=8
MAX_FAILED_LOGINS=5
LOCKOUT_MINUTES=15
API_DOCS=false
API_WORKERS=2
FRONTEND_PORT=3000
SIGEDA_HOST=${host}
OCR_LANGUAGE=spa
MAX_UPLOAD_MB=750
# Integraciones externas: deshabilitadas hasta contar con autorización explícita.
OPENAI_API_KEY=
GOOGLE_DRIVE_ACCESS_TOKEN=
EOF
chmod 600 .env
printf '.env creado (modo comisión, SIGEDA_HOST=%s).\n' "$host"
printf 'Siguiente paso: docker compose -f compose.yaml -f compose.lan.yaml up -d --build\n'
printf 'Luego: docker compose exec backend python -m sigeda.cli create-admin --email <correo> --name "<nombre>"\n'

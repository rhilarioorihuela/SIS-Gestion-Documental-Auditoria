#!/bin/bash
# Actualiza SADE en el servidor de GCP con el código de /home/sade/sade.tar.gz (ver docs/DESPLIEGUE_GCP.md).
set -e
cd /home/sade/sade
F="-f compose.yaml -f compose.cloud.yaml"
mkdir -p /home/sade/respaldos
S=$(date +%Y%m%d-%H%M%S)
sudo docker compose $F exec -T db pg_dump -U sigeda_admin -Fc sigeda > /home/sade/respaldos/sigeda-$S.dump
echo "respaldo: /home/sade/respaldos/sigeda-$S.dump ($(stat -c %s /home/sade/respaldos/sigeda-$S.dump) bytes)"
tar -xzf /home/sade/sade.tar.gz -C /home/sade/sade
# Límite por archivo acordado con el usuario: 750 MB (para no llenar el disco del servidor).
if grep -q "^MAX_UPLOAD_MB=" .env; then sed -i "s/^MAX_UPLOAD_MB=.*/MAX_UPLOAD_MB=750/" .env; else echo "MAX_UPLOAD_MB=750" >> .env; fi
sudo docker compose $F build migrate frontend 2>&1 | grep -iE " error|failed" || true
sudo docker compose $F up -d --wait 2>&1 | grep -iE "error|unhealthy" || true
sudo docker compose $F ps --format '{{.Service}} {{.Status}}'
sudo docker compose $F exec -T db psql -U sigeda_admin -d sigeda -tAc "select 'migracion '||version_num from alembic_version"
HOST=$(grep -E '^SIGEDA_HOST=' .env | cut -d= -f2)
sleep 3
curl -s -m 10 --connect-to "$HOST:443:127.0.0.1:443" "https://$HOST/api/v1/health"; echo
sudo docker image prune -f >/dev/null
rm -f /home/sade/sade.tar.gz

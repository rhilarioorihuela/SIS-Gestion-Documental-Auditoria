# Operación local con la comisión

## Topología

```text
Equipos de la comisión ──HTTPS 443──▶ Caddy (tls internal) ──▶ Nginx + React ──▶ FastAPI ──▶ PostgreSQL 17 + pgvector
                                                                                  │            ▲
                                                                                  └─▶ Redis ─▶ Celery (extracción/OCR)
```

PostgreSQL y Redis están en la red interna `data`, sin salida a Internet ni puertos publicados. Solo Caddy escucha en la LAN. Sin `compose.lan.yaml`, el frontend se publica únicamente en `127.0.0.1:3000`.

## Puesta en marcha

1. Asigne al servidor una IP fija o una reserva DHCP. Registre un nombre (`sigeda.local` o el que defina TI) en el DNS interno, o agréguelo al archivo `hosts` de cada equipo.
2. Ejecute `bash scripts/init-env.sh <nombre-o-ip>`. El script crea `.env` con permisos 600, contraseñas aleatorias de PostgreSQL, un `JWT_SECRET` de 64 caracteres, `DEMO_MODE=false` y `AUTH_MODE=local`. No lo comparta ni lo versione.
3. Ejecute `docker compose -f compose.yaml -f compose.lan.yaml up -d --build --wait` y compruebe el resultado con `docker compose ps -a`. El servicio `migrate` debe terminar con código 0.
4. Cree la primera cuenta administradora: `docker compose exec backend python -m sigeda.cli create-admin --email <correo> --name "<nombre>"`. Si no define `SIGEDA_ADMIN_PASSWORD`, se genera una contraseña temporal.
5. En el firewall del servidor permita el puerto 443/TCP (y el 80 para la redirección) solo desde la subred de la comisión.

### Confianza en el certificado

Caddy emite el certificado con una CA local propia. Expórtela una vez:

```sh
docker compose -f compose.yaml -f compose.lan.yaml cp proxy:/data/caddy/pki/authorities/local/root.crt ./sigeda-ca.crt
```

En Windows, importe `sigeda-ca.crt` en **Entidades de certificación raíz de confianza** con `certmgr.msc`, o distribúyala por GPO. La CA solo autentica este servidor. Si TI provee un certificado institucional, reemplace `tls internal` en `deploy/Caddyfile` por `tls /ruta/cert.pem /ruta/key.pem`.

## Cuentas y accesos

- **Administración** (cuenta con `is_admin`): crea cuentas y auditorías, restablece contraseñas y consulta los eventos de seguridad.
- **Jefatura** (por auditoría): agrega o retira integrantes, cambia roles y configura el calendario. Una auditoría no puede quedarse sin jefatura.
- **Integrante**: trabaja con la documentación de las auditorías a las que pertenece. La base de datos impide consultar otras auditorías (RLS).
- Las contraseñas exigen 12 caracteres y tres tipos de carácter, y no pueden contener el nombre ni el correo. Tras 5 intentos fallidos la cuenta se bloquea 15 minutos. Para desbloquearla: `docker compose exec backend python -m sigeda.cli unlock --email <correo>`.
- Desactivar una cuenta, restablecer su contraseña o cambiarla cierra de inmediato todas sus sesiones. Las sesiones duran `SESSION_HOURS` (8 h por defecto).

## Migración de los Excel institucionales

1. Importe primero la **matriz de correspondencia (EP-MC)**. Así se crean los oficios con su plazo, las recepciones y los vínculos respuesta → oficio.
2. Importe después el **índice documental**. Sus requerimientos se concilian con los oficios ya registrados por número y fecha. Los procesamientos, paquetes, documentos, numerales y relaciones se incorporan con su código histórico (`PRC/PKG/D/REQ/REL`).
3. Las relaciones históricas quedan con estado **importada · sin verificar**. Cuentan en la matriz como importadas, nunca como evidencia confirmada.
4. Los documentos históricos aparecen como **históricos sin original**. Al cargar el archivo original con el mismo SHA-256, SIGEDA lo concilia automáticamente.
5. Volver a importar el mismo libro reutiliza el lote. Al importar una versión nueva, se omiten los códigos ya incorporados.

## Respaldos

```sh
bash scripts/backup.sh 30       # pg_dump + tar de /storage + SHA-256, conserva 30 días
```

Programe el respaldo con `cron` (por ejemplo, `0 20 * * 1-5 cd /opt/sigeda && bash scripts/backup.sh 30`). Copie la carpeta `backups/` a un disco externo cifrado o a un repositorio institucional autorizado. Pruebe la restauración una vez al mes:

```sh
bash scripts/restore-db.sh backups/sigeda-AAAAMMDDTHHMMSSZ.dump sigeda_restore_prueba
bash scripts/restore-storage.sh backups/sigeda-storage-AAAAMMDDTHHMMSSZ.tar.gz
```

**Nunca ejecute `docker compose down -v`.** Esa orden elimina los volúmenes con la base de datos y los originales.

## Actualización

```sh
bash scripts/backup.sh
git pull                        # o copie la nueva versión
docker compose -f compose.yaml -f compose.lan.yaml up -d --build --wait
```

`migrate` aplica las migraciones de Alembic antes de iniciar la API. La migración `0004` no tiene reversa automática: ante un problema, restaure el respaldo previo.

## Rotación de secretos

- `JWT_SECRET`: cámbielo en `.env` y reinicie `backend`. Todas las sesiones quedan cerradas.
- `APP_DB_PASSWORD`: cámbiela en `.env` y ejecute `up -d`. `migrate` actualiza la contraseña del rol `sigeda_app`.
- `POSTGRES_PASSWORD`: requiere `ALTER ROLE sigeda_admin PASSWORD ...` dentro del contenedor `db` antes de cambiar `.env`.

## Diagnóstico

- Salud: `curl -k https://<host>/api/v1/health` devuelve `auth_mode`, `demo` y `version`.
- Registros: `docker compose logs --since 1h backend worker`. Cada solicitud lleva un `X-Request-ID` y los registros no incluyen cuerpos, contraseñas ni tokens.
- Procesamientos detenidos (por ejemplo, después de reiniciar Redis): en **Procesamientos** use *Reintentar*. El trabajo y su avance se conservan en PostgreSQL.

## Datos de demostración y pruebas automáticas

- Con `DEMO_MODE=true`, una base nueva se carga con **una sola auditoría de desempeño** (`ADE-<año>-1`, en Ejecución) y tres personas: `jefe@`, `integrante@` y `supervisor@sigeda.demo` (contraseña `SigedaDemo2026!`). Incluye entregables de Planeamiento y Planificación, 4 oficios C1, 3 respuestas C2 con anexos y la matriz con cobertura.
- Las pruebas automáticas crean auditorías y personas en cada ejecución. **No las ejecute contra la base de trabajo**: use la base `sigeda_test`, una API aparte en el puerto 8001 y su propia carpeta de archivos (en el entorno de desarrollo, `env-test.ps1` define `ADMIN_DATABASE_URL`, `DATABASE_URL`, `STORAGE_DIR`, `SIGEDA_TEST_URL` y `SIGEDA_SKIP_OCR`).

## OCR con Tesseract (PDF escaneados)

- Instale Tesseract para Windows (instalador de UB Mannheim). Instalación silenciosa sin administrador:
  `tesseract-ocr-w64-setup-5.4.0.20240606.exe /S` (queda en `%LOCALAPPDATA%\Programs\Tesseract-OCR`). Copie
  `spa.traineddata` (repositorio `tesseract-ocr/tessdata`) en su carpeta `tessdata`. El sistema lo encuentra ahí o en
  `C:\Program Files\Tesseract-OCR`; si lo instala en otra, defina
  `TESSERACT_CMD` con la ruta completa de `tesseract.exe`.
- Compruebe con `tesseract --list-langs` que aparezca `spa`.
- El OCR se hace en el propio equipo: el texto no sale a servicios externos y se guarda por página en la base.

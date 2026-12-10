# SIGEDA

Sistema Inteligente de Gestión de Evidencia Documental de Auditoría. La versión **0.2** está preparada para trabajar en la red local de la comisión de control. Incluye cuentas administradas, HTTPS en la LAN, migración del índice documental y de la matriz de correspondencia, y respaldos completos. También conserva el modo de demostración con datos sintéticos.

## Requisitos

Necesita un servidor Ubuntu o Windows con WSL2, Docker Engine y Compose v2. Se recomiendan 16 GB de RAM, 4 vCPU y espacio en disco para los originales más un margen del 30 %. Los pasos para habilitar WSL2 están en [docs/INSTALL_WINDOWS.md](docs/INSTALL_WINDOWS.md).

## A. Modo comisión (datos reales, red local)

```sh
bash scripts/init-env.sh sigeda.local          # .env con secretos aleatorios, DEMO_MODE=false
docker compose -f compose.yaml -f compose.lan.yaml up -d --build --wait
docker compose exec backend python -m sigeda.cli create-admin --email admin@entidad.gob.pe --name "Nombre Apellido"
```

1. Abra `https://sigeda.local` (o la IP del servidor) desde los equipos de la comisión. Instale la CA local de Caddy en esos equipos para evitar la advertencia del navegador ([docs/OPERACION_LOCAL.md](docs/OPERACION_LOCAL.md)).
2. Ingrese con la cuenta administradora y la contraseña temporal. El sistema exige cambiarla.
3. En **Administración → Usuarios** cree las cuentas de los integrantes. Cada contraseña temporal se muestra una sola vez.
4. En **Auditorías → Nueva auditoría** cree la auditoría. En **Configuración** agregue a los integrantes, asigne la jefatura y registre los feriados.
5. En **Importación y migración** cargue primero la **matriz de correspondencia (EP-MC)** y después el **índice documental**. Revise las advertencias y confirme cada carga.
6. Programe `bash scripts/backup.sh` todos los días y copie `backups/` a un medio externo cifrado.

## B. Modo demostración (datos sintéticos)

```sh
cp -n .env.example .env
docker compose up -d --build --wait
```

Abra <http://127.0.0.1:3000>. Las cuentas `jefe@sigeda.demo` y `integrante@sigeda.demo` usan la contraseña `SigedaDemo2026!`. **No cargue documentación real en el modo demo.** Sus credenciales son públicas.

## Pruebas

```sh
python3 -m venv backend/.venv && backend/.venv/bin/pip install -r backend/requirements-dev.txt
backend/.venv/bin/python -m pytest -q tests/test_units.py                     # sin servicios
SIGEDA_TEST_URL=http://127.0.0.1:3000 backend/.venv/bin/python -m pytest -q   # contra la instancia demo
docker compose exec -T db psql -X -U sigeda_admin -d sigeda < tests/rls.sql
docker compose exec -T db psql -X -U sigeda_admin -d sigeda < tests/audit_log_append_only.sql
npm --prefix frontend ci && npm --prefix frontend run build
npx --prefix frontend playwright install chromium && node frontend/tests/smoke.mjs
```

## Documentación

- [Operación local con la comisión](docs/OPERACION_LOCAL.md): HTTPS en la LAN, cuentas, respaldos, actualización e incidentes.
- [Seguridad](docs/SECURITY.md) y [opciones de nube](docs/CLOUD_OPTIONS.md).
- [Arquitectura](docs/ARCHITECTURE.md), [modelo de datos](docs/DATA_MODEL.md), [reglas de negocio](docs/BUSINESS_RULES.md) y [API](docs/API.md).
- [Estado](docs/STATUS.md), [resultados de pruebas](docs/TEST_RESULTS.md) y [hoja de ruta](docs/ROADMAP.md).

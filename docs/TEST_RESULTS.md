# Resultados de pruebas

Validación con datos sintéticos en Codex Cloud, el 3 de diciembre de 2026.

| Comprobación | Resultado |
| --- | --- |
| Arranque sobre volúmenes nuevos | Cinco servicios saludables. Alembic y seed completados, revisión `0003`. |
| Compilación web | TypeScript y Vite completaron el build. |
| pytest contra Compose | Cuatro pruebas aprobadas. Cubren plazos, autorización, ambos importadores y el flujo documental, incluido OCR e indexación. |
| Chromium con Playwright | Login, búsqueda, descarga, creación de auditoría, oficio, numeral, cargo, respuesta, archivo, revisión de evidencia, exportación y navegación móvil. |
| Controles PostgreSQL | RLS ocultó documentos ajenos. Una clave compuesta rechazó una ocurrencia con documento de otra auditoría. |
| Persistencia | Un oficio creado y los bytes de un original local coincidieron después del reinicio de los servicios. |
| Recuperación | Se verificó el SHA-256 del respaldo PostgreSQL y se restauró en una base separada. La base restaurada informó la revisión 0003 y pgvector 0.8.7. |

Se corrigieron la lectura de celdas combinadas en el importador y el healthcheck de Nginx bajo el proxy administrado. Para compilar en Cloud se montó el almacén de confianza del entorno mediante el secreto BuildKit `registry_ca`. En el host de pruebas, PyMuPDF emitió avisos de depreciación de tipos SWIG.

La evaluación automática, Drive institucional, RAR, pruebas de carga de 5 GB y una restauración conjunta de originales y base de datos quedan pendientes. El funcionamiento de Tesseract se validó con un PDF sintético escaneado en español. La imagen incluye los paquetes de idioma español e inglés.

## Repetición de las comprobaciones

```sh
docker compose up -d --build --wait
SIGEDA_TEST_URL=http://127.0.0.1:3000 backend/.venv/bin/python -m pytest -q
docker compose exec -T db psql -X -U sigeda_admin -d sigeda < tests/rls.sql
node frontend/tests/smoke.mjs
backend/.venv/bin/python tests/restart_check.py
```

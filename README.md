# SIGEDA

Sistema Inteligente de Gestión de Evidencia Documental de Auditoría. La versión 0.1 permite probar con datos sintéticos el recorrido de una comisión, desde el oficio y su cargo hasta la búsqueda, revisión y exportación de evidencia.

## Inicio local

Desde la copia del repositorio que contiene el MVP, ejecuta estos comandos en Ubuntu o WSL2 con Docker Engine y Compose v2.

```sh
cp -n .env.example .env
docker compose up -d --build --wait
docker compose ps -a
curl --fail http://127.0.0.1:3000/api/v1/health
```

Abre [SIGEDA en el equipo local](http://127.0.0.1:3000). Las cuentas sintéticas usan la contraseña `SigedaDemo2026!`.

| Correo | Acceso inicial |
| --- | --- |
| `jefe@sigeda.demo` | Jefatura de la auditoría piloto |
| `integrante@sigeda.demo` | Integrante de la segunda auditoría |

Compose ejecuta Alembic y la carga inicial en el servicio de arranque `migrate`. Debe terminar con código 0. Los cinco servicios permanentes deben aparecer saludables. PostgreSQL y Redis tienen sus puertos dentro de la red de datos.

## Recorrido de 5 a 10 minutos

1. Entra como jefatura. Abre **Requerimientos → Nuevo requerimiento**. Registra un oficio, agrega un numeral y un subnumeral.
2. En **Configuración**, registra `2026-10-12` como feriado del ejemplo. Notifica el oficio el viernes `2026-10-09` con plazo de cinco días hábiles. El vencimiento esperado es `2026-10-19`.
3. En **Correspondencia recibida**, registra una respuesta vinculada al oficio. Indica el canal y el código SGD si corresponde. Usa **Adjuntar a esta recepción** para cargar `respuesta.zip`.
4. En **Procesamientos**, actualiza hasta ver la finalización. En **Matriz de seguimiento**, abre **Revisar**, elige un documento y un fragmento, confirma la relación y registra una evaluación manual.
5. En **Buscador inteligente**, busca `2745678` y descarga una fuente. Exporta el XLSX desde **Matriz de seguimiento**. En **Importación y migración**, prueba los dos Excel sintéticos y descarga el reporte de conciliación.
6. Cierra sesión y entra como integrante. Verás la segunda auditoría sintética.

Genera los archivos sintéticos y ejecuta las pruebas con el servidor iniciado.

```sh
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements-dev.txt
PYTHONPATH=backend backend/.venv/bin/python fixtures/synthetic/generate.py data/synthetic
SIGEDA_TEST_URL=http://127.0.0.1:3000 backend/.venv/bin/python -m pytest -q
npm --prefix frontend ci
npm --prefix frontend run build
npx --prefix frontend playwright install chromium
node frontend/tests/smoke.mjs
```

La comprobación automatizada de persistencia se ejecuta con `backend/.venv/bin/python tests/restart_check.py` en la instancia demo. Interrumpe y reanuda sus servicios.

Para detener o reiniciar utiliza `docker compose stop`, `docker compose start` o `docker compose restart`. Consulta los pasos de respaldo en [Despliegue](docs/DEPLOYMENT.md).

## Documentación

- [Instalación Windows y WSL2](docs/INSTALL_WINDOWS.md)
- [Arquitectura](docs/ARCHITECTURE.md), [modelo de datos](docs/DATA_MODEL.md) y [reglas de negocio](docs/BUSINESS_RULES.md)
- [API](docs/API.md), [pruebas de aceptación](docs/ACCEPTANCE_TESTS.md) y [resultados](docs/TEST_RESULTS.md)
- [Estado](docs/STATUS.md) y [siguiente iteración](docs/ROADMAP.md)

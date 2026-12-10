# API de SIGEDA

El contrato versionado se expone en `/api/v1`. La definición OpenAPI está en `/api/openapi.json`. Las solicitudes autenticadas usan el JWT de `POST /api/v1/auth/login` mediante `Authorization: Bearer …`. El token vence según `SESSION_HOURS` (8 h por defecto) y se revoca al cambiar la contraseña o cerrar la sesión.

| Grupo | Rutas destacadas bajo `/api/v1` |
| --- | --- |
| Identidad y cuentas | `/auth/login`, `/auth/me`, `/auth/password`, `/auth/logout`; para la administración, `/admin/users`, `/admin/users/{id}/reset-password` y `/admin/security-events` |
| Auditorías | `/audits` (crear: solo la administración), `PUT /audits/{id}`, `/audits/{id}/members` (`PUT`/`DELETE` por integrante), `/audits/{id}/activity` |
| Correspondencia | `/audits/{id}/correspondence`, `/audits/{id}/responses`, `/audits/{id}/correspondence/{letter_id}/receipts` |
| Oficios, cargos y plazos | `/audits/{id}/requests`, `/audits/{id}/requests/{request_id}/items`, `/notification` y `/extensions` del requerimiento |
| Evidencia y cobertura | `/audits/{id}/request-items/{item_id}/evidence`, `/assessments` del numeral, `/audits/{id}/matrix` |
| Inventario y fuente | `/audits/{id}/documents`, `/audits/{id}/documents/{document_id}/source` |
| Recuperación | `POST /audits/{id}/search` con `{"query":"2745678","mode":"textual"}` |
| Operación | `/audits/{id}/dashboard`, `/jobs`, `/imports`, `/exports/{kind}` por auditoría |

La descarga permite fijar `version_id`. Search devuelve los metadatos, fragmento y ocurrencias. Las cargas usan `multipart/form-data`. El Excel histórico puede previsualizarse, consultarse por páginas, confirmarse y exportar sus incidencias. Los formatos de exportación son `matriz`, `correspondencia`, `inventario` e `indice` (5 hojas compatibles con el índice maestro). Las respuestas incluyen `X-Request-ID`. La documentación interactiva `/api/docs` solo está disponible con `API_DOCS=true`.

# Resultados de pruebas

## Versión 0.3 (en desarrollo) — 11 de diciembre de 2026: ficha del oficio, correcciones y visor

| Comprobación | Resultado |
| --- | --- |
| Suite completa (API :8001, sin clave de IA) | **20 aprobadas**. Nueva `test_letter_sheet_and_corrections`: ficha con archivo principal, puntos e historial; motivo obligatorio; fecha posterior a la notificación, número vacío con pedido y autorreiteración rechazados (422); corrección registra antes/ahora sin cambiar el código; "reiterado por" en el oficio original; corrección y retiro de numerales con motivo; vista en línea de PDF y rechazo (415) de HTML; anulada no se corrige. |
| Frontend | `npm run build` sin errores. Capturas en Edge: lista con enlaces a la ficha, ficha, diálogo "Corregir datos" y visor de PDF (sin guardar cambios en la base de trabajo). |

## Versión 0.3 (en desarrollo) — 11 de diciembre de 2026: elección de modelo y archivo principal

| Comprobación | Resultado |
| --- | --- |
| Evaluación de modelos (3 oficios sintéticos: reiterativo con texto, el mismo escaneado con OCR, ampliación con literales y destinatario con nombre) | Opus 5.5: US$ 0,037–0,043 y 10–12 s; Sonnet 5.5: US$ 0,013–0,016 y 5–6 s; **Haiku 5.5: US$ 0,0014–0,0016** y 9–11 s. Los tres acertaron número, fecha, tipo, reiterado (C1.1.1), entidad, nombre, cargo, plazo y puntos; difieren solo en la redacción de algunos resúmenes. Se adopta Haiku por defecto y Opus a pedido. |
| Flujo en Edge | Haiku leyó el oficio de ampliación (US$ 0,001, 16 s); "Leer con modelo avanzado (Opus)" lo releyó (US$ 0,039, 12 s); borrador descartado. |
| Archivo principal | Migración `0011` (respaldo de base y archivos previo): el oficio real de ADE-2026-2 pasó de C1.1.1.1 a C1.1.1; los anexos de la demo siguen .1, .2. Prueba: principal = código del oficio, cargo .1, segundo principal 409. |
| Suite completa | **19 aprobadas**; `npm run build` sin errores. |

## Versión 0.3 (en desarrollo) — 11 de diciembre de 2026: destinatario en tres campos y OCR local

| Comprobación | Resultado |
| --- | --- |
| Migración `0010` | Aplicada en la base de trabajo (respaldo `sigeda-antes-0010-20261211-114020.dump`) y en `sigeda_test`. |
| Suite completa (API :8001, sin clave de IA) | **19 aprobadas**. Nueva `test_outgoing_pdf_source` (texto / OCR / imagen y `TESSERACT_CMD`); `test_outgoing_letter_manual` y la normalización verifican entidad, nombre y cargo. |
| Prueba real con Claude (oficio sintético) | Propuso entidad y cargo; dejó el nombre vacío porque el documento no lo trae y lo advirtió en sus observaciones. |
| Supervisor con facultades de jefe | Prueba de flujo actualizada: el supervisor configura el calendario y edita feriados. Captura en Edge con el botón "Nuevo oficio emitido" visible. |
| Tesseract | **No instalado aún**: la red bloquea GitHub para descargas automáticas. Sin él, los escaneados siguen el camino anterior (PDF a la IA). |

## Versión 0.3 (en desarrollo) — 11 de diciembre de 2026: oficio emitido con IA

| Comprobación | Resultado |
| --- | --- |
| Migración `0009` | Aplicada en la base de trabajo (respaldo previo) y en `sigeda_test`. |
| Suite completa contra la API de pruebas (:8001, sin clave de IA: no consume saldo) | **18 aprobadas**. Nuevas: `test_outgoing_proposal_normalization` (resumen ≤ 50, máximo 50 puntos, numerales únicos, cruce de reiterados por número o código) y `test_outgoing_letter_manual` (solo PDF, borrador sin duplicar, numerales repetidos 422, número obligatorio si pide información, código C1 y archivo .1, puntos con resumen, vencimiento, reiterativo, 409 al aceptar dos veces o resubir el PDF, descarte). |
| Prueba real con Claude (`claude-opus-5-5`, esfuerzo medio) | Oficio **sintético** de una página: 21 s, 3 038 tokens de entrada y 1 213 de salida (≈ US$ 0,04). Propuso número, fecha, asunto, tipo *requerimiento*, reiterativo del C1.1.1, 6 puntos con resumen y plazo de 5 días, todo correcto. Quedó como borrador pendiente en la auditoría demo para la revisión del usuario. |
| Frontend | `npm run build` sin errores; capturas en Edge del flujo (subir, analizando, revisión, pendientes) sin errores de página. |

## Versión 0.3 (en desarrollo) — 11 de diciembre de 2026: feriados

| Comprobación | Resultado |
| --- | --- |
| Migración `0008` | Aplicada en la base de trabajo (con respaldo previo `pg_dump -Fc`) y en `sigeda_test`. Carga 48 feriados nacionales (2025–2027). |
| Suite completa contra la API de pruebas (:8001, base `sigeda_test`) | **16 aprobadas**. Nuevas: `test_national_holidays` (Semana Santa y feriados fijos) y `test_holidays` (permisos, duplicados 409, día no laborable, feriado regional que solo aplica con la región de la entidad, edición, eliminación y recálculo del vencimiento, carga de un año). |
| Frontend | `npm run build` sin errores. Capturas en Edge de *Feriados* (jefe y supervisor), diálogo *Agregar día* y *Configuración*, sin errores de página. |

## Versión 0.3 (en desarrollo) — 10 de diciembre de 2026

| Comprobación | Resultado |
| --- | --- |
| Migraciones `0005` y `0006` | Aplicadas sobre la base existente. El relleno asignó partes y correlativos a la auditoría de ensayo (Parte 1: 9 emitidos y 15 recibidos; Parte 2: 13 y 16) sin conflictos. |
| Suite completa (API :8000 y proxy web :3000) | **14 aprobadas**, incluidas `test_lifecycle` (comisión, etapas, permisos) y `test_paper_codes` (C1.1.n, reutilización del código anulado, respuesta tardía en C2.1, archivos C1.1.2.m, 403 del supervisor, resumen de supervisión y contenido del ZIP del expediente). |
| Ensayo con los Excel institucionales | Índice: 176 paquetes, 857 documentos, 155 requerimientos, 840 relaciones, 24 procesamientos y 53 comunicaciones en 3,7 s. Expediente ZIP en 4,0 s (sin originales cargados aún, solo índice y guía). |
| Frontend | `npm run build` sin errores (295 kB, 86 kB gzip). |

## Versión 0.2.0 — 10 de diciembre de 2026

Equipo Windows 11 sin Docker. PostgreSQL 16.2 portable con pgvector, sin `pg_trgm`. La migración lo detecta y omite los índices de trigramas. Uvicorn local con Celery en modo *eager* y Node 22.16.

| Comprobación | Resultado |
| --- | --- |
| Migraciones | Se actualizó de `0003` a `0004` una base existente, sin errores (`python -m sigeda.bootstrap`). |
| Pruebas unitarias (`tests/test_units.py`) | 7 aprobadas: fechas reales, texto libre, plazos y ampliaciones, vista previa de ambos importadores, política de contraseñas y hash heredado. |
| Suite completa contra la API (`SIGEDA_TEST_URL`, `SIGEDA_SKIP_OCR=1`) | **12 aprobadas**: las unitarias más cuentas (alta, cambio obligatorio, revocación, bloqueo 423, permisos de administración), autorización entre auditorías, ambos importadores con promoción y reimportación, y el flujo documental vertical. |
| RLS (`tests/rls.sql`) | Aprobada. |
| Bitácora de solo inserción (`tests/audit_log_append_only.sql`) | `sigeda_app` recibe `insufficient_privilege` al intentar UPDATE o DELETE en `audit_logs`. |
| Modo comisión | Con `DEMO_MODE=false`, `AUTH_MODE` vacío resuelve a `local`. `AUTH_MODE=demo` sin demo se rechaza. `create-admin` crea la cuenta con contraseña temporal. |
| Frontend | `npm ci` y `npm run build` sin errores de TypeScript (bundle de 275 kB, 82 kB gzip). |

Se corrigieron dos defectos durante la verificación: el nombre de un parámetro en la conciliación de correspondencia (HTTP 500 al confirmar) y la persistencia de los intentos fallidos, que antes se revertían junto con la respuesta de error, por lo que el bloqueo nunca se activaba.

### Ensayo con los Excel institucionales (solo local)

Se cargaron en una auditoría de ensayo de la base local. Los archivos no se copiaron al repositorio, a fixtures ni a servicios externos. Se registran solo conteos.

| Libro | Vista previa / confirmación | Resultado |
| --- | --- | --- |
| Matriz de correspondencia (EP-MC) | 0,4 s / 0,3 s | 35 filas, 0 bloqueantes, 14 con advertencias. 52 comunicaciones, 30 recepciones, 29 vínculos respuesta → oficio, 17 requerimientos con plazo. |
| Índice documental | 1,2 s / 1,8 s | 2042 filas, 0 bloqueantes, 340 advertencias. 24 procesamientos, 176 paquetes, 745 documentos (857 ocurrencias; 112 registros comparten bytes), 145 numerales, 7 oficios conciliados con la correspondencia y 1 creado, 840 relaciones (537 por numeral y 303 a nivel de oficio). |

Advertencias del EP-MC: 9 fechas incompatibles (por ejemplo, años de emisión mal digitados), 8 respuestas con fecha anterior al oficio vinculado, 2 recepciones sin oficio identificable en la fila y 2 comentarios sin documento recibido. Advertencias del índice: 338 documentos sin SHA-256 (no se afirma duplicidad exacta), 1 documento con paquete inexistente y 1 tipo `NO-DETERMINADA` normalizado.

Reimportar cualquiera de los dos libros reutilizó el lote sin duplicar registros. Con los datos cargados, el dashboard respondió en 32 ms y la matriz de 145 numerales en 33 ms. La exportación `indice` generó un XLSX de 5 hojas. Estado histórico de los numerales: 136 con respuesta identificada, 8 sin respuesta y 1 con respuesta parcial. Hay 8 requerimientos vencidos según la fecha del sistema.

### Pendiente de ejecutar en el servidor

```sh
docker compose up -d --build --wait && docker compose ps -a
SIGEDA_TEST_URL=http://127.0.0.1:3000 backend/.venv/bin/python -m pytest -q      # incluye OCR con Tesseract
docker compose exec -T db psql -X -U sigeda_admin -d sigeda < tests/rls.sql
docker compose exec -T db psql -X -U sigeda_admin -d sigeda < tests/audit_log_append_only.sql
node frontend/tests/smoke.mjs
backend/.venv/bin/python tests/restart_check.py
bash scripts/backup.sh && bash scripts/restore-db.sh backups/<dump> sigeda_restore_prueba
docker compose -f compose.yaml -f compose.lan.yaml up -d --wait   # y acceso https desde otro equipo
```

## Versión 0.1.0 — 3 de diciembre de 2026

Se validó en Codex Cloud con Compose: cinco servicios saludables, pytest con 4 pruebas (incluido OCR), Playwright, RLS, persistencia tras reinicio y restauración del respaldo de PostgreSQL en una base separada.

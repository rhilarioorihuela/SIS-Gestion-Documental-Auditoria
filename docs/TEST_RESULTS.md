# Resultados de pruebas

## Versión 0.3 (en desarrollo) — 16 de diciembre de 2026: tablero de entregables

- `pytest tests`: **45 aprobadas** (nueva: `test_deliverable_board`: permisos, reprogramación con motivo, avance solo del responsable, tareas sin impacto,
  limitaciones, conformidad, observación, pesos, bloqueo del cierre y apertura desde 90 %). Base `sigeda_test` migrada a `0024`. `npm run build` correcto.
- Recorrido en Edge con una auditoría ficticia, como jefatura y como integrante: sin errores de página. En celular las columnas se apilan; persiste el
  desborde de ancho de la cabecera que ya tenían todas las pantallas.

## Versión 0.3 (en desarrollo) — 16 de diciembre de 2026: hacer reiterativo

- `pytest tests`: **44 aprobadas**; la prueba de evaluación por punto cubre el bloqueo sin evaluación, el reiterativo total sin respuestas, el parcial y el punto completo que ya no se reitera. `npm run build` correcto.
- Revisado en Edge con el expediente ficticio (8 puntos). No se probó todavía la redacción del Word en ChatGPT.

## Versión 0.3 (en desarrollo) — 16 de diciembre de 2026: comparación de Sonnet y Opus con el índice real

Tres preguntas redactadas por Claude (sencilla, intermedia y compleja) sobre el índice del servidor (44 puntos, 306 documentos, 79 mil tokens).
Referencia: lo que Opus marcó como imprescindible; falta el criterio del auditor.

| Pregunta | Sonnet | Opus | Imprescindibles de Opus que Sonnet omitió |
|---|---|---|---|
| Sencilla | 9 documentos | 10 y 9 (dos corridas) | Ninguno |
| Intermedia | 19 | 22 | Ninguno |
| Compleja, instrucciones iniciales | 17 | 23 | 1 de 11: el POI programado |
| Compleja, instrucciones corregidas (3 corridas de Sonnet) | 16, 19 y 18 | (la misma) | Copia de un acta que sí eligió (3 de 3) y el seguimiento anual del POI (1 de 3) |

- Sonnet calificó «alta» la compleja en las 4 corridas y «alta» la intermedia: en ambas la pantalla recomienda revisar con Opus.
- Opus respondió una vez sin documentos ni vacíos; SADE ahora repite la consulta y, si vuelve a ocurrir, muestra un error sin tocar la lista.
- Costo real: primera consulta US$ 0.21 (Sonnet) y 0.42 (Opus); siguientes, 0.03–0.04 y 0.05–0.10. Total de la prueba: alrededor de US$ 1.32.
- `pytest tests`: **44 aprobadas**. `npm run build` correcto.

## Versión 0.3 (en desarrollo) — 16 de diciembre de 2026: Sonnet por defecto y revisión con Opus

- `pytest tests`: **43 aprobadas** (`test_audit_questions` ampliada). `npm run build` correcto.
- Corrida real desde la pantalla con el expediente ficticio (5 documentos): dos preguntas en grupo con Sonnet 5.5, **US$ 0.013** cada una;
  calificó «baja» la sencilla y «alta» la de causas. La revisión de esta con Opus 5.5 costó **US$ 0.048** y eligió los mismos 4 documentos
  y 6 puntos. El expediente es muy pequeño para concluir que Sonnet basta: falta la comparación con el índice real.

## Versión 0.3 (en desarrollo) — 16 de diciembre de 2026: preguntas de auditoría

- `pytest tests`: **43 aprobadas** (nueva: `test_audit_questions`, con Opus simulado y el MCP real). Base `sigeda_test` migrada a
  `0023`. `npm run build` correcto.
- Corrida real con Opus 5.5 sobre el expediente ficticio (8 puntos, 5 documentos): primera pregunta 28 s y **US$ 0.048** (3 062
  tokens guardados en memoria, 1 621 de salida); segunda 8 s y **US$ 0.015** (3 062 tokens releídos de la memoria, 718 de salida).
  La segunda trataba un tema sin documentos: no eligió ninguno y dijo qué pedir. El estimado se ajustó con esta medición.
- Captura en Edge de la lista, el detalle, «Agregar documento» y el ancho de celular: sin errores de página.
- Pendiente: costo con el índice real del servidor y lectura en ChatGPT.

## Versión 0.3 (en desarrollo) — 16 de diciembre de 2026: índice documental optimizado

- `pytest tests`: **42 aprobadas** (nuevas: `test_document_index`, `test_annex_own_data`, `test_index_consideration`). Base `sigeda_test`
  migrada a `0022`. `npm run build` correcto.
- Lectura real con Haiku 5.5 sobre el expediente ficticio (4 anexos: Excel, PDF escaneado, PDF digital e imagen): datos propios y
  periodo registrados, fechas vacías donde no constan, y relaciones intactas con `solo_datos`. Costo: US$ 0.0040 en total (unos
  US$ 0.001 por archivo; se ajustó el estimado de la pantalla). La imagen PNG se describió solo por su nombre (no se lee su contenido).
- Captura en Edge de «Anexos y puntos» con «Completar datos del índice»: sin errores de página. Excel abierto en Microsoft Excel.

## Versión 0.3 (en desarrollo) — 15 de diciembre de 2026: lote en la Biblioteca con estados verificables

- Edge (Playwright) con anfitrión simulado y los siete PDF del numeral 2 de C1.1.2 (C2.1.2.2, .11 a .16): un clic los procesa
  uno por uno con `{ library: true }` y nombres «<código> - <nombre> [lote ddmm-hhmm].pdf»; un 403 simulado de SADE en
  C2.1.2.13 queda en «Error: SADE respondió HTTP 403»; «Reintentar solo los fallidos» descarga y carga solo ese; «Verificar en
  Biblioteca» marca «Visible» solo las copias elegidas en el selector (por fileId o nombre) y el resto queda «pendiente de
  verificación». Sin errores de página. `pytest tests`: **39 aprobadas**.
- Sesión real (Biblioteca, chat nuevo y lectura de una página por PDF): pendiente.

## Versión 0.3 (en desarrollo) — 15 de diciembre de 2026: botón «Guardar y usar en este chat»

- Edge (Playwright) con anfitrión simulado y C2.1.2.14 (5,9 MB en el servidor): con `message: { text, resourceLink }` se guarda
  «C2.1.2.14 - anexo-1-ROF-2024-vigente.pdf» con `{ library: true }` y se envía `ui/message` con el texto y un `resource_link`
  al enlace de la copia (`openai/fileId`); con `message: { text }` se envía solo el texto y la fila lo dice; sin `ui/message` se usa
  `sendFollowUpMessage` y la fila dice «sin recurso adjunto». Sin errores de página. `pytest tests`: **39 aprobadas**.
- Sesión real de ChatGPT: pendiente (Biblioteca, adjunto en el mensaje y lectura de una página nueva sin SADE).

## Versión 0.3 (en desarrollo) — 15 de diciembre de 2026: tarjeta de copias con el canal estándar MCP Apps

- Edge (Playwright) con una página anfitriona que implementa el lado del anfitrión del canal estándar: la tarjeta envía
  `ui/initialize` (protocolo 2026-01-26) y `ui/notifications/initialized`, recibe la lista por `ui/notifications/tool-result`
  (1 fila, C2.1.2.4) e informa su tamaño. Sin `window.openai.uploadFile` el botón queda deshabilitado con aviso; con él se
  habilita, pide el enlace con `tools/call` → `obtener_documento`, guarda «C2.1.2.4 - Plan de Desarrollo Concertado
  2016-2021.pdf» con `{ library: true }` y avisa con `ui/update-model-context`. Compatibilidad con solo `window.openai`: correcta.
  Sin errores de página. `pytest tests`: **39 aprobadas** (la prueba verifica el canal en el HTML servido por `resources/read`).

## Versión 0.3 (en desarrollo) — 15 de diciembre de 2026: indicación por punto más rápida y limitaciones

- `test_point_evaluation_with_external_ai`: la propuesta por MCP con `limitaciones` las guarda y la vista de evaluación las
  devuelve. Base `sigeda_test` migrada a `0021`. `pytest tests`: **39 aprobadas**. `npm run build` correcto. Captura con
  Playwright del texto del numeral 7 (fases 1 y 2 y resultado con los campos de la ventana): sin errores de página.

## Versión 0.3 (en desarrollo) — 15 de diciembre de 2026: copias de los originales en ChatGPT

- `test_mcp_delivers_originals_without_indexing`: `tools/list` trae `guardar_copias` con `_meta.ui.resourceUri`; `initialize` declara
  `resources`; `resources/list` y `resources/read` entregan la tarjeta (`text/html;profile=mcp-app`, CSP con el dominio de SADE); un
  recurso ajeno es error. `guardar_copias` con códigos (uno en minúsculas y uno ajeno) devuelve los dos válidos con nombre
  «<código> - <nombre>», tipo PDF y enlace; el ajeno queda en `problemas`; la descarga con cabecera Origin responde 200 con
  `Access-Control-Allow-Origin: *` y los bytes del original; OPTIONS 204; por numeral (7) trae el archivo relacionado; sin
  códigos ni numeral es error. `obtener_documento` entrega `structuredContent` con el enlace.
- Tarjeta probada en Edge (Playwright) con una imitación de `window.openai`: pide el enlace vigente con `obtener_documento`,
  descarga, llama `uploadFile(archivo, { library: true })` con el nombre «C2.1.2.4 - Plan de Desarrollo Concertado 2016-2021.pdf»,
  publica `modelContent` e `imageIds`, y un enlace que falla (404) se informa por fila sin detener los demás. Sin errores de página.
- `pytest tests`: **39 aprobadas**. `npm run build` correcto.
- Validación en ChatGPT (sesión del usuario): pendiente (tabla por PDF en el informe de la entrega).

## Versión 0.3 (en desarrollo) — 15 de diciembre de 2026: un chat por punto (indice_punto y hoja PUNTOS)

- `test_mcp_delivers_originals_without_indexing` (expediente ficticio): `indice_punto` del numeral 7 trae el texto pedido y los grupos OFICIO_DEL_PEDIDO 1, RELACIONADO_AL_PUNTO 1 (el Excel del POI, confirmado), SIN_RELACIONAR 3 (incluye el escaneado) y RELACIONADO_A_OTRO_PUNTO 1 (el informe PEI, punto 2), en ese orden y sin `siguiente`; un numeral inexistente es error. La hoja PUNTOS del Excel índice tiene la misma clasificación y la consulta `indice_punto pedido=C1.1.1 punto=7`. La prueba del índice importado espera la hoja PUNTOS.
- `pytest tests` (API :8001, base `sigeda_test`): **39 aprobadas**. `npm run build` correcto. Captura con Playwright (Edge) de la tabla de puntos con «Indicación para ChatGPT» y de la ventana con el texto del numeral 7: sin errores de página.

## Versión 0.3 (en desarrollo) — 15 de diciembre de 2026: correcciones por jefatura y vínculos del recibido

- Nueva `test_corrections_by_chief_and_incoming_links` (auditoría con jefe e integrante nuevos y el administrador fuera de la
  comisión): el integrante registra el oficio y el recibido sin vínculo, recibe 403 en «Corregir datos», al cambiar o quitar
  una relación confirmada, al quitar todas y al retirar o reemplazar un anexo, y solicita la corrección; la administración la ve
  pendiente, vincula «responde» y «pide ampliar» (5 → 7 días sin reabrir el pedido: misma fecha de creación), el código C2 no
  cambia, quitar el oficio con relaciones confirmadas da 409, tras «Quitar todas» se desvincula y la ampliación pedida
  desaparece; la solicitud se atiende una sola vez y queda en el historial. `pytest tests` (API :8001, base `sigeda_test` con
  la migración 0020): **38 aprobadas**. `npm run build` correcto. Capturas en Edge sin errores de página: ficha del integrante
  con «Solicitar corrección» y la solicitud pendiente, diálogo de solicitud, tablero de la administración con las solicitudes
  y «Corregir datos» del recibido con «Oficios que atiende».

## Versión 0.3 (en desarrollo) — 15 de diciembre de 2026: visor en el servidor y límite de 750 MB

- Visor: en el servidor la política CSP del nginx (`default-src 'self'`) bloqueaba el iframe `blob:` del visor («Este
  contenido está bloqueado»). Reproducido en Edge con un PDF sintético y la misma cabecera; con `frame-src 'self' blob:` e
  `img-src blob:` el PDF se muestra.
- Límite por archivo: 750 MB en la API (`MAX_UPLOAD_MB`, aviso «supera el límite de 750 MB»), nginx (760m), Caddy local y en la
  nube (760MB; antes 70MB, que cortaba los anexos grandes en el servidor) y `.env` del servidor al desplegar. La pantalla avisa
  antes de subir un archivo mayor. `pytest tests` (API :8001, base `sigeda_test`): **37 aprobadas**; `npm run build` correcto.

## Versión 0.3 (en desarrollo) — 11 de diciembre de 2026: anexos y puntos (fase 2)

- Archivos posteriores: `test_annex_files_later` (agregar con código siguiente, recuperar carpeta sin duplicar, reemplazo que
  conserva código y carpeta, retiro bloqueado con relación confirmada, código liberado reutilizado). `pytest tests`: **27 aprobadas**.
- Anexo que amplía otro archivo (migración 0014, dentro de `test_annex_files_later`): vínculo al principal y entre anexos, ciclo
  rechazado, el principal no amplía, el reemplazo conserva y redirige vínculos. **27 aprobadas**; captura sin errores de página.
- Archivos grandes: límite 2 GB por archivo (archivo sintético de 300 MB guardado). Partes para lectura: `test_reading_parts_split`
  (rangos continuos, cada parte bajo el límite, original intacto) y `test_reading_parts_api` con la API de pruebas en
  `READ_PART_MB=1` (panel, descarga, expediente ZIP con partes). **29 aprobadas** (pytest tests).

- `pytest tests` (API :8001, base `sigeda_test`): **26 aprobadas**. Nueva `test_annex_points`: rutas de carpeta conservadas
  (y saneadas: `../../` se elimina), panel con requerimiento y puntos, relación manual confirmada, validaciones 422, revisión en
  bloque, evidencia visible en el punto, emitido sin panel, evidencia confirmada que bloquea la anulación.
- Prueba real de la IA en la base de prueba con datos ficticios (3 puntos, 4 anexos en carpetas), Haiku: resolución que aprueba
  el POI → P1 complementaria; informe SCI 2024 cuando se pedían 2024 y 2025 → P2 **parcial** (tras pedir la comparación
  explícita de alcance); cuadro de personal → P3 directa; directorio → no determinada. US$ 0,0018 en total.
- `npm run build` correcto; capturas en Edge de la lista, la vista por carpeta y la vista por punto.

## Versión 0.3 (en desarrollo) — 11 de diciembre de 2026: correspondencia recibida (fase 1)

- `pytest tests` (API :8001, base `sigeda_test`): **25 aprobadas**. Nuevas: `test_incoming_proposal_normalization` (relaciones
  coherentes con el origen, ampliación pedida, recepción, correo sin número) y `test_incoming_shipment` (principal `C2.p.n` y
  anexos `.1/.2` en el orden elegido; validaciones 422 de fecha, días sin oficio, relación incoherente y anexo ajeno; recepción
  por Casilla; ampliación «solicitada» con 10 días que no duplica la respuesta; principal repetido 409 y anexo reenviado marcado;
  complemento por correo; la respuesta bloquea anular el oficio; descarte).
- `npm run build` correcto. Captura en Edge con un oficio ficticio en ADE-2026-1: Haiku propuso número, fecha, asunto,
  remitente, «responde a» y «pide ampliar el plazo de» C1.1.2 con 10 días, puntos 1 y 2 y dos anexos mencionados
  (US$ 0,001). Borrador descartado después.
- Migración `0013` aplicada a `sigeda_test` y a la base de trabajo (respaldo previo `sigeda-antes-0013-20261211-173445`).
- Corrección: un escaneo con sello de firma digital (mesa de partes) tenía poco texto digital y no pasaba por OCR; la IA solo veía el
  sello. Ahora una página cubierta por una imagen con menos de 800 caracteres digitales se lee con OCR y conserva el texto del
  sello (oficios, recibidos y buscador). Probado con el oficio real escaneado: el OCR obtiene número, fecha, asunto y referencia.
  `pytest tests`: 25 aprobadas.

## Versión 0.3 (en desarrollo) — 11 de diciembre de 2026: anulación completa

- `pytest tests` (API :8001, base `sigeda_test`): **23 aprobadas**. Nueva `test_annulment_cleans_and_blocks`: el original
  reiterado no se anula (409) y el reiterativo sí; tras anular, el oficio sale de requerimientos, matriz, repositorio, buscador
  y tablero; su requerimiento no admite cambios (409) pero su ficha conserva puntos y archivo; el antecedente se retira con
  historial; una respuesta de la entidad bloquea hasta anularla; no se registra respuesta a un oficio anulado.
- `npm run build` correcto. En la base de trabajo (solo lectura): ADE-2026-2 pasa de 8 requerimientos, 136 puntos y
  9 documentos visibles a 0; ADE-2026-1 sin cambios.

## Versión 0.3 (en desarrollo) — 11 de diciembre de 2026: documentos relacionados y ampliación de plazo

- `pytest tests` con la API de prueba (puerto 8001, base `sigeda_test`): **22 aprobadas**. Nuevas: separación de citas agrupadas y
  propuesta de ampliación de la IA; oficio de ampliación (5 días desde el vencimiento del 9/11 → 16/11; validaciones de parcial,
  de oficio sin plazo y de tipo; corrección con motivo → 19/11; segunda ampliación encadenada; anulación que recalcula; la
  ampliación no cuenta como respuesta).
- `npm run build`: correcto. Capturas en Edge de la revisión (documentos relacionados y campos de ampliación) y de la ficha.
- Migración `0012` aplicada a `sigeda_test` y a la base de trabajo (respaldo previo `sigeda-antes-0012-20261211-144649`).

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

## Versión 0.3 (en desarrollo) — 15 de diciembre de 2026: revisión del MCP (búsqueda, límites y sustento)

| Comprobación | Resultado |
| --- | --- |
| `test_mcp_delivers_originals_without_indexing` (ampliada) | «Activo AO» en `JQ4` (columna 277) encontrado con `busqueda_completa`; «Sin coincidencias» definitivo solo con búsqueda completa; rango Excel invertido y páginas `desde=4, hasta=2` rechazados. Con límites reducidos en la prueba: la página del oficio llega en varios tramos con `desde_caracter` y unida es idéntica al texto completo; el inventario llega en tramos sin repetir ni perder archivos (6); el rango Excel se completa siguiendo `siguiente` (también cuando la hoja termina antes del rango pedido); la búsqueda limitada a 2 coincidencias continúa hasta completar; `text_result` con un contenido mayor al máximo responde error legible y no JSON recortado. Sustento con código inexistente rechazado y no guardado; un archivo sin vincular (en minúsculas) aceptado y normalizado. |
| `test_point_evaluation_with_external_ai` (ampliada) | `listar_documentos` con `siguiente` nulo; propuesta con un código ajeno rechazada (nombra el código, no se guarda); «Pegar resultado de la IA» con un código inexistente lo informa y no crea la propuesta. |

## Versión 0.3 (en desarrollo) — 15 de diciembre de 2026: MCP entrega los originales sin esperar el OCR

| Comprobación | Resultado |
| --- | --- |
| Suite completa (:8001, `sigeda_test`) | **39 aprobadas**. Nueva `test_mcp_delivers_originals_without_indexing` sobre el expediente ficticio (`demo_evaluacion.py`), sin ningún texto extraído por SADE: `indice_pedido` (8 numerales, el 7 con el Excel confirmado, 6 archivos, los no vinculados marcados); `leer_excel` lista hojas, encuentra «Código OEI/AEI/AOI» en `POI 2024!A4`, `C4`, `E4` y lee `A4:I11` con coordenadas; `leer_paginas` indica que la p. 3 del escaneo no tiene texto y la entrega como JPEG; el oficio se lee por texto digital (numeral 7); `obtener_documento` devuelve el Excel incrustado y un enlace que descarga el mismo archivo, rechaza una firma alterada y deja de servir al pausar la conexión; un código ajeno al pedido da error. |
| Frontend | `npm run build` sin errores (texto sugerido para ChatGPT y citas por hoja y rango). |

### Prueba de aceptación en ChatGPT (por completar con el usuario)

| Formato | Mecanismo probado | ¿Lo abrió ChatGPT? |
| --- | --- | --- |
| Oficio (PDF digital) | `leer_paginas` modo texto | pendiente |
| Excel sin indexar | `leer_excel` (buscar y rango) | pendiente |
| Excel original | `obtener_documento`: recurso incrustado / enlace de 15 min | pendiente |
| PDF escaneado | `leer_paginas` modo imagen (p. 3) | pendiente |
| PDF completo | `obtener_documento`: recurso incrustado / enlace de 15 min | pendiente |

## Versión 0.3 (en desarrollo) — 14 de diciembre de 2026: una conexión MCP por auditoría

| Comprobación | Resultado |
| --- | --- |
| Suite completa (:8001, `sigeda_test`, migración 0017) | **34 aprobadas**. `test_point_evaluation_with_external_ai` actualizada: una sola conexión por auditoría (crearla de nuevo devuelve la misma dirección), listar_pedidos, `pedido` obligatorio por código C1 o número, pausar (rechaza), reanudar (misma dirección) y cambiar clave (la anterior deja de servir). |
| Frontend | `npm run build` sin errores; capturas en Edge (tarjeta «Crear conexión para ChatGPT» y ventana), sin errores de página. |
| Túnel en la red de la oficina | Cloudflare falla por QUIC y por HTTP/2 (puerto 7844 bloqueado); el agente de ngrok (`connect.ngrok-agent.com:443`) no completa el saludo TLS. Probar desde otra red. |
| Base de trabajo | Respaldo `respaldos/sigeda-antes-0017-20261214-142555.dump` + `storage-antes-0017-…` y migración a 0017. |

## Versión 0.3 (en desarrollo) — 14 de diciembre de 2026: evaluación por punto con IA externa

| Comprobación | Resultado |
| --- | --- |
| Suite completa (:8001, `sigeda_test`, migración 0016) | **34 aprobadas**. Nueva `test_point_evaluation_with_external_ai`: acceso temporal MCP (initialize, tools/list, las cinco herramientas, clave alterada y acceso revocado rechazados), propuestas por MCP y por «Pegar resultado», aceptar exige archivo confirmado, propuesta revisada una sola vez, paquete ZIP con matriz y texto. |
| Frontend | `npm run build` sin errores; capturas en Edge con datos sintéticos (opciones, acceso con dirección del túnel, revisar y aceptar), sin errores de página. |
| Base de trabajo | Respaldo `respaldos/antes-0016-*` (pg_dump + archivos) y migración a 0016. |

## Versión 0.3 (en desarrollo) — 14 de diciembre de 2026: ampliación pedida y fuera de plazo

| Comprobación | Resultado |
| --- | --- |
| Suite completa (:8001, `sigeda_test`) | **33 aprobadas**. Nuevas: `test_pending_extension_and_late_days` y `test_extension_pending_denied_and_late` (pedido sin respuesta no vence y cuenta en la supervisión, denegada deja el plazo anterior, respuesta 3 días hábiles tarde en la ficha y el requerimiento). `test_business_days_and_extensions` ahora espera «ampliacion_pedida» con un pedido sin respuesta. |
| Frontend | `npm run build` sin errores; capturas en Edge con datos sintéticos de `sigeda_test` (aviso en la ficha, oportunidad de la respuesta, supervisión), sin errores de página. |

## Versión 0.3 (en desarrollo) — 14 de diciembre de 2026: cadena del pedido

| Comprobación | Resultado |
| --- | --- |
| Migración `0015` | Aplicada en `sigeda_test` y en la base de trabajo (respaldo previo `pg_dump -Fc` y copia de archivos en `respaldos/antes-0015-*`). |
| Suite completa (:8001, `sigeda_test`, sin clave de IA) | **31 aprobadas**. Nuevas: `test_reiteration_pairing_proposal` (punto mencionado, literal, mismo numeral, indicación de la IA) y `test_reiteration_chain` (propuesta sin guardar, 422 con punto de otro oficio, emparejamiento, motivo obligatorio al corregir, historial, respuesta al reiterativo en la cadena, plazo que rige, supervisión parcial en el original, 409 al quitar un punto reiterado). |
| Frontend | `npm run build` sin errores; capturas en Edge con datos sintéticos de `sigeda_test` (cadena en el original y en el reiterativo, «Emparejar puntos»), sin errores de página. El usuario probó el registro de un reiterativo en su base. |

## Versión 0.3 (en desarrollo) — 14 de diciembre de 2026: corregir y quitar relaciones

| Comprobación | Resultado |
| --- | --- |
| Suite completa contra la API de pruebas (:8001, base `sigeda_test`, sin clave de IA) | **29 aprobadas**. `test_annex_points` amplía: bloqueo de la anulación con mensaje «Quitar todas las relaciones», `annul-check` con conteos, corrección de punto y tipo (queda confirmada; 422 si el tipo no corresponde), unión con la relación que ya existía, «Quitar todas» (3 confirmadas), anulación posterior y 409 al quitar en un anulado. |
| Frontend | `npm run build` sin errores; capturas en Edge de «Anexos y puntos» (lápiz y botón), corrección de relación y ventana Anular. El diálogo de confirmación se canceló: no se cambiaron datos de la base de trabajo. |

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

## Costos de IA y tipo de cambio — 14 de diciembre de 2026

| Comprobación | Resultado |
| --- | --- |
| Migración `0019` | Aplicada en `sigeda_test` y en la base de trabajo (respaldo `sigeda-antes-0019-*.dump`). |
| Suite completa (API de pruebas :8001) | **37 aprobadas**: `test_ai_costs_dashboard` (registro de consulta correcta y fallida, RLS: sin contexto de administración no se leen los costos, 403 para no administradores, totales US$ 0,15 → S/ 0,525 con TC 3,5 del último día publicado, exportación a Excel) y `test_ai_costs_prices_and_bcrp_rates` (tarifas con sufijo de versión, lectura de la respuesta del BCRP con «n.d.»). |
| API del BCRP | Consulta real de PD04640PD del 1 al 14/12/2026: 7 días hábiles (p. ej. 11/12/2026: S/ 3,471). |
| Frontend | `npm run build` sin errores. Captura (Edge) del tablero con datos de la base de pruebas, sin errores de página. |

## Referencia completa y tipos de oficio — 14 de diciembre de 2026

| Comprobación | Resultado |
| --- | --- |
| Migración `0018` | Aplicada en `sigeda_test` y en la base de trabajo (respaldo previo `sigeda-antes-0018-*.dump` y carpeta de archivos). `reference` pasa a TEXT; nueva columna `letter_type_other`. |
| Suite completa (API de pruebas :8001) | **35 aprobadas**, incluida `test_outgoing_full_reference_and_other_types` (12 referencias en literales de más de 250 caracteres, «Otro» obligatorio con su descripción, «Acreditación»). |
| Frontend | `npm run build` sin errores. Captura (Edge) de «Corregir datos» con tipo «Otro» y referencia en literales, sin errores de página. |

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

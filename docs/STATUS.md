# Estado de SADE (Sistema de Auditoría de Desempeño)

> El sistema se denominaba SIGEDA. El nombre interno del código (paquete `sigeda`, variables `SIGEDA_*`, base de datos) se mantiene para no afectar instalaciones ni respaldos.

Versión **0.2.0** (10 de diciembre de 2026). Preparada para el piloto en la red local de la comisión de control.

## En desarrollo: 0.3 (rama `mejoras-v0.2`)

- **Correcciones solo por jefatura, supervisión o administración (15/12/2026):** los integrantes registran y, si hay un error, lo piden con «Solicitar corrección» (pendiente en la ficha y en el tablero hasta que se atiende; migración `0020`, tabla `correction_requests` con RLS). El servidor rechaza (403) que un integrante use «Corregir datos», retire o reemplace anexos o cambie relaciones confirmadas. La administración trabaja en todas las auditorías. «Corregir datos» de un recibido permite indicar después a qué oficio responde, de cuál pide ampliar el plazo (con los días), a qué complementa y sus antecedentes.
- **Visor y límite de archivos en el servidor (15/12/2026):** la política CSP permite el visor (`frame-src blob:`); límite de 750 MB por archivo en todo el sistema, con aviso antes de subir.

- **Costos de IA (solo administración, 14/12/2026):** cada consulta a Claude (también las fallidas) queda en `ai_usage` con acción, documento, hojas, modelo que respondió, tokens, costo en US$ y número de solicitud de Anthropic; página «Costos de IA» con totales, por mes, acción, auditoría, usuario y modelo, detalle paginado y exportación a Excel. Costo en soles con el tipo de cambio SBS venta del BCRP (API pública, serie PD04640PD; el del día o el último publicado antes), guardado en `exchange_rates`. El registro va en una transacción propia y nunca interrumpe al auditor; los totales se calculan en la base. Migración `0019`.
- **nginx sin 502 tras actualizar:** el proxy web vuelve a consultar la dirección del backend (DNS interno de Docker) cuando este se recrea.
- **Referencia completa y nuevos tipos de oficio (14/12/2026):** la referencia se registra completa y tal como figura (hasta 6 000 caracteres, una línea por referencia o literal a), b), c)); tipos de oficio «Acreditación de la comisión» y «Otro» (con «¿Qué tipo de oficio es?» obligatorio); la IA clasifica por el propósito principal y, si duda, elige «Otro». Migración `0018`.
- **Publicación en la nube (pruebas):** servidor GCP con dominio `sade-ade.lat` (`compose.cloud.yaml`, `deploy/Caddyfile.cloud`; certificados de Let's Encrypt; la IP fija redirige al dominio). Solo datos de demostración hasta autorización de la CGR.
- **Ciclo de la auditoría:** código `ADE-año-n`, registro de personas con código CGR, comisión (supervisor, jefe, 1–4 integrantes) con historial por parte, etapas con entregables y ficha con línea de tiempo (migración `0005`).
- **Códigos C1/C2:** asignación automática e inmutable por parte, archivos de cuarto nivel, anulación que libera el código y conversión de códigos históricos (migración `0006`).
- **Supervisión:** resumen por parte y requerimientos sin respuesta, parciales y vencidos en la ficha. El supervisor tiene las mismas facultades que el jefe (registra, avanza etapas y gestiona la comisión); solo cuentan como respuesta los documentos recibidos de la entidad.
- **Papeles de trabajo:** nueva página con el índice completo C1/C2 por parte, relación responde a / respondido por, archivos de cuarto nivel y descarga del índice y del expediente.
- **Feriados y días no laborables:** tabla única con interfaz (administración y jefatura editan; todos consultan), feriados nacionales precargados, región de la entidad por auditoría y recálculo automático de vencimientos (migración `0008`).
- **Ficha del oficio y corrección de errores materiales:** al hacer clic en el código o el número se abre la ficha (datos, destinatario, reiterativos, plazo, puntos con resumen y texto, archivos, texto leído del PDF e historial). "Corregir datos" y "Corregir" o "Quitar" numeral exigen un motivo que queda en el historial con el valor anterior y el nuevo; el código C nunca cambia. Sin migración.
- **Visor de documentos:** PDF, imágenes y texto se ven dentro del sistema (visor de Edge) con "Abrir en pestaña nueva" y "Descargar"; otros formatos (HTML, Office) solo se descargan, por seguridad. En la revisión de la IA, "Ver PDF en pestaña nueva" para comparar.
- **Modelo económico por defecto:** Haiku 5.5 para leer oficios y botón para releer con Opus 5.5 (evaluación en `TEST_RESULTS.md`).
- **Correspondencia recibida, fase 1 (envío de la entidad):** «Registrar documento recibido» sube el documento principal (o el correo impreso en PDF), Claude Haiku lo lee y propone tipo, número, fecha, asunto, remitente, recepción (fecha, medio con Casilla Electrónica - CGR, SGD), oficios que responde o cuyo plazo pide ampliar, días pedidos, puntos que declara atender y anexos que menciona. Los anexos se suben uno a uno (archivos, carpeta o ZIP) con avance y aviso de duplicados; al aceptar toma `C2.p.n` y los anexos `.1, .2…`, y el texto se indexa en segundo plano. Borradores pendientes como en lo emitido. Migración `0013`. Pendiente: fases 2 (anexos ↔ puntos con lectura escalonada), 3 (estado por punto en la cadena), 4 (índice ampliado y MCP) y 5 (importar el índice de Drive).
- **Correspondencia recibida, fase 2 (anexos y puntos):** botón «Anexos y puntos» en la lista y en la ficha: árbol de carpetas con código, descripción y relaciones de cada archivo, vista por punto (qué archivos responden a cada numeral y cuáles no tienen ninguno), «Relacionar con IA» con costo estimado y avance, confirmación en bloque de propuestas de confianza alta y relación manual. Se conserva la ruta de carpetas de cada anexo y las lecturas de texto pendientes se retoman al abrir la auditoría. Sin migración.
- **Evaluación por punto con ChatGPT (paso 5):** página `#/evaluacion/<oficio>` (botón en «Puntos solicitados»). **Una sola conexión MCP por auditoría** con dirección fija (se registra una vez en ChatGPT; jefatura y supervisión la pausan, reanudan o cambian la clave; migración `0017`) (`sigeda/mcp_server.py`, puerto 8010, herramientas listar_pedidos, listar_puntos, listar_documentos, leer_documento, buscar_texto y proponer_evaluacion) publicado con `entorno-dev/iniciar-chatgpt.ps1` (túnel rápido de Cloudflare); paquete ZIP (INSTRUCCIONES, MATRIZ.csv, documentos y texto) y «Pegar resultado de la IA». Migración `0016` (ai_sessions, assessment_proposals con RLS). Pendiente: prueba real con la cuenta de ChatGPT del usuario. La red de la oficina bloquea los túneles (Cloudflare, puerto 7844, y el agente de ngrok): probar desde otra red o con el paquete; la dirección pública fija definitiva llega con el despliegue en GCP.
- **Ampliación pedida y fuera de plazo:** estado «Ampliación pedida · por responder» con aviso en la ficha y en la supervisión; constancia «fuera de plazo (N días hábiles)» en el recibido, el requerimiento y la cadena. Sin migración.
- **Cadena del pedido (reiterativos):** emparejamiento de cada punto del reiterativo con el punto que reitera (propuesta de la IA, del texto o del numeral; confirmación del auditor; corrección con motivo), sección «Cadena del pedido» en la ficha y respuesta que vale para toda la cadena en la supervisión. Migración `0015`.
- **Corregir relaciones y quitarlas todas:** en «Anexos y puntos» cada relación tiene un lápiz para cambiar el punto y el tipo (propuesta de la IA o confirmada) y el botón «Quitar todas las relaciones» con confirmación; la ventana Anular de un recibido muestra cuántas relaciones tiene y ofrece el mismo botón. Sin migración.
- **Anulación completa:** lo de un oficio anulado sale de toda la operación (regla única en `sigeda/vigencia.py`); se bloquea si otro documento vigente lo reitera, amplía o responde, o si tiene evidencia o evaluación. Sin migración ni cambios de datos.
- **Documentos relacionados y ampliación de plazo:** al leer un oficio emitido, la IA propone los documentos citados en la referencia y su relación; el auditor elige el registro que corresponde. El oficio de ampliación registra días concedidos y recalcula el vencimiento de cada oficio ampliado desde el día siguiente a su vencimiento vigente; la ficha muestra «vencía → nuevo vencimiento» y permite corregirlo con motivo. Migración `0012`. Comando `python -m sigeda.cli vincular-referencias` (sin `--aplicar` solo muestra la propuesta) para vincular los oficios ya registrados.
- **Archivo principal con el código del oficio:** el oficio o carta misma es C1.1.1 y sus cargos o anexos C1.1.1.1, C1.1.1.2 (migración `0011` corrige lo ya registrado).
- **Supervisor con facultades de jefe:** registra, acepta propuestas de la IA, avanza etapas, configura y actualiza feriados.
- **Destinatario y OCR local:** entidad, nombre y cargo de quien recibe en campos separados (migración `0010`); los oficios escaneados se leen con Tesseract en el servidor antes de consultar a la IA. **Pendiente:** instalar Tesseract con idioma español en este equipo (la red bloquea la descarga automática desde GitHub).
- **Oficio emitido con IA (Claude):** subir el PDF, propuesta de todos los campos y de los puntos solicitados (texto completo y resumen ≤ 50 caracteres), detección de reiterativos y del tipo de oficio, revisión y aceptación del auditor; borradores pendientes de revisión (migración `0009`). Clave solo en el entorno local, fuera de Git.
- **Índice para IA:** índice documental con hojas CORRESPONDENCIA y LEEME y expediente ZIP organizado por código C.

## Novedades de 0.2

- **Operación sin modo demo:** `AUTH_MODE=local` con cuentas administradas. Incluye alta con contraseña temporal y cambio obligatorio, bloqueo por intentos, revocación de sesiones, eventos de seguridad y CLI `create-admin`/`unlock`. Solo la administración crea auditorías. La jefatura cambia roles y retira integrantes.
- **Migración de los Excel reales:** fechas `dd.mm.aaaa` y fecha-hora, filas combinadas de EP-MC ancladas al oficio, vínculo respuesta → oficio, requerimientos con plazo, canal, recepción y SGD propuestos desde el texto libre. Las incidencias se separan en bloqueantes y advertencias.
- **Promoción del índice histórico:** `PRC → PKG → D → REQ → REL` con tabla `legacy_codes`, documentos históricos sin original, bytes compartidos, conciliación del oficio por número y fecha, y relaciones `importada` (sin verificar). La reimportación es incremental y la exportación `indice` es compatible en 5 hojas.
- **Base de datos:** JSONB, CHECK de estados, índices compuestos por auditoría, HNSW y trigramas (si `pg_trgm` está disponible), RLS optimizada con `(SELECT current_setting(...))` y bitácora de solo inserción (migración `0004`).
- **Rendimiento:** la matriz y el dashboard se calculan con consultas agregadas en lugar de N+1.
- **Operación:** `compose.lan.yaml` con Caddy y HTTPS interno, `init-env.sh`, respaldo de base y originales con rotación, cabeceras de seguridad y registros sin datos sensibles.
- **Interfaz:** Usuarios, cambio de contraseña, gestión de integrantes, revisión de importaciones con filtros y edición de propuestas, columnas históricas en la matriz y exportación del índice.

## Verificado en este equipo

Consulte [TEST_RESULTS.md](TEST_RESULTS.md). Se verificó el backend contra PostgreSQL real, la suite de pruebas, RLS, la bitácora de solo inserción, el ensayo con los dos Excel institucionales y el build del frontend.

## Configurado, no verificado aquí

Este equipo no tiene Docker ni WSL. No se ejecutaron `docker compose up`, el proxy Caddy en la LAN, OCR con Tesseract, la prueba de humo con Playwright ni los scripts de respaldo. Los comandos para hacerlo están en [TEST_RESULTS.md](TEST_RESULTS.md#pendiente-de-ejecutar-en-el-servidor).

## Pendiente

- OIDC institucional y MFA (requisito antes de la nube).
- Revisión humana de las 840 relaciones históricas importadas y carga de los originales para conciliarlos por SHA-256.
- Drive en solo lectura y OpenAI (embeddings y evaluación asistida), solo con autorización explícita.
- RAR, imágenes independientes, paquetes anidados y cargas grandes.
- Adaptador de almacenamiento de objetos para la nube.

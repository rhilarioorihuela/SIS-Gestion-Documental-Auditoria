# SADE · Sistema de Auditoría de Desempeño (antes SIGEDA)

Contexto para Claude Code. Se carga automáticamente al abrir el proyecto en cualquier equipo.

@AGENTS.md

## Qué es y para quién

- Sistema para la comisión de control de la Contraloría General de la República (Perú) que ordena la correspondencia y la
  evidencia de las **auditorías de desempeño**. El usuario es auditor de la CGR y lo presentará como buena práctica.
- Objetivo final: que una IA revise **solo** la información necesaria para responder preguntas de auditoría, mediante un
  índice documental (LEEME, CORRESPONDENCIA, PUNTOS, DOCUMENTOS, RELACIONES, REGISTRO_TECNICO; formato del 16/12/2026) y un expediente ZIP organizado por código C.
- Stack: FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL (pgvector, RLS) · React 19 + TypeScript + Vite.
- El nombre visible es **SADE**; el nombre técnico interno sigue siendo `sigeda` (paquete, variables `SIGEDA_*`, base, correos
  demo `@sigeda.demo`). No lo renombres: rompería instalaciones y respaldos.

## Forma de trabajo acordada con el usuario

- Todo en **español** (respuestas, interfaz, errores, documentación). El usuario no es programador: explica en lenguaje claro.
- El usuario revisa pantalla por pantalla y comenta; se explica cómo funciona y **se cambia solo lo que aprueba**.
- Ramas: el trabajo va en `mejoras-v0.2` (no en `main`). Commits descriptivos en español. Subir a GitHub solo cuando lo pida.
- Antes de cerrar un cambio: pruebas (`pytest`), `npm run build` y, si es visual, captura con Playwright (Edge) para revisarlo.
- Las pruebas automáticas **nunca** contra la base de trabajo: usan la base `sigeda_test`, API en el puerto 8001 y carpeta de
  archivos aparte (ver `docs/OPERACION_LOCAL.md`). La base de trabajo debe tener solo la auditoría de demostración.
- Antes de borrar o reemplazar datos: respaldo (`pg_dump -Fc` + copia de la carpeta de archivos).
- **Desde el 14/12/2026 el usuario prueba en el servidor** (`https://sade-ade.lat`): cada cambio aprobado se despliega allí
  (`docs/DESPLIEGUE_GCP.md`). En otro equipo, empezar por `docs/TRASPASO_CLAUDE.md`. El repositorio es **público**:
  nunca subir correos, claves, contraseñas ni identificadores de Drive.

## Seguridad y datos (obligatorio)

- Los Excel reales (`insumos/`: INDICE_DOCUMENTAL_ADES_SCI, Seguimiento_Correspondencia_GORE_LIMA, AGENTS_DOCUMENTAL, ficha)
  **no** van a Git, imágenes Docker, fixtures, registros ni servicios externos. Solo inspección local mostrando conteos o patrones.
- Fuera de Git: `insumos/`, `.env`, credenciales, originales, respaldos, `diseno-auditoria.zip`.
- Drive, OpenAI o cualquier servicio externo: solo con autorización explícita y alcance acordado.
- No crear recursos facturables (GCP) sin confirmación. Nunca `docker compose down -v`.
- El logo de la CGR está autorizado por el usuario (`frontend/public/img/logo-institucional*.png`). No usar el logo de Acceso360.

## Reglas de negocio acordadas (resumen; detalle en docs/BUSINESS_RULES.md)

- Solo auditorías de desempeño. Código automático `ADE-<año>-<n>`, correlativo global por año.
- Etapas sin retroceso: Por iniciar → **Parte 1** Planeamiento (OS parte 1; cierra con Estudio Previo N.°) → **Parte 2**
  Planificación (OS parte 2; Plan N.°) → Ejecución (Informe Preliminar) → Elaboración de Informe (Informe N.° de SAGU) →
  Concluida (sigue aceptando correspondencia). Al cerrar: número, fecha y documento; la notificación es opcional y posterior.
- La crean el administrador o el jefe; ambos editan la materia. **El supervisor tiene las mismas facultades que el jefe**
  (lo reemplaza en vacaciones o licencias): registra, avanza etapas y gestiona la comisión. Los integrantes registran; corregir lo registrado es solo de jefe, supervisor o administración (que trabaja en todas las auditorías). Comisión: 1 supervisor, 1 jefe, 1–4 integrantes; puede cambiar al pasar a la Parte 2.
- Personas: nombres, código CGR y carrera obligatorios y **en mayúsculas**; nacimiento y celular opcionales, visibles solo
  para jefe, supervisor y administración.
- Códigos C (automáticos, inmodificables, máx. 4 niveles): emitidos `C1.<parte>.<n>`, recibidos `C2.<parte>.<n>`. El archivo
  principal (el oficio o la carta misma) lleva el mismo código; sus cargos y anexos son `<código>.<m>` desde 1. La parte la da la etapa; una respuesta toma la parte del oficio que responde. Al anular, el código queda
  libre y lo ocupa el siguiente documento. Importación histórica: `C1.n` → `C1.1.n` conservando el original.
- Ficha: la comisión se muestra por parte ("Parte 1 - Planeamiento - Estudio Previo") en viñetas: cargo y nombre completo.

## Diseño

- Tema institucional en `frontend/src/theme-cgr.css` (rojo #e01c19, azul #0047b3, verde #8cb312, gris #8f8f8f; Helvetica
  Neue/Arial; cabecera blanca fija, franja roja de título, tarjetas con borde superior de color, login de dos columnas).

## Estado y pendientes

- Hecho (rama `mejoras-v0.2`): ciclo de auditoría y comisión, códigos C1/C2 con anulación, vista de supervisión, página
  "Papeles de trabajo", índice documental y expediente ZIP para IA, tema CGR, nombre SADE,
  datos demo con una sola auditoría (ADE-<año>-1), feriados compartidos, oficio emitido con IA (Claude propone,
  el auditor acepta; entidad, nombre y cargo del destinatario), OCR local con Tesseract para escaneados y supervisor con
  facultades de jefe; archivo principal con el código del oficio (C1.1.1) y adjuntos .1, .2. Lectura con Haiku 5.5 y
  botón para releer con Opus 5.5. Ficha del oficio con corrección de errores materiales (motivo obligatorio, historial) y visor de PDF.
  Documentos relacionados (reitera, amplía el plazo de, responde a, antecedente) y ampliación de plazo con días hábiles
  contados desde el vencimiento vigente. Correspondencia recibida fase 1: envío = principal C2.p.n (o correo impreso) + anexos .1, .2, leído con IA, con recepción, relaciones y ampliación pedida. Fase 2: ventana «Anexos y puntos» (árbol de carpetas con ruta conservada, vista por punto, «Relacionar con IA» con lectura escalonada y costo previo, confirmación en bloque, relación manual con tipos DIRECTA/PARCIAL/COMPLEMENTARIA/REFERENCIAL/NO_DETERMINADA; agregar archivos o carpetas, reemplazar y retirar después; reintento automático de subidas). OCR también en escaneos con sello de firma digital. Anexo que amplía al principal u otro archivo del envío. Archivos de hasta 750 MB (límite acordado para no llenar el servidor) y «partes para lectura» de PDF > 200 MB (original intacto). Corregir punto y tipo de cada relación (lápiz) y «Quitar todas las relaciones» con confirmación, obligatorio antes de anular un recibido con relaciones confirmadas. Cadena del pedido: emparejamiento de puntos del reiterativo con el original (`reiterates_item_id`), sección en la ficha y respuesta que vale para la cadena. Ampliación pedida por responder (no figura vencido) y constancia «fuera de plazo (N días hábiles)». «Evaluación por punto» con ChatGPT: una conexión MCP con dirección fija por auditoría (pausar, reanudar, cambiar clave; la IA elige el pedido con listar_pedidos) por túnel (`entorno-dev/iniciar-chatgpt.ps1`) o paquete ZIP; la IA propone y el auditor acepta. La red de la oficina bloquea los túneles (Cloudflare y ngrok): probar desde otra red. Referencia completa (literales a), b)…) y tipos de oficio Acreditación y Otro. Publicado para pruebas en GCP con dominio `sade-ade.lat`. Tablero «Costos de IA» solo para administración (tokens, hojas, costo en US$ y en soles con el tipo de cambio SBS venta del BCRP). Integrantes registran; solo jefe, supervisor o administración corrigen (los integrantes usan «Solicitar corrección»); «Corregir datos» del recibido vincula después el oficio que responde o cuyo plazo pide ampliar. MCP que entrega los originales sin esperar el OCR (indice_pedido, obtener_documento con enlace de 15 min, leer_paginas texto/imagen, leer_excel); expediente ficticio con `cli demo-evaluacion` para pruebas (el ADE-2026-2 del servidor se borró; lectura automática pausada con `WORKER_REPLICAS=0`). Un chat por punto: «Indicación para ChatGPT» en cada numeral, herramienta `indice_punto` (relacionados, sin relacionar y de otros puntos) y hoja PUNTOS del índice. Copias en ChatGPT: `guardar_copias` con tarjeta «Guardar seleccionados en Biblioteca» (uploadFile con library; nombre «<código> - <nombre>»); adjuntarlas al chat lo hace el usuario («+» → Biblioteca). Índice optimizado para la IA (datos propios de cada anexo, periodo, qué cubre, `CONSIDERAR_EN_ANALISIS`; «Completar datos del índice»). El sistema empieza limpio en 2027: no se importará de otros sistemas ni Excel. «Preguntas de auditoría» (`preguntas.py`): Sonnet por defecto (avisa si es compleja) y Opus como revisión o directo; elige en el índice compacto (en caché 5 minutos), el auditor ajusta y ChatGPT lee con `pedido = P<n>`; `buscar_indice` para búsqueda puntual. «Hacer reiterativo» en la ficha del oficio emitido (`reiterativo.py`): exige todos los puntos evaluados (salvo que no haya llegado nada), uno por oficio; SADE arma la indicación y ChatGPT redacta el Word con la plantilla (fuera de Git, en `insumos/reiterativos`). «Tablero de entregables» (`tablero.py`, `board.tsx`): Kanban por etapa con partes y pesos, responsable que registra el avance, tareas por persona sin impacto, limitaciones, revisión de pares, conformidad de la jefatura, reunión del día; cierre de etapa y apertura del tablero siguiente desde 90 %. Migraciones hasta `0024`.
- Claude: clave `ANTHROPIC_API_KEY` solo en el entorno local (fuera de Git). Tesseract instalado por usuario en
  `%LOCALAPPDATA%\Programs\Tesseract-OCR` con `spa.traineddata`.
- Entrega 3 (siguiente): reiterativos con estado por punto en la cadena, respuestas que valen para original y reiterativos,
  ampliaciones de plazo (concedida, parcial, denegada y silencio administrativo positivo). Decisiones del usuario (14/12/2026):
  - Orden: (3) cadena original + reiterativos con emparejamiento de puntos; (4) ampliación denegada y marca «fuera de plazo»;
    (5) módulo «Evaluación por punto» con MCP para ChatGPT (y paquete ZIP de respaldo).
  - Reiterativo: solo repite puntos del original, a veces precisando el detalle; nunca pide información nueva (eso es otro
    oficio). A veces conserva la numeración y a veces renumera («1. En el punto 22…»): la IA propone el emparejamiento y el
    auditor lo confirma.
  - Ampliación: la entidad la pide el último día hábil; la comisión responde el mismo día o al siguiente con un oficio que cita
    el original y el pedido y fija los días concedidos. Mientras no se responde, se muestra «ampliación pedida – responder» y no
    «vencido». La denegada (sobre todo en una segunda ampliación) deja el último plazo concedido y lo que llegue después se marca
    «fuera de plazo (N días hábiles)» como constancia. **No** agregar campo de procedimiento sancionador.
  - Completitud: un punto puede completarse sumando documentos parciales de distintas áreas. La relación por documento
    (DIRECTA/PARCIAL…) no basta: hace falta la evaluación del punto con todo lo recibido (tabla `coverage_assessments`).
  - IA externa para evaluar: **ChatGPT** (cuentas personales de pago, sin API; permitido mientras la entidad adopta una
    herramienta), no Claude.ai. El usuario autorizó que lea documentos de la entidad y su texto. Pruebas: MCP en el equipo del
    usuario expuesto con un túnel; la IA solo propone y el auditor confirma en SADE; cada consulta queda en la bitácora.
- Pendiente / próximos pasos:
  - Tablero de entregables: que el usuario lo pruebe y ajuste los pesos propuestos; después, vista de cronograma y fichas de revisión (Estudio Previo, 27 numerales; Plan, 20 criterios). No hay ficha para los informes: se usa la revisión de pares.
  - «Preguntas de auditoría» construida (16/12/2026): Sonnet y Opus ya se compararon con el índice real (Sonnet alcanza salvo en las complejas, donde recomienda Opus; decisión confirmada por el usuario el 16/12/2026); falta probarla en ChatGPT (el usuario debe actualizar las
    herramientas del conector para ver `buscar_indice`). Decidido (16/12/2026): la respuesta de ChatGPT a las preguntas NO se guarda en SADE y no se agrega verificación de citas (la verificación es del auditor); solo la evaluación por punto vuelve a SADE, para sustentar el reiterativo.
  - Fase 3 (estado por punto en la cadena y reiterativos), fase 4 (MCP de solo lectura para toda la auditoría). La fase 5 (importar el índice de Drive) se descartó el 16/12/2026: no se importará nada.
  - «Failed to fetch» al subir dos PDF desde `D:\ver\RRHH\…` (no llegaron al servidor): se agregó reintento; confirmar si se repite.
  - Que el usuario siga revisando cada pantalla y pida ajustes.
  - Decidir si se desactiva el modo demostración para la presentación (oculta "Cuentas de prueba").
  - Pull request de `mejoras-v0.2` a `main` cuando el usuario lo pida.
  - **Después** de terminar la funcionalidad: despliegue en GCP (Cloud Storage para originales, Drive solo lectura, OIDC).
    El usuario no conoce GCP y quiere aprender: ejecutar `gcloud` paso a paso explicando cada comando, con facturación y
    autorizaciones aprobadas antes.

## Entorno local sin Docker (Windows)

El equipo original usaba PostgreSQL 16 portable con pgvector y Node 22 portable fuera del repositorio, con un script que
define `ADMIN_DATABASE_URL`, `DATABASE_URL`, `APP_DB_PASSWORD`, `JWT_SECRET`, `STORAGE_DIR`, `DEMO_MODE=true`,
`CELERY_ALWAYS_EAGER=true`, `REDIS_URL=memory://` y `NODE_OPTIONS=--use-system-ca` (red con inspección TLS). En un equipo nuevo:
usar Docker (`README.md`) o pedir a Claude que arme de nuevo el entorno portable; luego `python -m sigeda.bootstrap` (migra y
siembra la demo), `uvicorn sigeda.main:app --port 8000` y `npx vite preview --port 3000` en `frontend/` (proxy a la API).

# Estado de SADE (Sistema de Auditoría de Desempeño)

> El sistema se denominaba SIGEDA. El nombre interno del código (paquete `sigeda`, variables `SIGEDA_*`, base de datos) se mantiene para no afectar instalaciones ni respaldos.

Versión **0.2.0** (10 de diciembre de 2026). Preparada para el piloto en la red local de la comisión de control.

## En desarrollo: 0.3 (rama `mejoras-v0.2`)

- **Ciclo de la auditoría:** código `ADE-año-n`, registro de personas con código CGR, comisión (supervisor, jefe, 1–4 integrantes) con historial por parte, etapas con entregables y ficha con línea de tiempo (migración `0005`).
- **Códigos C1/C2:** asignación automática e inmutable por parte, archivos de cuarto nivel, anulación que libera el código y conversión de códigos históricos (migración `0006`).
- **Supervisión:** resumen por parte y requerimientos sin respuesta, parciales y vencidos en la ficha; el supervisor no ve acciones de escritura (correspondencia, requerimientos, matriz, repositorio, procesamientos) ni los módulos de importación y configuración, y la API las rechaza (403).
- **Papeles de trabajo:** nueva página con el índice completo C1/C2 por parte, relación responde a / respondido por, archivos de cuarto nivel y descarga del índice y del expediente.
- **Feriados y días no laborables:** tabla única con interfaz (administración y jefatura editan; todos consultan), feriados nacionales precargados, región de la entidad por auditoría y recálculo automático de vencimientos (migración `0008`).
- **Ficha del oficio y corrección de errores materiales:** al hacer clic en el código o el número se abre la ficha (datos, destinatario, reiterativos, plazo, puntos con resumen y texto, archivos, texto leído del PDF e historial). "Corregir datos" y "Corregir" o "Quitar" numeral exigen un motivo que queda en el historial con el valor anterior y el nuevo; el código C nunca cambia. Sin migración.
- **Visor de documentos:** PDF, imágenes y texto se ven dentro del sistema (visor de Edge) con "Abrir en pestaña nueva" y "Descargar"; otros formatos (HTML, Office) solo se descargan, por seguridad. En la revisión de la IA, "Ver PDF en pestaña nueva" para comparar.
- **Modelo económico por defecto:** Haiku 5.5 para leer oficios y botón para releer con Opus 5.5 (evaluación en `TEST_RESULTS.md`).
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

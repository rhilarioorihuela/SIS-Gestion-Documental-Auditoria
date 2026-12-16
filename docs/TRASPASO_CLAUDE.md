# Traspaso para continuar con Claude Code en otro equipo

Resumen del contexto acordado con el usuario hasta el 16/12/2026, para seguir trabajando desde otro equipo (por ejemplo,
en casa). Complementa `CLAUDE.md`, que Claude Code carga solo. **El repositorio es público**: aquí no van correos, claves,
contraseñas, cuentas de facturación ni identificadores de carpetas de Drive.

## Cómo seguir desde otro equipo

1. Clonar el repositorio y cambiar a la rama de trabajo: `git clone <repositorio>` y `git checkout mejoras-v0.2`.
2. Abrir Claude Code en la carpeta del proyecto y pedirle: «lee docs/TRASPASO_CLAUDE.md y continuemos».
3. Las pruebas del usuario se hacen **en el servidor** (`https://sade-ade.lat`), no en el equipo local. Para desplegar desde
   otro equipo hace falta instalar `gcloud` e iniciar sesión con la cuenta del proyecto de GCP (ver
   `docs/DESPLIEGUE_GCP.md`). Sin eso, se puede programar y probar localmente con Docker (`README.md`).
4. La clave de Anthropic y los Excel reales (`insumos/`) **no** están en el repositorio: nunca se suben.

## Forma de trabajo con el usuario

- El usuario es auditor de la CGR, no programador: todo en español y en lenguaje claro; cambiar solo lo que aprueba.
- Antes de cada entrega: `pytest` (base `sigeda_test`, API de pruebas en el puerto 8001), `npm run build` y captura de
  pantalla con Playwright (Edge) si es visual. Después, desplegar en el servidor para que el usuario pruebe.
- Respaldo antes de migrar o borrar datos (en local y en el servidor; el script de despliegue lo hace solo).
- Commits descriptivos en español en `mejoras-v0.2`; subir a GitHub cuando lo pida.
- Para GCP: explicar cada comando `gcloud`; pedir aprobación antes de crear cualquier recurso que se cobre.

## Red de la oficina (CGR)

- Bloquea GitHub, los túneles (Cloudflare, puerto 7844, y el agente de ngrok) y hace inspección TLS (Python usa
  `truststore`; `curl` necesita `--ssl-no-revoke`). PyPI y el BCRP sí responden.
- FortiGuard bloqueaba la IP y `sslip.io` como «Unrated»; el dominio `sade-ade.lat` abre sin bloqueo (al menos para el
  grupo del usuario; falta confirmar con sus colegas). No buscar formas de saltar el filtro (VPN, falsear el navegador).
- Desde la oficina, GitHub se alcanza solo a través del servidor de GCP (llave de despliegue del repositorio).

## Servidor en la nube (pruebas)

- GCP, prueba gratuita (crédito de unos US$ 300 que vence el 15/03/2027), proyecto `sade-auditoria-dev`, máquina
  `sade-servidor` (e2-medium, 4 GB, Santiago `southamerica-west1-a`), encendida de lunes a viernes de 8 a. m. a 8 p. m.
  (hora de Lima), IP fija y dominio **`sade-ade.lat`** (comprado para pruebas por un año; después pasar a un `.com`, por
  ejemplo `sadepe.com`; evitar «cgr» en el nombre para no parecer suplantación).
- Docker con `compose.yaml` + `compose.cloud.yaml` y `deploy/Caddyfile.cloud` (certificados de Let's Encrypt; la IP
  redirige al dominio). Modo comisión (`DEMO_MODE=false`, `AUTH_MODE=local`): **nunca** modo demostración en internet.
- Solo datos de demostración hasta que la CGR autorice documentos reales. La clave de Anthropic está en el `.env` del
  servidor (fuera de Git).
- Alerta de presupuesto mensual configurada en GCP. Subir a e2-standard-2 (8 GB) cuando lleguen documentos reales u OCR
  pesado.
- El usuario es administrador del sistema y también jefe de comisión en sus auditorías.

## Servicios externos autorizados

- **Claude (Anthropic)**: leer oficios emitidos, documentos recibidos y anexos. Haiku 5.5 por defecto (barato); Opus 5.5
  solo a pedido. No cambiar el modelo por defecto a uno más caro sin preguntar.
- **ChatGPT** (cuentas de pago del usuario, sin API): evaluación de completitud por punto mediante el servidor MCP (una
  dirección fija por auditoría). No usar Claude.ai para eso.
- **BCRP** (API pública, serie PD04640PD, tipo de cambio SBS venta): costo en soles del tablero «Costos de IA». Solo se
  envían fechas.
- Google Drive: el expediente real está en Drive y Claude solo puede leerlo para dar conteos o patrones; nunca copiar su
  contenido al repositorio. Cualquier otro servicio externo requiere autorización explícita.

## Decisiones de negocio recientes (detalle en docs/BUSINESS_RULES.md)

- Ampliación de plazo: la entidad la pide el último día hábil y la comisión responde ese día o el siguiente; mientras no
  responde, se muestra «ampliación pedida – responder» y no «vencido». Denegada: rige el último plazo concedido y lo que
  llegue después queda «fuera de plazo (N días hábiles)». No agregar procedimiento sancionador.
- Reiterativos: solo repiten puntos del original (a veces renumerados); la IA propone el emparejamiento y el auditor
  confirma. La información nueva va en otro oficio.
- Anular un recibido con relaciones confirmadas exige quitarlas antes (botón «Quitar todas las relaciones»).
- Completitud: un punto se completa sumando documentos parciales; se evalúa con todo lo recibido (tabla
  `coverage_assessments`).
- Oficio emitido: la referencia se registra completa, tal como figura (literales a), b), c) en líneas); tipos de oficio:
  requerimiento, ampliación, comunicación, **acreditación** y **otro** (con descripción). La IA clasifica por el propósito
  principal.
- Costos de IA: tablero solo para administración, con costo en US$ y en soles.

## Decisiones del 15 y 16/12/2026

- **Permisos:** los integrantes registran; corrigen jefe, supervisor o administración (que trabaja en todas las auditorías). El integrante usa
  «Solicitar corrección». Cada ruta verifica el rol en el servidor, no solo en la pantalla.
- **Lectura en ChatGPT:** SADE entrega los originales por MCP sin esperar el OCR (lectura automática del servidor en pausa) y se usa **un chat por
  numeral**, con tres grupos: relacionados, sin relacionar y de otros puntos. Límite por archivo: 750 MB, no subirlo sin preguntar.
- **Índice Excel:** rige el formato del 16/12/2026. No se importará nada de otros sistemas: SADE empieza limpio en 2027.
- **Preguntas de auditoría:** Sonnet por defecto y Opus para las complejas (definitivo, salvo que el usuario reporte omisiones). SADE termina al entregar
  la indicación: la respuesta de ChatGPT **no** se guarda y **no** se agrega verificación automática de citas (crearía una falsa expectativa). No volver a
  proponer ninguna de las dos cosas.
- **Hacer reiterativo:** uno por oficio, no por punto; exige todos los puntos evaluados, salvo que no haya llegado nada. ChatGPT redacta el Word con la
  plantilla de la comisión, que está fuera de Git (`insumos/reiterativos`) y debe copiarse aparte al otro equipo.
- **Tablero de entregables:** reglas en `docs/BUSINESS_RULES.md`. Se diseñó con los cronogramas de la comisión (`insumos/seguimiento_avances`, fuera de
  Git porque tienen nombres, códigos y vacaciones).
- El usuario cuida el costo: mostrar siempre el estimado antes de gastar en IA.

## Qué falta copiar a mano al otro equipo

No está en GitHub, a propósito: la carpeta `insumos/`, la clave de Anthropic, el `.env`, la base de datos y los archivos originales. Para programar no
hacen falta: las pruebas usan datos ficticios. Las notas internas de Claude tampoco se suben porque contienen datos de cuentas; lo necesario está aquí.

## Pendientes

- **Tablero:** que el usuario lo pruebe en el servidor y ajuste los pesos; luego, cronograma y fichas de revisión del Estudio Previo y del Plan.
- **Reiterativo:** primera prueba real en ChatGPT.
- **Preguntas:** actualizar las herramientas del conector de ChatGPT (para ver `buscar_indice`) y probar una pregunta completa.
- **Celular:** la cabecera desborda el ancho en todas las pantallas.
- Calidad: integración continua en GitHub, ruff/mypy y ESLint, pruebas de pantallas, dividir `workflow.py` e `imports.py`, respaldos automáticos y
  monitoreo en el servidor.
- «Cerrar y archivar auditoría»: falta que el usuario defina el formato de la base de la CGR, el tipo de Drive, qué registro mínimo queda en SADE y el
  plazo de conservación.
- Estado por punto en la cadena de reiterativos, modo demostración para la presentación y pull request de `mejoras-v0.2` a `main` cuando el usuario lo pida.

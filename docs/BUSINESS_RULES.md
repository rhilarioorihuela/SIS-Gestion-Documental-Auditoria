# Reglas de negocio

- Una auditoría determina el ámbito de acceso. La administración crea cuentas y auditorías; la jefatura añade cuentas existentes a su comisión, cambia roles y retira integrantes, sin dejar la auditoría sin jefatura. Cada integrante revisa los numerales y documentos de sus auditorías.
- Registra por separado las fechas de emisión, notificación y recepción. Las fechas desconocidas quedan vacías. El cargo requiere fecha efectiva y canal.
- El primer día hábil se cuenta a partir del día siguiente de la notificación. Se excluyen los fines de semana, los feriados y los días no laborables. El cálculo se hace por fechas en el contexto de Lima. Un plazo expreso validado prevalece al registrar el cargo.
- **Feriados:** una sola tabla para todas las auditorías (página *Feriados*). Cada día es *feriado* o *día no laborable* y es nacional o de una región. La consultan todas las cuentas; la registran y actualizan la administración y la jefatura de comisión. Se precargan los feriados nacionales de 2025 a 2027 y un botón agrega los de cualquier año (incluye Jueves y Viernes Santo). Cada auditoría indica en *Configuración* la región de la entidad (aplica sus feriados regionales) y puede tener días adicionales propios. Si cambia cualquiera de estos días, los vencimientos notificados se recalculan automáticamente.
- Las ampliaciones solicitadas o denegadas se registran como eventos. La concesión vigente exige fecha efectiva y nuevo vencimiento. La matriz conserva el estado del plazo separado de la cobertura documental.
- Un oficio recibido puede atender varios requerimientos. Una comunicación puede llegar por múltiples canales y conservar ocurrencias del mismo archivo. El hash deduplica bytes dentro de la auditoría; cada ocurrencia conserva su vínculo de recepción.
- Los numerales se registran literalmente. Su clave es el requerimiento y numeral. La jerarquía impide ciclos y vínculos a padres de otros oficios. Las ediciones conservan la versión anterior del texto.
- La confirmación de una relación documental, la evaluación de cobertura y la suficiencia probatoria son decisiones distintas. Para registrar cobertura completa o parcial se exige una relación confirmada. Una nueva respuesta vuelve desactualizada la última evaluación vigente y conserva su historial.
- Los fragmentos citan página física, párrafo, tabla o fila. El OCR queda marcado para revisión. La API devuelve el original bajo autenticación.
- La importación conserva los datos de origen y las propuestas por separado. Las incidencias **bloqueantes** (claves obligatorias ausentes, referencias obligatorias rotas, fechas ilegibles) excluyen la fila. Las **advertencias** (SHA-256 ausente, paquete opcional inexistente, fechas incompatibles, respuesta anterior al oficio) no impiden la importación y quedan visibles para la revisión.
- **Correspondencia (EP-MC):** las filas combinadas se anclan al oficio de la fila superior. El oficio se emite solo con sus celdas propias. La respuesta de la misma fila se vincula como `responde` (o `solicita_ampliacion` si el asunto lo indica). Un oficio emitido cuyo asunto es un requerimiento genera Request, notificación y vencimiento. El canal, la fecha de recepción y los códigos SGD que se extraen del texto libre quedan como propuesta editable.
- **Índice documental:** se promueve en el orden `PRC → PKG → D → REQ → REL`. Cada código histórico se registra una sola vez por auditoría (`legacy_codes`), por eso reimportar no duplica. Un REQ se concilia con un oficio existente solo si el número y la fecha coinciden de manera inequívoca; si no, se crea el oficio. Una relación sin numeral queda a nivel de oficio. Una relación sin oficio identificable queda pendiente de clasificación.
- Las relaciones históricas se crean con el estado `importada`. **No equivalen a evidencia confirmada** ni habilitan una cobertura completa o parcial: requieren revisión humana. Los documentos sin SHA-256 no se consideran duplicados. Varios códigos D con el mismo SHA-256 comparten bytes y conservan cada ocurrencia.
- Un documento histórico sin original muestra el estado `historico`. Al cargar un archivo con el mismo SHA-256 se agrega la versión y se procesa.

## Ciclo de la auditoría de desempeño (0.3)

- Solo auditorías de desempeño. El código `ADE-<año>-<n>` es correlativo global por año de registro y lo asigna el sistema.
- Etapas en orden, sin retroceso: **Por iniciar** (entidad, materia tentativa editable y periodo) → **Planeamiento** (Parte 1, cierra con el Estudio Previo N.°) → **Planificación** (Parte 2, cierra con el Plan N.°) → **Ejecución** (cierra con el Informe Preliminar) → **Elaboración de Informe** (cierra con el Informe N.° de SAGU) → **Concluida**, que sigue aceptando correspondencia.
- El cierre de una etapa registra número, fecha y documento. La fecha de notificación y su sustento son opcionales y pueden registrarse después. La OS de la Parte 1 y de la Parte 2 puede llegar tarde.
- La administración o el jefe crea la auditoría; ambos editan la materia. Solo el jefe avanza etapas. El supervisor solo consulta.
- Comisión: 1 supervisor, 1 jefe y de 1 a 4 integrantes, elegidos del registro de personas (nombre, código CGR y carrera obligatorios; fecha de nacimiento y celular opcionales, visibles solo para jefe, supervisor y administración). Al pasar a la Parte 2 se confirma o modifica la comisión y queda el historial por parte.

## Códigos de papel de trabajo C1/C2 (0.3)

- Emitidos `C1.<parte>.<n>`; recibidos `C2.<parte>.<n>`; sus archivos (cargos, anexos) `<código>.<m>`. Máximo cuatro niveles; el contenido interno de un comprimido conserva su ruta dentro de la carpeta del archivo.
- La parte la determina la etapa al registrar (Parte 1 = Planeamiento). Una respuesta toma la parte del oficio al que responde, aunque llegue en la Parte 2.
- El código lo asigna el sistema y no se edita. Es independiente del identificador interno. Al anular un registro (con motivo) su código queda libre y lo toma el siguiente documento del mismo tipo y parte; el registro anulado se conserva con su código anterior para trazabilidad.
- Importación histórica: los códigos `C1.n` de la Parte 1 se convierten a `C1.1.n` y el código original queda como referencia (`legacy_paper_code`).

## Índice documental y expediente para IA (0.3)

- `exports/indice`: las cinco hojas y cabeceras del INDICE_DOCUMENTAL histórico más `CORRESPONDENCIA` (códigos C, qué responde a qué, archivos, carpeta) y `LEEME` (cómo navegarlo). `ID_DOCUMENTO` usa el código C del archivo; `RUTA_ORGANIZADA` es la ruta dentro del expediente.
- `exports/expediente`: ZIP con `INDICE_DOCUMENTAL.xlsx`, `LEEME.txt` y los originales en `C1_EMITIDOS|C2_RECIBIDOS/PARTE_n/<código> - <documento>/<código.m> - <archivo>` y `ENTREGABLES/`. La IA ubica el requerimiento, filtra RELACIONES y lee solo los archivos indicados. Los registros anulados no se incluyen. Contiene información reservada: no se comparte fuera de la comisión.
- Los nombres y apellidos, el código CGR y la carrera se guardan en mayúsculas y con un solo espacio entre palabras, sin importar cómo se escriban (migración `0007` para los ya registrados). El correo no se modifica.

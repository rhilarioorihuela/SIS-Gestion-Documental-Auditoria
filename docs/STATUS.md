# Estado de SIGEDA

Versión **0.1.0**. La auditoría piloto es sintética. Siguen faltando el índice documental institucional, la matriz de correspondencia institucional, la ficha de mapeo y las instrucciones del agente documental anterior. Se usaron las cabeceras publicadas en la especificación y un generador de insumos ficticios.

## Operativo en demostración

- Inicio de sesión, alta y selección de auditoría, invitación de cuentas demo existentes y control de acceso de comisión.
- Registro de correspondencia y numerales jerárquicos, cargos, feriados, vencimientos y ampliaciones. Una respuesta puede referirse a varios oficios y tener varias recepciones.
- Matriz de seguimiento, evidencia revisable, cobertura manual versionada, indicadores derivados de PostgreSQL y exportaciones XLSX.
- Almacenamiento local con SHA-256, ocurrencias, ZIP acotado, extracción PDF/DOCX/XLSX/texto y OCR local. Trabajos duraderos con avance, errores y reintento.
- Búsqueda FTS en español, coincidencias en texto y metadatos, anclas y descarga autenticada del original.
- Importación histórica Excel con conservación de columnas, vista previa, corrección de propuestas de recepción, confirmación idempotente, reporte de incidencias y alta de correspondencia conciliada.

## Pendiente

- Conciliar los archivos institucionales reales y promover el índice histórico a inventario operativo tras validar cada referencia contra sus originales.
- Integrar OAuth de Drive para inventario real. El adaptador de solo lectura se entrega como contrato pendiente de pruebas con carpeta autorizada.
- Habilitar, medir y validar OpenAI, evaluación asistida y recuperación híbrida. La API contiene el adaptador, almacenamiento vectorial y fusión RRF, deshabilitados en el recorrido demo. El flujo de revisión de cobertura es manual.
- OIDC institucional, administración global de cuentas, resolución de conflictos de conciliación y clasificación automática.
- RAR, archivos de imagen independientes, paquetes anidados y cargas de 5 GB. El desarrollo limita la carga a 64 MB por defecto y descompresión a 128 MB.
- Medición de rendimiento y restauración coordinada de binarios para el despliegue compartido.

Consulta [pruebas](TEST_RESULTS.md), [reglas](BUSINESS_RULES.md) y [siguiente iteración](ROADMAP.md).

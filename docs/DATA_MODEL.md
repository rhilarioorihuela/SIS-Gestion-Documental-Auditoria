# Modelo de datos

Las claves internas son UUID serializados de forma uniforme. Los índices y claves foráneas compuestas incluyen el identificador de auditoría cuando hay referencias de negocio.

```mermaid
erDiagram
  AUDITS ||--o{ AUDIT_MEMBERS : tiene
  USERS ||--o{ AUDIT_MEMBERS : integra
  AUDITS ||--|| AUDIT_SETTINGS : configura
  AUDITS ||--o{ CORRESPONDENCE : contiene
  CORRESPONDENCE ||--o{ CORRESPONDENCE_LINKS : vincula
  CORRESPONDENCE ||--o{ REQUESTS : solicita
  CORRESPONDENCE ||--o{ RECEIPTS : recibe
  REQUESTS ||--o| NOTIFICATIONS : notifica
  REQUESTS ||--o{ DEADLINE_EXTENSIONS : amplía
  REQUESTS ||--o{ REQUEST_ITEMS : requiere
  REQUEST_ITEMS ||--o{ ITEM_REQUIREMENTS : detalla
  RECEIPTS o|--o{ DOCUMENT_OCCURRENCES : aporta
  DOCUMENTS ||--o{ DOCUMENT_OCCURRENCES : registra
  DOCUMENTS ||--o{ DOCUMENT_VERSIONS : versiona
  DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : ancla
  DOCUMENT_CHUNKS ||--o{ CHUNK_EMBEDDINGS : representa
  REQUEST_ITEMS ||--o{ REQUEST_ITEM_EVIDENCE : relaciona
  DOCUMENTS ||--o{ REQUEST_ITEM_EVIDENCE : sustenta
  REQUEST_ITEMS ||--o{ COVERAGE_ASSESSMENTS : evalúa
  DOCUMENT_OCCURRENCES ||--o| JOBS : procesa
  IMPORT_BATCHES ||--o{ IMPORT_ROWS : conserva
```

Los paquetes conservan su ZIP original y sus ocurrencias de archivos. Los trabajos mantienen avance, intentos e incidencias. Las operaciones principales registran auditoría, actor, evento y fecha en `audit_logs`.

`document_chunks` indexa `to_tsvector('spanish', text)` mediante GIN. `chunk_embeddings` conserva modelo, versión y dimensión 1536. Las evaluaciones conservan referencias a documentos y fragmentos; las relaciones con fragmentos validan que su documento y auditoría coincidan.

Los lotes de importación guardan huella del libro, hojas, filas, literal, propuestas e incidencias. El índice histórico conserva D, PKG, REQ, REL y PRC. La asociación a originales y la promoción del inventario histórico quedan en conciliación posterior.

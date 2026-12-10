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
  PROCESSING_RUNS ||--o{ PACKAGES : agrupa
  AUDITS ||--o{ LEGACY_CODES : mapea
  USERS ||--o{ SECURITY_EVENTS : registra
```

Los paquetes conservan su ZIP original y sus ocurrencias de archivos. Los trabajos mantienen avance, intentos e incidencias. Las operaciones principales registran auditoría, actor, evento y fecha en `audit_logs`.

`document_chunks` indexa `to_tsvector('spanish', text)` mediante GIN. `chunk_embeddings` conserva modelo, versión y dimensión 1536. Las evaluaciones conservan referencias a documentos y fragmentos; las relaciones con fragmentos validan que su documento y auditoría coincidan.

Los lotes de importación guardan la huella del libro, las hojas, las filas literales, las propuestas, las incidencias y las advertencias.

## Cambios de la migración 0004

- `users` incorpora `is_admin`, `active`, `must_change_password`, `failed_attempts`, `locked_until`, `last_login`, `token_version` y `password_changed`, con un índice único sobre `lower(email)`. `security_events` registra ingresos, bloqueos y cambios de cuentas, y solo admite inserción.
- `processing_runs` (PRC) y `legacy_codes` (`audit_id`, `kind`, `code` → `entity_id`, con UNIQUE). Esta tabla hace idempotente la promoción histórica.
- Metadatos históricos en `documents` (`origin`, `kind`, `doc_number`, `doc_date`, `issuer`, `description`, `parent_id`; `sha256` admite nulo), `packages`, `document_occurrences` (`legacy_code`, `organized_path`), `request_items` (`description`, `legacy_status`) y `request_item_evidence` (`relation_type`, `confidence`, `legacy_*`).
- Todas las columnas JSON pasan a JSONB. CHECK de estados en documentos, trabajos, evidencia, cobertura, recepciones, ampliaciones y tipos de vínculo.
- Índices compuestos `(audit_id, …)` para los listados, HNSW en `chunk_embeddings` y GIN de trigramas en `document_chunks.text` y `documents.name` cuando existe `pg_trgm`.
- Las políticas RLS usan `(SELECT current_setting('sigeda.audit_id', true))::uuid`, que se evalúa una vez por consulta. `audit_logs` y `security_events` no admiten UPDATE ni DELETE desde `sigeda_app`.

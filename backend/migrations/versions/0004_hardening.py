"""Endurece seguridad, rendimiento e integridad; prepara la promoción del índice histórico.

- Cuentas locales con bloqueo, versión de sesión y cambio obligatorio de contraseña.
- Bitácora de seguridad global y bitácora de auditoría de solo inserción.
- JSON -> JSONB, índices compuestos por auditoría, trigramas, HNSW y FTS.
- Políticas RLS con contexto evaluado una vez por consulta.
- Restricciones CHECK de estados y tablas de códigos históricos y procesamientos.
"""

from alembic import op

revision = "0004"
down_revision = "0003"

CURRENT_AUDIT = "(SELECT current_setting('sigeda.audit_id', true))"
CURRENT_USER = "(SELECT current_setting('sigeda.user_id', true))"

SCOPED_TABLES = (
    "audit_logs", "audit_members", "audit_settings", "correspondence", "documents", "import_batches",
    "correspondence_links", "document_versions", "import_rows", "packages", "receipts", "requests",
    "deadline_extensions", "document_chunks", "document_occurrences", "notifications", "request_items",
    "chunk_embeddings", "coverage_assessments", "item_requirements", "jobs", "request_item_evidence",
    "processing_runs", "legacy_codes",
)

JSONB_COLUMNS = (
    ("audit_settings", "holidays"), ("audit_settings", "groups"), ("receipts", "sgd_codes"),
    ("request_items", "revisions"), ("notifications", "revisions"), ("jobs", "errors"),
    ("coverage_assessments", "citations"), ("import_batches", "counts"), ("import_rows", "values"),
    ("import_rows", "issues"), ("import_rows", "proposed"),
)


def policy(table):
    scope = f"id = {CURRENT_AUDIT}" if table == "audits" else f"audit_id = {CURRENT_AUDIT}"
    extra = {
        "audits": f" OR EXISTS (SELECT 1 FROM audit_members m WHERE m.audit_id = audits.id AND m.user_id = {CURRENT_USER})",
        "audit_members": f" OR user_id = {CURRENT_USER}",
    }.get(table, "")
    op.execute(f"DROP POLICY IF EXISTS audit_scope ON {table}")
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY audit_scope ON {table} USING ({scope}{extra}) WITH CHECK ({scope})")


def upgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm') THEN
                CREATE EXTENSION IF NOT EXISTS pg_trgm;
            END IF;
        END $$
    """)

    # --- Cuentas y bitácoras -------------------------------------------------------------
    op.execute("""
        ALTER TABLE users
            ADD COLUMN IF NOT EXISTS is_admin BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN IF NOT EXISTS active BOOLEAN NOT NULL DEFAULT true,
            ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN IF NOT EXISTS failed_attempts INTEGER NOT NULL DEFAULT 0,
            ADD COLUMN IF NOT EXISTS locked_until TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS last_login TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1,
            ADD COLUMN IF NOT EXISTS password_changed TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS created TIMESTAMPTZ NOT NULL DEFAULT now()
    """)
    op.execute("ALTER TABLE users ADD CONSTRAINT users_email_lower CHECK (email = lower(email)) NOT VALID")
    op.execute("GRANT SELECT, INSERT, UPDATE ON users TO sigeda_app")

    op.execute("""
        CREATE TABLE IF NOT EXISTS security_events (
            id VARCHAR(36) PRIMARY KEY,
            user_id VARCHAR(36),
            email VARCHAR(250),
            event VARCHAR(60) NOT NULL,
            ip VARCHAR(64),
            details JSONB NOT NULL DEFAULT '{}'::jsonb,
            created TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_security_events_created ON security_events (created DESC)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_security_events_user ON security_events (user_id, created DESC)")
    op.execute("GRANT SELECT, INSERT ON security_events TO sigeda_app")

    op.execute("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS details JSONB NOT NULL DEFAULT '{}'::jsonb")
    op.execute("CREATE INDEX IF NOT EXISTS ix_audit_logs_audit_created ON audit_logs (audit_id, created DESC)")
    # La bitácora de auditoría es de solo inserción para el rol de aplicación.
    op.execute("REVOKE UPDATE, DELETE ON audit_logs FROM sigeda_app")

    op.execute("ALTER TABLE audits ADD COLUMN IF NOT EXISTS active BOOLEAN NOT NULL DEFAULT true")
    op.execute("ALTER TABLE audits ADD COLUMN IF NOT EXISTS created TIMESTAMPTZ NOT NULL DEFAULT now()")
    op.execute("ALTER TABLE audit_members ADD COLUMN IF NOT EXISTS created TIMESTAMPTZ NOT NULL DEFAULT now()")

    # --- JSONB ---------------------------------------------------------------------------
    for table, column in JSONB_COLUMNS:
        op.execute(f'ALTER TABLE {table} ALTER COLUMN "{column}" TYPE JSONB USING "{column}"::jsonb')
    op.execute("ALTER TABLE import_rows ADD COLUMN IF NOT EXISTS warnings JSONB NOT NULL DEFAULT '[]'::jsonb")

    # --- Procedencia y metadatos históricos -----------------------------------------------
    op.execute("""
        ALTER TABLE correspondence
            ADD COLUMN IF NOT EXISTS created TIMESTAMPTZ DEFAULT now(),
            ADD COLUMN IF NOT EXISTS created_by VARCHAR(36)
    """)
    op.execute("ALTER TABLE documents ALTER COLUMN sha256 DROP NOT NULL")
    op.execute("""
        ALTER TABLE documents
            ADD COLUMN IF NOT EXISTS origin VARCHAR(20) NOT NULL DEFAULT 'carga',
            ADD COLUMN IF NOT EXISTS kind VARCHAR(160),
            ADD COLUMN IF NOT EXISTS doc_number VARCHAR(250),
            ADD COLUMN IF NOT EXISTS doc_date DATE,
            ADD COLUMN IF NOT EXISTS issuer VARCHAR(250),
            ADD COLUMN IF NOT EXISTS description TEXT,
            ADD COLUMN IF NOT EXISTS parent_id VARCHAR(36)
    """)
    op.execute("""
        ALTER TABLE documents ADD CONSTRAINT documents_parent_fk
            FOREIGN KEY (audit_id, parent_id) REFERENCES documents (audit_id, id)
    """)
    op.execute("ALTER TABLE packages ALTER COLUMN document_id DROP NOT NULL")
    op.execute("""
        ALTER TABLE packages
            ADD COLUMN IF NOT EXISTS name TEXT,
            ADD COLUMN IF NOT EXISTS kind VARCHAR(20),
            ADD COLUMN IF NOT EXISTS source_path TEXT,
            ADD COLUMN IF NOT EXISTS sha256 VARCHAR(64),
            ADD COLUMN IF NOT EXISTS legacy_status VARCHAR(40),
            ADD COLUMN IF NOT EXISTS observation TEXT,
            ADD COLUMN IF NOT EXISTS run_id VARCHAR(36)
    """)
    op.execute("""
        ALTER TABLE document_occurrences
            ADD COLUMN IF NOT EXISTS legacy_code VARCHAR(40),
            ADD COLUMN IF NOT EXISTS organized_path TEXT,
            ADD COLUMN IF NOT EXISTS legacy_status VARCHAR(40),
            ADD COLUMN IF NOT EXISTS observation TEXT
    """)
    op.execute("""
        ALTER TABLE request_items
            ADD COLUMN IF NOT EXISTS description TEXT,
            ADD COLUMN IF NOT EXISTS legacy_status VARCHAR(40)
    """)
    op.execute("""
        ALTER TABLE request_item_evidence
            ADD COLUMN IF NOT EXISTS relation_type VARCHAR(30),
            ADD COLUMN IF NOT EXISTS confidence VARCHAR(10),
            ADD COLUMN IF NOT EXISTS legacy_code VARCHAR(40),
            ADD COLUMN IF NOT EXISTS legacy_type VARCHAR(40),
            ADD COLUMN IF NOT EXISTS legacy_state VARCHAR(40)
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS processing_runs (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits (id),
            code VARCHAR(60) NOT NULL,
            kind VARCHAR(60),
            started TIMESTAMPTZ,
            finished TIMESTAMPTZ,
            origin_code VARCHAR(60),
            rules_version VARCHAR(250),
            status VARCHAR(40),
            backup_location TEXT,
            summary TEXT,
            counts JSONB NOT NULL DEFAULT '{}'::jsonb,
            UNIQUE (audit_id, id),
            UNIQUE (audit_id, code)
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_processing_runs_audit_id ON processing_runs (audit_id)")
    op.execute("""
        ALTER TABLE packages ADD CONSTRAINT packages_run_fk
            FOREIGN KEY (audit_id, run_id) REFERENCES processing_runs (audit_id, id)
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS legacy_codes (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits (id),
            kind VARCHAR(5) NOT NULL CHECK (kind IN ('PKG', 'D', 'REQ', 'REL', 'PRC')),
            code VARCHAR(80) NOT NULL,
            entity_table VARCHAR(60) NOT NULL,
            entity_id VARCHAR(36) NOT NULL,
            batch_id VARCHAR(36),
            "row" INTEGER,
            UNIQUE (audit_id, id),
            UNIQUE (audit_id, kind, code),
            FOREIGN KEY (audit_id, batch_id) REFERENCES import_batches (audit_id, id)
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_legacy_codes_audit_id ON legacy_codes (audit_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_legacy_codes_entity ON legacy_codes (audit_id, entity_id)")

    # --- Integridad de estados ------------------------------------------------------------
    checks = {
        "documents": ("documents_status_check",
                      "status IN ('pendiente', 'procesando', 'completo', 'parcial', 'error', 'historico')"),
        "jobs": ("jobs_status_check", "status IN ('pendiente', 'procesando', 'completo', 'parcial', 'error', 'cancelado')"),
        "request_item_evidence": ("evidence_state_check",
                                  "state IN ('propuesta', 'importada', 'confirmada', 'rechazada')"),
        "coverage_assessments": ("coverage_check",
                                 "coverage IN ('completa', 'parcial', 'sin_evidencia', 'no_evaluable', 'no_aplicable_propuesta')"),
        "receipts": ("receipts_completeness_check", "completeness IN ('parcial', 'completa')"),
        "deadline_extensions": ("extensions_decision_check", "decision IN ('solicitada', 'concedida', 'denegada')"),
        "correspondence_links": ("links_kind_check",
                                 "kind IN ('responde', 'complementa', 'solicita_ampliacion', 'concede_ampliacion', "
                                 "'adjunta', 'reitera', 'referencia')"),
        "requests": ("requests_business_days_check", "business_days BETWEEN 1 AND 260"),
    }
    for table, (name, condition) in checks.items():
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({condition})")
    op.execute("ALTER TABLE jobs ADD CONSTRAINT jobs_progress_check CHECK (progress BETWEEN 0 AND 100)")

    # --- Índices por auditoría -------------------------------------------------------------
    indexes = (
        "CREATE INDEX IF NOT EXISTS ix_correspondence_scope ON correspondence (audit_id, direction, issued DESC)",
        "CREATE INDEX IF NOT EXISTS ix_correspondence_code ON correspondence (audit_id, paper_code)",
        "CREATE INDEX IF NOT EXISTS ix_receipts_scope ON receipts (audit_id, letter_id)",
        "CREATE INDEX IF NOT EXISTS ix_links_scope ON correspondence_links (audit_id, target_id)",
        "CREATE INDEX IF NOT EXISTS ix_links_source ON correspondence_links (audit_id, source_id)",
        "CREATE INDEX IF NOT EXISTS ix_requests_letter ON requests (audit_id, letter_id)",
        "CREATE INDEX IF NOT EXISTS ix_items_scope ON request_items (audit_id, request_id, position)",
        "CREATE INDEX IF NOT EXISTS ix_requirements_scope ON item_requirements (audit_id, item_id)",
        "CREATE INDEX IF NOT EXISTS ix_documents_created ON documents (audit_id, created DESC)",
        "CREATE INDEX IF NOT EXISTS ix_documents_code ON documents (audit_id, code)",
        "CREATE INDEX IF NOT EXISTS ix_occurrences_document ON document_occurrences (audit_id, document_id)",
        "CREATE INDEX IF NOT EXISTS ix_occurrences_receipt ON document_occurrences (audit_id, receipt_id)",
        "CREATE INDEX IF NOT EXISTS ix_occurrences_letter ON document_occurrences (audit_id, letter_id)",
        "CREATE INDEX IF NOT EXISTS ix_evidence_item ON request_item_evidence (audit_id, item_id, state)",
        "CREATE INDEX IF NOT EXISTS ix_evidence_request ON request_item_evidence (audit_id, request_id)",
        "CREATE INDEX IF NOT EXISTS ix_evidence_document ON request_item_evidence (audit_id, document_id)",
        "CREATE INDEX IF NOT EXISTS ix_assessments_latest ON coverage_assessments (audit_id, item_id, number DESC)",
        "CREATE INDEX IF NOT EXISTS ix_jobs_status ON jobs (audit_id, status, updated DESC)",
        "CREATE INDEX IF NOT EXISTS ix_chunks_document ON document_chunks (audit_id, document_id, ordinal)",
        "CREATE INDEX IF NOT EXISTS ix_extensions_scope ON deadline_extensions (audit_id, request_id)",
        "CREATE INDEX IF NOT EXISTS ix_import_rows_scope ON import_rows (audit_id, batch_id, sheet, \"row\")",
        "CREATE INDEX IF NOT EXISTS ix_embeddings_hnsw ON chunk_embeddings USING hnsw (vector vector_cosine_ops)",
    )
    for statement in indexes:
        op.execute(statement)
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm') THEN
                CREATE INDEX IF NOT EXISTS ix_chunks_text_trgm ON document_chunks USING gin (text gin_trgm_ops);
                CREATE INDEX IF NOT EXISTS ix_documents_name_trgm ON documents USING gin (name gin_trgm_ops);
            END IF;
        END $$
    """)

    # --- Permisos y RLS ---------------------------------------------------------------------
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON processing_runs, legacy_codes TO sigeda_app")
    for table in ("audits", *SCOPED_TABLES):
        policy(table)


def downgrade():
    raise RuntimeError("La migración 0004 no se revierte automáticamente. Restaure un respaldo verificado.")

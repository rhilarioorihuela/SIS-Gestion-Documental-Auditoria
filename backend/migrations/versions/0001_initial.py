"""Inicializa PostgreSQL, pgvector, FTS en español y políticas por auditoría."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None

TABLES = (
    "audits",
    "users",
    "audit_logs",
    "audit_members",
    "audit_settings",
    "correspondence",
    "documents",
    "import_batches",
    "correspondence_links",
    "document_versions",
    "import_rows",
    "packages",
    "receipts",
    "requests",
    "deadline_extensions",
    "document_chunks",
    "document_occurrences",
    "notifications",
    "request_items",
    "chunk_embeddings",
    "coverage_assessments",
    "item_requirements",
    "jobs",
    "request_item_evidence",
)


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    schema = Path(__file__).with_name("0001_schema.sql").read_text(encoding="utf-8")
    for statement in schema.split(";"):
        if statement.strip():
            op.execute(statement)
    op.execute("""
        CREATE INDEX chunks_spanish_fts ON document_chunks USING gin
        (to_tsvector('spanish'::regconfig, text))
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO sigeda_app")
    op.execute("GRANT SELECT ON users TO sigeda_app")
    for name in TABLES:
        if name == "users":
            continue
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {name} TO sigeda_app")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        current_audit = "current_setting('sigeda.audit_id', true)"
        key = "id" if name == "audits" else "audit_id"
        scope = f"{key} = {current_audit}"
        listing = {
            "audits": " OR EXISTS (SELECT 1 FROM audit_members m WHERE m.audit_id = audits.id AND m.user_id = current_setting('sigeda.user_id', true))",
            "audit_members": " OR user_id = current_setting('sigeda.user_id', true)",
        }.get(name, "")
        op.execute(f"CREATE POLICY audit_scope ON {name} USING ({scope}{listing}) WITH CHECK ({scope})")


def downgrade():
    for name in reversed(TABLES):
        op.execute(f"DROP TABLE {name}")

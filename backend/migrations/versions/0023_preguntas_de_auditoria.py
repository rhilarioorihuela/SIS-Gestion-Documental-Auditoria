"""Preguntas de auditoría (decisión del usuario, 16/12/2026).

El auditor escribe una pregunta; Claude Opus lee el índice documental (sin abrir archivos) y propone puntos y documentos;
el auditor ajusta la lista y SADE arma la indicación para ChatGPT. Tabla con audit_id, FK por auditoría y RLS.
Además, «Costos de IA» registra los tokens leídos y guardados en la memoria temporal de Claude, que tienen otra tarifa.
"""

from alembic import op

revision = "0023"
down_revision = "0022"

CURRENT_AUDIT = "(SELECT current_setting('sigeda.audit_id', true))"


def upgrade():
    op.execute("""
        CREATE TABLE audit_questions (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits(id),
            number INTEGER NOT NULL CHECK (number > 0),
            text TEXT NOT NULL CHECK (length(btrim(text)) > 0),
            hints TEXT NOT NULL DEFAULT '',
            analysis JSONB,
            selection JSONB NOT NULL DEFAULT '[]',
            index_version VARCHAR(20),
            usage JSONB NOT NULL DEFAULT '{}',
            created_by VARCHAR(36) NOT NULL REFERENCES users(id),
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            analyzed TIMESTAMPTZ,
            updated TIMESTAMPTZ NOT NULL DEFAULT now(),
            archived BOOLEAN NOT NULL DEFAULT false,
            UNIQUE (audit_id, id),
            UNIQUE (audit_id, number)
        )
    """)
    op.execute("ALTER TABLE audit_questions ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY audit_scope ON audit_questions USING (audit_id = {CURRENT_AUDIT}) "
               f"WITH CHECK (audit_id = {CURRENT_AUDIT})")
    op.execute("GRANT SELECT, INSERT, UPDATE ON audit_questions TO sigeda_app")
    op.execute("ALTER TABLE ai_usage ADD COLUMN IF NOT EXISTS cache_read_tokens INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE ai_usage ADD COLUMN IF NOT EXISTS cache_write_tokens INTEGER NOT NULL DEFAULT 0")


def downgrade():
    op.drop_column("ai_usage", "cache_write_tokens")
    op.drop_column("ai_usage", "cache_read_tokens")
    op.execute("DROP TABLE IF EXISTS audit_questions")

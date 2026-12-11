"""Oficios emitidos con propuesta de IA.

- correspondence.letter_type: tipo de oficio (requerimiento, ampliación de plazo, comunicación o coordinación).
- letter_drafts: documento subido, propuesta de la IA (o vacía, si se llena a mano) y estado de revisión.
  El oficio solo se registra cuando el auditor revisa, corrige y acepta la propuesta.
"""

from alembic import op

revision = "0009"
down_revision = "0008"

CURRENT_AUDIT = "(SELECT current_setting('sigeda.audit_id', true))"


def upgrade():
    op.execute("ALTER TABLE correspondence ADD COLUMN IF NOT EXISTS letter_type VARCHAR(30)")
    op.execute("""ALTER TABLE correspondence ADD CONSTRAINT correspondence_letter_type_check
                  CHECK (letter_type IS NULL OR letter_type IN ('requerimiento', 'ampliacion', 'comunicacion'))""")
    op.execute("""
        CREATE TABLE letter_drafts (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits(id),
            document_id VARCHAR(36) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'lista'
                CHECK (status IN ('lista', 'error', 'aceptada', 'descartada')),
            source VARCHAR(20) NOT NULL DEFAULT 'manual' CHECK (source IN ('texto', 'imagen', 'manual')),
            proposal JSONB NOT NULL DEFAULT '{}'::jsonb,
            notes TEXT NOT NULL DEFAULT '',
            model VARCHAR(60),
            usage JSONB NOT NULL DEFAULT '{}'::jsonb,
            letter_id VARCHAR(36),
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            created_by VARCHAR(36),
            updated TIMESTAMPTZ,
            UNIQUE (audit_id, id),
            FOREIGN KEY (audit_id, document_id) REFERENCES documents (audit_id, id),
            FOREIGN KEY (audit_id, letter_id) REFERENCES correspondence (audit_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_letter_drafts_audit_status ON letter_drafts (audit_id, status)")
    op.execute("ALTER TABLE letter_drafts ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY audit_scope ON letter_drafts USING (audit_id = {CURRENT_AUDIT}) "
               f"WITH CHECK (audit_id = {CURRENT_AUDIT})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON letter_drafts TO sigeda_app")


def downgrade():
    op.execute("DROP TABLE IF EXISTS letter_drafts")
    op.execute("ALTER TABLE correspondence DROP CONSTRAINT IF EXISTS correspondence_letter_type_check")
    op.execute("ALTER TABLE correspondence DROP COLUMN IF EXISTS letter_type")

"""Borradores de documentos recibidos de la entidad.

Los borradores (documento subido + propuesta de la IA pendiente de revisión) sirven ahora para los dos sentidos:
emitidos por la comisión y recibidos de la entidad. Un envío recibido trae además sus anexos, que se suben al
borrador antes de aceptarlo y se registran como <código>.1, <código>.2…
"""

from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade():
    op.execute("ALTER TABLE letter_drafts ADD COLUMN direction VARCHAR(10) NOT NULL DEFAULT 'emitida'")
    op.execute("""ALTER TABLE letter_drafts ADD CONSTRAINT letter_drafts_direction_check
                  CHECK (direction IN ('emitida', 'recibida'))""")
    op.execute("ALTER TABLE letter_drafts ADD COLUMN attachments JSONB NOT NULL DEFAULT '[]'::jsonb")
    op.execute("CREATE INDEX ix_letter_drafts_direction ON letter_drafts (audit_id, direction, status)")


def downgrade():
    op.execute("DELETE FROM letter_drafts WHERE direction = 'recibida'")
    op.execute("DROP INDEX ix_letter_drafts_direction")
    op.execute("ALTER TABLE letter_drafts DROP COLUMN attachments")
    op.execute("ALTER TABLE letter_drafts DROP CONSTRAINT letter_drafts_direction_check")
    op.execute("ALTER TABLE letter_drafts DROP COLUMN direction")

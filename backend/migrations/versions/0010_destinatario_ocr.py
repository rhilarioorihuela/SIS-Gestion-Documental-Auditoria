"""Destinatario del oficio en campos separados y lectura OCR local.

- correspondence.recipient_name / recipient_role: nombre y cargo de la persona a quien se notifica
  (la entidad sigue en correspondence.entity).
- letter_drafts.source admite 'ocr': texto obtenido con Tesseract en el servidor para PDF escaneados.
"""

from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade():
    op.execute("ALTER TABLE correspondence ADD COLUMN IF NOT EXISTS recipient_name VARCHAR(250)")
    op.execute("ALTER TABLE correspondence ADD COLUMN IF NOT EXISTS recipient_role VARCHAR(250)")
    op.execute("ALTER TABLE letter_drafts DROP CONSTRAINT IF EXISTS letter_drafts_source_check")
    op.execute("""ALTER TABLE letter_drafts ADD CONSTRAINT letter_drafts_source_check
                  CHECK (source IN ('texto', 'ocr', 'imagen', 'manual'))""")


def downgrade():
    op.execute("ALTER TABLE letter_drafts DROP CONSTRAINT IF EXISTS letter_drafts_source_check")
    op.execute("UPDATE letter_drafts SET source = 'imagen' WHERE source = 'ocr'")
    op.execute("""ALTER TABLE letter_drafts ADD CONSTRAINT letter_drafts_source_check
                  CHECK (source IN ('texto', 'imagen', 'manual'))""")
    op.execute("ALTER TABLE correspondence DROP COLUMN IF EXISTS recipient_role")
    op.execute("ALTER TABLE correspondence DROP COLUMN IF EXISTS recipient_name")

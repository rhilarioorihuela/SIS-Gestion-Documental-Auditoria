"""Referencia completa y nuevos tipos de oficio emitido (pedido del usuario, 14/12/2026).

- correspondence.reference: de VARCHAR(250) a TEXT. Hay oficios con muchas referencias, a veces en literales a), b), c),
  que deben registrarse completas y tal como figuran (con sus saltos de línea).
- correspondence.letter_type: se agregan «acreditacion» (acreditación de la comisión ante la entidad) y «otro».
- correspondence.letter_type_other: qué tipo de oficio es cuando se elige «otro» (p. ej. «Citación a reunión»).
"""

from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade():
    op.execute("ALTER TABLE correspondence ALTER COLUMN reference TYPE TEXT")
    op.execute("ALTER TABLE correspondence DROP CONSTRAINT IF EXISTS correspondence_letter_type_check")
    op.execute("""ALTER TABLE correspondence ADD CONSTRAINT correspondence_letter_type_check
                  CHECK (letter_type IS NULL OR letter_type IN
                         ('requerimiento', 'ampliacion', 'comunicacion', 'acreditacion', 'otro'))""")
    op.execute("ALTER TABLE correspondence ADD COLUMN IF NOT EXISTS letter_type_other VARCHAR(120)")


def downgrade():
    op.execute("ALTER TABLE correspondence DROP COLUMN IF EXISTS letter_type_other")
    op.execute("UPDATE correspondence SET letter_type = 'comunicacion' WHERE letter_type IN ('acreditacion', 'otro')")
    op.execute("ALTER TABLE correspondence DROP CONSTRAINT IF EXISTS correspondence_letter_type_check")
    op.execute("""ALTER TABLE correspondence ADD CONSTRAINT correspondence_letter_type_check
                  CHECK (letter_type IS NULL OR letter_type IN ('requerimiento', 'ampliacion', 'comunicacion'))""")
    op.execute("UPDATE correspondence SET reference = left(reference, 250) WHERE length(reference) > 250")
    op.execute("ALTER TABLE correspondence ALTER COLUMN reference TYPE VARCHAR(250)")

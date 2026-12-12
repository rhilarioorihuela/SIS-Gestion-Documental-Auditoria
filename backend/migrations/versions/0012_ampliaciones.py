"""Ampliaciones de plazo otorgadas con un oficio emitido.

Cada ampliación queda ligada al oficio que la concede (letter_id) y guarda los días hábiles concedidos y
solicitados. El nuevo vencimiento se cuenta desde el día siguiente al vencimiento vigente (base_due).
Se agrega la decisión "parcial" (se conceden menos días de los solicitados).
"""

from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade():
    op.execute("ALTER TABLE deadline_extensions ADD COLUMN letter_id VARCHAR(36)")
    op.execute("ALTER TABLE deadline_extensions ADD COLUMN days INTEGER CHECK (days BETWEEN 1 AND 260)")
    op.execute("ALTER TABLE deadline_extensions ADD COLUMN requested_days INTEGER CHECK (requested_days BETWEEN 1 AND 260)")
    op.execute("ALTER TABLE deadline_extensions ADD COLUMN base_due DATE")
    op.execute("""ALTER TABLE deadline_extensions ADD CONSTRAINT deadline_extensions_letter_fkey
                  FOREIGN KEY (audit_id, letter_id) REFERENCES correspondence (audit_id, id)""")
    op.execute("CREATE INDEX ix_extensions_letter ON deadline_extensions (audit_id, letter_id)")
    op.execute("ALTER TABLE deadline_extensions DROP CONSTRAINT extensions_decision_check")
    op.execute("""ALTER TABLE deadline_extensions ADD CONSTRAINT extensions_decision_check
                  CHECK (decision IN ('solicitada', 'concedida', 'parcial', 'denegada'))""")


def downgrade():
    op.execute("DELETE FROM deadline_extensions WHERE decision = 'parcial'")
    op.execute("ALTER TABLE deadline_extensions DROP CONSTRAINT extensions_decision_check")
    op.execute("""ALTER TABLE deadline_extensions ADD CONSTRAINT extensions_decision_check
                  CHECK (decision IN ('solicitada', 'concedida', 'denegada'))""")
    op.execute("DROP INDEX ix_extensions_letter")
    op.execute("ALTER TABLE deadline_extensions DROP CONSTRAINT deadline_extensions_letter_fkey")
    for column in ("base_due", "requested_days", "days", "letter_id"):
        op.execute(f"ALTER TABLE deadline_extensions DROP COLUMN {column}")

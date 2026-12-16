"""Datos propios de cada anexo para el índice documental (decisión del usuario, 16/12/2026).

El índice mostraba en los anexos la fecha, el tipo y el emisor del oficio de remisión. Ahora la lectura con IA registra los
del propio archivo (columnas que ya existían) y el periodo que cubre; cada relación guarda qué parte del punto cubre.
"""

from alembic import op

revision = "0022"
down_revision = "0021"


def upgrade():
    op.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS period VARCHAR(120)")
    op.execute("ALTER TABLE request_item_evidence ADD COLUMN IF NOT EXISTS covers TEXT")


def downgrade():
    op.drop_column("request_item_evidence", "covers")
    op.drop_column("documents", "period")

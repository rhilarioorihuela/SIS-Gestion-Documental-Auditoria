"""Limitaciones u observaciones en la propuesta de la IA (decisión del usuario, 15/12/2026).

La ventana «Revisar propuesta de la IA» tiene tres campos: completitud, qué falta y limitaciones u observaciones. La IA
ahora propone también el tercero, que el auditor revisa antes de aceptar.
"""

from alembic import op

revision = "0021"
down_revision = "0020"


def upgrade():
    op.execute("ALTER TABLE assessment_proposals ADD COLUMN IF NOT EXISTS limitations TEXT NOT NULL DEFAULT ''")


def downgrade():
    op.drop_column("assessment_proposals", "limitations")

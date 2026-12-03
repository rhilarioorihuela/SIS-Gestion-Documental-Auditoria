"""Añade campos de procedencia y conserva las correcciones del cargo."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.execute("ALTER TABLE correspondence ADD COLUMN IF NOT EXISTS unit VARCHAR(250)")
    op.execute("ALTER TABLE correspondence ADD COLUMN IF NOT EXISTS reference VARCHAR(250)")
    op.execute("ALTER TABLE notifications ADD COLUMN IF NOT EXISTS revisions JSON NOT NULL DEFAULT '[]'::json")
    op.execute("ALTER TABLE notifications ALTER COLUMN revisions DROP DEFAULT")


def downgrade():
    op.drop_column("notifications", "revisions")
    op.drop_column("correspondence", "reference")
    op.drop_column("correspondence", "unit")

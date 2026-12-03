"""Admite varios requerimientos registrados bajo el mismo oficio."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.execute("ALTER TABLE requests DROP CONSTRAINT IF EXISTS requests_audit_id_letter_id_key")


def downgrade():
    op.create_unique_constraint("requests_audit_id_letter_id_key", "requests", ["audit_id", "letter_id"])

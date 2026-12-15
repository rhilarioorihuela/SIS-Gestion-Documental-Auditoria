"""Solicitudes de corrección (decisión del usuario, 15/12/2026).

Los integrantes registran; solo jefatura, supervisión o administración corrigen lo registrado. Cuando un integrante
advierte un error, lo describe en la ficha del documento con «Solicitar corrección»: la solicitud queda pendiente para
jefatura y supervisión hasta que la atienden (con una nota de lo hecho). Tabla con audit_id, FK compuesta y RLS.
"""

from alembic import op

revision = "0020"
down_revision = "0019"

CURRENT_AUDIT = "(SELECT current_setting('sigeda.audit_id', true))"


def upgrade():
    op.execute("""
        CREATE TABLE correction_requests (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits(id),
            letter_id VARCHAR(36) NOT NULL,
            requested_by VARCHAR(36) NOT NULL REFERENCES users(id),
            text TEXT NOT NULL CHECK (length(btrim(text)) > 0),
            status VARCHAR(20) NOT NULL DEFAULT 'pendiente' CHECK (status IN ('pendiente', 'atendida')),
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            resolved_by VARCHAR(36) REFERENCES users(id),
            resolved TIMESTAMPTZ,
            resolution TEXT NOT NULL DEFAULT '',
            UNIQUE (audit_id, id),
            FOREIGN KEY (audit_id, letter_id) REFERENCES correspondence (audit_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_correction_requests_status ON correction_requests (audit_id, status, created)")
    op.execute("CREATE INDEX ix_correction_requests_letter ON correction_requests (audit_id, letter_id)")
    op.execute("ALTER TABLE correction_requests ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY audit_scope ON correction_requests USING (audit_id = {CURRENT_AUDIT}) "
               f"WITH CHECK (audit_id = {CURRENT_AUDIT})")
    op.execute("GRANT SELECT, INSERT, UPDATE ON correction_requests TO sigeda_app")


def downgrade():
    op.execute("DROP TABLE IF EXISTS correction_requests")

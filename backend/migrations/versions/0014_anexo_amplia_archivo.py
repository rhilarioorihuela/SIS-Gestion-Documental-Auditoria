"""Anexo que amplía o detalla otro archivo del mismo documento recibido.

Algunos anexos no responden directamente a un punto del requerimiento: amplían el documento principal (por ejemplo,
un correo con enlaces que detalla el correo de respuesta) u otro archivo del mismo envío (los anexos de un informe).
"""

from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade():
    op.execute("ALTER TABLE document_occurrences ADD COLUMN complements_id VARCHAR(36)")
    op.execute("""ALTER TABLE document_occurrences ADD CONSTRAINT fk_document_occurrences_complements
                  FOREIGN KEY (audit_id, complements_id) REFERENCES document_occurrences (audit_id, id)""")
    op.execute("""ALTER TABLE document_occurrences ADD CONSTRAINT document_occurrences_complements_self
                  CHECK (complements_id IS NULL OR complements_id <> id)""")
    op.execute("CREATE INDEX ix_document_occurrences_complements ON document_occurrences (audit_id, complements_id)")


def downgrade():
    op.execute("DROP INDEX ix_document_occurrences_complements")
    op.execute("ALTER TABLE document_occurrences DROP CONSTRAINT document_occurrences_complements_self")
    op.execute("ALTER TABLE document_occurrences DROP CONSTRAINT fk_document_occurrences_complements")
    op.execute("ALTER TABLE document_occurrences DROP COLUMN complements_id")

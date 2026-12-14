"""Punto del oficio reiterado al que corresponde cada punto de un reiterativo.

Un reiterativo solo repite puntos del oficio original (a veces con más detalle o con otra numeración: «1. En el punto 22
no se consideró…»). Cada punto del reiterativo apunta al punto que reitera; así la cadena original → reiterativos se
lee como un solo pedido por punto. Columna nueva y opcional: no cambia datos existentes.
"""

from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade():
    op.execute("ALTER TABLE request_items ADD COLUMN reiterates_item_id VARCHAR(36)")
    op.execute("""ALTER TABLE request_items ADD CONSTRAINT fk_request_items_reiterates
                  FOREIGN KEY (audit_id, reiterates_item_id) REFERENCES request_items (audit_id, id)""")
    op.execute("""ALTER TABLE request_items ADD CONSTRAINT request_items_reiterates_self
                  CHECK (reiterates_item_id IS NULL OR reiterates_item_id <> id)""")
    op.execute("CREATE INDEX ix_request_items_reiterates ON request_items (audit_id, reiterates_item_id)")


def downgrade():
    op.execute("DROP INDEX ix_request_items_reiterates")
    op.execute("ALTER TABLE request_items DROP CONSTRAINT request_items_reiterates_self")
    op.execute("ALTER TABLE request_items DROP CONSTRAINT fk_request_items_reiterates")
    op.execute("ALTER TABLE request_items DROP COLUMN reiterates_item_id")

"""Una sola conexión MCP por auditoría (decisión del usuario, 14/12/2026).

Antes cada pedido abría un acceso temporal con una dirección nueva, y en ChatGPT había que crear un conector por
consulta. Ahora cada auditoría tiene un acceso permanente (letter_id NULL, sin vencimiento) con una dirección fija que se
registra una sola vez; la IA elige el pedido con la herramienta listar_pedidos. El auditor lo pausa, lo reanuda o cambia
la clave (key_version). La clave no se guarda: se deriva con HMAC de la llave del servidor; token_hash sigue guardando
su huella. Los accesos por pedido ya abiertos siguen funcionando hasta que vencen.
"""

from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade():
    op.execute("ALTER TABLE ai_sessions ALTER COLUMN letter_id DROP NOT NULL")
    op.execute("ALTER TABLE ai_sessions ALTER COLUMN expires DROP NOT NULL")
    op.execute("ALTER TABLE ai_sessions ADD COLUMN key_version INTEGER NOT NULL DEFAULT 1")
    op.execute("CREATE UNIQUE INDEX ux_ai_sessions_audit ON ai_sessions (audit_id) WHERE letter_id IS NULL")


def downgrade():
    op.execute("DELETE FROM assessment_proposals WHERE session_id IN (SELECT id FROM ai_sessions WHERE letter_id IS NULL)")
    op.execute("DELETE FROM ai_sessions WHERE letter_id IS NULL")
    op.execute("DROP INDEX IF EXISTS ux_ai_sessions_audit")
    op.execute("ALTER TABLE ai_sessions DROP COLUMN key_version")
    op.execute("ALTER TABLE ai_sessions ALTER COLUMN expires SET NOT NULL")
    op.execute("ALTER TABLE ai_sessions ALTER COLUMN letter_id SET NOT NULL")

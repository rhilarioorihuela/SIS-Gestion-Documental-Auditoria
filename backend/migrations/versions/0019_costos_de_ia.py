"""Registro de costos de IA: una fila por cada consulta a Claude (también las que fallan, porque también se cobran).

- ai_usage: acción, documento, hojas procesadas, modelo que respondió, tokens de entrada y salida, costo en US$ y número de
  solicitud de Anthropic (para cotejar con la consola de facturación). Solo inserción: nadie la modifica ni la borra.
- exchange_rates: tipo de cambio SBS venta (S/ por US$) publicado por el BCRP (serie PD04640PD), uno por día hábil.
  Es un dato público: no lleva auditoría ni RLS. Sirve para expresar en soles el costo de cada consulta.
- Seguridad (RLS): se inserta solo dentro del contexto de la auditoría que hizo la consulta; solo la administración la lee
  (tablero «Costos de IA»).
"""

from alembic import op

revision = "0019"
down_revision = "0018"

CURRENT_AUDIT = "(SELECT current_setting('sigeda.audit_id', true))"
IS_ADMIN = "(SELECT current_setting('sigeda.is_admin', true)) = 'true'"


def upgrade():
    op.execute("""
        CREATE TABLE ai_usage (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits(id),
            user_id VARCHAR(36) REFERENCES users(id),
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            action VARCHAR(40) NOT NULL,
            document_id VARCHAR(36),
            document VARCHAR(300) NOT NULL DEFAULT '',
            pages INTEGER,
            model VARCHAR(60) NOT NULL DEFAULT '',
            input_tokens INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            cost_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
            request_id VARCHAR(120),
            ok BOOLEAN NOT NULL DEFAULT true,
            error VARCHAR(300) NOT NULL DEFAULT '',
            UNIQUE (audit_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_ai_usage_created ON ai_usage (created)")
    op.execute("CREATE INDEX ix_ai_usage_audit ON ai_usage (audit_id, created)")
    op.execute("ALTER TABLE ai_usage ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY ai_usage_insert ON ai_usage FOR INSERT WITH CHECK (audit_id = {CURRENT_AUDIT})")
    op.execute(f"CREATE POLICY ai_usage_admin ON ai_usage FOR SELECT USING ({IS_ADMIN})")
    op.execute("GRANT SELECT, INSERT ON ai_usage TO sigeda_app")
    op.execute("""
        CREATE TABLE exchange_rates (
            day DATE PRIMARY KEY,
            rate NUMERIC(8, 4) NOT NULL CHECK (rate > 0),
            source VARCHAR(80) NOT NULL DEFAULT 'BCRP PD04640PD',
            fetched TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE ON exchange_rates TO sigeda_app")


def downgrade():
    op.execute("DROP TABLE IF EXISTS exchange_rates")
    op.execute("DROP TABLE IF EXISTS ai_usage")

"""Evaluación por punto con apoyo de una IA externa (ChatGPT) mediante un servidor MCP de acceso temporal.

- ai_sessions: acceso temporal que abre el auditor para un pedido (oficio original y sus reiterativos). La IA se conecta
  con una dirección que lleva un secreto; aquí solo se guarda su huella SHA-256. Vence sola y se puede revocar.
- assessment_proposals: evaluaciones que propone la IA (o que se pegan desde el paquete ZIP). Nunca son la evaluación
  vigente: el auditor las acepta (se crea la evaluación en coverage_assessments), las corrige o las descarta.
"""

from alembic import op

revision = "0016"
down_revision = "0015"

CURRENT_AUDIT = "(SELECT current_setting('sigeda.audit_id', true))"


def scoped(table):
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY audit_scope ON {table} USING (audit_id = {CURRENT_AUDIT}) WITH CHECK (audit_id = {CURRENT_AUDIT})")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO sigeda_app")


def upgrade():
    op.execute("""
        CREATE TABLE ai_sessions (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits(id),
            letter_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(36) NOT NULL REFERENCES users(id),
            token_hash VARCHAR(64) NOT NULL,
            label VARCHAR(120) NOT NULL DEFAULT '',
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            expires TIMESTAMPTZ NOT NULL,
            revoked BOOLEAN NOT NULL DEFAULT false,
            last_used TIMESTAMPTZ,
            calls INTEGER NOT NULL DEFAULT 0,
            UNIQUE (audit_id, id),
            FOREIGN KEY (audit_id, letter_id) REFERENCES correspondence (audit_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_ai_sessions_letter ON ai_sessions (audit_id, letter_id)")
    scoped("ai_sessions")
    op.execute("""
        CREATE TABLE assessment_proposals (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits(id),
            item_id VARCHAR(36) NOT NULL,
            session_id VARCHAR(36),
            origin VARCHAR(20) NOT NULL DEFAULT 'mcp' CHECK (origin IN ('mcp', 'paquete')),
            coverage VARCHAR(30) NOT NULL
                CHECK (coverage IN ('completa', 'parcial', 'sin_evidencia', 'no_evaluable', 'no_aplicable_propuesta')),
            missing TEXT NOT NULL DEFAULT '',
            reasoning TEXT NOT NULL DEFAULT '',
            citations JSONB NOT NULL DEFAULT '[]'::jsonb,
            state VARCHAR(20) NOT NULL DEFAULT 'propuesta' CHECK (state IN ('propuesta', 'aceptada', 'descartada')),
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            reviewer_id VARCHAR(36) REFERENCES users(id),
            reviewed TIMESTAMPTZ,
            assessment_id VARCHAR(36),
            UNIQUE (audit_id, id),
            FOREIGN KEY (audit_id, item_id) REFERENCES request_items (audit_id, id),
            FOREIGN KEY (audit_id, session_id) REFERENCES ai_sessions (audit_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_assessment_proposals_item ON assessment_proposals (audit_id, item_id, state)")
    scoped("assessment_proposals")


def downgrade():
    op.execute("DROP TABLE IF EXISTS assessment_proposals")
    op.execute("DROP TABLE IF EXISTS ai_sessions")

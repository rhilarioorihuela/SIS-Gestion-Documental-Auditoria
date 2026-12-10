"""Ciclo de la auditoría de desempeño: personas, comisión, código ADE, etapas y entregables.

- Datos de persona en users (código CGR, carrera, fecha de nacimiento y celular opcionales).
- Rol de supervisor y composición de la comisión por parte (historial).
- Código ADE-<año>-<n> con correlativo global por año (audit_counters).
- Etapas: por_iniciar, planeamiento, planificacion, ejecucion, elaboracion_informe, concluida.
- Órdenes de servicio de la Parte 1 y la Parte 2 y entregables de cierre de cada etapa.
"""

from alembic import op

revision = "0005"
down_revision = "0004"

CURRENT_AUDIT = "(SELECT current_setting('sigeda.audit_id', true))"
CURRENT_USER = "(SELECT current_setting('sigeda.user_id', true))"
IS_ADMIN = "(SELECT current_setting('sigeda.is_admin', true)) = 'true'"
STAGES = "('por_iniciar', 'planeamiento', 'planificacion', 'ejecucion', 'elaboracion_informe', 'concluida')"


def scoped_policy(table):
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS audit_scope ON {table}")
    op.execute(f"CREATE POLICY audit_scope ON {table} USING (audit_id = {CURRENT_AUDIT}) WITH CHECK (audit_id = {CURRENT_AUDIT})")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO sigeda_app")


def upgrade():
    # --- Personas ----------------------------------------------------------------------
    op.execute("""
        ALTER TABLE users
            ADD COLUMN IF NOT EXISTS cgr_code VARCHAR(30),
            ADD COLUMN IF NOT EXISTS career VARCHAR(150),
            ADD COLUMN IF NOT EXISTS birth_date DATE,
            ADD COLUMN IF NOT EXISTS phone VARCHAR(30)
    """)
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_cgr_code ON users (upper(cgr_code)) WHERE cgr_code IS NOT NULL")

    # --- Auditoría: código, etapa y órdenes de servicio ----------------------------------
    op.execute("""
        ALTER TABLE audits
            ADD COLUMN IF NOT EXISTS os_part1 VARCHAR(60),
            ADD COLUMN IF NOT EXISTS os_part2 VARCHAR(60),
            ADD COLUMN IF NOT EXISTS created_by VARCHAR(36)
    """)
    op.execute("""
        UPDATE audits SET stage = CASE
            WHEN lower(stage) LIKE 'ejecuci%' THEN 'ejecucion'
            WHEN lower(stage) LIKE 'planificaci%' THEN 'planificacion'
            WHEN lower(stage) LIKE 'planeamiento%' THEN 'planeamiento'
            WHEN lower(stage) LIKE 'elaboraci%' OR lower(stage) LIKE 'informe%' THEN 'elaboracion_informe'
            WHEN lower(stage) LIKE 'conclu%' THEN 'concluida'
            ELSE 'por_iniciar' END
    """)
    op.execute("ALTER TABLE audits ALTER COLUMN stage SET DEFAULT 'por_iniciar'")
    op.execute(f"ALTER TABLE audits ADD CONSTRAINT audits_stage_check CHECK (stage IN {STAGES})")
    op.execute("""
        CREATE TABLE audit_counters (
            year INTEGER PRIMARY KEY CHECK (year BETWEEN 2000 AND 2100),
            last INTEGER NOT NULL CHECK (last >= 0)
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE ON audit_counters TO sigeda_app")
    # Los códigos ADE existentes alimentan el correlativo para no repetirlos.
    op.execute(r"""
        INSERT INTO audit_counters (year, last)
        SELECT substring(code FROM '^ADE-(\d{4})-')::int, max(substring(code FROM '^ADE-\d{4}-(\d+)$')::int)
        FROM audits WHERE code ~ '^ADE-\d{4}-\d+$' GROUP BY 1
    """)
    # La administración ve los metadatos de todas las auditorías, no su documentación.
    op.execute("DROP POLICY IF EXISTS audit_scope ON audits")
    op.execute(f"""
        CREATE POLICY audit_scope ON audits USING (
            id = {CURRENT_AUDIT} OR {IS_ADMIN}
            OR EXISTS (SELECT 1 FROM audit_members m WHERE m.audit_id = audits.id AND m.user_id = {CURRENT_USER})
        ) WITH CHECK (id = {CURRENT_AUDIT})
    """)

    # --- Comisión: rol de supervisor e historial por parte --------------------------------
    op.execute("""
        DO $$ DECLARE name text; BEGIN
            FOR name IN SELECT conname FROM pg_constraint
                WHERE conrelid = 'audit_members'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%role%'
            LOOP EXECUTE format('ALTER TABLE audit_members DROP CONSTRAINT %I', name); END LOOP;
        END $$
    """)
    op.execute("ALTER TABLE audit_members ADD CONSTRAINT audit_members_role_check CHECK (role IN ('supervisor', 'jefe', 'integrante'))")
    op.execute("""
        CREATE TABLE commission_history (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits(id),
            part SMALLINT NOT NULL CHECK (part IN (1, 2)),
            user_id VARCHAR(36) NOT NULL REFERENCES users(id),
            role VARCHAR(20) NOT NULL CHECK (role IN ('supervisor', 'jefe', 'integrante')),
            recorded TIMESTAMPTZ NOT NULL DEFAULT now(),
            recorded_by VARCHAR(36),
            UNIQUE (audit_id, id),
            UNIQUE (audit_id, part, user_id)
        )
    """)
    scoped_policy("commission_history")

    # --- Entregables de cierre de etapa ---------------------------------------------------
    op.execute("""
        CREATE TABLE audit_milestones (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits(id),
            stage VARCHAR(30) NOT NULL CHECK (stage IN ('planeamiento', 'planificacion', 'ejecucion', 'elaboracion_informe')),
            deliverable VARCHAR(40) NOT NULL,
            number VARCHAR(120),
            approved_on DATE NOT NULL,
            document_id VARCHAR(36),
            notified_on DATE,
            notification_document_id VARCHAR(36),
            notes TEXT NOT NULL DEFAULT '',
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            created_by VARCHAR(36),
            UNIQUE (audit_id, id),
            UNIQUE (audit_id, stage),
            FOREIGN KEY (audit_id, document_id) REFERENCES documents (audit_id, id),
            FOREIGN KEY (audit_id, notification_document_id) REFERENCES documents (audit_id, id)
        )
    """)
    scoped_policy("audit_milestones")


def downgrade():
    raise RuntimeError("La migración 0005 no tiene reversa automática. Restaure el respaldo previo.")

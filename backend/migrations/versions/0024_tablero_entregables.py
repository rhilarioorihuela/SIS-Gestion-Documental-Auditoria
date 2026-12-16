"""Tablero de entregables (decisión del usuario, 16/12/2026).

Cada etapa divide su entregable en partes con peso; cada parte tiene un responsable que registra el avance diario y
tareas por persona que no cambian ese avance. Tres tablas con audit_id, FK por auditoría y RLS.
"""

from alembic import op

revision = "0024"
down_revision = "0023"

CURRENT_AUDIT = "(SELECT current_setting('sigeda.audit_id', true))"


def upgrade():
    op.execute("""
        CREATE TABLE board_parts (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits(id),
            stage VARCHAR(40) NOT NULL CHECK (stage IN ('planeamiento', 'planificacion', 'ejecucion', 'elaboracion_informe')),
            position INTEGER NOT NULL,
            title VARCHAR(300) NOT NULL CHECK (length(btrim(title)) > 0),
            weight NUMERIC(5, 2) NOT NULL DEFAULT 0 CHECK (weight BETWEEN 0 AND 100),
            responsible_id VARCHAR(36) REFERENCES users(id),
            start DATE,
            "end" DATE,
            first_start DATE,
            first_end DATE,
            progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
            started BOOLEAN NOT NULL DEFAULT false,
            observed BOOLEAN NOT NULL DEFAULT false,
            validated_by VARCHAR(36) REFERENCES users(id),
            validated_at TIMESTAMPTZ,
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            archived BOOLEAN NOT NULL DEFAULT false,
            UNIQUE (audit_id, id),
            CHECK ("end" >= start)
        )
    """)
    op.execute("CREATE INDEX ix_board_parts_stage ON board_parts (audit_id, stage)")
    op.execute("""
        CREATE TABLE board_tasks (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits(id),
            part_id VARCHAR(36) NOT NULL,
            position INTEGER NOT NULL,
            title VARCHAR(500) NOT NULL CHECK (length(btrim(title)) > 0),
            assignee_id VARCHAR(36) REFERENCES users(id),
            start DATE,
            "end" DATE,
            done_on DATE,
            done_by VARCHAR(36) REFERENCES users(id),
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            archived BOOLEAN NOT NULL DEFAULT false,
            UNIQUE (audit_id, id),
            FOREIGN KEY (audit_id, part_id) REFERENCES board_parts (audit_id, id),
            CHECK ("end" >= start)
        )
    """)
    op.execute("CREATE INDEX ix_board_tasks_part ON board_tasks (audit_id, part_id)")
    op.execute("""
        CREATE TABLE board_entries (
            id VARCHAR(36) PRIMARY KEY,
            audit_id VARCHAR(36) NOT NULL REFERENCES audits(id),
            part_id VARCHAR(36) NOT NULL,
            kind VARCHAR(20) NOT NULL CHECK (kind IN ('avance', 'comentario', 'observacion', 'conformidad', 'reprogramacion')),
            day DATE NOT NULL,
            progress INTEGER CHECK (progress BETWEEN 0 AND 100),
            text TEXT NOT NULL DEFAULT '',
            limitation TEXT NOT NULL DEFAULT '',
            resolution TEXT NOT NULL DEFAULT '',
            resolved_by VARCHAR(36) REFERENCES users(id),
            resolved_at TIMESTAMPTZ,
            author_id VARCHAR(36) NOT NULL REFERENCES users(id),
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (audit_id, id),
            FOREIGN KEY (audit_id, part_id) REFERENCES board_parts (audit_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_board_entries_part ON board_entries (audit_id, part_id, day)")
    for table in ("board_parts", "board_tasks", "board_entries"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY audit_scope ON {table} USING (audit_id = {CURRENT_AUDIT}) "
                   f"WITH CHECK (audit_id = {CURRENT_AUDIT})")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO sigeda_app")


def downgrade():
    for table in ("board_entries", "board_tasks", "board_parts"):
        op.execute(f"DROP TABLE IF EXISTS {table}")

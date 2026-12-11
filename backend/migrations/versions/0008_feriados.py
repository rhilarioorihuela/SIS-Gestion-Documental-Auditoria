"""Tabla de feriados y días no laborables compartida por todas las auditorías.

- holidays: fecha, nombre, tipo (feriado o no laborable) y región (vacía = nacional). No contiene datos de
  auditorías, por eso no lleva audit_id ni RLS; la API limita la edición a la administración y la jefatura.
- audit_settings.region: región de la entidad auditada (aplica sus feriados regionales).
- audit_settings.calendar_key: huella del calendario con el que se calcularon los vencimientos.
- Carga los feriados nacionales de 2025 a 2027.
"""

from uuid import uuid4

import sqlalchemy as sa
from alembic import op

from sigeda.feriados import national_holidays

revision = "0008"
down_revision = "0007"


def upgrade():
    op.execute("""
        CREATE TABLE holidays (
            id VARCHAR(36) PRIMARY KEY,
            day DATE NOT NULL,
            name VARCHAR(150) NOT NULL,
            kind VARCHAR(20) NOT NULL DEFAULT 'feriado' CHECK (kind IN ('feriado', 'no_laborable')),
            region VARCHAR(60),
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            created_by VARCHAR(36),
            updated TIMESTAMPTZ,
            updated_by VARCHAR(36)
        )
    """)
    op.execute("CREATE UNIQUE INDEX holidays_day_region ON holidays (day, coalesce(region, ''))")
    op.execute("CREATE INDEX ix_holidays_day ON holidays (day)")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON holidays TO sigeda_app")
    op.execute("ALTER TABLE audit_settings ADD COLUMN IF NOT EXISTS region VARCHAR(60)")
    op.execute("ALTER TABLE audit_settings ADD COLUMN IF NOT EXISTS calendar_key VARCHAR(64)")
    table = sa.table("holidays", sa.column("id", sa.String), sa.column("day", sa.Date),
                     sa.column("name", sa.String), sa.column("kind", sa.String))
    op.bulk_insert(table, [{"id": str(uuid4()), "day": day, "name": name, "kind": "feriado"}
                           for year in (2025, 2026, 2027) for day, name in national_holidays(year)])


def downgrade():
    op.execute("ALTER TABLE audit_settings DROP COLUMN IF EXISTS calendar_key")
    op.execute("ALTER TABLE audit_settings DROP COLUMN IF EXISTS region")
    op.execute("DROP TABLE IF EXISTS holidays")

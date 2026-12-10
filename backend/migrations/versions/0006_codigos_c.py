"""Códigos C de papeles de trabajo para la correspondencia.

- Emitidos C1.<parte>.<n>, recibidos C2.<parte>.<n>; sus archivos <código>.<m> (máximo 4 niveles).
- Correlativo sin huecos ni duplicados por auditoría, dirección y parte: un registro anulado libera su código.
- Los códigos históricos se normalizan: C1.n (Parte 1 del Excel) pasa a C1.1.n; el original queda en legacy_paper_code.
"""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade():
    op.execute("""
        ALTER TABLE correspondence
            ADD COLUMN IF NOT EXISTS part SMALLINT CHECK (part IN (1, 2)),
            ADD COLUMN IF NOT EXISTS seq INTEGER CHECK (seq > 0),
            ADD COLUMN IF NOT EXISTS legacy_paper_code VARCHAR(80),
            ADD COLUMN IF NOT EXISTS annulled BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN IF NOT EXISTS annulled_code VARCHAR(40),
            ADD COLUMN IF NOT EXISTS annulled_reason TEXT,
            ADD COLUMN IF NOT EXISTS annulled_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS annulled_by VARCHAR(36)
    """)
    op.execute("""
        ALTER TABLE document_occurrences
            ADD COLUMN IF NOT EXISTS seq INTEGER CHECK (seq > 0),
            ADD COLUMN IF NOT EXISTS paper_code VARCHAR(40),
            ADD COLUMN IF NOT EXISTS annulled BOOLEAN NOT NULL DEFAULT false
    """)

    # Normalización de códigos existentes (C1.n → C1.1.n; C1.p.n y C2.p.n se respetan).
    op.execute(r"""
        WITH parsed AS (
            SELECT id, audit_id, direction,
                   CASE WHEN paper_code ~ '^C[12]\.\d+$' THEN 1
                        WHEN paper_code ~ '^C[12]\.[12]\.\d+$' THEN split_part(paper_code, '.', 2)::int END AS part,
                   CASE WHEN paper_code ~ '^C[12]\.\d+$' THEN split_part(paper_code, '.', 2)::int
                        WHEN paper_code ~ '^C[12]\.[12]\.\d+$' THEN split_part(paper_code, '.', 3)::int END AS seq
            FROM correspondence
            WHERE (direction = 'emitida' AND paper_code LIKE 'C1.%') OR (direction = 'recibida' AND paper_code LIKE 'C2.%')
        ), ranked AS (
            SELECT *, row_number() OVER (PARTITION BY audit_id, direction, part, seq ORDER BY id) AS copy
            FROM parsed WHERE seq IS NOT NULL
        )
        UPDATE correspondence c SET part = r.part, seq = r.seq, legacy_paper_code = c.paper_code,
            paper_code = (CASE c.direction WHEN 'emitida' THEN 'C1.' ELSE 'C2.' END) || r.part || '.' || r.seq
        FROM ranked r WHERE r.id = c.id AND r.copy = 1
    """)
    # El resto recibe el siguiente correlativo de la parte según la etapa actual de la auditoría.
    op.execute(r"""
        WITH pending AS (
            SELECT c.id, c.audit_id, c.direction,
                   CASE WHEN a.stage IN ('por_iniciar', 'planeamiento') THEN 1 ELSE 2 END AS part,
                   row_number() OVER (PARTITION BY c.audit_id, c.direction,
                                      CASE WHEN a.stage IN ('por_iniciar', 'planeamiento') THEN 1 ELSE 2 END
                                      ORDER BY c.issued NULLS LAST, c.created NULLS LAST, c.id) AS position
            FROM correspondence c JOIN audits a ON a.id = c.audit_id
            WHERE c.seq IS NULL
        ), base AS (
            SELECT audit_id, direction, part, max(seq) AS last FROM correspondence WHERE seq IS NOT NULL
            GROUP BY audit_id, direction, part
        )
        UPDATE correspondence c SET part = p.part, seq = coalesce(b.last, 0) + p.position,
            legacy_paper_code = coalesce(c.legacy_paper_code, c.paper_code),
            paper_code = (CASE c.direction WHEN 'emitida' THEN 'C1.' ELSE 'C2.' END) || p.part || '.' || (coalesce(b.last, 0) + p.position)
        FROM pending p LEFT JOIN base b ON b.audit_id = p.audit_id AND b.direction = p.direction AND b.part = p.part
        WHERE p.id = c.id
    """)
    op.execute("""
        CREATE UNIQUE INDEX correspondence_code_unique ON correspondence (audit_id, direction, part, seq)
        WHERE seq IS NOT NULL
    """)
    # Archivos ya vinculados a una comunicación: <código>.<m> en orden de registro.
    op.execute("""
        WITH ranked AS (
            SELECT o.id, c.paper_code,
                   row_number() OVER (PARTITION BY o.audit_id, o.letter_id ORDER BY o.id) AS position
            FROM document_occurrences o JOIN correspondence c ON c.audit_id = o.audit_id AND c.id = o.letter_id
            WHERE o.package_id IS NULL AND c.paper_code IS NOT NULL
        )
        UPDATE document_occurrences o SET seq = r.position, paper_code = r.paper_code || '.' || r.position
        FROM ranked r WHERE r.id = o.id
    """)
    op.execute("""
        CREATE UNIQUE INDEX occurrences_code_unique ON document_occurrences (audit_id, letter_id, seq)
        WHERE seq IS NOT NULL
    """)


def downgrade():
    raise RuntimeError("La migración 0006 no tiene reversa automática. Restaure el respaldo previo.")

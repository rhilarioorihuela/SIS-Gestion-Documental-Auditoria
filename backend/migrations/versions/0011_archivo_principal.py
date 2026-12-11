"""Archivo principal con el código de la comunicación.

El oficio o carta misma lleva el código de la comunicación (C1.1.1, seq 0); los adjuntos siguen <código>.<m>
desde 1. Los oficios ya registrados desde "Nuevo oficio emitido" pasan su PDF a principal y sus demás archivos
se renumeran desde 1.
"""

from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade():
    op.execute("ALTER TABLE document_occurrences DROP CONSTRAINT document_occurrences_seq_check")
    op.execute("ALTER TABLE document_occurrences ADD CONSTRAINT document_occurrences_seq_check CHECK (seq >= 0)")
    op.execute("""
        UPDATE document_occurrences o SET seq = 0, paper_code = c.paper_code
        FROM letter_drafts d, correspondence c
        WHERE d.status = 'aceptada' AND d.letter_id = o.letter_id AND d.document_id = o.document_id
          AND d.audit_id = o.audit_id AND c.id = o.letter_id AND c.audit_id = o.audit_id
          AND c.paper_code IS NOT NULL AND o.seq IS NOT NULL AND NOT o.annulled
    """)
    op.execute("""
        UPDATE document_occurrences o SET seq = o.seq + 100000
        WHERE o.seq > 0 AND EXISTS (SELECT 1 FROM document_occurrences main
                                    WHERE main.letter_id = o.letter_id AND main.audit_id = o.audit_id AND main.seq = 0)
    """)
    op.execute("""
        WITH ordered AS (
            SELECT o.id, c.paper_code AS letter_code,
                   row_number() OVER (PARTITION BY o.letter_id ORDER BY o.seq, o.id) AS position
            FROM document_occurrences o JOIN correspondence c ON c.id = o.letter_id AND c.audit_id = o.audit_id
            WHERE o.seq > 0 AND EXISTS (SELECT 1 FROM document_occurrences main
                                        WHERE main.letter_id = o.letter_id AND main.audit_id = o.audit_id AND main.seq = 0)
        )
        UPDATE document_occurrences o SET seq = ordered.position, paper_code = ordered.letter_code || '.' || ordered.position
        FROM ordered WHERE o.id = ordered.id
    """)


def downgrade():
    op.execute("""
        UPDATE document_occurrences o SET seq = o.seq + 100001
        WHERE o.seq IS NOT NULL AND EXISTS (SELECT 1 FROM document_occurrences main
                                            WHERE main.letter_id = o.letter_id AND main.audit_id = o.audit_id AND main.seq = 0)
    """)
    op.execute("""
        UPDATE document_occurrences o SET seq = o.seq - 100000, paper_code = c.paper_code || '.' || (o.seq - 100000)
        FROM correspondence c
        WHERE c.id = o.letter_id AND c.audit_id = o.audit_id AND o.seq IS NOT NULL
          AND o.seq > 100000
    """)
    op.execute("ALTER TABLE document_occurrences DROP CONSTRAINT document_occurrences_seq_check")
    op.execute("ALTER TABLE document_occurrences ADD CONSTRAINT document_occurrences_seq_check CHECK (seq > 0)")

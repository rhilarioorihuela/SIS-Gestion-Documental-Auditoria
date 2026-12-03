\set ON_ERROR_STOP on
BEGIN;
SELECT id AS audit FROM audits WHERE code = 'AUD-002' \gset
SELECT id AS foreign_document FROM documents WHERE audit_id = (SELECT id FROM audits WHERE code = 'AUD-001') LIMIT 1 \gset
SET LOCAL ROLE sigeda_app;
SELECT set_config('sigeda.audit_id', :'audit', true), set_config('test.foreign_document', :'foreign_document', true);
DO $$
BEGIN
    IF EXISTS (SELECT FROM documents WHERE id = current_setting('test.foreign_document')) THEN
        RAISE EXCEPTION 'RLS expuso un documento de otra auditoría';
    END IF;
    BEGIN
        INSERT INTO document_occurrences (id, audit_id, document_id, path)
        VALUES (gen_random_uuid()::text, current_setting('sigeda.audit_id'),
                current_setting('test.foreign_document'), 'comprobacion');
        RAISE EXCEPTION 'La relación cruzada debería fallar';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;
END $$;
ROLLBACK;

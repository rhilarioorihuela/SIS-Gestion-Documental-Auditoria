\set ON_ERROR_STOP on
-- La bitácora de auditoría debe ser de solo inserción para el rol de aplicación.
BEGIN;
SET LOCAL ROLE sigeda_app;
DO $$
BEGIN
    BEGIN
        UPDATE audit_logs SET action = 'alterado';
        RAISE EXCEPTION 'sigeda_app pudo modificar audit_logs';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        DELETE FROM audit_logs;
        RAISE EXCEPTION 'sigeda_app pudo eliminar audit_logs';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $$;
ROLLBACK;

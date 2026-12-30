-- Production PostgreSQL hardening: enforce strict append-only immutability on audit_logs.
-- Apply in production after Alembic migrations using a DBA role:
--   psql "$DATABASE_URL" -f infra/db/audit_immutability.sql

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'apila_app_role') THEN
    REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM apila_app_role;
    GRANT SELECT, INSERT ON audit_logs TO apila_app_role;
  END IF;
END $$;

CREATE OR REPLACE FUNCTION apila_block_audit_mutation()
RETURNS TRIGGER AS $$
BEGIN
  RAISE EXCEPTION 'audit_logs is append-only; % is prohibited for tamper-evident compliance.', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;
CREATE TRIGGER trg_audit_logs_immutable
  BEFORE UPDATE OR DELETE ON audit_logs
  FOR EACH ROW
  EXECUTE FUNCTION apila_block_audit_mutation();

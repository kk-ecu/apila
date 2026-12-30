-- Optional PostgreSQL Row-Level Security (RLS) enforcement for multi-tenant deployments.
-- Apply ONLY after configuring app middleware to run:
--   SET LOCAL app.tenant_id = '<caller-tenant-id>';
-- inside every DB transaction.

ALTER TABLE products ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE research_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;

CREATE POLICY products_tenant_isolation ON products
  USING (tenant_id = current_setting('app.tenant_id', true));

CREATE POLICY documents_tenant_isolation ON documents
  USING (tenant_id = current_setting('app.tenant_id', true));

CREATE POLICY runs_tenant_isolation ON research_runs
  USING (tenant_id = current_setting('app.tenant_id', true));

CREATE POLICY audit_tenant_isolation ON audit_logs
  USING (tenant_id = current_setting('app.tenant_id', true));

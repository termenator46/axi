"""Workflow intake, tenant membership and revocable sessions."""

from alembic import op

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE roles (name text PRIMARY KEY);
        INSERT INTO roles VALUES ('viewer'), ('operator'), ('approver'), ('admin');
        CREATE TABLE tenants (id uuid PRIMARY KEY, name text NOT NULL UNIQUE);
        CREATE TABLE users (id uuid PRIMARY KEY, login text NOT NULL UNIQUE,
            password_hash text NOT NULL, CHECK (login=lower(login)));
        CREATE TABLE memberships (tenant_id uuid REFERENCES tenants NOT NULL,
            user_id uuid REFERENCES users NOT NULL, role text NOT NULL REFERENCES roles,
            PRIMARY KEY (tenant_id,user_id));
        CREATE INDEX memberships_user ON memberships(user_id);
        CREATE TABLE sessions (token_hash char(64) PRIMARY KEY, user_id uuid NOT NULL REFERENCES users,
            csrf_hash char(64) NOT NULL, expires_at timestamptz NOT NULL);
        CREATE INDEX sessions_expiry ON sessions(expires_at);
        CREATE TABLE provider_configurations (
            tenant_id uuid REFERENCES tenants NOT NULL, name text NOT NULL,
            kind text NOT NULL CHECK(kind IN ('demo','openai','anthropic','nim')),
            model text NOT NULL, PRIMARY KEY(tenant_id,name));
        CREATE TABLE workflow_runs (
            id uuid PRIMARY KEY, tenant_id uuid NOT NULL, owner_id uuid NOT NULL,
            objective text NOT NULL CHECK(length(objective) BETWEEN 1 AND 4000),
            provider text NOT NULL, status text NOT NULL CHECK(status='CREATED'),
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY(tenant_id,owner_id) REFERENCES memberships(tenant_id,user_id),
            FOREIGN KEY(tenant_id,provider) REFERENCES provider_configurations(tenant_id,name),
            UNIQUE(tenant_id,id), UNIQUE(tenant_id,owner_id,id));
        CREATE INDEX runs_owner ON workflow_runs(tenant_id,owner_id,created_at);
        CREATE TABLE jobs (id uuid PRIMARY KEY, tenant_id uuid NOT NULL, run_id uuid NOT NULL UNIQUE,
            status text NOT NULL CHECK(status IN ('queued','prepared','failed')),
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY(tenant_id,run_id) REFERENCES workflow_runs(tenant_id,id));
        CREATE INDEX jobs_queue ON jobs(created_at,id) WHERE status='queued';
        CREATE TABLE workflow_events (tenant_id uuid NOT NULL, run_id uuid NOT NULL,
            seq integer NOT NULL CHECK(seq>0), kind text NOT NULL,
            details jsonb NOT NULL DEFAULT '{}', created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY(run_id,seq), FOREIGN KEY(tenant_id,run_id) REFERENCES workflow_runs(tenant_id,id));
        CREATE TABLE idempotency_records (tenant_id uuid NOT NULL, owner_id uuid NOT NULL,
            key text NOT NULL CHECK(length(key) BETWEEN 1 AND 128), fingerprint char(64) NOT NULL,
            run_id uuid NOT NULL UNIQUE, PRIMARY KEY(tenant_id,owner_id,key),
            FOREIGN KEY(tenant_id,owner_id,run_id) REFERENCES workflow_runs(tenant_id,owner_id,id));
    """)
    for table in (
        "workflow_runs",
        "workflow_events",
        "jobs",
        "provider_configurations",
        "idempotency_records",
    ):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_scope ON {table}
            USING (tenant_id = nullif(current_setting('axi.tenant_id',true),'')::uuid)
            WITH CHECK (tenant_id = nullif(current_setting('axi.tenant_id',true),'')::uuid)""")
    op.execute("""
        GRANT USAGE ON SCHEMA public TO axi_app;
        GRANT SELECT ON alembic_version, roles, users, memberships, tenants, provider_configurations TO axi_app;
        GRANT SELECT, INSERT, DELETE ON sessions TO axi_app;
        GRANT SELECT, INSERT ON workflow_runs, workflow_events, idempotency_records TO axi_app;
        GRANT SELECT, INSERT, UPDATE(status) ON jobs TO axi_app;
    """)


def downgrade() -> None:
    for table in (
        "idempotency_records",
        "workflow_events",
        "jobs",
        "workflow_runs",
        "provider_configurations",
        "sessions",
        "memberships",
        "users",
        "tenants",
        "roles",
    ):
        op.drop_table(table)

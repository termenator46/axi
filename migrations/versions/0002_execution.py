"""Durable graph, evidence, review and immutable report deliveries."""

from alembic import op
from langgraph.checkpoint.postgres import PostgresSaver

revision = "0002_execution"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE EXTENSION IF NOT EXISTS vector;
    ALTER TABLE workflow_runs DROP CONSTRAINT workflow_runs_status_check,
      ADD CHECK(status IN ('CREATED','PLANNING','RUNNING','VALIDATING','RETRYING','AWAITING_APPROVAL','COMPLETED','FAILED','CANCELLED')),
      ADD COLUMN options jsonb NOT NULL DEFAULT '{}', ADD COLUMN report jsonb,
      ADD COLUMN ended_at timestamptz;
    ALTER TABLE jobs DROP CONSTRAINT jobs_status_check,
      ADD CHECK(status IN ('queued','prepared','failed','waiting','done')),
      ADD COLUMN attempts integer NOT NULL DEFAULT 0;
    ALTER TABLE provider_configurations DROP CONSTRAINT provider_configurations_kind_check,
      ADD CHECK(kind IN ('demo','openai','nim','anthropic','ollama'));
    ALTER TABLE workflow_events ADD COLUMN step_key text;
    CREATE UNIQUE INDEX events_step ON workflow_events(run_id,step_key) WHERE step_key IS NOT NULL;
    CREATE TABLE passages (
      tenant_id uuid NOT NULL REFERENCES tenants, id uuid NOT NULL, collection text NOT NULL,
      title text NOT NULL, version text NOT NULL, ordinal integer NOT NULL,
      content text NOT NULL, embedding vector(384) NOT NULL, is_current boolean NOT NULL DEFAULT true, PRIMARY KEY(tenant_id,id),
      UNIQUE(tenant_id,collection,title,version,ordinal));
    CREATE INDEX passages_filter ON passages(tenant_id,collection);
    CREATE TABLE approvals (
      tenant_id uuid NOT NULL, run_id uuid PRIMARY KEY, payload_hash text NOT NULL,
      decision text CHECK(decision IN ('approved','denied')), actor uuid, decided_at timestamptz,
      FOREIGN KEY(tenant_id,run_id) REFERENCES workflow_runs(tenant_id,id));
    CREATE TABLE deliveries (tenant_id uuid NOT NULL,run_id uuid PRIMARY KEY, report jsonb NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY(tenant_id,run_id) REFERENCES workflow_runs(tenant_id,id));
    CREATE TABLE evaluations (tenant_id uuid REFERENCES tenants NOT NULL, id uuid PRIMARY KEY,
      owner_id uuid NOT NULL, result jsonb NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY(tenant_id,owner_id) REFERENCES memberships(tenant_id,user_id));
    GRANT UPDATE(status,report,ended_at,options) ON workflow_runs TO axi_app;
    GRANT UPDATE(attempts) ON jobs TO axi_app;
    GRANT SELECT,INSERT ON passages,deliveries,evaluations,approvals TO axi_app;
    GRANT UPDATE(is_current) ON passages TO axi_app;
    GRANT UPDATE(decision,actor,decided_at) ON approvals TO axi_app;
    CREATE SCHEMA axi_graph;
    SET LOCAL search_path TO axi_graph,public;
    """)
    for idx, migration in enumerate(PostgresSaver.MIGRATIONS):
        op.execute(migration.replace("CONCURRENTLY ", ""))
        op.execute(f"INSERT INTO checkpoint_migrations VALUES ({idx})")
    op.execute(
        "GRANT USAGE ON SCHEMA axi_graph TO axi_app; GRANT SELECT,INSERT,UPDATE,DELETE ON checkpoints,checkpoint_writes,checkpoint_blobs TO axi_app"
    )
    for table in ("checkpoints", "checkpoint_writes", "checkpoint_blobs"):
        op.execute(
            f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY; ALTER TABLE {table} FORCE ROW LEVEL SECURITY; CREATE POLICY thread_scope ON {table} USING(thread_id=current_setting('axi.thread',true))"
        )
    op.execute("SET LOCAL search_path TO public")
    for table in ("passages", "approvals", "deliveries", "evaluations"):
        op.execute(
            f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY; ALTER TABLE {table} FORCE ROW LEVEL SECURITY; CREATE POLICY tenant_scope ON {table} USING(tenant_id=nullif(current_setting('axi.tenant_id',true),'')::uuid)"
        )


def downgrade() -> None:
    # Refuse a lossy downgrade on an active release installation.
    op.execute(
        """DO $$ BEGIN IF EXISTS(SELECT 1 FROM workflow_runs WHERE status<>'CREATED' OR options<>'{}') OR EXISTS(SELECT 1 FROM passages) OR EXISTS(SELECT 1 FROM evaluations) THEN RAISE EXCEPTION 'Restore a pre-upgrade backup before downgrading active investigations'; END IF; END $$"""
    )
    op.execute("""
      DROP SCHEMA axi_graph CASCADE;
      DROP TABLE deliveries, approvals, passages, evaluations;
      ALTER TABLE workflow_events DROP COLUMN step_key;
      ALTER TABLE jobs DROP COLUMN attempts,DROP CONSTRAINT jobs_status_check, ADD CHECK(status IN ('queued','prepared','failed'));
      ALTER TABLE workflow_runs DROP COLUMN options,DROP COLUMN report,DROP COLUMN ended_at,
        DROP CONSTRAINT workflow_runs_status_check, ADD CHECK(status='CREATED');
      ALTER TABLE provider_configurations DROP CONSTRAINT provider_configurations_kind_check, ADD CHECK(kind IN ('demo','openai','anthropic','nim'));
      REVOKE UPDATE ON workflow_runs FROM axi_app;
    """)

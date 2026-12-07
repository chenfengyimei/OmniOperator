"""Hook subscriptions, invocation receipts and task-scoped extension references.

All five tables are additive: an older instance upgrades in place and keeps every
existing Run, action, extension and MCP record. Down-migration is not offered; a
failed upgrade is restored from a validated snapshot instead.
"""

from alembic import op

revision = "v2_0069"
down_revision = "v2_0068"
branch_labels = None
depends_on = None

SQL = (
    # One declarative subscription: event + optional task scope + registered handler.
    # The handler revision is pinned at creation so replaying the same event cannot
    # invoke a newer handler revision twice.
    """CREATE TABLE hook_subscriptions (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_hook_subscriptions_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    name VARCHAR(64) NOT NULL,
    event VARCHAR(24) NOT NULL,
    task_key VARCHAR(100) NOT NULL DEFAULT '',
    handler_id VARCHAR(64) NOT NULL,
    handler_revision INTEGER NOT NULL,
    role VARCHAR(10) NOT NULL,
    scope JSON NOT NULL,
    enabled BOOLEAN NOT NULL,
    revision INTEGER NOT NULL,
    CONSTRAINT pk_hook_subscriptions PRIMARY KEY (id),
    CONSTRAINT fk_hook_subscriptions_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT uq_hook_subscriptions_agent_id UNIQUE (agent_id, name),
    CONSTRAINT uq_hook_subscriptions_id UNIQUE (id, agent_id),
    CONSTRAINT ck_hook_subscriptions_identity CHECK (
        length(name) BETWEEN 1 AND 64
        AND event IN ('tool.before_dispatch','action.settled','run.end')
        AND length(task_key)<=100
        AND length(handler_id) BETWEEN 1 AND 64
        AND role IN ('observe','guard')
        AND enabled IN (0,1)
        AND typeof(handler_revision)='integer' AND handler_revision BETWEEN 1 AND 1000000
        AND typeof(revision)='integer' AND revision BETWEEN 1 AND 1000000
    ),
    CONSTRAINT ck_hook_subscriptions_scope CHECK (
        json_valid(scope) AND json_type(scope)='object' AND length(CAST(scope AS BLOB))<=4096
    )
)""",
    # Append-only configuration history for rollback; a rollback writes a new
    # disabled revision instead of mutating earlier evidence.
    """CREATE TABLE hook_subscription_revisions (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_hook_subscription_revisions_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    subscription_id VARCHAR(36) NOT NULL,
    revision INTEGER NOT NULL,
    snapshot JSON NOT NULL,
    enabled BOOLEAN NOT NULL,
    CONSTRAINT pk_hook_subscription_revisions PRIMARY KEY (id),
    CONSTRAINT fk_hook_subscription_revisions_subscription_id_hook_subscriptions
        FOREIGN KEY(subscription_id, agent_id) REFERENCES hook_subscriptions (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_hook_subscription_revisions_agent_id_agents
        FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT uq_hook_subscription_revisions_subscription_id UNIQUE (subscription_id, revision),
    CONSTRAINT uq_hook_subscription_revisions_id UNIQUE (id, agent_id),
    CONSTRAINT ck_hook_subscription_revisions_bounds CHECK (
        typeof(revision)='integer' AND revision BETWEEN 1 AND 1000000
        AND enabled IN (0,1)
        AND json_valid(snapshot) AND json_type(snapshot)='object' AND length(CAST(snapshot AS BLOB))<=4096
    )
)""",
    # One durable invocation receipt per (event id, subscription, pinned handler
    # revision). The unique key is the replay barrier: a replayed event never runs
    # the same handler revision twice and never repeats its effects.
    """CREATE TABLE hook_invocations (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_hook_invocations_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    subscription_id VARCHAR(36) NOT NULL,
    subscription_revision INTEGER NOT NULL,
    handler_id VARCHAR(64) NOT NULL,
    handler_revision INTEGER NOT NULL,
    event VARCHAR(24) NOT NULL,
    event_id VARCHAR(64) NOT NULL,
    run_id VARCHAR(36) NOT NULL,
    tool VARCHAR(100) NOT NULL DEFAULT '',
    role VARCHAR(10) NOT NULL,
    state VARCHAR(20) NOT NULL,
    summary JSON,
    error_code VARCHAR(64) NOT NULL DEFAULT '',
    duration_ms INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT pk_hook_invocations PRIMARY KEY (id),
    CONSTRAINT fk_hook_invocations_subscription_id_hook_subscriptions
        FOREIGN KEY(subscription_id, agent_id) REFERENCES hook_subscriptions (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_hook_invocations_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT uq_hook_invocations_event UNIQUE (agent_id, event_id, subscription_id, handler_revision),
    CONSTRAINT uq_hook_invocations_id UNIQUE (id, agent_id),
    CONSTRAINT ck_hook_invocations_bounds CHECK (
        event IN ('tool.before_dispatch','action.settled','run.end')
        AND length(event_id)=64 AND event_id NOT GLOB '*[^0-9a-f]*'
        AND length(run_id)=36
        AND length(tool)<=100
        AND role IN ('observe','guard')
        AND state IN ('ok','failed','blocked','guard_failed','skipped')
        AND typeof(subscription_revision)='integer' AND subscription_revision BETWEEN 1 AND 1000000
        AND typeof(handler_revision)='integer' AND handler_revision BETWEEN 1 AND 1000000
        AND length(error_code)<=64
        AND typeof(duration_ms)='integer' AND duration_ms BETWEEN 0 AND 300000
        AND (summary IS NULL OR (json_valid(summary) AND json_type(summary)='object' AND length(CAST(summary AS BLOB))<=4096))
    )
)""",
    # A development task references at most one reviewed revision per extension
    # kind (skill, plugin snapshot, MCP tool authorization). Rebinding increments
    # revision; the run capture keeps what the run actually relied on.
    """CREATE TABLE task_extension_bindings (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_task_extension_bindings_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    task_key VARCHAR(100) NOT NULL,
    kind VARCHAR(12) NOT NULL,
    target_id VARCHAR(36) NOT NULL,
    target_revision_id VARCHAR(36) NOT NULL,
    target_sha256 VARCHAR(64) NOT NULL,
    tool_name VARCHAR(100) NOT NULL DEFAULT '',
    label VARCHAR(160) NOT NULL DEFAULT '',
    revision INTEGER NOT NULL,
    CONSTRAINT pk_task_extension_bindings PRIMARY KEY (id),
    CONSTRAINT fk_task_extension_bindings_agent_id_agents
        FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT uq_task_extension_bindings_agent_id UNIQUE (agent_id, task_key, kind),
    CONSTRAINT uq_task_extension_bindings_id UNIQUE (id, agent_id),
    CONSTRAINT ck_task_extension_bindings_identity CHECK (
        length(task_key) BETWEEN 1 AND 100
        AND kind IN ('skill','extension','mcp')
        AND length(target_id) BETWEEN 1 AND 36
        AND length(target_revision_id) BETWEEN 1 AND 36
        AND length(target_sha256)=64 AND target_sha256 NOT GLOB '*[^0-9a-f]*'
        AND length(tool_name)<=100
        AND length(label)<=160
        AND typeof(revision)='integer' AND revision BETWEEN 1 AND 1000000
    )
)""",
    # Binds an accepted Run to the task identity it was started for. The digest
    # covers every binding revision used at accept time, so preview and dispatch
    # can prove whether the run still runs under the reviewed configuration.
    """CREATE TABLE run_task_bindings (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_run_task_bindings_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    run_id VARCHAR(36) NOT NULL,
    task_key VARCHAR(100) NOT NULL,
    bindings_sha256 VARCHAR(64) NOT NULL,
    CONSTRAINT pk_run_task_bindings PRIMARY KEY (id),
    CONSTRAINT fk_run_task_bindings_run_id_runs FOREIGN KEY(run_id, agent_id) REFERENCES runs (id, agent_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_run_task_bindings_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT uq_run_task_bindings_run_id UNIQUE (run_id),
    CONSTRAINT uq_run_task_bindings_id UNIQUE (id, agent_id),
    CONSTRAINT ck_run_task_bindings_identity CHECK (
        length(task_key) BETWEEN 1 AND 100
        AND length(bindings_sha256)=64 AND bindings_sha256 NOT GLOB '*[^0-9a-f]*'
    )
)""",
    "CREATE INDEX ix_hook_invocations_run ON hook_invocations (agent_id, run_id, created_at)",
    "CREATE INDEX ix_hook_invocations_subscription ON hook_invocations (agent_id, subscription_id, created_at)",
    "CREATE INDEX ix_task_extension_bindings_task ON task_extension_bindings (agent_id, task_key)",
)


def upgrade() -> None:
    for statement in SQL:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Restore a validated snapshot into a new home instead of downgrading")

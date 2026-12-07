"""Persistent engineering plans (goal version, acceptance criteria, dependencies, next action).

One plan row per session, additive to an older instance: existing Runs, todos, actions and
project handoffs are untouched. Down-migration is not offered; restore a validated snapshot
instead.
"""

from alembic import op

revision = "v2_0072"
down_revision = "v2_0071"
branch_labels = None
depends_on = None

SQL = (
    """CREATE TABLE task_plans (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_task_plans_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    session_id VARCHAR(36) NOT NULL,
    revision INTEGER NOT NULL,
    goal_revision INTEGER NOT NULL DEFAULT 0,
    goal TEXT NOT NULL DEFAULT '',
    items JSON NOT NULL,
    plan_sha256 VARCHAR(64) NOT NULL DEFAULT '',
    session_epoch INTEGER NOT NULL DEFAULT 0,
    state VARCHAR(16) NOT NULL DEFAULT 'active',
    updated_at VARCHAR(40) NOT NULL,
    CONSTRAINT pk_task_plans PRIMARY KEY (id),
    CONSTRAINT uq_task_plans_id UNIQUE (id, agent_id),
    CONSTRAINT uq_task_plans_session UNIQUE (session_id),
    CONSTRAINT fk_task_plans_session FOREIGN KEY(session_id, agent_id) REFERENCES sessions (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_task_plans_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT ck_task_plans_bounds CHECK (
        typeof(revision)='integer' AND revision BETWEEN 1 AND 1000000000
        AND typeof(goal_revision)='integer' AND goal_revision BETWEEN 0 AND 1000000000
        AND length(goal)<=4000
        AND json_valid(items) AND json_type(items)='array' AND json_array_length(items)<=32
        AND length(CAST(items AS BLOB))<=48000
        AND (length(plan_sha256)=0 OR (length(plan_sha256)=64 AND plan_sha256 NOT GLOB '*[^0-9a-f]*'))
        AND typeof(session_epoch)='integer' AND session_epoch>=0
        AND length(state) BETWEEN 1 AND 16
        AND length(updated_at) BETWEEN 1 AND 40
    )
)""",
    "CREATE INDEX ix_task_plans_agent_id ON task_plans (agent_id)",
)


def upgrade() -> None:
    for statement in SQL:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Restore a validated snapshot into a new home instead of downgrading")

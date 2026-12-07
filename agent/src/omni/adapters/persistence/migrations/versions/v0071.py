"""Project handoff revisions, their source registry, and deterministic summary anchors."""

from alembic import op

revision = "v2_0071"
down_revision = "v2_0070"
branch_labels = None
depends_on = None

SQL = (
    # Project-level handoff projections: one revisioned row per (Agent, project key). Facts
    # keep source kind/id/version and visibility inside the JSON body; the source registry
    # below makes accepted facts traceable so source erasure can scrub the stored bodies.
    """CREATE TABLE project_handoffs (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_project_handoffs_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    project_key VARCHAR(200) NOT NULL DEFAULT '',
    kind VARCHAR(16) NOT NULL DEFAULT 'workspace',
    scope_id VARCHAR(200) NOT NULL DEFAULT '',
    revision INTEGER NOT NULL,
    state VARCHAR(16) NOT NULL DEFAULT 'ready',
    error_code VARCHAR(80) NOT NULL DEFAULT '',
    session_epoch INTEGER NOT NULL DEFAULT 0,
    goal_version INTEGER NOT NULL DEFAULT 0,
    goal_ticket_id VARCHAR(36),
    goal_run_id VARCHAR(36),
    goal_sha256 VARCHAR(64) NOT NULL DEFAULT '',
    baseline_ref VARCHAR(200) NOT NULL DEFAULT '',
    baseline_sha256 VARCHAR(64) NOT NULL DEFAULT '',
    facts JSON NOT NULL,
    chars INTEGER NOT NULL DEFAULT 0,
    fact_count INTEGER NOT NULL DEFAULT 0,
    stale JSON NOT NULL,
    audience VARCHAR(16) NOT NULL DEFAULT 'owner',
    CONSTRAINT pk_project_handoffs PRIMARY KEY (id),
    CONSTRAINT uq_project_handoffs_id UNIQUE (id, agent_id),
    CONSTRAINT uq_project_handoffs_revision UNIQUE (agent_id, project_key, revision),
    CONSTRAINT fk_project_handoffs_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT ck_project_handoffs_bounds CHECK (
        revision>0 AND chars>=0 AND fact_count>=0 AND session_epoch>=0 AND goal_version>=0
        AND json_valid(facts) AND json_type(facts)='array'
        AND json_valid(stale) AND json_type(stale)='array'
        AND state IN ('ready','invalidated','failed')
        AND audience IN ('owner','worker')
        AND length(goal_sha256) IN (0,64) AND length(baseline_sha256) IN (0,64)
    )
)""",
    "CREATE INDEX ix_project_handoffs_agent_id ON project_handoffs(agent_id)",
    "CREATE INDEX ix_project_handoffs_scope ON project_handoffs(agent_id, project_key, revision)",
    """CREATE TABLE project_handoff_sources (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_project_handoff_sources_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    handoff_id VARCHAR(36) NOT NULL,
    position INTEGER NOT NULL,
    source_kind VARCHAR(20) NOT NULL,
    source_id VARCHAR(36) NOT NULL,
    source_version VARCHAR(80) NOT NULL DEFAULT '',
    CONSTRAINT pk_project_handoff_sources PRIMARY KEY (id),
    CONSTRAINT uq_project_handoff_sources_id UNIQUE (id, agent_id),
    CONSTRAINT uq_project_handoff_sources_position UNIQUE (handoff_id, position),
    CONSTRAINT ck_project_handoff_sources_position CHECK (position>=0),
    CONSTRAINT fk_project_handoff_sources_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT fk_project_handoff_sources_handoff_id FOREIGN KEY(handoff_id, agent_id)
        REFERENCES project_handoffs (id, agent_id) ON DELETE RESTRICT
)""",
    "CREATE INDEX ix_project_handoff_sources_agent_id ON project_handoff_sources(agent_id)",
    # Lossy model summaries keep the deterministic goal/constraint anchors captured from
    # the same source turns, so a compressed window still contains the original request.
    "ALTER TABLE summaries ADD COLUMN anchors JSON",
)


def upgrade() -> None:
    for statement in SQL:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Restore a validated snapshot into a new home instead of downgrading")

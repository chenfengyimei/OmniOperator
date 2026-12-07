"""Engineering-split Worker checkouts and pending patch bindings (DEV-05.1/05.3)."""

from alembic import op

revision = "v2_0074"
down_revision = "v2_0073"
branch_labels = None
depends_on = None

SQL = (
    # One row per (task, goal version). `isolated` records the platform-created copy of the
    # root Router run's repository for a coding Worker; `verify` rows bind a pending patch
    # (source_task_id, plus the full source list in detail) to a verification Worker. The
    # captured patch text stays in `detail` so verification materialization and delivery
    # reduction survive a restart, while the fingerprint and changed paths stay queryable
    # for the delivery summary.
    """CREATE TABLE owa_task_workspaces (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_owa_task_workspaces_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    ticket_id VARCHAR(36) NOT NULL,
    task_id VARCHAR(36) NOT NULL,
    source_task_id VARCHAR(36),
    goal_version INTEGER NOT NULL,
    mode VARCHAR(8) NOT NULL,
    repo VARCHAR(1000) NOT NULL,
    base VARCHAR(80) NOT NULL,
    baseline VARCHAR(64) NOT NULL DEFAULT '',
    workspace VARCHAR(1000) NOT NULL DEFAULT '',
    status VARCHAR(12) NOT NULL DEFAULT 'planned',
    patch_sha256 VARCHAR(64) NOT NULL DEFAULT '',
    changed_files JSON NOT NULL DEFAULT '[]',
    detail JSON NOT NULL DEFAULT '{}',
    updated_at VARCHAR(40) NOT NULL,
    CONSTRAINT pk_owa_task_workspaces PRIMARY KEY (id),
    CONSTRAINT uq_owa_task_workspaces_id UNIQUE (id, agent_id),
    CONSTRAINT fk_owa_task_workspaces_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT fk_owa_task_workspaces_ticket_id FOREIGN KEY(ticket_id, agent_id)
        REFERENCES owa_tickets (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_owa_task_workspaces_task_id FOREIGN KEY(task_id, agent_id)
        REFERENCES owa_tasks (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_owa_task_workspaces_source_task_id FOREIGN KEY(source_task_id, agent_id)
        REFERENCES owa_tasks (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT ck_owa_task_workspaces_mode CHECK (mode IN ('isolated','verify')),
    CONSTRAINT ck_owa_task_workspaces_status CHECK (status IN ('planned','prepared','captured','failed')),
    CONSTRAINT ck_owa_task_workspaces_source CHECK ((mode='verify') = (source_task_id IS NOT NULL)),
    CONSTRAINT ck_owa_task_workspaces_base CHECK (length(base) BETWEEN 1 AND 80),
    CONSTRAINT ck_owa_task_workspaces_baseline CHECK (
        length(baseline) IN (0,40) AND baseline NOT GLOB '*[^0-9a-f]*'),
    CONSTRAINT ck_owa_task_workspaces_patch CHECK (
        length(patch_sha256) IN (0,64) AND patch_sha256 NOT GLOB '*[^0-9a-f]*'),
    CONSTRAINT ck_owa_task_workspaces_changed CHECK (
        json_valid(changed_files) AND json_type(changed_files)='array'),
    CONSTRAINT ck_owa_task_workspaces_detail CHECK (json_valid(detail) AND json_type(detail)='object')
)""",
    "CREATE INDEX ix_owa_task_workspaces_agent_id ON owa_task_workspaces(agent_id)",
    "CREATE INDEX ix_owa_task_workspaces_ticket ON owa_task_workspaces(agent_id, ticket_id, goal_version)",
    # The same root-Ticket binding the other OWA tables enforce: a workspace row may only
    # reference a task of its own Ticket, and a verification binding may only bind a
    # source task of that same Ticket.
    """CREATE TRIGGER owa_task_workspace_binding BEFORE INSERT ON owa_task_workspaces
    WHEN NOT (
        EXISTS (SELECT 1 FROM owa_tasks t
                WHERE t.id=new.task_id AND t.agent_id=new.agent_id AND t.ticket_id=new.ticket_id)
        AND (
            new.source_task_id IS NULL OR EXISTS (
                SELECT 1 FROM owa_tasks s
                WHERE s.id=new.source_task_id AND s.agent_id=new.agent_id AND s.ticket_id=new.ticket_id
            )
        )
    )
    BEGIN SELECT RAISE(ABORT, 'invalid OWA workspace binding'); END""",
    """CREATE TRIGGER owa_task_workspace_immutable BEFORE UPDATE ON owa_task_workspaces
    WHEN NOT (
        new.id = old.id AND new.agent_id = old.agent_id AND new.ticket_id = old.ticket_id
        AND new.task_id = old.task_id AND new.goal_version = old.goal_version
        AND new.mode = old.mode AND new.repo = old.repo AND new.base = old.base
        AND new.source_task_id IS old.source_task_id AND new.created_at = old.created_at
    )
    BEGIN SELECT RAISE(ABORT, 'OWA workspace binding identity is immutable'); END""",
)


def upgrade() -> None:
    for statement in SQL:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Restore a validated snapshot into a new home instead of downgrading")

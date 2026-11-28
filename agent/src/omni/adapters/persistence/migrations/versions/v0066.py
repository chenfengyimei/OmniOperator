"""External OmniWeave sources: trigger identity, trust level and thread triple binding."""

from alembic import op

revision = "v2_0066"
down_revision = "v2_0065"
branch_labels = None
depends_on = None

SQL = (
    # The trigger contract was rebuilt: owner_web rows keep their stored decision
    # while external sources (qq, schedule) may now record observed admissions.
    """CREATE TABLE owa_triggers_new (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_owa_triggers_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    ticket_id VARCHAR(36) NOT NULL,
    inbox_id VARCHAR(36) NOT NULL,
    source VARCHAR(20) NOT NULL,
    version INTEGER NOT NULL,
    payload_sha256 VARCHAR(64) NOT NULL,
    decision VARCHAR(20) NOT NULL,
    source_key VARCHAR(200) NOT NULL DEFAULT 'owner_web',
    external_thread_key VARCHAR(200) NOT NULL DEFAULT 'owner_web',
    trust_level INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT pk_owa_triggers PRIMARY KEY (id),
    CONSTRAINT fk_owa_triggers_ticket_id_owa_tickets FOREIGN KEY(ticket_id, agent_id) REFERENCES owa_tickets (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_owa_triggers_inbox_id_inbox FOREIGN KEY(inbox_id, agent_id) REFERENCES inbox (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT uq_owa_triggers_inbox_id UNIQUE (inbox_id),
    CONSTRAINT ck_owa_triggers_contract CHECK (source IN ('owner_web','qq','schedule') AND version=1 AND decision='observe'),
    CONSTRAINT ck_owa_triggers_source_key CHECK (length(source_key) BETWEEN 1 AND 200),
    CONSTRAINT ck_owa_triggers_external_thread_key CHECK (length(external_thread_key) BETWEEN 1 AND 200),
    CONSTRAINT ck_owa_triggers_trust CHECK (trust_level BETWEEN 0 AND 2),
    CONSTRAINT ck_owa_triggers_fingerprint CHECK (length(payload_sha256)=64 AND payload_sha256 NOT GLOB '*[^0-9a-f]*'),
    CONSTRAINT uq_owa_triggers_id UNIQUE (id, agent_id),
    CONSTRAINT fk_owa_triggers_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT
)""",
    """INSERT INTO owa_triggers_new
       (id, agent_id, created_at, ticket_id, inbox_id, source, version, payload_sha256, decision,
        source_key, external_thread_key, trust_level)
       SELECT id, agent_id, created_at, ticket_id, inbox_id, source, version, payload_sha256, decision,
              'owner_web', 'owner_web', 0
       FROM owa_triggers""",
    "DROP TABLE owa_triggers",
    "ALTER TABLE owa_triggers_new RENAME TO owa_triggers",
    "ALTER TABLE owa_threads ADD COLUMN source_key VARCHAR(200) NOT NULL DEFAULT 'owner_web'",
    "ALTER TABLE owa_threads ADD COLUMN external_thread_key VARCHAR(200)",
    """CREATE UNIQUE INDEX uq_owa_threads_external
       ON owa_threads(agent_id, source_key, external_thread_key) WHERE external_thread_key IS NOT NULL""",
    # The owa_triggers rebuild dropped its attached validation trigger; both
    # validation triggers return generalized: the run+fingerprint anchor stays,
    # the chat channel pin opens to the trigger's own source, and explicitly
    # bound external thread sessions (channel bindings) may become threads.
    "DROP TRIGGER IF EXISTS owa_thread_binding",
    "DROP TRIGGER IF EXISTS owa_trigger_binding",
    """CREATE TRIGGER owa_trigger_binding BEFORE INSERT ON owa_triggers
WHEN NOT EXISTS (SELECT 1 FROM owa_tickets t JOIN inbox i ON i.run_id=t.run_id AND i.agent_id=t.agent_id
  WHERE t.id=new.ticket_id AND i.id=new.inbox_id AND t.agent_id=new.agent_id
  AND i.request_fingerprint=new.payload_sha256 AND (i.channel='chat' OR i.channel=new.source))
BEGIN SELECT RAISE(ABORT, 'invalid OWA Trigger binding'); END""",
    """CREATE TRIGGER owa_thread_binding BEFORE INSERT ON owa_threads
WHEN (
  NOT EXISTS (SELECT 1 FROM sessions s JOIN instances i ON i.slot=1
    WHERE s.id=new.main_session_id AND s.agent_id=new.agent_id AND s.deleted_at IS NULL AND i.owner_id=new.owner_id)
  OR EXISTS (SELECT 1 FROM run_delegations d WHERE d.child_session_id=new.main_session_id)
)
AND NOT EXISTS (SELECT 1 FROM qq_bindings q WHERE q.session_id=new.main_session_id AND q.agent_id=new.agent_id)
BEGIN SELECT RAISE(ABORT, 'invalid OWA main session binding'); END""",
)


def upgrade() -> None:
    for statement in SQL:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Restore a validated snapshot into a new home instead of downgrading")

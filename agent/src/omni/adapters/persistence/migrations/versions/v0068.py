"""Proactive rules: per-source admission gates decoupled from the OWA mode."""

from alembic import op

revision = "v2_0068"
down_revision = "v2_0067"
branch_labels = None
depends_on = None

SQL = (
    # Owner-registered proactive rules: one explicit admission gate per external
    # source scope. The mode is independent of the OWA mode (spec §8).
    """CREATE TABLE owa_proactive_rules (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_owa_proactive_rules_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    revision INTEGER NOT NULL,
    mode VARCHAR(12) NOT NULL,
    source VARCHAR(20) NOT NULL,
    source_key VARCHAR(200) NOT NULL,
    external_thread_key VARCHAR(200),
    CONSTRAINT pk_owa_proactive_rules PRIMARY KEY (id),
    CONSTRAINT fk_owa_proactive_rules_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT ck_owa_proactive_rules_revision CHECK (revision>=1),
    CONSTRAINT ck_owa_proactive_rules_mode CHECK (mode IN ('off','observe','auto')),
    CONSTRAINT ck_owa_proactive_rules_source CHECK (source IN ('qq','schedule')),
    CONSTRAINT ck_owa_proactive_rules_source_key CHECK (length(source_key) BETWEEN 1 AND 200),
    CONSTRAINT ck_owa_proactive_rules_thread CHECK (external_thread_key IS NULL OR length(external_thread_key) BETWEEN 1 AND 200),
    CONSTRAINT uq_owa_proactive_rules_scope UNIQUE (agent_id, source, source_key),
    CONSTRAINT uq_owa_proactive_rules_id UNIQUE (id, agent_id)
)""",
    # The trigger contract gains a rule association and the auto decision for
    # explicitly authorized proactive rules; owner_web rows keep their shape.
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
    rule_id VARCHAR(36),
    CONSTRAINT pk_owa_triggers PRIMARY KEY (id),
    CONSTRAINT fk_owa_triggers_ticket_id_owa_tickets FOREIGN KEY(ticket_id, agent_id) REFERENCES owa_tickets (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_owa_triggers_inbox_id_inbox FOREIGN KEY(inbox_id, agent_id) REFERENCES inbox (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT uq_owa_triggers_inbox_id UNIQUE (inbox_id),
    CONSTRAINT ck_owa_triggers_contract CHECK (source IN ('owner_web','qq','schedule') AND version=1 AND decision IN ('observe','auto')),
    CONSTRAINT ck_owa_triggers_source_key CHECK (length(source_key) BETWEEN 1 AND 200),
    CONSTRAINT ck_owa_triggers_external_thread_key CHECK (length(external_thread_key) BETWEEN 1 AND 200),
    CONSTRAINT ck_owa_triggers_trust CHECK (trust_level BETWEEN 0 AND 2),
    CONSTRAINT ck_owa_triggers_fingerprint CHECK (length(payload_sha256)=64 AND payload_sha256 NOT GLOB '*[^0-9a-f]*'),
    CONSTRAINT uq_owa_triggers_id UNIQUE (id, agent_id),
    CONSTRAINT fk_owa_triggers_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT
)""",
    """INSERT INTO owa_triggers_new
       (id, agent_id, created_at, ticket_id, inbox_id, source, version, payload_sha256, decision,
        source_key, external_thread_key, trust_level, rule_id)
       SELECT id, agent_id, created_at, ticket_id, inbox_id, source, version, payload_sha256, decision,
              source_key, external_thread_key, trust_level, NULL
       FROM owa_triggers""",
    "DROP TABLE owa_triggers",
    "ALTER TABLE owa_triggers_new RENAME TO owa_triggers",
    # The rebuild drops the validation trigger attached to owa_triggers; the
    # generalized binding trigger from v2_0066 returns verbatim.
    "DROP TRIGGER IF EXISTS owa_trigger_binding",
    """CREATE TRIGGER owa_trigger_binding BEFORE INSERT ON owa_triggers
WHEN NOT EXISTS (SELECT 1 FROM owa_tickets t JOIN inbox i ON i.run_id=t.run_id AND i.agent_id=t.agent_id
  WHERE t.id=new.ticket_id AND i.id=new.inbox_id AND t.agent_id=new.agent_id
  AND i.request_fingerprint=new.payload_sha256 AND (i.channel='chat' OR i.channel=new.source))
BEGIN SELECT RAISE(ABORT, 'invalid OWA Trigger binding'); END""",
)


def upgrade() -> None:
    for statement in SQL:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Restore a validated snapshot into a new home instead of downgrading")

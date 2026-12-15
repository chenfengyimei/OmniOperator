"""V2 relational schema tables (split by domain); package re-exports the public surface."""

from __future__ import annotations

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.sql.schema import SchemaItem

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)


def ident() -> Column[str]:
    return Column("id", String(36), CheckConstraint("length(id) = 36", name="uuid_length"), primary_key=True)


def scope() -> Column[str]:
    return Column("agent_id", String(36), ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False, index=True)


def stamp() -> Column[str]:
    return Column("created_at", String(40), nullable=False)


def scoped_fk(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint([column, "agent_id"], [f"{table}.id", f"{table}.agent_id"], ondelete="RESTRICT")


def scoped(name: str, *columns: SchemaItem) -> Table:
    return Table(name, metadata, ident(), scope(), stamp(), *columns, UniqueConstraint("id", "agent_id"))


def preference_columns():
    return (
        Column("persona", Text, nullable=False),
        Column("workspace", Text, nullable=False),
        Column(
            "daily_budget_micro", Integer, CheckConstraint("daily_budget_micro>=0", name="daily_budget"), nullable=False
        ),
        Column(
            "call_reservation_micro",
            Integer,
            CheckConstraint("call_reservation_micro>0", name="call_budget"),
            nullable=False,
        ),
        Column("max_steps", Integer, CheckConstraint("max_steps BETWEEN 1 AND 32", name="step_budget"), nullable=False),
        Column(
            "approval_mode",
            String(16),
            CheckConstraint("approval_mode IN ('manual','auto','full')", name="approval_mode_choice"),
            nullable=False,
            server_default="manual",
        ),
        Column("model_profile_id", String(36), nullable=False),
        Column(
            "model_kind",
            String(20),
            CheckConstraint("model_kind='model'", name="model_kind"),
            nullable=False,
            server_default="model",
        ),
        ForeignKeyConstraint(
            ["model_profile_id", "agent_id", "model_kind"],
            ["configurations.id", "configurations.agent_id", "configurations.kind"],
            ondelete="RESTRICT",
        ),
    )


def option_columns(kind: str) -> tuple[SchemaItem, ...]:
    return (
        Column("revision_id", String(36), primary_key=True),
        Column("agent_id", String(36), nullable=False),
        Column("kind", String(20), CheckConstraint(f"kind='{kind}'", name="kind"), nullable=False, server_default=kind),
        ForeignKeyConstraint(
            ["revision_id", "agent_id", "kind"],
            ["configuration_revisions.id", "configuration_revisions.agent_id", "configuration_revisions.kind"],
            ondelete="RESTRICT",
        ),
    )

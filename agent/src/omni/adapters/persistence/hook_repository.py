"""Hook subscriptions, invocation receipts and task-extension bindings storage.

The repository stores declarative subscription revisions, the replay barrier
(unique event id + subscription + pinned handler revision), owner-visible
invocation receipts and the run-to-task link. It never executes a handler, never
calls an extension host and never decides whether dispatch is allowed.
"""

from __future__ import annotations

from typing import cast

from sqlalchemy import and_, delete, func, or_, select, update

from ...application.ports import Record
from ...domain.contracts import BusinessError
from ...domain.hooks import MAX_INVOCATION_PAGE, MAX_INVOCATIONS_PER_HOOK
from . import schema as s
from .repository_base import RepositoryBase


class HookRepositories(RepositoryBase):
    # ---------- subscriptions ----------

    def _hook_agent(self, agent_id: str) -> None:
        if not self.connection.execute(select(s.agents.c.id).where(s.agents.c.id == agent_id)).first():
            raise BusinessError("not_found", "Agent does not exist", status=404)

    def _hook(self, agent_id: str, hook_id: str) -> Record:
        return self._one(s.hook_subscriptions, agent_id, hook_id)

    @staticmethod
    def _hook_snapshot(row: Record) -> Record:
        return {
            "name": row["name"],
            "event": row["event"],
            "task_key": row["task_key"],
            "handler_id": row["handler_id"],
            "handler_revision": row["handler_revision"],
            "role": row["role"],
            "scope": row["scope"],
        }

    def _hook_after(self, table_name: str, agent_id: str, after: str, limit: int) -> tuple[str, str] | None:
        """Keyset cursor for append-only hook tables; an unknown cursor is a protocol error."""
        if not isinstance(after, str) or len(after) > 36 or type(limit) is not int or not 1 <= limit <= 50:
            raise BusinessError("invalid_hook_query", "Bounded cursor and limit are required", status=422)
        if not after:
            return None
        table = getattr(s, table_name)
        row = (
            self.connection.execute(
                select(table.c.created_at, table.c.id).where(table.c.agent_id == agent_id, table.c.id == after)
            )
            .mappings()
            .first()
        )
        if row is None:
            raise BusinessError("invalid_hook_query", "The page cursor no longer exists", status=422)
        return cast(str, row["created_at"]), cast(str, row["id"])

    def hook_subscription_get(self, agent_id: str, hook_id: str) -> Record:
        return self._hook(agent_id, hook_id)

    def hook_subscription_page(self, agent_id: str, after: str = "", limit: int = 20) -> list[Record]:
        self._hook_agent(agent_id)
        cursor = self._hook_after("hook_subscriptions", agent_id, after, limit)
        statement = select(s.hook_subscriptions).where(s.hook_subscriptions.c.agent_id == agent_id)
        if cursor is not None:
            stamp, identity = cursor
            statement = statement.where(
                or_(
                    s.hook_subscriptions.c.created_at > stamp,
                    and_(s.hook_subscriptions.c.created_at == stamp, s.hook_subscriptions.c.id > identity),
                )
            )
        return [
            cast(Record, dict(row))
            for row in self.connection.execute(
                statement.order_by(s.hook_subscriptions.c.created_at, s.hook_subscriptions.c.id).limit(limit)
            ).mappings()
        ]

    def hook_subscription_create(self, agent_id: str, snapshot: Record) -> Record:
        self._hook_agent(agent_id)
        if self.connection.execute(
            select(s.hook_subscriptions.c.id).where(
                s.hook_subscriptions.c.agent_id == agent_id, s.hook_subscriptions.c.name == snapshot["name"]
            )
        ).first():
            raise BusinessError("hook_name_conflict", "A subscription with this name already exists", status=409)
        head = self._record(
            s.hook_subscriptions,
            {**snapshot, "enabled": False, "revision": 1},
            agent_id,
        )
        self._record(
            s.hook_subscription_revisions,
            {
                "subscription_id": head["id"],
                "revision": 1,
                "snapshot": snapshot,
                "enabled": False,
            },
            agent_id,
        )
        return head

    def _hook_write_revision(self, head: Record, snapshot: Record, enabled: bool) -> Record:
        revision = cast(int, head["revision"]) + 1
        changed = self.connection.execute(
            update(s.hook_subscriptions)
            .where(
                s.hook_subscriptions.c.agent_id == head["agent_id"],
                s.hook_subscriptions.c.id == head["id"],
                s.hook_subscriptions.c.revision == head["revision"],
            )
            .values(**snapshot, enabled=enabled, revision=revision)
        )
        if not changed.rowcount:
            raise BusinessError("revision_conflict", "Hook subscription changed; reload it", status=409)
        self._record(
            s.hook_subscription_revisions,
            {
                "subscription_id": head["id"],
                "revision": revision,
                "snapshot": snapshot,
                "enabled": enabled,
            },
            cast(str, head["agent_id"]),
        )
        return cast(Record, {**head, **snapshot, "enabled": enabled, "revision": revision})

    def hook_subscription_update(self, agent_id: str, hook_id: str, revision: int, snapshot: Record) -> Record:
        head = self._hook(agent_id, hook_id)
        if head["revision"] != revision:
            raise BusinessError("revision_conflict", "Hook subscription changed; reload it", status=409)
        return self._hook_write_revision(head, snapshot, bool(head["enabled"]))

    def hook_subscription_state(self, agent_id: str, hook_id: str, revision: int, enabled: bool) -> Record:
        head = self._hook(agent_id, hook_id)
        if head["revision"] != revision:
            raise BusinessError("revision_conflict", "Hook subscription changed; reload it", status=409)
        return self._hook_write_revision(head, self._hook_snapshot(head), enabled)

    def hook_subscription_rollback(self, agent_id: str, hook_id: str, revision: int, target: int) -> Record:
        head = self._hook(agent_id, hook_id)
        if head["revision"] != revision:
            raise BusinessError("revision_conflict", "Hook subscription changed; reload it", status=409)
        old = (
            self.connection.execute(
                select(s.hook_subscription_revisions).where(
                    s.hook_subscription_revisions.c.agent_id == agent_id,
                    s.hook_subscription_revisions.c.subscription_id == hook_id,
                    s.hook_subscription_revisions.c.revision == target,
                )
            )
            .mappings()
            .first()
        )
        if old is None:
            raise BusinessError("not_found", "That hook revision does not exist", status=404)
        snapshot = cast(Record, dict(cast(Record, old["snapshot"])))
        # A rollback produces a new disabled revision; the owner must review and enable it.
        return self._hook_write_revision(head, snapshot, False)

    def hook_subscription_history(self, agent_id: str, hook_id: str, after: int = 0, limit: int = 50) -> list[Record]:
        self._hook(agent_id, hook_id)
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 50:
            raise BusinessError("invalid_hook_query", "Bounded history cursor and limit are required", status=422)
        return [
            cast(Record, dict(row))
            for row in self.connection.execute(
                select(s.hook_subscription_revisions)
                .where(
                    s.hook_subscription_revisions.c.agent_id == agent_id,
                    s.hook_subscription_revisions.c.subscription_id == hook_id,
                    s.hook_subscription_revisions.c.revision > after,
                )
                .order_by(s.hook_subscription_revisions.c.revision)
                .limit(limit)
            ).mappings()
        ]

    def hook_subscription_delete(self, agent_id: str, hook_id: str, revision: int) -> None:
        head = self._hook(agent_id, hook_id)
        if head["revision"] != revision:
            raise BusinessError("revision_conflict", "Hook subscription changed; reload it", status=409)
        self.connection.execute(
            delete(s.hook_invocations).where(
                s.hook_invocations.c.agent_id == agent_id, s.hook_invocations.c.subscription_id == hook_id
            )
        )
        self.connection.execute(
            delete(s.hook_subscription_revisions).where(
                s.hook_subscription_revisions.c.agent_id == agent_id,
                s.hook_subscription_revisions.c.subscription_id == hook_id,
            )
        )
        self.connection.execute(
            delete(s.hook_subscriptions).where(
                s.hook_subscriptions.c.agent_id == agent_id, s.hook_subscriptions.c.id == hook_id
            )
        )

    # ---------- invocations ----------

    def hook_invocation_claim(
        self,
        agent_id: str,
        snapshot: Record,
        *,
        event: str,
        event_id: str,
        run_id: str,
        tool: str,
    ) -> Record | None:
        """Claim one event for a pinned handler revision; None means an earlier replay won."""
        self._hook_agent(agent_id)
        existing = self.connection.execute(
            select(s.hook_invocations.c.id, s.hook_invocations.c.state).where(
                s.hook_invocations.c.agent_id == agent_id,
                s.hook_invocations.c.event_id == event_id,
                s.hook_invocations.c.subscription_id == snapshot["subscription_id"],
                s.hook_invocations.c.handler_revision == snapshot["handler_revision"],
            )
        ).first()
        if existing is not None:
            return None
        return self._record(
            s.hook_invocations,
            {
                "subscription_id": snapshot["subscription_id"],
                "subscription_revision": snapshot["revision"],
                "handler_id": snapshot["handler_id"],
                "handler_revision": snapshot["handler_revision"],
                "event": event,
                "event_id": event_id,
                "run_id": run_id,
                "tool": tool[:100],
                "role": snapshot["role"],
                # The claim is visible before the handler finishes; a crash leaves
                # this honest "not completed" receipt instead of a silent gap.
                "state": "skipped",
                "summary": None,
                "error_code": "",
                "duration_ms": 0,
            },
            agent_id,
        )

    def hook_invocation_finish(
        self,
        agent_id: str,
        invocation_id: str,
        *,
        state: str,
        summary: Record | None,
        error_code: str,
        duration_ms: int,
    ) -> Record:
        changed = self.connection.execute(
            update(s.hook_invocations)
            .where(
                s.hook_invocations.c.agent_id == agent_id,
                s.hook_invocations.c.id == invocation_id,
            )
            .values(state=state, summary=summary, error_code=error_code[:64], duration_ms=duration_ms)
        )
        if not changed.rowcount:
            raise BusinessError("not_found", "Hook invocation does not exist", status=404)
        row = (
            self.connection.execute(
                select(s.hook_invocations).where(
                    s.hook_invocations.c.agent_id == agent_id, s.hook_invocations.c.id == invocation_id
                )
            )
            .mappings()
            .one()
        )
        self._hook_prune(agent_id, cast(str, row["subscription_id"]))
        return cast(Record, dict(row))

    def _hook_prune(self, agent_id: str, subscription_id: str) -> None:
        keep = (
            select(s.hook_invocations.c.id)
            .where(
                s.hook_invocations.c.agent_id == agent_id,
                s.hook_invocations.c.subscription_id == subscription_id,
            )
            .order_by(s.hook_invocations.c.created_at.desc(), s.hook_invocations.c.id.desc())
            .limit(MAX_INVOCATIONS_PER_HOOK)
        )
        self.connection.execute(
            delete(s.hook_invocations).where(
                s.hook_invocations.c.agent_id == agent_id,
                s.hook_invocations.c.subscription_id == subscription_id,
                ~s.hook_invocations.c.id.in_(keep),
            )
        )

    def hook_invocation_page(
        self,
        agent_id: str,
        after: str = "",
        limit: int = MAX_INVOCATION_PAGE,
        *,
        hook_id: str = "",
        run_id: str = "",
    ) -> list[Record]:
        self._hook_agent(agent_id)
        cursor = self._hook_after("hook_invocations", agent_id, after, limit)
        statement = select(s.hook_invocations).where(s.hook_invocations.c.agent_id == agent_id)
        if hook_id:
            statement = statement.where(s.hook_invocations.c.subscription_id == hook_id)
        if run_id:
            statement = statement.where(s.hook_invocations.c.run_id == run_id)
        if cursor is not None:
            stamp, identity = cursor
            statement = statement.where(
                or_(
                    s.hook_invocations.c.created_at > stamp,
                    and_(s.hook_invocations.c.created_at == stamp, s.hook_invocations.c.id > identity),
                )
            )
        return [
            cast(Record, dict(row))
            for row in self.connection.execute(
                statement.order_by(s.hook_invocations.c.created_at, s.hook_invocations.c.id).limit(limit)
            ).mappings()
        ]

    def hook_invocation_last(self, agent_id: str, hook_id: str) -> Record | None:
        row = (
            self.connection.execute(
                select(s.hook_invocations)
                .where(
                    s.hook_invocations.c.agent_id == agent_id,
                    s.hook_invocations.c.subscription_id == hook_id,
                )
                .order_by(s.hook_invocations.c.created_at.desc(), s.hook_invocations.c.id.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        return cast(Record, dict(row)) if row else None

    # ---------- task extension bindings ----------

    def task_binding_get(self, agent_id: str, task_key: str) -> list[Record]:
        self._hook_agent(agent_id)
        return [
            cast(Record, dict(row))
            for row in self.connection.execute(
                select(s.task_extension_bindings)
                .where(
                    s.task_extension_bindings.c.agent_id == agent_id,
                    s.task_extension_bindings.c.task_key == task_key,
                )
                .order_by(s.task_extension_bindings.c.kind)
            ).mappings()
        ]

    def task_binding_keys(self, agent_id: str) -> list[str]:
        self._hook_agent(agent_id)
        rows = self.connection.execute(
            select(s.task_extension_bindings.c.task_key)
            .where(s.task_extension_bindings.c.agent_id == agent_id)
            .group_by(s.task_extension_bindings.c.task_key)
            .order_by(func.min(s.task_extension_bindings.c.created_at))
            .limit(100)
        ).scalars()
        return [str(row) for row in rows]

    def task_binding_put(self, agent_id: str, task_key: str, snapshot: Record) -> Record:
        self._hook_agent(agent_id)
        existing = (
            self.connection.execute(
                select(s.task_extension_bindings).where(
                    s.task_extension_bindings.c.agent_id == agent_id,
                    s.task_extension_bindings.c.task_key == task_key,
                    s.task_extension_bindings.c.kind == snapshot["kind"],
                )
            )
            .mappings()
            .first()
        )
        if existing is None:
            return self._record(
                s.task_extension_bindings,
                {**snapshot, "task_key": task_key, "revision": 1},
                agent_id,
            )
        changed = self.connection.execute(
            update(s.task_extension_bindings)
            .where(
                s.task_extension_bindings.c.agent_id == agent_id,
                s.task_extension_bindings.c.id == existing["id"],
                s.task_extension_bindings.c.revision == existing["revision"],
            )
            .values(**snapshot, revision=cast(int, existing["revision"]) + 1)
        )
        if not changed.rowcount:
            raise BusinessError("revision_conflict", "Task binding changed; reload it", status=409)
        return cast(
            Record,
            {
                **dict(existing),
                **snapshot,
                "task_key": task_key,
                "revision": cast(int, existing["revision"]) + 1,
            },
        )

    def task_binding_delete(self, agent_id: str, task_key: str, kind: str) -> None:
        removed = self.connection.execute(
            delete(s.task_extension_bindings).where(
                s.task_extension_bindings.c.agent_id == agent_id,
                s.task_extension_bindings.c.task_key == task_key,
                s.task_extension_bindings.c.kind == kind,
            )
        )
        if not removed.rowcount:
            raise BusinessError("not_found", "That task binding does not exist", status=404)

    def run_task_binding_capture(self, agent_id: str, run_id: str, task_key: str, bindings_sha256: str) -> Record:
        run = self._one(s.runs, agent_id, run_id)
        if run["state"] != "queued":
            raise BusinessError("task_binding_unavailable", "The run already started", status=409)
        return self._record(
            s.run_task_bindings,
            {"run_id": run_id, "task_key": task_key, "bindings_sha256": bindings_sha256},
            agent_id,
        )

    def run_task_binding_get(self, agent_id: str, run_id: str) -> Record | None:
        row = (
            self.connection.execute(
                select(s.run_task_bindings).where(
                    s.run_task_bindings.c.agent_id == agent_id,
                    s.run_task_bindings.c.run_id == run_id,
                )
            )
            .mappings()
            .first()
        )
        return cast(Record, dict(row)) if row else None

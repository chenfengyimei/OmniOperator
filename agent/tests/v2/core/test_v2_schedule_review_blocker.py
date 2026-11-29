"""Scheduling blocker scope: auxiliary summary calls never hold the next occurrence back."""

from __future__ import annotations

import asyncio
import json

from omni_test_support.v2.scheduling import SchedulingService, interval, setup
from sqlalchemy import func, select, update

from omni.adapters.persistence import schema as s
from omni.adapters.timezones import PinnedTimezones
from omni.application.omniweave import OmniWeaveService
from omni.domain.contracts import BusinessError, ToolSpec
from omni.domain.omniweave import OWA_JOB_START, OWA_PLAN


async def enqueue(service, agent, clock, schedule_id, seconds=60):
    """Advance the clock, run one tick and return the run enqueued for one schedule."""
    clock.advance(seconds)
    await service.tick()
    rows = await service.occurrences(agent, schedule_id)
    assert rows and rows[-1]["run_id"], "the schedule did not enqueue a run"
    return rows[-1]["run_id"]


async def succeed(db, agent, run_id, text="scheduled output"):
    """Drive one queued run to succeeded through the real claim/transition/finish path."""
    await db.write(lambda u: u.claim_runs(8))
    await db.write(lambda u: u.transition(agent, run_id, "running"))
    await db.write(lambda u: u.finish(agent, run_id, text))


async def reserve(db, agent, run_id, purpose):
    return await db.write(lambda u: u.reserve_call(agent, run_id, 1, 10**9, "fixture", purpose=purpose))


async def call_state(db, call_id, state):
    await db.write(
        lambda u: u.connection.execute(update(s.model_calls).where(s.model_calls.c.id == call_id).values(state=state))
    )


async def blocker(db, agent, schedule_id):
    return await db.read(lambda u: u.schedule_blocker(agent, schedule_id))


def test_reserved_summary_call_does_not_block_the_next_occurrence(tmp_path):
    async def scenario():
        db, agent, clock, service = await setup(tmp_path)
        try:
            job = await service.save(agent, "nightly", True, interval())
            first = await enqueue(service, agent, clock, job["id"])
            await succeed(db, agent, first)
            await reserve(db, agent, first, "summary")

            assert await blocker(db, agent, job["id"]) is None
            # The next occurrence is admitted while the review-time reservation is still open.
            second = await enqueue(service, agent, clock, job["id"])
            await succeed(db, agent, second)
            assert await blocker(db, agent, job["id"]) is None
            assert len(await service.occurrences(agent, job["id"])) == 2
        finally:
            await db.close()

    asyncio.run(scenario())


def test_unknown_summary_call_does_not_block_after_a_crash(tmp_path):
    async def scenario():
        db, agent, clock, service = await setup(tmp_path)
        try:
            job = await service.save(agent, "nightly", True, interval())
            run = await enqueue(service, agent, clock, job["id"])
            await succeed(db, agent, run)
            call_id = await reserve(db, agent, run, "summary")
            await call_state(db, call_id, "unknown")

            assert await blocker(db, agent, job["id"]) is None
            await enqueue(service, agent, clock, job["id"])
        finally:
            await db.close()

    asyncio.run(scenario())


def test_reserved_turn_call_still_blocks_the_next_occurrence(tmp_path):
    async def scenario():
        db, agent, clock, service = await setup(tmp_path)
        try:
            job = await service.save(agent, "nightly", True, interval())
            run = await enqueue(service, agent, clock, job["id"])
            await succeed(db, agent, run)
            await reserve(db, agent, run, "turn")

            blocked = await blocker(db, agent, job["id"])
            assert blocked is not None and blocked["reason"] == "unknown"
            assert [item["kind"] for item in blocked["items"]] == ["model_calls"]

            clock.advance(60)
            assert await service.tick() == 0
            row = await service.get(agent, job["id"])
            assert row["progress"]["error_code"] == "previous_outcome_unknown"
        finally:
            await db.close()

    asyncio.run(scenario())


def test_unknown_turn_call_still_blocks_until_reviewed(tmp_path):
    async def scenario():
        db, agent, clock, service = await setup(tmp_path)
        try:
            job = await service.save(agent, "nightly", True, interval())
            run = await enqueue(service, agent, clock, job["id"])
            await succeed(db, agent, run)
            call_id = await reserve(db, agent, run, "turn")
            await call_state(db, call_id, "unknown")

            blocked = await blocker(db, agent, job["id"])
            assert blocked is not None and blocked["reason"] == "unknown"

            # An owner review of the exact occurrence clears the turn-call blocker.
            fingerprint = blocked["fingerprint"]
            await service.review(agent, job["id"], blocked["id"], fingerprint)
            assert await blocker(db, agent, job["id"]) is None
        finally:
            await db.close()

    asyncio.run(scenario())


def test_summary_reservation_never_hides_an_open_turn_call(tmp_path):
    async def scenario():
        db, agent, clock, service = await setup(tmp_path)
        try:
            job = await service.save(agent, "nightly", True, interval())
            run = await enqueue(service, agent, clock, job["id"])
            await succeed(db, agent, run)
            await reserve(db, agent, run, "summary")
            await reserve(db, agent, run, "turn")

            blocked = await blocker(db, agent, job["id"])
            assert blocked is not None and blocked["reason"] == "unknown"
            assert [item["kind"] for item in blocked["items"]] == ["model_calls"]
        finally:
            await db.close()

    asyncio.run(scenario())


def test_observe_mode_records_schedule_triggers_on_a_bound_thread(tmp_path):
    """OmniWeave observe records one trigger per enqueued occurrence, bound to the schedule thread."""

    async def scenario():
        db, agent, clock, _plain = await setup(tmp_path)
        try:
            omniweave = OmniWeaveService(
                mode="observe", database=db, notify=lambda: None, objects=None, cancel_run=None
            )

            async def cancel(a, r):
                await db.write(lambda u: u.cancel(a, r))

            service = SchedulingService(
                db,
                clock,
                PinnedTimezones(),
                lambda: None,
                cancel,
                redact=lambda t: t,
                omniweave=omniweave,
            )
            job = await service.save(agent, "nightly", True, interval())
            run_id = await enqueue(service, agent, clock, job["id"])
            [trigger] = await db.read(
                lambda u: (
                    u.connection.execute(
                        select(
                            s.owa_triggers.c.source,
                            s.owa_triggers.c.source_key,
                            s.owa_triggers.c.external_thread_key,
                        ).where(s.owa_triggers.c.source == "schedule")
                    )
                    .mappings()
                    .all()
                )
            )
            assert trigger["source_key"] == "schedule:" + job["id"]
            assert len(trigger["external_thread_key"]) == 64
            [thread] = await db.read(
                lambda u: (
                    u.connection.execute(
                        select(
                            s.owa_threads.c.main_session_id,
                            s.owa_threads.c.source_key,
                        ).where(s.owa_threads.c.external_thread_key == trigger["external_thread_key"])
                    )
                    .mappings()
                    .all()
                )
            )
            assert thread["source_key"] == "schedule:" + job["id"]
            [run_session] = await db.read(
                lambda u: u.connection.execute(select(s.runs.c.session_id).where(s.runs.c.id == run_id)).fetchall()
            )
            assert thread["main_session_id"] == run_session[0]

            # The same occurrence never re-enters: the next tick advances the cursor
            # and produces a new occurrence instead of replaying this one.
            await succeed(db, agent, run_id)
            second = await enqueue(service, agent, clock, job["id"])
            assert second != run_id
            [count] = await db.read(
                lambda u: u.connection.execute(select(func.count()).select_from(s.owa_triggers)).fetchall()
            )
            assert count == (2,), count
        finally:
            await db.close()

    asyncio.run(scenario())


def test_proactive_rule_records_schedule_triggers_independent_of_owa_mode(tmp_path):
    """A schedule rule records triggers with its own decision while the OWA mode stays off."""

    async def scenario():
        db, agent, clock, _plain = await setup(tmp_path)
        try:
            omniweave = OmniWeaveService(mode="off", database=db, notify=lambda: None, objects=None, cancel_run=None)

            async def cancel(a, r):
                await db.write(lambda u: u.cancel(a, r))

            service = SchedulingService(
                db,
                clock,
                PinnedTimezones(),
                lambda: None,
                cancel,
                redact=lambda t: t,
                omniweave=omniweave,
            )
            job = await service.save(agent, "nightly", True, interval())
            # Without a rule and the OWA mode off: the occurrence runs, nothing is observed.
            run_id = await enqueue(service, agent, clock, job["id"])
            assert await db.read(lambda u: u.connection.execute(select(s.owa_triggers.c.id).limit(1)).fetchall()) == []
            await succeed(db, agent, run_id)

            # An explicit observe rule records the admission on its own authority.
            rule = await omniweave.set_rule(agent, "schedule", "schedule:" + job["id"], "observe")
            second = await enqueue(service, agent, clock, job["id"])
            await succeed(db, agent, second)
            [trigger] = await db.read(
                lambda u: (
                    u.connection.execute(
                        select(
                            s.owa_triggers.c.decision,
                            s.owa_triggers.c.rule_id,
                            s.owa_triggers.c.source_key,
                        ).where(s.owa_triggers.c.rule_id.is_not(None))
                    )
                    .mappings()
                    .all()
                )
            )
            assert trigger["decision"] == "observe"
            assert trigger["rule_id"] == rule["rule_id"]
            assert trigger["source_key"] == "schedule:" + job["id"]
            assert second != run_id  # one execution entry per occurrence

            # The auto decision belongs to the explicitly authorized rule.
            await omniweave.set_rule(agent, "schedule", "schedule:" + job["id"], "auto")
            third = await enqueue(service, agent, clock, job["id"])
            await succeed(db, agent, third)
            [auto_row] = await db.read(
                lambda u: u.connection.execute(
                    select(s.owa_triggers.c.decision).where(
                        s.owa_triggers.c.rule_id == rule["rule_id"],
                        s.owa_triggers.c.decision == "auto",
                    )
                ).fetchall()
            )
            assert auto_row == ("auto",)
            assert third != second

            # The owner closes the source: occurrences keep running, nothing is observed.
            await omniweave.set_rule(agent, "schedule", "schedule:" + job["id"], "off")
            await enqueue(service, agent, clock, job["id"])
            assert await db.read(
                lambda u: u.connection.execute(
                    select(func.count()).select_from(s.owa_triggers).where(s.owa_triggers.c.rule_id.is_not(None))
                ).fetchall()
            ) == [(2,)]
        finally:
            await db.close()

    asyncio.run(scenario())


def test_auto_rule_takes_the_occurrence_run_over_as_the_owa_router_turn(tmp_path):
    """Spec §8 single dispatch entry: an explicit auto rule with OWA dispatch drives the
    occurrence's own Run as the OWA Router turn; observe rules keep the legacy route."""

    async def scenario():
        db, agent, clock, _plain = await setup(tmp_path)
        try:
            omniweave = OmniWeaveService(
                mode="dispatch",
                database=db,
                notify=lambda: None,
                objects=None,
                cancel_run=None,
                worker_tool_specs=(
                    ToolSpec("files_list", "list files", {"type": "object"}),
                    ToolSpec("files_read", "read files", {"type": "object"}),
                    ToolSpec("files_search", "search files", {"type": "object"}),
                    ToolSpec("files_write", "write files", {"type": "object"}, writes=True),
                    ToolSpec("files_patch", "patch files", {"type": "object"}, writes=True),
                ),
            )

            async def cancel(a, r):
                await db.write(lambda u: u.cancel(a, r))

            service = SchedulingService(
                db,
                clock,
                PinnedTimezones(),
                lambda: None,
                cancel,
                redact=lambda t: t,
                omniweave=omniweave,
            )
            await db.write(
                lambda u: u.configuration_put(
                    agent,
                    (model := u.configuration_get(agent, u.settings(agent)["value"]["model_profile_id"]))["id"],
                    model["name"],
                    True,
                    {**model["value"], "model": "fixture"},
                    model["revision"],
                )
            )
            job = await service.save(agent, "nightly", True, interval())

            # Without a rule the dispatch-mode fallback records the occurrence and the
            # legacy route keeps driving the run: a ticket without an execution row.
            plain = await enqueue(service, agent, clock, job["id"])
            await succeed(db, agent, plain)
            [(plain_ticket,)] = await db.read(
                lambda u: u.connection.execute(
                    select(s.owa_tickets.c.id).where(s.owa_tickets.c.run_id == plain)
                ).fetchall()
            )
            [(plain_executions,)] = await db.read(
                lambda u: u.connection.execute(
                    select(func.count())
                    .select_from(s.owa_executions)
                    .where(s.owa_executions.c.ticket_id == plain_ticket)
                ).fetchall()
            )
            assert plain_executions == 0

            # An observe rule records the trigger but keeps the legacy route in charge.
            await omniweave.set_rule(agent, "schedule", "schedule:" + job["id"], "observe")
            observed = await enqueue(service, agent, clock, job["id"])
            await succeed(db, agent, observed)
            [(observed_ticket,)] = await db.read(
                lambda u: u.connection.execute(
                    select(s.owa_tickets.c.id).where(s.owa_tickets.c.run_id == observed)
                ).fetchall()
            )
            [(observed_executions,)] = await db.read(
                lambda u: u.connection.execute(
                    select(func.count())
                    .select_from(s.owa_executions)
                    .where(s.owa_executions.c.ticket_id == observed_ticket)
                ).fetchall()
            )
            assert observed_executions == 0, "an observe rule must not hand the run to the Router"

            # The auto rule takes the very same occurrence Run over inside the enqueue
            # transaction: one run, one dispatch entry, the OWA Router face and mandate.
            await omniweave.set_rule(agent, "schedule", "schedule:" + job["id"], "auto")
            taken = await enqueue(service, agent, clock, job["id"])
            [(taken_ticket,)] = await db.read(
                lambda u: u.connection.execute(
                    select(s.owa_tickets.c.id).where(s.owa_tickets.c.run_id == taken)
                ).fetchall()
            )
            [(taken_executions,)] = await db.read(
                lambda u: u.connection.execute(
                    select(func.count())
                    .select_from(s.owa_executions)
                    .where(s.owa_executions.c.ticket_id == taken_ticket)
                ).fetchall()
            )
            assert taken_executions == 1
            router = await db.read(lambda u: u.omniweave_router(agent, taken))
            assert router is not None and str(router["ticket_id"]) == taken_ticket
            assert router["cancelled_at"] is None
            [(mandates,)] = await db.read(
                lambda u: u.connection.execute(
                    select(func.count())
                    .select_from(s.owa_mandates)
                    .where(s.owa_mandates.c.run_id == taken, s.owa_mandates.c.profile == "router")
                ).fetchall()
            )
            assert mandates == 1
            [(trigger_decision,)] = await db.read(
                lambda u: u.connection.execute(
                    select(s.owa_triggers.c.decision).where(s.owa_triggers.c.ticket_id == taken_ticket)
                ).fetchall()
            )
            assert trigger_decision == "auto"

            # The occurrence keeps exactly one Run; the legacy entry did not double-dispatch.
            [(occurrence_runs,)] = await db.read(
                lambda u: u.connection.execute(
                    select(func.count()).select_from(s.runs).where(s.runs.c.id == taken)
                ).fetchall()
            )
            assert occurrence_runs == 1

            # Bring the taken-over Router turn to its running state; planning reads it.
            await db.write(lambda u: u.claim_runs(8))
            await db.write(lambda u: u.transition(agent, taken, "running"))

            # The external auto source stays read-only: the captured root Mandate holds no
            # write tool and no managed-job grant, even though the plan vocabulary offers
            # them to owner-initiated sessions.
            [(mandate_tools,)] = await db.read(
                lambda u: u.connection.execute(
                    select(s.owa_mandates.c.tools).where(s.owa_mandates.c.run_id == taken)
                ).fetchall()
            )
            assert "files_write" not in mandate_tools and "files_patch" not in mandate_tools
            assert "owa_body_execute" not in mandate_tools and OWA_JOB_START.name not in mandate_tools
            assert "files_read" in mandate_tools

            # A Worker plan declaring a write tool is rejected against the read-only grant;
            # a read-only plan admits through the real admission path and its Worker Mandate
            # carries no write tool either.
            from omni_test_support.v2.context import Observer

            from omni.adapters.token_counter import ConservativeTokenCounter
            from omni.application.context import ContextService
            from omni.application.model_calls import ModelCalls
            from omni.domain.contracts import ModelReply

            class Source:
                async def complete(self, messages, tools, settings):
                    return ModelReply("scheduled router ready", cost_micro=7)

            settings = await db.read(lambda u: u.run_settings(agent, taken))
            calls = ModelCalls(db, Source(), Observer(), ConservativeTokenCounter())
            contexts = ContextService(db, calls)
            prepared = await contexts.prepare(agent, taken, settings, (OWA_PLAN,))
            await calls.invoke(agent, taken, prepared["request"], (OWA_PLAN,), settings, baseline_tools=(OWA_PLAN,))

            write_plan = {"tasks": [{"key": "writer", "goal": "write", "profile": "coding", "tools": ["files_write"]}]}
            readonly_plan = {"tasks": [{"key": "reader", "goal": "read only", "profile": "research"}]}
            catalog = omniweave.worker_catalog()
            for arguments, expected in ((write_plan, "owa_worker_tool_not_authorized"), (readonly_plan, None)):
                try:
                    await db.write(lambda u, arguments=arguments: u.omniweave_plan(agent, taken, arguments, catalog))
                    assert expected is None
                except BusinessError as error:
                    assert error.code == expected, error.code
            [(worker_run,)] = await db.read(
                lambda u: u.connection.execute(select(s.owa_task_attempts.c.run_id).limit(1)).fetchall()
            )
            [(worker_tools,)] = await db.read(
                lambda u: u.connection.execute(
                    select(s.owa_mandates.c.tools).where(s.owa_mandates.c.run_id == worker_run)
                ).fetchall()
            )
            assert "files_write" not in worker_tools and "files_patch" not in worker_tools
            # The taken-over Router turn is already running from the planning phase above.
            await db.write(lambda u: u.finish(agent, taken, "scheduled takeover output"))

            # The next occurrence follows the same explicit rule on its own admission.
            following = await enqueue(service, agent, clock, job["id"])
            assert following != taken
            [(following_tickets,)] = await db.read(
                lambda u: u.connection.execute(
                    select(func.count())
                    .select_from(s.owa_executions)
                    .join(s.owa_tickets, s.owa_tickets.c.id == s.owa_executions.c.ticket_id)
                    .where(s.owa_tickets.c.run_id == following)
                ).fetchall()
            )
            assert following_tickets == 1
        finally:
            await db.close()

    asyncio.run(scenario())


def test_following_observe_occurrence_continues_the_live_ticket(tmp_path):
    """T05 multi-Trigger continuation: a later observe occurrence on the same Thread
    advances the live Ticket instead of opening another one, and the Worker scope
    receives one supplementary-context mailbox turn citing the trigger."""

    async def scenario():
        db, agent, clock, _plain = await setup(tmp_path)
        try:
            omniweave = OmniWeaveService(
                mode="dispatch",
                database=db,
                notify=lambda: None,
                objects=None,
                cancel_run=None,
                worker_tool_specs=(ToolSpec("files_read", "read files", {"type": "object"}),),
            )

            async def cancel(a, r):
                await db.write(lambda u: u.cancel(a, r))

            service = SchedulingService(
                db,
                clock,
                PinnedTimezones(),
                lambda: None,
                cancel,
                redact=lambda t: t,
                omniweave=omniweave,
            )
            await db.write(
                lambda u: u.configuration_put(
                    agent,
                    (model_row := u.configuration_get(agent, u.settings(agent)["value"]["model_profile_id"]))["id"],
                    model_row["name"],
                    True,
                    {**model_row["value"], "model": "fixture"},
                    model_row["revision"],
                )
            )
            job = await service.save(agent, "nightly", True, interval())

            # The first occurrence is taken over by the auto rule and plans for real.
            await omniweave.set_rule(agent, "schedule", "schedule:" + job["id"], "auto")
            taken = await enqueue(service, agent, clock, job["id"])
            await db.write(lambda u: u.claim_runs(8))
            await db.write(lambda u: u.transition(agent, taken, "running"))
            from omni_test_support.v2.context import Observer

            from omni.adapters.token_counter import ConservativeTokenCounter
            from omni.application.context import ContextService
            from omni.application.model_calls import ModelCalls
            from omni.domain.contracts import ModelReply
            from omni.domain.omniweave import OWA_PLAN

            class Source:
                async def complete(self, messages, tools, settings):
                    return ModelReply("scheduled router ready", cost_micro=7)

            settings = await db.read(lambda u: u.run_settings(agent, taken))
            calls = ModelCalls(db, Source(), Observer(), ConservativeTokenCounter())
            contexts = ContextService(db, calls)
            prepared = await contexts.prepare(agent, taken, settings, (OWA_PLAN,))
            await calls.invoke(agent, taken, prepared["request"], (OWA_PLAN,), settings, baseline_tools=(OWA_PLAN,))
            catalog = omniweave.worker_readonly_catalog()
            await db.write(
                lambda u: u.omniweave_plan(
                    agent,
                    taken,
                    {"tasks": [{"key": "reader", "goal": "read the schedule", "profile": "research"}]},
                    catalog,
                )
            )
            [(root_ticket,)] = await db.read(
                lambda u: u.connection.execute(
                    select(s.owa_tickets.c.id).where(s.owa_tickets.c.run_id == taken)
                ).fetchall()
            )
            [(worker_run,)] = await db.read(
                lambda u: u.connection.execute(
                    select(s.owa_task_attempts.c.run_id).where(s.owa_task_attempts.c.attempt_no == 1)
                ).fetchall()
            )
            # Finish the Worker attempt and the Router turn so the family is idle.
            await db.write(lambda u: u.claim_delegated_runs(4, include_owa=True, include_legacy=False))
            await db.write(lambda u: u.transition(agent, worker_run, "running"))
            await db.write(lambda u: u.finish(agent, worker_run, "read-only worker output"))
            await db.write(lambda u: u.finish(agent, taken, "scheduled takeover output"))

            # The follow-up occurrence runs under the observe decision: it keeps its own
            # schema-conformant Ticket/Trigger pair (the frozen binding contract ties a
            # Trigger to its own admission run) while the live first Ticket receives the
            # supplementary context delivery into the Worker scope.
            await omniweave.set_rule(agent, "schedule", "schedule:" + job["id"], "observe")
            following = await enqueue(service, agent, clock, job["id"])
            await db.write(lambda u: u.claim_runs(8))
            await db.write(lambda u: u.transition(agent, following, "running"))
            await db.write(lambda u: u.finish(agent, following, "legacy route output"))

            [(ticket_count,)] = await db.read(
                lambda u: u.connection.execute(select(func.count()).select_from(s.owa_tickets)).fetchall()
            )
            assert ticket_count == 2
            [(first_ticket,), (second_ticket,)] = await db.read(
                lambda u: u.connection.execute(
                    select(s.owa_triggers.c.ticket_id).order_by(s.owa_triggers.c.created_at)
                ).fetchall()
            )
            assert first_ticket == root_ticket and second_ticket != first_ticket
            [(attempts,)] = await db.read(
                lambda u: u.connection.execute(select(func.count()).select_from(s.owa_task_attempts)).fetchall()
            )
            assert attempts == 2
            [(continuation_run,)] = await db.read(
                lambda u: u.connection.execute(
                    select(s.owa_task_attempts.c.run_id).where(s.owa_task_attempts.c.attempt_no == 2)
                ).fetchall()
            )
            [(continuation_text,)] = await db.read(
                lambda u: u.connection.execute(
                    select(s.messages.c.content).where(
                        s.messages.c.run_id == continuation_run, s.messages.c.role == "user"
                    )
                ).fetchall()
            )
            payload = json.loads(str(continuation_text).split("\n", 1)[1])
            assert payload["events"][0]["type"] == "trigger.context"
            assert payload["events"][0]["source"] == "schedule"
            assert payload["events"][0]["source_key"] == "schedule:" + job["id"]
            [(state,)] = await db.read(
                lambda u: u.connection.execute(select(s.runs.c.state).where(s.runs.c.id == continuation_run)).fetchall()
            )
            assert state == "queued"
        finally:
            await db.close()

    asyncio.run(scenario())

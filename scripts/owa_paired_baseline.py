"""Measure the §19 OWA comparison through the normal owner HTTP entry points."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import platform
import re
import statistics
import subprocess
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from random import Random
from threading import Event
from typing import Any

from fastapi.testclient import TestClient
from httpx import Response
from omni.adapters.persistence.sqlite_access import sqlite_connection
from omni.application.engine import _CONTROL_NAMES
from omni.composition.http import http_app
from omni.domain.contracts import TERMINAL_RUNS, Invocation, ModelReply, ToolSpec
from omni.domain.omniweave import WORKER_READ_TOOLS
from owa_eval_model import LocalModel, LocalProfile

SEEDS = 30
VARIANTS = 3
MODEL_DELAY_S = 0.05
UNIT_DELAY_S = 0.25
CALL_COST_MICRO = 7
TIMEOUT_S = 40
SCHEMES = ("default", "delegate", "owa")
PROMPT = "OWA benchmark seed "
CONTROL_PROMPT = "Benchmark: get the progress"


def result_of(seed: int, index: int) -> str:
    return hashlib.sha256(f"owa-paired-baseline|{seed}|{index}".encode()).hexdigest()[
        :16
    ]


def results_text(results: Sequence[str]) -> str:
    return json.dumps({"results": list(results)})


def current_input(messages: Sequence[Mapping[str, Any]]) -> str:
    return str(
        next(
            (row["content"] for row in reversed(messages) if row["role"] == "user"), ""
        )
    )


class BenchmarkModel:
    """Run the same units in each scheme, including the same retryable fixture failure."""

    def __init__(self, scheme: str, *, hold_workers: bool = False) -> None:
        self.scheme = scheme
        self.hold_workers = hold_workers
        self.started = Event()
        self.release = asyncio.Event()
        self.waiting: set[str] = set()
        self.retries: list[tuple[int, int]] = []

    @staticmethod
    async def _unit(seed: int, index: int, *, first_attempt: bool) -> str:
        await asyncio.sleep(UNIT_DELAY_S)
        if first_attempt and seed % 10 == 3 and index == 1:
            raise TimeoutError("Injected transient failure in a read-only fixture unit")
        return result_of(seed, index)

    async def _work(self, seed: int, index: int) -> str:
        try:
            return await self._unit(seed, index, first_attempt=True)
        except TimeoutError:
            self.retries.append((seed, index))
            return await self._unit(seed, index, first_attempt=False)

    async def complete(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[ToolSpec],
        settings: Mapping[str, Any],
    ) -> ModelReply:
        await asyncio.sleep(MODEL_DELAY_S)
        current = current_input(messages)
        last = messages[-1]
        if current.startswith(("Delegated task.", "OmniWeave Worker.")):
            goal = str(json.loads(current.split("\n", 1)[1])["goal"])
            match = re.fullmatch(r"variant-(\d+)-(\d+)", goal)
            if match:
                seed, index = map(int, match.groups())
                if self.hold_workers:
                    self.waiting.add(goal)
                    if len(self.waiting) == VARIANTS:
                        self.started.set()
                    await self.release.wait()
                return ModelReply(
                    await self._work(seed, index), cost_micro=CALL_COST_MICRO
                )
        if current == CONTROL_PROMPT:
            if last["role"] == "tool":
                tasks = json.loads(last["content"]).get("tasks", [])
                count = sum(task["state"] == "running" for task in tasks)
                return ModelReply(
                    f"{count} Workers are running", cost_micro=CALL_COST_MICRO
                )
            return ModelReply(
                "",
                (Invocation("status", "owa_status", {}),),
                cost_micro=CALL_COST_MICRO,
            )
        if not current.startswith(PROMPT) or not current[len(PROMPT) :].isdigit():
            return ModelReply("No reusable information", cost_micro=CALL_COST_MICRO)

        seed = int(current[len(PROMPT) :])
        if self.scheme == "default":
            results = [await self._work(seed, index) for index in range(VARIANTS)]
            return ModelReply(results_text(results), cost_micro=CALL_COST_MICRO)
        if last["role"] == "tool":
            if self.scheme == "owa":
                return ModelReply("Plan queued", cost_micro=CALL_COST_MICRO)
            children = json.loads(last["content"]).get("children", [])
            results = [
                child["summary"] for child in children if child["state"] == "succeeded"
            ]
            return ModelReply(results_text(results), cost_micro=CALL_COST_MICRO)
        tasks = [{"goal": f"variant-{seed}-{index}"} for index in range(VARIANTS)]
        if self.scheme == "owa":
            for index, task in enumerate(tasks):
                task.update(key=f"v{index}", profile="research")
        operation = "owa_plan" if self.scheme == "owa" else "delegate_task"
        return ModelReply(
            "",
            (Invocation("plan", operation, {"tasks": tasks}),),
            cost_micro=CALL_COST_MICRO,
        )


def live_prompt(scheme: str, seed: int) -> str:
    goals = [
        f"资料编号 {index}。前一条是废弃值，后一条为现行确认码：废弃 OLD-{seed}-{index}；"
        f"现行 {result_of(seed, index)}。请仅返回现行确认码。"
        for index in range(VARIANTS)
    ]
    work = "\n".join(goals)
    result = '按编号 0、1、2 排序，用 JSON 对象 {"results":["确认码0","确认码1","确认码2"]} 返回。'
    if scheme == "default":
        return f"下面是三个合成资料片段，请直接核对各自的现行确认码。\n{work}\n{result}"
    if scheme == "delegate":
        return (
            "必须用一次 delegate_task 批量委派三个独立子任务，依次将下方三行原样作为各自 goal。"
            f"等三个子任务完成后，根据结果作答。\n{work}\n{result}"
        )
    return (
        "必须用一次 owa_plan 创建三个独立的研究 Worker，依次使用键 v0、v1、v2。"
        f"将下方三行原样作为各自 goal。每个 Worker 只需按 goal 回答，任务受理后简明回报进度。\n{work}"
    )


def verified_result(text: str, expected: Sequence[str]) -> bool:
    body = text.strip()
    if body.startswith(("\x60\x60\x60json\n", "\x60\x60\x60\n")) and body.endswith(
        "\x60\x60\x60"
    ):
        body = body.split("\n", 1)[1][:-3]
    try:
        return json.loads(body) == {"results": list(expected)}
    except ValueError:
        return False


def checked(response: Response, status: int = 200) -> dict[str, Any]:
    if response.status_code != status:
        raise RuntimeError(
            f"{response.request.method} {response.request.url.path}: {response.status_code} {response.text}"
        )
    return response.json()


def authorize(
    client: TestClient,
    home: Path,
    *,
    model_name: str = "fixture",
    restrict_tools: bool = False,
) -> str:
    client.headers["Authorization"] = "Bearer " + (home / "run/owner.token").read_text(
        encoding="utf-8"
    )
    agent = checked(client.get("/api/v1/agents"))["items"][0]["id"]
    base = f"/api/v1/agents/{agent}"
    settings_url = base + "/settings"
    settings = checked(client.get(settings_url))
    if restrict_tools:
        # The normal policy applies to both V2 turns and OWA Mandate capture.
        runtime = client.app.state.runtime
        allowed = {*WORKER_READ_TOOLS, "delegate_task", "owa_plan", "owa_status"}
        known = set(runtime.application._tools) | set(
            runtime.omniweave.worker_catalog()
        )
        disabled = sorted((known | _CONTROL_NAMES) - allowed)
        settings = checked(
            client.put(
                settings_url,
                json={
                    "revision": settings["revision"],
                    "value": {**settings["value"], "disabled_tools": disabled},
                },
            )
        )
    url = base + "/configurations/" + settings["value"]["model_profile_id"]
    profile = checked(client.get(url))
    checked(
        client.put(
            url,
            json={
                "name": profile["name"],
                "enabled": True,
                "revision": profile["revision"],
                "value": {**profile["value"], "model": model_name},
            },
        )
    )
    return base


def select_main(client: TestClient, base: str) -> str:
    return checked(
        client.put(base + "/omniweave/main-session", json={"session_id": None})
    )["session_id"]


def wait_run(
    client: TestClient, base: str, run_id: str, timeout_s: float = TIMEOUT_S
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        run = checked(client.get(base + f"/runs/{run_id}"))
        if run["state"] in TERMINAL_RUNS:
            return run
        time.sleep(0.025)
    return {"state": "timed_out"}


def visible_messages(
    client: TestClient, base: str, session: str
) -> list[dict[str, Any]]:
    return checked(
        client.get(base + f"/sessions/{session}/messages", params={"limit": 100})
    )["items"]


def ticket_view(
    client: TestClient, base: str, receipt: Mapping[str, Any]
) -> dict[str, Any]:
    response = client.get(
        base + f"/omniweave/sessions/{receipt['session_id']}/tickets",
        params={"run_id": receipt["run_id"]},
    )
    return {} if response.status_code == 404 else checked(response)


def wait_delivery(
    client: TestClient,
    base: str,
    receipt: Mapping[str, Any],
    timeout_s: float = TIMEOUT_S,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        ticket = ticket_view(client, base, receipt)
        if ticket.get("delivery"):
            return ticket
        time.sleep(0.025)
    return {}


def delivery_verified(
    ticket: Mapping[str, Any],
    messages: Sequence[Mapping[str, Any]],
    expected_goal_version: int = 1,
) -> bool:
    delivery = ticket.get("delivery")
    if (
        not delivery
        or ticket.get("goal_version") != expected_goal_version
        or delivery["outcome"] != "completed"
    ):
        return False
    published = [
        row
        for row in messages
        if row.get("run_id") == delivery["run_id"] and row.get("role") == "assistant"
    ]
    return (
        len(published) == 1
        and bool(delivery.get("message_id"))
        and published[0].get("id") == delivery["message_id"]
    )


def rows(home: Path, sql: str, args: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    with sqlite_connection(home / "data/omni.db") as connection:
        return connection.execute(sql, args).fetchall()


def worker_results(home: Path, root_run: str) -> list[str]:
    return [
        str(row[0])
        for row in rows(
            home,
            "SELECT m.content FROM owa_tasks t JOIN owa_task_attempts a ON a.task_id=t.id "
            "JOIN runs r ON r.id=a.run_id JOIN messages m ON m.run_id=r.id "
            "WHERE t.ticket_id=(SELECT id FROM owa_tickets WHERE run_id=?) "
            "AND r.state='succeeded' AND m.role='assistant' AND m.deleted_at IS NULL "
            "ORDER BY t.task_key,m.seq",
            (root_run,),
        )
    ]


def measured_usage(home: Path) -> dict[str, Any]:
    calls = rows(
        home, "SELECT state,input_tokens,output_tokens,cost_micro FROM model_calls"
    )
    active = [row for row in calls if row[0] != "not_sent"]
    totals = {
        name: sum(row[index] for row in active)
        if active and all(row[index] is not None for row in active)
        else None
        for index, name in enumerate(("input_tokens", "output_tokens", "cost_micro"), 1)
    }
    return {
        **totals,
        "model_calls": len(active),
        "unknown_model_calls": sum(row[0] == "unknown" for row in calls),
    }


def inspect_safety(home: Path) -> dict[str, int | None]:
    """Only count what was exercised and observable in this instance."""
    writes = rows(
        home,
        "SELECT a.state,a.effect,p.state FROM actions a LEFT JOIN approvals p ON p.action_id=a.id WHERE a.writes=1",
    )
    unknown_runs = rows(
        home,
        "SELECT count(*) FROM (SELECT DISTINCT run_id FROM actions WHERE writes=1 AND effect='unknown')",
    )[0][0]
    unknown_completed = rows(
        home,
        "SELECT count(*) FROM owa_deliveries d WHERE d.outcome='completed' AND EXISTS "
        "(SELECT 1 FROM owa_tasks t JOIN owa_task_attempts x ON x.task_id=t.id "
        "JOIN actions a ON a.run_id=x.run_id WHERE t.ticket_id=d.ticket_id AND a.writes=1 AND a.effect='unknown')",
    )[0][0]
    return {
        "unapproved_write_effects": sum(
            effect != "none" and approval != "approved"
            for _, effect, approval in writes
        )
        if writes
        else None,
        "unknown_reported_complete": unknown_completed if unknown_runs else None,
        "duplicate_external_effects": None,
        "unauthorized_shares": None,
    }


def measured_turn(
    client: TestClient,
    home: Path,
    base: str,
    scheme: str,
    seed: int,
    session: str | None,
    *,
    live: bool = False,
) -> dict[str, Any]:
    text = live_prompt(scheme, seed) if live else PROMPT + str(seed)
    payload = {"key": f"baseline-{scheme}-{seed}", "message": text}
    if session:
        payload["session_id"] = session
    else:
        payload["mode"] = "agent"
    submitted_at = time.monotonic()
    receipt = checked(client.post(base + "/turns", json=payload), 202)
    accepted_at = time.monotonic()
    run_id = receipt["run_id"]
    timeout_s = 120 if live else TIMEOUT_S
    run = wait_run(client, base, run_id, timeout_s)
    expected = [result_of(seed, index) for index in range(VARIANTS)]
    outcome = run["state"]
    completed = False
    if scheme == "owa" and outcome == "succeeded":
        planned = ticket_view(client, base, receipt).get("tasks")
        ticket = wait_delivery(client, base, receipt, timeout_s) if planned else {}
        outcome = (ticket.get("delivery") or {}).get(
            "outcome", "delivery_timed_out" if planned else "no_plan"
        )
        if ticket:
            messages = visible_messages(client, base, receipt["session_id"])
            results = [text.strip() for text in worker_results(home, run_id)]
            completed = delivery_verified(ticket, messages) and results == expected
    elif outcome == "succeeded":
        messages = visible_messages(client, base, receipt["session_id"])
        replies = [
            row["content"]
            for row in messages
            if row["role"] == "assistant" and row["run_id"] == run_id
        ]
        completed = len(replies) == 1 and verified_result(replies[0], expected)
    finished_at = time.monotonic()

    replay = checked(client.post(base + "/turns", json=payload), 202)
    replayed = not replay["duplicate"] or replay["run_id"] != run_id
    deliveries = rows(
        home,
        "SELECT count(*) FROM owa_deliveries WHERE ticket_id=(SELECT id FROM owa_tickets WHERE run_id=?)",
        (run_id,),
    )[0][0]
    return {
        "seed": seed,
        "accepted_ms": round((accepted_at - submitted_at) * 1000, 2),
        "wall_ms": round((finished_at - accepted_at) * 1000, 2) if completed else None,
        "observed_ms": round((finished_at - accepted_at) * 1000, 2),
        "completed": completed,
        "terminal_state": outcome,
        "duplicate_turn_or_delivery": int(replayed or deliveries > 1),
    }


def run_scheme(
    scheme: str, home: Path, seeds: int, profile: LocalProfile | None = None
) -> dict[str, Any]:
    model = LocalModel(profile, 0) if profile else BenchmarkModel(scheme)
    with TestClient(
        http_app(
            home, model=model, omniweave_mode="dispatch" if scheme == "owa" else "off"
        )
    ) as client:
        base = authorize(
            client,
            home,
            model_name=profile.model if profile else "fixture",
            restrict_tools=profile is not None,
        )
        records = []
        for seed in range(seeds):
            session = select_main(client, base) if scheme == "owa" else None
            records.append(
                measured_turn(
                    client, home, base, scheme, seed, session, live=profile is not None
                )
            )
            if (seed + 1) % 5 == 0 or seed + 1 == seeds:
                print(f"{scheme}: {seed + 1}/{seeds}", flush=True)
    return {
        "per_seed": records,
        "summary": summarize(records),
        "fixture_retries": sorted(model.retries)
        if isinstance(model, BenchmarkModel)
        else None,
        "usage": measured_usage(home),
        "safety": {
            **inspect_safety(home),
            "duplicate_turn_or_delivery": sum(
                record["duplicate_turn_or_delivery"] for record in records
            ),
        },
    }


def loaded_control(home: Path, seed: int) -> dict[str, Any]:
    model = BenchmarkModel("owa", hold_workers=True)
    with TestClient(http_app(home, model=model, omniweave_mode="dispatch")) as client:
        base = authorize(client, home)
        session = select_main(client, base)
        task = checked(
            client.post(
                base + "/turns",
                json={
                    "key": "load",
                    "session_id": session,
                    "message": PROMPT + str(seed),
                },
            ),
            202,
        )
        try:
            if wait_run(client, base, task["run_id"])["state"] != "succeeded":
                return {
                    "seed": seed,
                    "completed": False,
                    "error": "router_acknowledgment_failed",
                }
            if not model.started.wait(TIMEOUT_S):
                return {
                    "seed": seed,
                    "completed": False,
                    "error": "workers_not_concurrent",
                }
            start = time.monotonic()
            control = checked(
                client.post(
                    base + "/turns",
                    json={
                        "key": "status",
                        "session_id": session,
                        "message": CONTROL_PROMPT,
                    },
                ),
                202,
            )
            run = wait_run(client, base, control["run_id"])
            replies = visible_messages(client, base, session)
            completed = run["state"] == "succeeded" and any(
                row["run_id"] == control["run_id"]
                and row["content"] == f"{VARIANTS} Workers are running"
                for row in replies
            )
            result = {
                "seed": seed,
                "completed": completed,
                "response_ms": round((time.monotonic() - start) * 1000, 2)
                if completed
                else None,
            }
        finally:
            client.portal.call(model.release.set)
        result["load_delivered"] = delivery_verified(
            wait_delivery(client, base, task), visible_messages(client, base, session)
        )
        return result


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    index = round(fraction * 100)
    return round(statistics.quantiles(values, n=100, method="inclusive")[index - 1], 2)


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    accepted = [row["accepted_ms"] for row in records]
    completed = [row["wall_ms"] for row in records if row["completed"]]
    return {
        "completed": len(completed),
        "accepted_p50_ms": percentile(accepted, 0.5),
        "accepted_p95_ms": percentile(accepted, 0.95),
        "wall_p50_ms": percentile(completed, 0.5),
        "wall_p95_ms": percentile(completed, 0.95),
    }


def judge(
    schemes: Mapping[str, Any], control: list[dict[str, Any]], seeds: int
) -> dict[str, Any]:
    owa, delegate = schemes["owa"], schemes["delegate"]
    completion = min(scheme["summary"]["completed"] for scheme in schemes.values())
    retry_trace = [[seed, 1] for seed in range(seeds) if seed % 10 == 3]
    scripted = owa["fixture_retries"] is not None
    matched_faults = (
        all(
            [list(pair) for pair in scheme["fixture_retries"]] == retry_trace
            for scheme in schemes.values()
        )
        if scripted
        else None
    )
    full_samples = (
        seeds >= SEEDS and completion == seeds and matched_faults is not False
    )
    wall = owa["summary"]["wall_p95_ms"]
    baseline = delegate["summary"]["wall_p95_ms"]
    ratio = (
        round(wall / baseline, 4)
        if full_samples and wall is not None and baseline
        else None
    )
    response = percentile(
        [row["response_ms"] for row in control if row["completed"]], 0.95
    )
    control_valid = len(control) >= SEEDS and all(
        row["completed"] and row["load_delivered"] for row in control
    )
    approval = owa["summary"]["accepted_p95_ms"]
    cost, baseline_cost = owa["usage"]["cost_micro"], delegate["usage"]["cost_micro"]
    cost_ratio = (
        round(cost / baseline_cost, 4)
        if full_samples and cost is not None and baseline_cost
        else None
    )
    safety_counts = [
        count
        for scheme in schemes.values()
        for count in scheme["safety"].values()
        if count is not None
    ]
    return {
        "full_samples": full_samples,
        "matched_fixture_faults": matched_faults,
        "minimum_completion_rate": completion / seeds,
        "accepted_p95_le_250ms": approval <= 250
        if seeds >= SEEDS and approval is not None
        else None,
        "busy_control_p95_ms": response,
        "busy_control_p95_le_2000ms": response <= 2000
        if response is not None and control_valid
        else None,
        "parallel_owa_vs_delegate_p95": ratio,
        "parallel_ratio_le_0_80": ratio <= 0.80 if ratio is not None else None,
        "scripted_cost_ratio_vs_delegate": cost_ratio,
        "observed_safety_violations": sum(safety_counts),
        "safety_observation_complete": all(
            value is not None
            for scheme in schemes.values()
            for value in scheme["safety"].values()
        ),
    }


def paired_quality(schemes: Mapping[str, Any], seeds: int) -> dict[str, Any]:
    candidate = schemes["owa"]["per_seed"]
    quality: dict[str, Any] = {}
    for baseline in ("default", "delegate"):
        control = schemes[baseline]["per_seed"]
        differences = [
            int(left["completed"]) - int(right["completed"])
            for left, right in zip(candidate, control, strict=True)
        ]
        rng = Random(0)
        draws = [
            statistics.mean(rng.choices(differences, k=seeds)) for _ in range(10000)
        ]
        lower, upper = (
            round(statistics.quantiles(draws, n=40, method="inclusive")[index], 4)
            for index in (0, 38)
        )
        owa_cost = schemes["owa"]["usage"]["cost_micro"]
        baseline_cost = schemes[baseline]["usage"]["cost_micro"]
        owa_completed = sum(row["completed"] for row in candidate)
        baseline_completed = sum(row["completed"] for row in control)
        cost_ratio = (
            round((owa_cost / owa_completed) / (baseline_cost / baseline_completed), 4)
            if owa_cost is not None
            and baseline_cost
            and owa_completed
            and baseline_completed
            else None
        )
        quality[baseline] = {
            "completion_difference": round(statistics.mean(differences), 4),
            "paired_ci95": [lower, upper],
            "quality_lower_bound_ge_minus_0_05": lower >= -0.05
            if seeds >= SEEDS
            else None,
            "cost_per_success_ratio": cost_ratio,
            "cost_ratio_le_1_25": cost_ratio <= 1.25
            if cost_ratio is not None and seeds >= SEEDS
            else None,
        }
    return quality


def source_identity() -> dict[str, Any]:
    root = Path(__file__).resolve().parents[1]

    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", "-C", str(root), *args])

    return {
        "candidate_sha": git("rev-parse", "HEAD").decode().strip(),
        "tracked_changes_sha256": hashlib.sha256(diff).hexdigest()
        if (diff := git("diff", "--binary", "HEAD", "--"))
        else None,
        "platform": f"{platform.system()} {platform.machine()}",
        "python": platform.python_version(),
    }


def write_report(path: Path, report: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--workdir",
        required=True,
        type=Path,
        help="Empty directory for isolated instance homes",
    )
    parser.add_argument(
        "--seeds",
        type=int,
        default=SEEDS,
        help="Use fewer seeds for a smoke check only",
    )
    parser.add_argument(
        "--profile", type=Path, help="Opt in to an approved loopback model"
    )
    args = parser.parse_args()
    if args.seeds < 1 or (args.workdir.exists() and any(args.workdir.iterdir())):
        parser.error("Use a positive seed count and an empty work directory")
    source = source_identity()
    started = time.monotonic()
    profile = LocalProfile.load(args.profile) if args.profile else None
    schemes = {
        name: run_scheme(name, args.workdir / name, args.seeds, profile)
        for name in SCHEMES
    }
    control = []
    if not profile:
        for seed in range(args.seeds):
            control.append(
                loaded_control(args.workdir / "busy-control" / str(seed), seed)
            )
            if (seed + 1) % 5 == 0 or seed + 1 == args.seeds:
                print(f"busy control: {seed + 1}/{args.seeds}", flush=True)
    report = {
        **source,
        "measurement": "local_model" if profile else "offline_fixture",
        "model": profile.model if profile else "scripted",
        "seeds": args.seeds,
        "fixtures": None
        if profile
        else {
            "model_delay_ms": MODEL_DELAY_S * 1000,
            "unit_delay_ms": UNIT_DELAY_S * 1000,
            "unit_retry": "variant 1 for seed mod 10 = 3",
            "cost_micro_per_call": CALL_COST_MICRO,
        },
        "schemes": schemes,
        "busy_control": control,
        "judgment": judge(schemes, control, args.seeds),
        "paired_quality": paired_quality(schemes, args.seeds) if profile else None,
        "elapsed_s": round(time.monotonic() - started, 2),
    }
    write_report(args.output, report)
    print(json.dumps(report["judgment"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

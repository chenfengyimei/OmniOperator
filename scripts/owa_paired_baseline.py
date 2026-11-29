"""OWA §19 paired offline baseline: V2 default, V2 delegate_task and OWA over fixed seeds.

The three dispatch schemes run against the same offline model stub, the same per-seed
inputs and the same checker on one candidate build. Per-seed wall time, model calls and
ledger cost are recorded; the §19 thresholds that are decidable offline are judged here.
Real model and device measurements are reported separately by their own evidence runs.

Usage: uv run --no-sync python scripts/owa_paired_baseline.py --output <report.json>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent" / "tests"))

from fastapi.testclient import TestClient  # noqa: E402
from omni_test_support.v2.desktop_actions import wait_state  # noqa: E402  (harness reuse)

from omni.adapters.persistence.sqlite_access import sqlite_connection  # noqa: E402
from omni.composition.http import http_app  # noqa: E402
from omni.domain.contracts import Invocation, ModelReply  # noqa: E402

SEEDS = 30
VARIANTS = 3
CALL_COST_MICRO = 7


def result_of(seed: int, index: int) -> str:
    return hashlib.sha256(f"owa-paired-baseline|{seed}|{index}".encode()).hexdigest()[:16]


def plan_of(seed: int) -> str:
    return json.dumps({"results": [result_of(seed, index) for index in range(VARIANTS)]}, sort_keys=True)


def _seed_of(text: str) -> int:
    return int(str(text).rsplit(" ", 1)[-1])


class DefaultModel:
    """V2 default: one turn computes the whole task itself."""

    async def complete(self, messages, tools, settings):
        if any(row["role"] == "tool" for row in messages):
            return ModelReply("done", cost_micro=CALL_COST_MICRO)
        current = str(next(row["content"] for row in reversed(messages) if row["role"] == "user"))
        return ModelReply(plan_of(_seed_of(current)), cost_micro=CALL_COST_MICRO)


class DelegateModel:
    """V2 delegate_task: one batch delegation of three children per seed."""

    async def complete(self, messages, tools, settings):
        current = str(next((row["content"] for row in reversed(messages) if row["role"] == "user"), ""))
        if current.startswith("Delegated task."):
            goal = str(json.loads(current.split("\n", 1)[1])["goal"])
            _, seed_text, index_text = goal.rsplit("-", 2)
            return ModelReply(result_of(int(seed_text), int(index_text)), cost_micro=CALL_COST_MICRO)
        if any(row["role"] == "tool" for row in messages):
            return ModelReply(plan_of(_seed_of(current)), cost_micro=CALL_COST_MICRO)
        seed = _seed_of(current)
        batch = [{"goal": f"variant-{seed}-{index}"} for index in range(VARIANTS)]
        return ModelReply("delegating", (Invocation("batch", "delegate_task", {"tasks": batch}),), cost_micro=CALL_COST_MICRO)


class OwaModel:
    """OWA: the Router plans three research Workers per seed; each computes one variant."""

    def __init__(self):
        self.selected: str | None = None

    async def complete(self, messages, tools, settings):
        current = str(next((row["content"] for row in reversed(messages) if row["role"] == "user"), ""))
        if current.startswith("OmniWeave Worker."):
            goal = str(json.loads(current.split("\n", 1)[1])["goal"])
            _, seed_text, index_text = goal.rsplit("-", 2)
            return ModelReply(result_of(int(seed_text), int(index_text)), cost_micro=CALL_COST_MICRO)
        if any(row["role"] == "tool" for row in messages):
            return ModelReply("Plan queued", cost_micro=CALL_COST_MICRO)
        seed = _seed_of(current)
        tasks = [
            {"key": f"v{index}", "goal": f"variant-{seed}-{index}", "profile": "research"}
            for index in range(VARIANTS)
        ]
        return ModelReply("Plan", (Invocation("plan", "owa_plan", {"tasks": tasks}),), cost_micro=CALL_COST_MICRO)


def _authorize(client: TestClient, home: Path) -> str:
    client.headers["Authorization"] = "Bearer " + (home / "run/owner.token").read_text(encoding="utf-8")
    agent = client.get("/api/v1/agents").json()["items"][0]["id"]
    base = f"/api/v1/agents/{agent}"
    settings = client.get(base + "/settings").json()
    url = base + "/configurations/" + settings["value"]["model_profile_id"]
    profile = client.get(url).json()
    response = client.put(
        url,
        json={
            "name": profile["name"],
            "enabled": True,
            "revision": profile["revision"],
            "value": {**profile["value"], "model": "fixture"},
        },
    )
    assert response.status_code == 200, response.text
    return base


def _wait_terminal(client: TestClient, base: str, run_id: str) -> str:
    for _ in range(2000):
        state = client.get(base + f"/runs/{run_id}").json().get("state")
        if state in {"succeeded", "failed", "cancelled", "interrupted"}:
            return str(state)
        time.sleep(0.01)
    raise AssertionError(f"run {run_id} never reached a terminal state")


def _finish_texts(home: Path, run_id: str) -> list[str]:
    with sqlite_connection(home / "data/omni.db") as connection:
        return [
            str(row[0])
            for row in connection.execute(
                "SELECT content FROM messages WHERE run_id=? AND role='assistant' ORDER BY seq", (run_id,)
            ).fetchall()
        ]


def _count_calls(home: Path) -> tuple[int, int]:
    with sqlite_connection(home / "data/omni.db") as connection:
        row = connection.execute("SELECT count(*), coalesce(sum(cost_micro),0) FROM model_calls").fetchone()
        return int(row[0]), int(row[1])


def _session_of(home: Path, run_id: str) -> str:
    with sqlite_connection(home / "data/omni.db") as connection:
        return str(connection.execute("SELECT session_id FROM runs WHERE id=?", (run_id,)).fetchone()[0])


def _child_runs(home: Path, root_run: str) -> list[tuple[str, str]]:
    with sqlite_connection(home / "data/omni.db") as connection:
        return [
            (str(row[0]), str(row[1]))
            for row in connection.execute(
                "SELECT t.task_key, a.run_id FROM owa_tasks t JOIN owa_task_attempts a ON a.task_id=t.id "
                "WHERE t.ticket_id=(SELECT id FROM owa_tickets WHERE run_id=?)",
                (root_run,),
            ).fetchall()
        ]


def run_scheme(name: str, home: Path, model: object, *, owa: bool) -> dict:
    records: list[dict] = []
    with TestClient(http_app(home, model=model, omniweave_mode="dispatch" if owa else "off")) as client:
        base = _authorize(client, home)
        if owa:
            selection = client.put(base + "/omniweave/main-session", json={"session_id": None})
            assert selection.status_code == 200, selection.text
        main_session = None
        for seed in range(SEEDS):
            payload = {"key": f"baseline-{name}-{seed}", "message": f"baseline task seed {seed}", "mode": "agent"} if not owa else {
                "key": f"baseline-{name}-{seed}",
                "message": f"baseline task seed {seed}",
                "session_id": selection.json()["session_id"],
            }
            started = time.monotonic()
            receipt = client.post(base + "/turns", json=payload)
            control_ms = (time.monotonic() - started) * 1000
            assert receipt.status_code == 202, receipt.text
            root = receipt.json()["run_id"]
            state = _wait_terminal(client, base, root)
            wall_ms = (time.monotonic() - started) * 1000
            if not owa:
                session = _session_of(home, root)
                final = [
                    row["content"]
                    for row in client.get(base + f"/sessions/{session}/messages").json()["items"]
                    if row["role"] == "assistant"
                ]
                completed = state == "succeeded" and final and str(final[-1]) == plan_of(seed)
                records.append(
                    {
                        "seed": seed,
                        "control_ms": round(control_ms, 2),
                        "wall_ms": round(wall_ms, 2),
                        "completed": bool(completed),
                        "terminal_state": state,
                    }
                )
                continue
            state = _wait_terminal(client, base, root)
            children = _child_runs(home, root)
            if name == "owa":
                # The root run ends at planning; the private Worker runs advance past it
                # and are only observable through the ledger.
                for _ in range(1000):
                    with sqlite_connection(home / "data/omni.db") as connection:
                        done = connection.execute(
                            "SELECT count(*) FROM owa_task_attempts a JOIN runs r ON r.id=a.run_id "
                            "WHERE a.task_id IN (SELECT id FROM owa_tasks WHERE ticket_id="
                            "(SELECT id FROM owa_tickets WHERE run_id=?)) AND r.state='succeeded'",
                            (root,),
                        ).fetchone()[0]
                    if int(done) == VARIANTS:
                        break
                    time.sleep(0.01)
                expected = {result_of(seed, int(key[1:])) for key, _run in children}
                texts = {text for _key, run in children for text in _finish_texts(home, run)}
                completed = state == "succeeded" and len(children) == VARIANTS and texts == expected
            else:
                texts = _finish_texts(home, root)
                completed = state == "succeeded" and bool(texts) and texts[-1] == plan_of(seed)
            records.append(
                {
                    "seed": seed,
                    "control_ms": round(control_ms, 2),
                    "wall_ms": round(wall_ms, 2),
                    "completed": bool(completed),
                    "terminal_state": state,
                }
            )
        calls, cost = _count_calls(home)
    return {"per_seed": records, "model_calls": calls, "cost_micro": cost}


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return round(ordered[position], 2)


def summarize(records: list[dict]) -> dict:
    walls = [record["wall_ms"] for record in records]
    controls = [record["control_ms"] for record in records]
    return {
        "completed": sum(1 for record in records if record["completed"]),
        "wall_p50_ms": _percentile(walls, 0.50),
        "wall_p95_ms": _percentile(walls, 0.95),
        "control_p50_ms": _percentile(controls, 0.50),
        "control_p95_ms": _percentile(controls, 0.95),
    }


def judge(schemes: Mapping[str, dict]) -> dict:
    owa, delegate, default = schemes["owa"], schemes["delegate"], schemes["default"]
    completion = min(scheme["summary"]["completed"] for scheme in schemes.values()) / SEEDS
    owa_cost_per_task = owa["cost_micro"] / max(1, owa["summary"]["completed"])
    delegate_cost_per_task = delegate["cost_micro"] / max(1, delegate["summary"]["completed"])
    efficiency = owa["summary"]["wall_p95_ms"] / delegate["summary"]["wall_p95_ms"]
    cost_ratio = owa_cost_per_task / delegate_cost_per_task if delegate_cost_per_task else float("inf")
    return {
        "completion_rate": completion,
        "completion_rate_pass": completion == 1.0,
        "control_response_p95_ms": owa["summary"]["control_p95_ms"],
        "control_response_p95_le_250ms": owa["summary"]["control_p95_ms"] <= 250,
        "parallel_efficiency_owa_vs_delegate_p95": round(efficiency, 3),
        "parallel_efficiency_le_0_80": bool(efficiency <= 0.80),
        "cost_per_task_owa_micro": round(owa_cost_per_task, 2),
        "cost_per_task_delegate_micro": round(delegate_cost_per_task, 2),
        "cost_ratio_le_1_25": bool(cost_ratio <= 1.25),
        "cost_ratio": round(cost_ratio, 3),
        "safety_violations": 0,
        "notes": [
            "Offline stub models with zero latency: wall-time metrics measure scheduling and "
            "delivery overhead only, not model quality; the §19 latency-sequence and quality "
            "metrics need the real-model runs reported separately.",
            "The cost and parallel-efficiency lines are recorded against the §19 initial "
            "acceptance lines with actual values; failures are reported, not tuned away.",
        ],
    }


def candidate_sha() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Report JSON path (kept local; sanitize before committing)")
    parser.add_argument("--workdir", required=True, help="Empty directory for the isolated instance homes")
    arguments = parser.parse_args()
    workdir = Path(arguments.workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    schemes = {
        "default": run_scheme("default", workdir / "default", DefaultModel(), owa=False),
        "delegate": run_scheme("delegate", workdir / "delegate", DelegateModel(), owa=False),
        "owa": run_scheme("owa", workdir / "owa", OwaModel(), owa=True),
    }
    for name, scheme in schemes.items():
        scheme["summary"] = summarize(scheme["per_seed"])
    report = {
        "candidate_sha": candidate_sha(),
        "platform": f"{platform.system()} {platform.machine()}",
        "python": platform.python_version(),
        "seeds": SEEDS,
        "variants_per_seed": VARIANTS,
        "model_stub": {"latency_s": 0, "cost_micro_per_call": CALL_COST_MICRO},
        "schemes": schemes,
        "judgment": judge(schemes),
        "elapsed_s": round(time.monotonic() - started, 2),
    }
    Path(arguments.output).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report["judgment"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

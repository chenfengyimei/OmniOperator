"""Owner-only HTTP surface of the persisted project handoff and its session overview link."""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager

from fastapi.testclient import TestClient
from omni_test_support.v2.v2_configuration_helpers import model_uow
from sqlalchemy import select

from omni.adapters.persistence import schema as s
from omni.composition.http import http_app

WORKSPACE = "D:/work/omnioperator"


def _seed_project(database, agent):
    def seed(u):
        cfg = u.settings(agent)
        u.settings_put(agent, {**cfg["value"], "workspace": WORKSPACE}, cfg["revision"])
        model_uow(u, agent)
        receipt = u.accept_turn(agent, None, "http-project", "HTTP 项目目标：修复跨文件解析缺陷", {})
        u.transition(agent, receipt["run_id"], "running")
        arguments = {"path": "src/parser.py", "content": "fixed"}
        action = u._record(
            s.actions,
            {
                "run_id": receipt["run_id"],
                "tool": "files_write",
                "arguments": arguments,
                "arguments_sha256": hashlib.sha256(json.dumps(arguments, sort_keys=True).encode("utf-8")).hexdigest(),
                "writes": True,
                "state": "ok",
                "effect": "applied",
                "policy_revision": u.settings(agent)["policy_revision"],
                "result": {"data": {"workspace_path": "src/parser.py", "sha256": "a" * 64}},
                "started_at": None,
                "ended_at": u.clock.now(),
            },
            agent,
        )
        u.finish(agent, receipt["run_id"], "done")
        return {"run_id": receipt["run_id"], "session_id": receipt["session_id"], "action": action["id"]}

    return database.write(seed)


@contextmanager
def _client(tmp_path):
    with TestClient(http_app(tmp_path)) as client:
        client.headers["Authorization"] = "Bearer " + (tmp_path / "run/owner.token").read_text()
        yield client


def test_project_context_http_persists_revisions_reads_and_history(tmp_path):
    with _client(tmp_path) as client:
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}"
        database = client.app.state.runtime.application._db
        seeded = client.portal.call(lambda: _seed_project(database, agent))

        first = client.post(base + "/project-context", params={"project_key": WORKSPACE})
        assert first.status_code == 200
        stored = first.json()
        assert stored["revision"] == 1 and stored["project_key"] == WORKSPACE
        kinds = {entry["kind"] for entry in stored["facts"]}
        assert {"goal", "changed_file"} <= kinds
        assert "HTTP 项目目标" in json.dumps(stored["facts"], ensure_ascii=False)

        read_back = client.get(base + "/project-context", params={"project_key": WORKSPACE})
        assert read_back.status_code == 200
        assert read_back.json()["revision"] == 1 and read_back.json()["state"] == "ready"

        second = client.post(base + "/project-context", params={"project_key": WORKSPACE}).json()
        assert second["revision"] == 2
        history = client.get(base + "/project-context/history", params={"project_key": WORKSPACE}).json()
        assert [row["revision"] for row in history["items"]] == [1, 2]
        assert history["next_after"] is None

        overview = client.get(base + f"/sessions/{seeded['session_id']}/context-overview").json()
        assert overview["handoff"]["fact_count"] >= 2 and overview["handoff"]["revision"] == 2

        other = client.get(base + "/project-context", params={"project_key": "D:/work/other"}).json()
        assert other["state"] == "absent" and other["facts"] == []
        assert client.get(base + "/project-context", params={"project_key": "x" * 201}).status_code == 422
        missing = "/api/v1/agents/00000000-0000-4000-8000-000000000000/project-context"
        assert client.get(missing, params={"project_key": WORKSPACE}).status_code == 404
        assert client.post(missing, params={"project_key": WORKSPACE}).status_code == 404
        client.headers.pop("Authorization")
        assert client.get(base + "/project-context", params={"project_key": WORKSPACE}).status_code == 401


def test_project_context_http_never_serves_erased_source_copy(tmp_path):
    with _client(tmp_path) as client:
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}"
        database = client.app.state.runtime.application._db
        seeded = client.portal.call(lambda: _seed_project(database, agent))
        assert client.post(base + "/project-context", params={"project_key": WORKSPACE}).status_code == 200

        def erase(u):
            message_id = u.connection.execute(
                select(s.messages.c.id)
                .where(
                    s.messages.c.agent_id == agent,
                    s.messages.c.session_id == seeded["session_id"],
                    s.messages.c.role == "user",
                )
                .order_by(s.messages.c.seq)
                .limit(1)
            ).scalar_one()
            u.erase_message(agent, message_id)

        client.portal.call(database.write, erase)
        response = client.get(base + "/project-context", params={"project_key": WORKSPACE})
        assert response.status_code == 200
        latest = response.json()
        assert latest["state"] == "invalidated" and latest["facts"] == []
        assert latest["error_code"] == "source_erased"
        assert "HTTP 项目目标" not in response.text
        rows = client.portal.call(
            database.read,
            lambda u: list(u.connection.execute(select(s.project_handoffs.c.facts)).scalars()),
        )
        assert all("HTTP 项目目标" not in json.dumps(row, ensure_ascii=False) for row in rows)

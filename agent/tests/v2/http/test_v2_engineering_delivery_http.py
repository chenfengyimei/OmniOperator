"""DEV-01: the ordinary Run detail HTTP entry exposes the engineering delivery summary.

The same authenticated ``GET /agents/{agent}/runs/{run}`` response that already carries
``completion`` must also carry the optional ``delivery`` summary for a real red-to-green
repair performed through the normal turn entry.
"""

import hashlib
import sys
import time

from omni_test_support.v2.http import TestClient as TestClient
from omni_test_support.v2.http import http_app as http_app

from omni.domain.contracts import Invocation, ModelReply

FIXED = "fixed contents"


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class RepairModel:
    def __init__(self):
        self.commands = [
            ("files_write", {"path": "answer.txt", "content": "first contents"}),
            (
                "shell_execute",
                {
                    "argv": [sys.executable, "-I", "verify.py"],
                    "cwd": ".",
                    "verify_paths": ["answer.txt"],
                },
            ),
            (
                "files_write",
                {
                    "path": "answer.txt",
                    "content": FIXED,
                    "expected_sha256": digest("first contents"),
                },
            ),
            (
                "shell_execute",
                {
                    "argv": [sys.executable, "-I", "verify.py"],
                    "cwd": ".",
                    "verify_paths": ["answer.txt"],
                },
            ),
        ]

    async def complete(self, messages, tools, settings):
        if not self.commands:
            return ModelReply("Repaired and verified.", cost_micro=0)
        name, arguments = self.commands.pop(0)
        assert name in {tool.name for tool in tools}
        return ModelReply("", (Invocation("call-" + str(len(self.commands)), name, arguments),), cost_micro=0)


def test_run_detail_returns_engineering_delivery(tmp_path):
    work = tmp_path / "workspace"
    work.mkdir()
    (work / "verify.py").write_text(
        "import pathlib, sys\n"
        f"sys.exit(0 if pathlib.Path('answer.txt').read_text(encoding='utf-8') == {FIXED!r} else 1)\n",
        encoding="utf-8",
    )
    with TestClient(http_app(tmp_path, model=RepairModel())) as client:
        token = (tmp_path / "run/owner.token").read_text()
        client.headers["Authorization"] = "Bearer " + token
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}"
        settings = client.get(base + "/settings").json()
        profile_id = settings["value"]["model_profile_id"]
        profile = client.get(base + "/configurations/" + profile_id).json()
        assert (
            client.put(
                base + "/configurations/" + profile_id,
                json={
                    "name": profile["name"],
                    "enabled": True,
                    "revision": profile["revision"],
                    "value": {**profile["value"], "model": "fake"},
                },
            ).status_code
            == 200
        )
        payload = {
            "revision": settings["revision"],
            "value": {**settings["value"], "workspace": str(work), "max_steps": 8},
        }
        assert client.put(base + "/settings", json=payload).status_code == 200
        receipt = client.post(base + "/turns", json={"key": "delivery", "message": "Fix the check"}).json()
        run = {}
        for _ in range(400):
            run = client.get(base + "/runs/" + receipt["run_id"]).json()
            if run["state"] in {"succeeded", "failed", "interrupted"}:
                break
            for approval in client.get(base + "/approvals").json()["items"]:
                client.post(
                    base + "/approvals/" + approval["id"],
                    json={"allowed": True, "policy_revision": approval["policy_revision"]},
                )
            time.sleep(0.02)
        assert run["state"] == "succeeded", run
        # The original failing receipt stays in the existing four-state completion report,
        # so it remains "partial"; the engineering delivery summary resolves it red-to-green.
        assert run["completion"]["state"] == "partial", run["completion"]
        delivery = run["delivery"]
        assert delivery["state"] == "verified", delivery
        assert delivery["target"]["text"] == "Fix the check"
        assert [row["path"] for row in delivery["files"]] == ["answer.txt"]
        assert delivery["files"][0]["version"] == hashlib.sha256((work / "answer.txt").read_bytes()).hexdigest()
        pair = delivery["checks"][0]
        assert pair["accepted"] is True
        assert [attempt["passed"] for attempt in pair["attempts"]] == [False, True]
        assert pair["attempts"][0]["verified_files"]["answer.txt"] == digest("first contents")

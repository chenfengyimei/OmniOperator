"""Browser page verification evidence: worker receipts, delivery section and Run detail.

A page observation is durable evidence only when the browser worker returns a bounded
fingerprint (URL/title/content digest) with the action; chat text is never evidence. The
same observation is reachable from the delivery summary and the Run detail projection.
"""

import asyncio
import hashlib

from omni_test_support.v2.execution import configure as configure
from omni_test_support.v2.execution import open_instance as open_instance

from omni.adapters.workers.main import Worker
from omni.composition.capabilities import BROWSER_TOOLS
from omni.domain.contracts import ActionResult, Effect, Invocation, ModelReply, Outcome
from omni.domain.engineering_delivery import browser_evidence, engineering_delivery
from omni.domain.routing import POLICY_DEFAULT

URL = "http://127.0.0.1:9/fixture"
TEXT = "fixture page body"


def _action(identity: str, tool: str, state: str, data: dict, **arguments) -> dict:
    return {
        "id": identity,
        "tool": tool,
        "state": state,
        "effect": "applied" if tool != "browser_read" else "none",
        "arguments": arguments,
        "result": {"data": data, "text": TEXT},
        "created_at": "2026-12-08T00:00:00+00:00",
        "body_pruned_at": None,
    }


def _navigate(identity: str = "nav") -> dict:
    return _action(
        identity,
        "browser_navigate",
        "ok",
        {
            "url": URL,
            "title": "fixture",
            "content_sha256": hashlib.sha256(TEXT.encode()).hexdigest(),
            "content_chars": len(TEXT),
        },
        url=URL,
    )


def test_browser_observations_are_evidence_not_prose():
    rows = browser_evidence([_navigate(), _action("read", "browser_read", "ok", {"url": URL, "title": "fixture"})])
    assert [row["url"] for row in rows] == [URL]
    assert rows[0]["content_sha256"] == hashlib.sha256(TEXT.encode()).hexdigest()
    assert rows[0]["content_chars"] == len(TEXT)
    assert rows[0]["tool"] == "browser_navigate"


def test_delivery_carries_browser_section_and_failed_actions_become_missing_evidence():
    version = hashlib.sha256(b"final").hexdigest()
    write = _action(
        "write", "files_write", "ok", {"workspace_path": "answer.txt", "sha256": version}, path="answer.txt"
    )
    check = _action(
        "check",
        "shell_execute",
        "ok",
        {"exit_code": 0, "verified_files": {"answer.txt": version}},
        argv=["pytest", "-q"],
        cwd="/workspace",
        verify_paths=["answer.txt"],
    )
    delivery = engineering_delivery([write, check, _navigate()], goal="Ship the UI fix")
    assert delivery is not None
    assert delivery["browser"] and delivery["browser"][0]["url"] == URL
    assert delivery["counts"]["browser"] == 1
    assert delivery["state"] == "verified"

    failed = engineering_delivery(
        [write, check, _action("nav-fail", "browser_navigate", "error", {"url": URL})], goal="Ship the UI fix"
    )
    assert failed is not None
    assert failed["counts"]["browser_failed"] == 1
    assert any(item["code"] == "browser_failed" for item in failed["pending"])
    assert failed["state"] in {"partial", "needs_review"}


class BrowserStub:
    """Offline managed browser worker returning bounded page evidence."""

    kind = "browser"
    tool_writes = dict(BROWSER_TOOLS)

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def invoke(self, name, arguments, *, operation_id, context):
        self.calls.append((name, dict(arguments)))
        applied = name != "browser_read"
        return ActionResult(
            Outcome.OK,
            TEXT,
            Effect.APPLIED if applied else Effect.NONE,
            verification=URL,
            data={
                "url": URL,
                "title": "fixture",
                "content_sha256": hashlib.sha256(TEXT.encode()).hexdigest(),
                "content_chars": len(TEXT),
            },
        )

    def health(self):
        return {"running": True, "cleanup_pending": False, "closed": False}

    def review_quiescent(self):
        return True

    async def reclaim(self, timeout_s):
        return True

    async def close(self, timeout_s=5):
        return True


class BrowserModel:
    def __init__(self):
        self.stage = 0

    async def complete(self, messages, tools, settings):
        if self.stage == 0:
            self.stage = 1
            return ModelReply(
                "",
                (
                    Invocation(
                        "write",
                        "files_write",
                        {"path": "answer.txt", "content": "final"},
                    ),
                ),
                cost_micro=0,
            )
        if self.stage == 1:
            self.stage = 2
            return ModelReply("", (Invocation("nav", "browser_navigate", {"url": URL}),), cost_micro=0)
        if self.stage == 2:
            self.stage = 3
            return ModelReply(
                "",
                (
                    Invocation(
                        "check",
                        "shell_execute",
                        {
                            "argv": ["python", "-c", "print('ok')"],
                            "verify_paths": ["answer.txt"],
                        },
                    ),
                ),
                cost_micro=0,
            )
        return ModelReply("UI fixed and verified on the page.", cost_micro=0)


async def _settle(app, agent, run):
    while True:
        row = await app.get_run(agent, run)
        if row["state"] in {"succeeded", "failed", "interrupted"}:
            return row
        for approval in await app.approvals(agent):
            await app.approve(agent, approval["id"], True, approval["policy_revision"])
        await asyncio.sleep(0.02)


def test_run_detail_exposes_browser_evidence_and_delivery_section(tmp_path):
    async def scenario():
        stub = BrowserStub()
        instance = await open_instance(tmp_path / "home", model=BrowserModel(), browser_worker=stub)
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            work = tmp_path / "workspace"
            work.mkdir()
            current = await app.settings(agent)
            await app.save_settings(
                agent, {**current["value"], "workspace": str(work), "max_steps": 8}, current["revision"]
            )
            await instance.routing.save(agent, {**POLICY_DEFAULT, "kernel": {"background_learning": False}}, 0)
            turn = await app.submit_turn(agent, None, "browser", "Fix the UI and verify the page", mode="agent")
            final = await _settle(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final
            assert stub.calls and stub.calls[0][0] == "browser_navigate"
            assert final["browser"] and final["browser"][0]["url"] == URL
            delivery = final["delivery"]
            assert delivery["browser"] and delivery["browser"][0]["title"] == "fixture"
            assert delivery["counts"]["browser"] == 1
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_run_detail_and_delivery_keep_the_latest_of_many_same_url_observations(tmp_path):
    """65 observations of one URL: the detail read window and the delivery summary must both
    keep the latest receipt, not the earliest one the detail used to read."""
    from omni.domain.contracts import ToolSpec

    class QuietModel:
        async def complete(self, messages, tools, settings):
            return ModelReply("done", cost_micro=0)

    async def scenario():
        instance = await open_instance(tmp_path / "home", model=QuietModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            work = tmp_path / "workspace"
            work.mkdir()
            current = await app.settings(agent)
            await app.save_settings(agent, {**current["value"], "workspace": str(work)}, current["revision"])
            url = "https://example.test/page"

            def seed(unit):
                turn = unit.accept_turn(agent, None, "browser-many", "observe the page", {})
                run_id = turn["run_id"]
                unit.transition(agent, run_id, "running")
                policy = unit.settings(agent)["policy_revision"]
                # One engineering read so the delivery summary is present alongside the browser rows.
                read = unit.prepare_action(
                    agent, run_id, ToolSpec("files_read", "read", {}, writes=False), {"path": "base.txt"}, policy
                )
                unit.authorize_action(agent, read["id"])
                unit.settle_action(
                    agent,
                    read["id"],
                    ActionResult(
                        Outcome.OK,
                        "base",
                        Effect.NONE,
                        data={"workspace_path": "base.txt", "sha256": hashlib.sha256(b"base").hexdigest()},
                    ),
                )
                last_id = last_sha = ""
                for i in range(65):
                    nav = unit.prepare_action(
                        agent, run_id, ToolSpec("browser_navigate", "nav", {}, writes=False), {"url": url}, policy
                    )
                    unit.authorize_action(agent, nav["id"])
                    fingerprint = hashlib.sha256(str(i).encode()).hexdigest()
                    unit.settle_action(
                        agent,
                        nav["id"],
                        ActionResult(
                            Outcome.OK,
                            "page",
                            Effect.NONE,
                            data={"url": url, "title": "page", "content_sha256": fingerprint, "content_chars": 10},
                        ),
                    )
                    last_id, last_sha = nav["id"], fingerprint
                return run_id, last_id, last_sha

            run_id, last_id, last_sha = await instance._database.write(seed)
            detail = await instance._database.read(lambda u: u.run_browser_evidence(agent, run_id))
            delivery = await instance._database.read(lambda u: u.run_delivery(agent, run_id))
            assert len(detail) == 1
            assert detail[0]["action_id"] == last_id and detail[0]["content_sha256"] == last_sha
            assert delivery is not None and len(delivery["browser"]) == 1
            assert delivery["browser"][0]["action_id"] == last_id
            assert delivery["browser"][0]["content_sha256"] == last_sha
        finally:
            await instance.close()

    asyncio.run(scenario())


def test_worker_page_evidence_uses_real_chromium(tmp_path):
    import http.server
    import threading

    page = "<!doctype html><html><head><title>evidence fixture</title></head><body>hello evidence</body></html>"

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            payload = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    try:

        async def scenario():
            worker = Worker()
            context = {"workspace": str(tmp_path), "agent_id": "evidence-agent"}
            try:
                navigated = await worker.invoke("browser_navigate", {"url": url}, context)
                assert navigated.data["title"] == "evidence fixture"
                assert len(str(navigated.data["content_sha256"])) == 64
                assert navigated.data["content_chars"] > 0
                read = await worker.invoke("browser_read", {}, context)
                assert read.data["url"] == url
                assert read.data["content_sha256"] == navigated.data["content_sha256"]
            finally:
                await worker.close()

        asyncio.run(scenario())
    finally:
        server.shutdown()
        server.server_close()

"""DEV-01 user-visible Run detail: red-to-green repair chain and missing evidence.

Both browser entries must surface the same server-derived engineering delivery summary on
the ordinary Run detail: the legacy V2 execution timeline and the WorkWeb activity run
snapshot. The scenario is a real turn through the normal entry with the real worker: a
failing check, a fix, and the same check passing on the final file version.
"""

import time

import pytest
from omni_test_support.paths import REPOSITORY_ROOT
from omni_test_support.v2.ui import EngineeringUiModel
from omni_test_support.v2.ui import v2_server as v2_server
from playwright.sync_api import expect
from test_workweb_ui import _serve_workweb, configure_fixture_model

VERIFY_SCRIPT = (
    "import pathlib, sys\n"
    "sys.exit(0 if pathlib.Path('answer.txt').read_text(encoding='utf-8') == 'fixed contents' else 1)\n"
)


def _configure_engineering_instance(page, origin, token, workspace):
    """Point the isolated instance at its fixture model and a real workspace."""
    headers = {"Authorization": f"Bearer {token}"}
    agents = configure_fixture_model(page, origin, token)
    agent = agents[0]["id"]
    base = f"{origin}/api/v1/agents/{agent}"
    settings = page.request.get(base + "/settings", headers=headers).json()
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "verify.py").write_text(VERIFY_SCRIPT, encoding="utf-8")
    response = page.request.put(
        base + "/settings",
        headers=headers,
        data={
            "revision": settings["revision"],
            "value": {**settings["value"], "workspace": str(workspace), "max_steps": 8},
        },
    )
    assert response.ok, response.text()
    return base, headers


def _approve_until_terminal(page, base, headers, run_id, timeout=90):
    deadline = time.monotonic() + timeout
    run = {}
    while time.monotonic() < deadline:
        run = page.request.get(base + "/runs/" + run_id, headers=headers).json()
        if run.get("state") in {"succeeded", "failed", "interrupted"}:
            return run
        for approval in page.request.get(base + "/approvals", headers=headers).json()["items"]:
            page.request.post(
                base + "/approvals/" + approval["id"],
                headers=headers,
                data={"allowed": True, "policy_revision": approval["policy_revision"]},
            )
        time.sleep(0.02)
    raise AssertionError(run)


def _assert_delivery_run(run):
    assert run["state"] == "succeeded", run
    delivery = run["delivery"]
    assert delivery["state"] == "verified", delivery
    assert delivery["target"]["text"] == "Fix the failing check"
    files = delivery["files"]
    assert [row["path"] for row in files] == ["answer.txt"]
    assert files[0]["verified_by"]["kind"] == "command_exit_and_file_version"
    pair = delivery["checks"][0]
    assert pair["accepted"] is True
    assert [attempt["passed"] for attempt in pair["attempts"]] == [False, True]
    return delivery


@pytest.mark.parametrize("v2_server", ["engineering"], indirect=True)
def test_v2_run_detail_shows_engineering_delivery(ui_browser, v2_server, tmp_path):
    url, token = v2_server
    context = ui_browser.new_context(viewport={"width": 1024, "height": 1000})
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(f"{url}/v2/")
        page.locator("#token").fill(token)
        page.get_by_role("button", name="连接实例", exact=True).click()
        expect(page.locator("#agents option")).to_have_count(1)
        base, headers = _configure_engineering_instance(page, url, token, tmp_path / "workspace")
        with page.expect_response(
            lambda response: response.url.endswith("/turns") and response.request.method == "POST"
        ) as pending:
            page.locator("#message").fill("Fix the failing check")
            page.get_by_role("button", name="发送", exact=True).click()
        receipt = pending.value.json()
        run = _approve_until_terminal(page, base, headers, receipt["run_id"])
        _assert_delivery_run(run)
        timeline = page.locator("#run-timeline")
        expect(timeline).to_contain_text("工程交付", timeout=30000)
        panel = timeline.locator(".timeline-delivery")
        expect(panel).to_have_attribute("data-state", "verified")
        expect(panel).to_contain_text("变更文件")
        expect(panel).to_contain_text("answer.txt")
        expect(panel).to_contain_text("失败（退出码 1） → 通过（退出码 0）")
        expect(panel).to_contain_text("已采信")
        expect(panel).to_contain_text("版本 ")
        expect(timeline).to_contain_text("动作回执")
        artifact = REPOSITORY_ROOT / "temp/build/v2-engineering-delivery" / "dev01-v2-1024.png"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        timeline.screenshot(path=str(artifact))
        assert errors == []
    finally:
        context.close()


@pytest.fixture
def workweb_engineering_server(tmp_path):
    with _serve_workweb(tmp_path, EngineeringUiModel()) as value:
        yield value


def test_workweb_activity_snapshot_shows_engineering_delivery(ui_browser, workweb_engineering_server, tmp_path):
    origin, token = workweb_engineering_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        base, headers = _configure_engineering_instance(page, origin, token, tmp_path / "workspace")
        receipt = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "dev01-workweb", "message": "Fix the failing check", "mode": "agent"},
        ).json()
        run = _approve_until_terminal(page, base, headers, receipt["run_id"])
        _assert_delivery_run(run)
        # The run created a new session after the page bootstrapped, so reload to pick it up
        # and select it in the session list before opening the activity page.
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.locator("#session-list").get_by_role("button", name="Fix the failing check").first.click()
        expect(page.locator("#thread-log .message-user").first).to_contain_text("Fix the failing check")
        page.get_by_role("button", name="工作进展", exact=True).click()
        expect(page.locator("#work-title")).to_have_text("工作进展")
        # The activity page renders as a board; each card expands to its run snapshot.
        board = page.locator("#work-board")
        expect(board).to_contain_text("Fix the failing check", timeout=15000)
        board.locator(".board-toggle").first.click()
        board.get_by_text("查看配置与技能快照").first.click()
        expect(board).to_contain_text("工程交付", timeout=15000)
        expect(board).to_contain_text("answer.txt")
        expect(board).to_contain_text("失败（退出码 1） → 通过（退出码 0）")
        expect(board).to_contain_text("已采信")
        expect(board).to_contain_text("目标：Fix the failing check")
        artifact = REPOSITORY_ROOT / "temp/build/v2-engineering-delivery" / "dev01-workweb.png"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        board.screenshot(path=str(artifact))
        assert errors == []
    finally:
        context.close()

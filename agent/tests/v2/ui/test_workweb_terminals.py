"""WorkWeb terminal transport and review controls against an injected native backend."""

import asyncio

from omni_test_support.v2.terminals_ui import attach, base, headers, output, select_terminal, watch_terminal, workspace
from omni_test_support.v2.terminals_ui import terminal_backend as terminal_backend
from omni_test_support.v2.terminals_ui import terminal_server as terminal_server
from omni_test_support.v2.ui import v2_server as v2_server
from omni_test_support.v2.v2_terminal_review_helpers import unknown
from playwright.sync_api import expect
from test_workweb_channels import enter, open_channel


def test_workweb_terminal_detach_reconnect_and_close_never_replays_input(
    ui_browser, terminal_server, terminal_backend, tmp_path
):
    with ui_browser.new_context(viewport={"width": 390, "height": 844}) as context:
        page = context.new_page()
        agent = page.request.get(terminal_server[0] + "/api/v1/agents", headers=headers(terminal_server)).json()[
            "items"
        ][0]["id"]
        workspace(context, terminal_server, agent, tmp_path / "workspace")
        enter(page, terminal_server)
        open_channel(page, "terminals")
        watch_terminal(page)
        page.locator("#terminal-create").click()
        confirm = page.locator("#ui-dialog")
        expect(confirm.get_by_role("button", name="取消")).to_be_focused()
        with page.expect_response(
            lambda item: item.request.method == "POST" and item.url.endswith("/terminals")
        ) as created:
            confirm.get_by_role("button", name="信任并启动终端").click()
        assert created.value.ok, created.value.text()
        session = created.value.json()
        select_terminal(page, session)
        attached = attach(page)
        page.wait_for_function("() => window.__fixtureTerminalText().includes('isolated terminal ready')")
        native = terminal_backend.processes[0]
        assert not native.writes

        page.locator("#terminal-input").fill("fixture-owner-input")
        page.locator("#terminal-send").click()
        expect(page.locator("#terminal-receipt")).to_contain_text("原生操作已接收")
        assert [text for _, text in native.writes] == ["fixture-owner-input"]
        page.locator("#terminal-resize").click()
        expect(page.locator("#terminal-receipt")).to_contain_text("resize")
        assert len(native.resizes) == 1
        with page.expect_response(lambda item: item.url.endswith("/detach")) as detached:
            page.locator("#open-tools").click()
        assert detached.value.ok, detached.value.text()
        expect(page.locator("#terminal-screen")).to_be_empty()
        assert not native.reclaimed

        open_channel(page, "terminals")
        select_terminal(page, session)
        returned = attach(page)
        assert returned["connection_id"] != attached["connection_id"]
        page.wait_for_function("() => window.__fixtureTerminalText().includes('fixture-owner-input')")
        assert len(native.writes) == 1
        page.locator("#terminal-close").click()
        expect(confirm).to_be_visible()
        output(terminal_server, native, "\r\nfixture-output-during-confirmation\r\n")
        page.wait_for_function("() => window.__fixtureTerminalText().includes('fixture-output-during-confirmation')")
        with page.expect_response(lambda item: item.request.method == "POST" and item.url.endswith("/close")) as closed:
            confirm.get_by_role("button", name="结束终端", exact=True).click()
        assert closed.value.ok, closed.value.text()
        expect(page.locator("#terminal-detail")).to_contain_text("已确认退出")
        assert native.reclaimed and len(native.writes) == 1
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_workweb_terminal_unknown_review_and_evidence_removal(ui_browser, terminal_server, terminal_backend, tmp_path):
    with ui_browser.new_context() as context:
        page = context.new_page()
        enter(page, terminal_server)
        agent = page.request.get(terminal_server[0] + "/api/v1/agents", headers=headers(terminal_server)).json()[
            "items"
        ][0]["id"]
        instance = terminal_server.app.state.runtime
        operation = asyncio.run_coroutine_threadsafe(
            unknown(instance.application._db, agent, tmp_path / "workspace"),
            terminal_server.app.state.terminal_fixture_loop,
        ).result(10)
        open_channel(page, "terminals")
        page.get_by_text("未知终端操作核查", exact=True).click()
        page.locator("#terminal-review-load").click()
        page.locator("#terminal-review-select").select_option(operation["id"])
        expect(page.locator("#terminal-review-detail")).to_contain_text("unknown")
        page.locator("#terminal-review-decision").select_option("still_unknown")
        page.locator("#terminal-review-evidence").fill("隔离核查未取得可以确认结果的证据")
        page.locator("#terminal-review-ack").check()
        page.locator("#terminal-review-submit").click()
        expect(page.locator("#terminal-review-history")).to_contain_text("隔离核查未取得")
        page.get_by_role("button", name="清除这条核查说明").click()
        page.locator("#ui-dialog").get_by_role("button", name="确认", exact=True).click()
        expect(page.locator("#terminal-review-history")).to_contain_text("核查说明已清除")
        recorded = page.request.get(
            base(terminal_server, agent) + "/terminal-operations/" + operation["id"], headers=headers(terminal_server)
        )
        assert recorded.json()["operation"]["state"] == "unknown"
        assert not terminal_backend.processes

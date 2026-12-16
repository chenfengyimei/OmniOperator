"""WorkWeb Hooks 入口：查看/新建/启停/回滚/试运行订阅并读取回执。"""

from contextlib import contextmanager

from playwright.sync_api import expect
from test_workweb_ui import LocalModel, _serve_workweb, configure_fixture_model, wait_api_run

from omni.application.hooks import HookHandler
from omni.domain.hooks import RUN_END

HOOK_ID = "observe.workweb"


async def _observe(event, context):
    return {"note": "fixture observation", "state": event.run_state}


@contextmanager
def hooks_server(tmp_path):
    handler = HookHandler(
        HOOK_ID,
        1,
        (RUN_END,),
        "observe",
        "WorkWeb fixture observer for hook lifecycle tests",
        _observe,
    )
    with _serve_workweb(tmp_path, LocalModel(), hook_handlers=(handler,)) as value:
        yield value


def _open_hooks(page):
    page.locator("#open-directory").click()
    expect(page.locator('#directory-groups [data-feature="automation.hooks"]')).to_be_visible()
    page.locator('[data-feature="automation.hooks"]').click()
    page.locator('[data-go-panel="hooks"]').click()
    expect(page.locator("#hooks-title")).to_have_text("Hooks 生命周期与回执")
    expect(page.locator("#hooks-section")).to_be_visible()


def test_hooks_workbench_creates_enables_dry_runs_and_reads_receipts(ui_browser, tmp_path):
    with hooks_server(tmp_path) as (origin, token):
        context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
        try:
            page = context.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"{origin}/workweb/")
            expect(page.locator("#connection-status")).to_have_text("已连接实例")
            agents = configure_fixture_model(page, origin, token)
            _open_hooks(page)
            expect(page.locator("#hooks-status")).to_contain_text("没有 Hook 订阅")

            page.locator("#hooks-name").fill("web-hook")
            page.locator("#hooks-event").select_option("run.end")
            page.locator("#hooks-handler").select_option(HOOK_ID)
            expect(page.locator("#hooks-handler")).to_have_value(HOOK_ID)
            page.locator("#hooks-save").click()
            expect(page.locator("#hooks-status")).to_contain_text("订阅已创建")
            expect(page.locator("#hooks-list")).to_contain_text("web-hook")
            expect(page.locator("#hooks-list")).to_contain_text("已停用")

            page.locator("#hooks-list button[data-hook]").first.click()
            expect(page.locator("#hooks-detail")).to_contain_text("run.end")
            page.locator("#hooks-toggle").click()
            expect(page.locator("#hooks-status")).to_contain_text("订阅已启用")
            expect(page.locator("#hooks-list")).to_contain_text("已启用")

            page.locator("#hooks-dry-run").click()
            expect(page.locator("#hooks-status")).to_contain_text("试运行完成")
            expect(page.locator("#hooks-receipts")).to_contain_text("选中：是")

            headers = {"Authorization": f"Bearer {token}"}
            base = f"{origin}/api/v1/agents/{agents[0]['id']}"
            receipt = page.request.post(
                base + "/turns",
                headers=headers,
                data={"key": "hooks-ui", "message": "hook receipt run"},
            ).json()
            run = wait_api_run(page, base, headers, receipt["run_id"], {"succeeded", "failed", "interrupted"})
            assert run["state"] == "succeeded", run

            import time as _time

            deadline = _time.monotonic() + 120
            invocation_items: list = []
            while _time.monotonic() < deadline:
                hooks_api = page.request.get(base + "/extensions/hooks?limit=20", headers=headers).json()
                hook_row = hooks_api["items"][0]
                invocation_items = (
                    page.request.get(base + f"/extensions/hooks/{hook_row['id']}/invocations?limit=20", headers=headers)
                    .json()
                    .get("items", [])
                )
                if invocation_items:
                    break
                _time.sleep(0.1)
            assert hook_row["enabled"] is True and hook_row["revision"] == 2, hook_row
            assert invocation_items and invocation_items[0]["event"] == "run.end", invocation_items
            page.locator("#hooks-invocations").click()
            expect(page.locator("#hooks-receipts")).to_contain_text("run.end")
            expect(page.locator("#hooks-receipts")).to_contain_text("ok")

            page.locator("#hooks-history").click()
            expect(page.locator("#hooks-receipts")).to_contain_text("v1")
            expect(page.locator("#hooks-receipts")).to_contain_text("v2")

            page.locator("#hooks-rollback").click()
            expect(page.locator("#hooks-status")).to_contain_text("已回滚到修订 1")
            assert errors == []
        finally:
            context.close()

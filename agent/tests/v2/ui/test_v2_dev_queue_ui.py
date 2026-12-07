"""DEV-09 WorkWeb surface: the activity page shows the long-running development queue summary."""

from playwright.sync_api import expect
from test_workweb_ui import configure_fixture_model, wait_api_run
from test_workweb_ui import workweb_server as workweb_server


def test_activity_page_shows_the_development_queue_summary(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        agents = configure_fixture_model(page, origin, token)
        headers = {"Authorization": f"Bearer {token}"}
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        receipt = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "dev-queue-ui", "message": "交付队列只读任务", "mode": "agent"},
        ).json()
        run = wait_api_run(page, base, headers, receipt["run_id"], {"succeeded", "failed", "interrupted"})
        assert run["state"] == "succeeded", run
        page.reload()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.locator("#session-list").get_by_role("button", name="交付队列只读任务").first.click()
        expect(page.locator("#thread-log .message-user").first).to_contain_text("交付队列只读任务")
        page.get_by_role("button", name="工作进展", exact=True).click()
        expect(page.locator("#work-title")).to_have_text("工作进展")
        more = page.locator("#work-more")
        expect(more).to_contain_text("开发队列", timeout=15000)
        expect(more).to_contain_text("交付 1")
        expect(more).to_contain_text("计划内审批")
        queue = page.request.get(base + "/dev-queue", headers=headers).json()
        assert queue["metrics"]["delivered"] >= 1
        assert queue["accepting"] is True
        assert errors == []
    finally:
        context.close()

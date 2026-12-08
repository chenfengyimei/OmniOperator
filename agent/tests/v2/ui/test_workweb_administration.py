"""Owner diagnostics, credential lifetime, and local command help through WorkWeb."""

import json
import zipfile
from argparse import _SubParsersAction

from omni_test_support.paths import REPOSITORY_ROOT
from playwright.sync_api import expect
from test_workweb_channels import configured_agent, enter, open_channel
from test_workweb_ui import wait_workweb_json
from test_workweb_ui import workweb_preview as workweb_preview
from test_workweb_ui import workweb_server as workweb_server

from omni.composition.cli import parser


def test_logs_diagnostics_maintenance_and_audit_use_live_readbacks(ui_browser, workweb_server):
    with ui_browser.new_context(accept_downloads=True, viewport={"width": 390, "height": 844}) as context:
        page = context.new_page()
        base, headers = configured_agent(page, workweb_server)
        response = page.request.post(
            base + "/documents",
            headers=headers,
            data={"title": "隔离维护资料", "content": "核对索引与结构化日志", "revision": 0},
        )
        assert response.ok, response.text()
        document = response.json()
        enter(page, workweb_server)
        open_channel(page, "logs")
        expect(page.locator("#metrics-status")).to_contain_text("实例已就绪")
        expect(page.locator("#log-visible-count")).to_contain_text("匹配当前筛选")
        page.locator("#start-debug").click()
        expect(page.locator("#debug-status")).to_contain_text("限时调试已开启")
        page.locator("#stop-debug").click()
        expect(page.locator("#debug-status")).to_have_text("限时调试已关闭")
        with page.expect_download() as downloaded:
            page.locator("#export-diagnostics").click()
        with zipfile.ZipFile(downloaded.value.path()) as bundle:
            assert bundle.namelist()
            assert all(not name.endswith((".db", ".token")) for name in bundle.namelist())

        page.locator("#maintenance-doc").fill(document.get("id") or document["document_id"])
        page.locator("#maintenance-revision").fill(str(document["revision"]))
        page.locator("#maintenance-submit").click()
        confirm = page.locator("#ui-dialog")
        expect(confirm.get_by_role("button", name="取消")).to_be_focused()
        with page.expect_response(
            lambda item: item.request.method == "POST" and item.url.endswith("/maintenance")
        ) as started:
            confirm.get_by_role("button", name="登记维护任务").click()
        assert started.value.ok, started.value.text()
        job = started.value.json()
        wait_workweb_json(
            page.request, base + "/maintenance/" + job["id"], headers, lambda row: row["state"] == "succeeded"
        )
        page.locator("#maintenance-read-receipt").click()
        expect(page.locator("#maintenance-receipt")).to_contain_text("succeeded")

        page.locator('#logs-section [data-page="audit"]').click()
        expect(page.locator("#audit-status")).to_contain_text("当前显示")
        expect(page.locator("#audit-detail")).to_contain_text("created_at")
        with page.expect_download() as exported:
            page.locator("#audit-export").click()
        assert json.loads(exported.value.path().read_text(encoding="utf-8"))
        with page.expect_response(lambda item: "/api/v1/system/audit?" in item.url) as instance:
            page.locator("#audit-scope").select_option("instance")
        assert instance.value.ok, instance.value.text()
        expect(page.locator("#audit-status")).to_contain_text("当前显示")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_owner_token_rotation_keeps_workweb_connected_and_clears_the_handoff(ui_browser, workweb_server):
    with ui_browser.new_context() as context:
        page = context.new_page()
        enter(page, workweb_server)
        open_channel(page, "tokens")
        expect(page.locator("#token-sessions")).to_contain_text("当前会话")
        expect(page.locator("#token-hide")).to_be_hidden()
        page.locator("#token-rotate").click()
        confirmation = page.locator("#ui-dialog")
        expect(confirmation.get_by_role("button", name="取消")).to_be_focused()
        with page.expect_response(lambda item: item.url.endswith("/owner-token/rotate")) as updated:
            confirmation.get_by_role("button", name="轮换令牌").click()
        assert updated.value.ok
        expect(page.locator("#token-status")).to_contain_text("旧令牌已失效")
        expect(page.locator("#token-hide")).to_be_visible()
        assert page.locator("#token-new").evaluate("node => node.textContent.length >= 32")
        token = updated.value.json()["token"]
        accounts_path = workweb_server[0] + "/api/v1/owner-token/sessions"
        assert page.request.get(accounts_path, headers={"Authorization": "Bearer " + workweb_server[1]}).status == 401
        assert page.request.get(accounts_path, headers={"Authorization": "Bearer " + token}).ok
        assert not page.evaluate("token => JSON.stringify(localStorage).includes(token)", token)
        page.locator("#open-tools").click()
        expect(page.locator("#token-new")).to_be_empty()
        expect(page.locator("#token-hide")).to_have_attribute("hidden", "")
        open_channel(page, "capabilities")
        expect(page.locator("#capabilities-status")).to_contain_text("个能力域")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")


def test_offline_family_guide_can_open_from_the_public_directory(ui_browser, workweb_preview):
    with ui_browser.new_context(viewport={"width": 390, "height": 844}) as context:
        page = context.new_page()
        page.goto(workweb_preview + "/ui/#feature=local.backup")
        page.get_by_role("button", name="查看本机命令参数").click()
        expect(page.locator("#offline-family")).to_have_value("restore")
        page.locator("#offline-command").select_option("restore")
        expect(page.locator("#offline-usage")).to_contain_text("restore")
        expect(page.locator("#offline-result")).to_contain_text("备份清单")
        expect(page.locator("#offline-command")).to_be_focused()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_local_command_catalog_covers_the_actual_cli():
    def commands(value):
        return {
            name: item
            for action in value._actions
            if isinstance(action, _SubParsersAction)
            for name, item in action.choices.items()
        }

    path = REPOSITORY_ROOT / "WorkWeb/ui/offline-command-help.js"
    raw = path.read_text(encoding="utf-8").split("export const offlineFamilies = ", 1)[1]
    groups = json.loads(raw.strip().removesuffix(";"))
    expected = commands(parser())
    expected_names = set(expected) | {f"{root} {name}" for root, node in expected.items() for name in commands(node)}
    entries = [item for group in groups for item in group["commands"]]
    assert {item["name"] for item in entries} == expected_names
    assert len(entries) == len(expected_names)
    assert all(item["help"] == f"python -m omni.composition.cli {item['name']} --help" for item in entries)

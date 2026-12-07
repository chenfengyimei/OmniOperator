"""A completed reply enters the normal WorkWeb delivery workflow with an offline sender."""

from omni.domain.delivery import DeliveryResult
from omni_test_support.v2.v2_delivery_helpers import FakePort
from playwright.sync_api import expect

from test_workweb_ui import LocalModel, _serve_workweb, configure_fixture_model, wait_workweb_json


class AmbiguousPort(FakePort):
    async def send(self, message):
        self.calls.append(message)
        return DeliveryResult("unknown", message.fingerprint, error_code="fixture_unknown")


def register_draft(page, server, target):
    origin, token = server
    headers = {"Authorization": "Bearer " + token}
    agent = configure_fixture_model(page, origin, token)[0]
    base = f"{origin}/api/v1/agents/{agent['id']}"
    channel = page.request.post(
        base + "/configurations",
        headers=headers,
        data={
            "kind": "channel",
            "name": "离线发送替身",
            "enabled": True,
            "value": {"driver": "qq", "account": "account-one", "credential_ref": "fixture/key"},
        },
    )
    assert channel.ok, channel.text()
    page.goto(origin)
    expect(page.locator("#connection-status")).to_have_text("已连接实例")
    page.locator("#draft").fill("生成可投递的回复")
    page.get_by_role("button", name="发送", exact=True).click()
    reply = page.locator("#thread-log .message-assistant")
    expect(reply).to_contain_text("verified reply")
    reply.get_by_role("button", name="准备投递").click()
    expect(page.locator("#work-title")).to_have_text("投递")
    expect(page.locator("#delivery-message-preview")).to_contain_text("拟发送内容 verified reply")
    page.locator("#delivery-channel").select_option(channel.json()["id"])
    page.locator("#delivery-target").fill(target)
    source = page.locator("#delivery-message").input_value()
    with page.expect_response(
        lambda item: item.request.method == "POST" and item.url.endswith("/deliveries")
    ) as pending:
        page.get_by_role("button", name="保存待批准").click()
    result = pending.value
    assert result.ok, result.text()
    row = result.json()
    assert row["message_id"] == source and row["state"] == "awaiting_approval"
    expect(page.locator("#delivery-detail")).to_contain_text("等待审批")
    return f"{base}/deliveries/{row['id']}", headers, row


def approve(page, path, row):
    page.locator("#delivery-approve").click()
    confirmation = page.locator("#delivery-confirm")
    expect(confirmation).to_contain_text(row["target"])
    expect(confirmation).to_contain_text("verified reply")
    expect(confirmation.get_by_role("button", name="返回")).to_be_focused()
    with page.expect_response(lambda item: item.url == path + "/decision") as pending:
        confirmation.get_by_role("button", name="批准外发", exact=True).click()
    assert pending.value.ok, pending.value.text()
    assert pending.value.request.post_data_json == {
        "allowed": True,
        "revision": row["revision"],
        "fingerprint": row["fingerprint"],
    }


def wait_delivery(page, path, headers, expected):
    wait_workweb_json(page.request, path, headers, lambda value: value["state"] == expected, timeout=15)
    page.locator("#delivery-refresh").click()


def test_message_delivery_approval_receipt_and_archive(ui_browser, tmp_path):
    port = FakePort()
    with (
        _serve_workweb(tmp_path, LocalModel(), delivery_ports={"qq": port}) as server,
        ui_browser.new_context(viewport={"width": 390, "height": 844}) as context,
    ):
        page = context.new_page()
        path, headers, row = register_draft(page, server, "fixture:one")
        assert not port.calls
        approve(page, path, row)
        wait_delivery(page, path, headers, "sent")
        expect(page.locator("#delivery-detail")).to_contain_text("服务方已接收")
        expect(page.locator("#delivery-attempts")).to_contain_text("fixture-receipt")
        assert len(port.calls) == 1
        page.locator("#delivery-archive").click()
        page.locator("#delivery-confirm").get_by_role("button", name="确认归档").click()
        expect(page.locator("#delivery-status")).to_have_text("已归档。")
        expect(page.locator("#delivery-details")).to_be_hidden()
        page.locator("#delivery-archived").check()
        page.locator("#delivery-list").select_option(row["id"])
        expect(page.locator("#delivery-detail")).to_contain_text("已归档")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_unknown_delivery_keeps_original_receipt_and_requires_review(ui_browser, tmp_path):
    port = AmbiguousPort()
    with (
        _serve_workweb(tmp_path, LocalModel(), delivery_ports={"qq": port}) as server,
        ui_browser.new_context() as context,
    ):
        page = context.new_page()
        path, headers, row = register_draft(page, server, "fixture:unknown")
        approve(page, path, row)
        wait_delivery(page, path, headers, "unknown")
        expect(page.locator("#delivery-detail")).to_contain_text("结果未知")
        expect(page.locator("#delivery-copy")).to_be_disabled()
        read = page.request.get(path, headers=headers).json()
        page.locator("#delivery-resolution").select_option("confirmed_not_sent")
        page.locator("#delivery-evidence").fill("在隔离对端核对，收到零条消息")
        page.get_by_role("button", name="核查未知结果").click()
        with page.expect_response(lambda item: item.url == path + "/review") as pending:
            page.locator("#delivery-confirm").get_by_role("button", name="登记核查").click()
        assert pending.value.ok, pending.value.text()
        assert pending.value.request.post_data_json["fingerprint"] == read["review_fingerprint"]
        expect(page.locator("#delivery-detail")).to_contain_text("已确认未发送")
        expect(page.locator("#delivery-attempts")).to_contain_text("fixture_unknown")
        expect(page.locator("#delivery-approve")).to_be_disabled()
        assert len(port.calls) == 1


def test_rejection_and_cancel_never_dispatch_the_original_reply(ui_browser, tmp_path):
    port = FakePort()
    with (
        _serve_workweb(tmp_path, LocalModel(), delivery_ports={"qq": port}) as server,
        ui_browser.new_context() as context,
    ):
        page = context.new_page()
        path, headers, row = register_draft(page, server, "fixture:reject")
        page.locator("#delivery-reject").click()
        with page.expect_response(lambda item: item.url == path + "/decision") as pending:
            page.locator("#delivery-confirm").get_by_role("button", name="拒绝外发").click()
        assert pending.value.ok, pending.value.text()
        assert pending.value.request.post_data_json["allowed"] is False
        expect(page.locator("#delivery-detail")).to_contain_text("已拒绝")

        second = page.request.post(
            path.rsplit("/", 1)[0],
            headers=headers,
            data={
                "message_id": row["message_id"],
                "config_id": row["config_id"],
                "target": "fixture:cancel",
                "key": "delivery-cancel-fixture",
            },
        )
        assert second.ok, second.text()
        other = second.json()
        page.locator("#delivery-refresh").click()
        page.locator("#delivery-list").select_option(other["id"])
        page.locator("#delivery-cancel").click()
        page.locator("#delivery-confirm").get_by_role("button", name="确认取消").click()
        expect(page.locator("#delivery-detail")).to_contain_text("已取消")
        expect(page.locator("#delivery-attempts-status")).to_have_text("尚未登记派发尝试。")
        assert not port.calls

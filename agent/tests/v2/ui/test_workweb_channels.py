"""QQ and Bilibili use the WorkWeb owner controls and isolated transports."""

import json

from omni.domain.contracts import BusinessError
from omni.domain.delivery import DeliveryResult
from omni_test_support.v2.bilibili import FORM, MENTIONS, TEXT, URL, Gateway, Model, Secrets
from omni_test_support.v2.v2_delivery_helpers import FakePort
from playwright.sync_api import expect

from test_workweb_ui import LocalModel, _serve_workweb, configure_fixture_model, wait_workweb_json


def configured_agent(page, server):
    origin, token = server
    agent = configure_fixture_model(page, origin, token)[0]
    return f"{origin}/api/v1/agents/{agent['id']}", {"Authorization": "Bearer " + token}


def configure_channel(page, base, headers, fields):
    response = page.request.post(base + "/configurations", headers=headers, data=fields)
    assert response.ok, response.text()
    return response.json()


def enter(page, server):
    page.goto(server[0])
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def open_channel(page, name):
    page.locator("#open-tools").click()
    page.locator(f'#files-media-entry [data-page="{name}"]').click()
    expect(page.locator(f"#{name}-section")).to_be_visible()
    expect(page.locator(f"#{name}-panel-status")).to_be_empty()


def test_qq_grant_edit_and_pause_then_prefill_delivery(ui_browser, tmp_path):
    sender = FakePort()
    with (
        _serve_workweb(tmp_path, LocalModel(), delivery_ports={"qq": sender}) as server,
        ui_browser.new_context(viewport={"width": 390, "height": 844}) as context,
    ):
        page = context.new_page()
        base, headers = configured_agent(page, server)
        name = "隔离 QQ 通道"
        value = {"driver": "qq", "account": "456", "credential_ref": "fixture/qq", "endpoint": "ws://127.0.0.1:3001"}
        channel = configure_channel(
            page,
            base,
            headers,
            {
                "kind": "channel",
                "name": name,
                "value": value,
                "enabled": False,
            },
        )
        enter(page, server)
        open_channel(page, "qq")
        expect(page.locator("#qq-config-options option")).to_have_count(1)
        page.locator("#qq-config").fill(channel["id"])
        page.locator("#qq-peer").fill("123")
        page.locator("#qq-enabled").check()
        page.locator("#qq-save").click()
        expect(page.locator("#qq-draft-status")).to_contain_text("已载入修订 1")
        expect(page.locator("#qq-config")).to_be_disabled()
        page.locator("#qq-persona").fill("更新后的隔离会话人设")
        page.locator("#qq-enabled").uncheck()
        page.locator("#qq-save").click()
        expect(page.locator("#qq-draft-status")).to_contain_text("已载入修订 2")
        binding = page.request.get(base + "/qq/bindings", headers=headers).json()["items"][0]
        assert binding["enabled"] is False and binding["persona"] == "更新后的隔离会话人设"
        state = page.request.get(base + "/qq/status", headers=headers).json()
        assert state["health"]["listeners"] == 0
        update = page.request.put(
            base + "/configurations/" + channel["id"],
            headers=headers,
            data={
                "name": name,
                "value": value,
                "revision": channel["revision"],
                "enabled": True,
            },
        )
        assert update.ok, update.text()
        page.locator("#qq-open-delivery").click()
        expect(page.locator("#work-title")).to_have_text("投递")
        expect(page.locator("#delivery-channel")).to_have_value(channel["id"])
        expect(page.locator("#delivery-target")).to_have_value("private:123")
        expect(page.locator("#delivery-create")).to_be_disabled()
        assert not sender.calls
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


class ChannelGateway(Gateway):
    pause_next = False

    async def read(self, configuration, operation, target, limit=10):
        if self.pause_next:
            self.pause_next = False
            raise BusinessError("bilibili_risk_code", "Fixture risk result", status=403, detail=12015)
        return {**await super().read(configuration, operation, target, limit), "limit": limit}

    async def send(self, message):
        self.calls.append(message)
        return DeliveryResult("sent", message.fingerprint, receipt_id="publication-fixture")


def test_bilibili_account_read_pause_resume_and_publication_approval(ui_browser, tmp_path):
    gateway = ChannelGateway()
    with (
        _serve_workweb(
            tmp_path,
            Model(),
            bilibili_backend=gateway,
            credential_backend=Secrets(),
        ) as server,
        ui_browser.new_context() as context,
    ):
        page = context.new_page()
        base, headers = configured_agent(page, server)
        channel = configure_channel(
            page,
            base,
            headers,
            {
                "kind": "channel",
                "name": "隔离 B 站账号",
                "enabled": True,
                "value": {"driver": "bilibili", "account": "456", "credential_ref": "fixture/bili"},
            },
        )
        registration = page.request.post(
            server[0] + "/api/v1/credentials/register",
            headers=headers,
            data={"reference": "fixture/bili"},
        )
        assert registration.ok, registration.text()
        enter(page, server)
        open_channel(page, "bilibili")
        page.locator("#bili-config").fill(channel["id"])
        page.locator("#bili-read-limit").fill("3")
        page.get_by_role("button", name="核验并读取").click()
        expect(page.locator("#bili-read-result")).to_contain_text('"uid": "456"')
        expect(page.locator("#bili-read-result")).to_contain_text('"limit": 3')

        gateway.pause_next = True
        page.locator("#bili-read-operation").select_option("video")
        page.locator("#bili-read-target").fill(URL.rsplit("/", 1)[-1])
        page.get_by_role("button", name="核验并读取").click()
        expect(page.locator("#bili-read-status")).to_contain_text("bilibili_risk_paused")
        page.get_by_text("页面规则与风险状态", exact=True).click()
        page.locator("#bili-risk-read").click()
        expect(page.locator("#bili-risk-status")).to_contain_text("已暂停")
        page.locator("#bili-risk-resume").click()
        confirm = page.locator("#bili-risk-confirm")
        expect(confirm.get_by_role("button", name="返回")).to_be_focused()
        confirm.get_by_role("button", name="确认恢复").click()
        expect(page.locator("#bili-risk-status")).to_contain_text("已恢复")
        page.locator("#bili-load-profile").click()
        expect(page.locator("#bili-profile-fields")).to_be_enabled()
        page.locator("#bili-forms").fill(json.dumps({"comment": FORM}))
        page.locator("#bili-enabled").check()
        page.get_by_role("button", name="保存规则修订").click()
        expect(page.locator("#bili-profile-status")).to_contain_text("已载入 · 修订 1")

        page.locator('[data-page="conversation"]').click()
        page.locator("#draft").fill("拟稿供逐次批准")
        page.get_by_role("button", name="发送", exact=True).click()
        reply = page.locator("#thread-log .message-assistant")
        expect(reply).to_contain_text(TEXT.splitlines()[0])
        reply.get_by_role("button", name="准备 B 站发布").click()
        expect(page.locator("#bili-compose")).to_have_attribute("open", "")
        page.locator("#bili-target").fill(URL)
        page.locator("#bili-mentions").fill(json.dumps(MENTIONS))
        with page.expect_response(
            lambda response: response.request.method == "POST" and response.url.endswith("/bilibili/publications")
        ) as pending:
            page.locator("#bili-prepare").click()
        assert pending.value.ok, pending.value.text()
        record = pending.value.json()["deliveries"][0]
        expect(page.locator("#bili-publication-status")).to_contain_text("发布意图已保存")
        assert not gateway.calls
        page.locator("#bili-open-delivery").click()
        expect(page.locator("#delivery-detail")).to_contain_text("等待审批")
        page.locator("#delivery-approve").click()
        decision = page.locator("#delivery-confirm")
        expect(decision).to_contain_text(URL)
        expect(decision).to_contain_text("Alice")
        decision.get_by_role("button", name="批准外发").click()
        wait_workweb_json(
            page.request, base + "/deliveries/" + record["id"], headers, lambda value: value["state"] == "sent"
        )
        page.locator("#delivery-refresh").click()
        expect(page.locator("#delivery-attempts")).to_contain_text("publication-fixture")
        assert len(gateway.calls) == 1

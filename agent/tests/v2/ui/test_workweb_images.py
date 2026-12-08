"""W04.2 图片附件的浏览器验收：上传登记、随消息附加、气泡展示。

链路拆两段验证：

- 附加与发送：真实实例 + 注入模型 + route 拦截 ``/turns`` 抓请求体——
  上传登记后草稿只显示尺寸与字节数（内容不进 DOM、不进存储），
  发送时 ``image_ids`` 随请求体携带，发送成功后草稿清空；
- 气泡展示：拦截 ``/messages`` 返回带 ``images`` 的消息行、拦截对象内容
  返回 PNG 字节——气泡显示缩略图与「图片 80 × 40」说明。

静态 ``/ui/`` 只演示界面；登记与回读必须用隔离实例验。
"""

from __future__ import annotations

import re

import json

from playwright.sync_api import expect

from omni_test_support.v2.images import png
from test_workweb_ui import configure_fixture_model, workweb_server  # noqa: F401 - fixtures


def _connect(page, origin, token):
    page.goto(f"{origin}/workweb/")
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#owner-token").fill(token)
    page.locator("#connect").click()
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def _open_dock(page):
    page.locator("#dock-more").click()
    expect(page.locator("#dock-extra")).to_be_visible()


def test_image_draft_travels_with_the_turn_and_clears(ui_browser, workweb_server):
    """上传登记进草稿，发送带 image_ids，成功后草稿清空、切换会话保留。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        settings = page.request.get(base + "/settings", headers=headers).json()
        profile_url = base + "/configurations/" + settings["value"]["model_profile_id"]
        profile = page.request.get(profile_url, headers=headers).json()
        assert page.request.put(
            profile_url,
            headers=headers,
            data={
                "name": profile["name"],
                "enabled": True,
                "revision": profile["revision"],
                "value": {**profile["value"], "model": "gpt-4o"},
                "image_policy": {"protocol": "openai_low", "per_call_limit": 4, "run_budget": 12},
            },
        ).ok
        _connect(page, origin, token)
        sent = []
        page.route(
            "**/api/v1/agents/*/turns",
            lambda route: (
                sent.append(route.request.post_data_json),
                route.continue_(),
            ),
        )
        _open_dock(page)
        page.locator("#image-file").set_input_files({"name": "source.png", "mimeType": "image/png", "buffer": png()})
        drafts = page.locator("#image-drafts")
        expect(drafts).to_contain_text("80 × 40")
        expect(drafts).to_contain_text("已登记，待附加")
        # 内容不进页面存储或 DOM：canary 只存在于实例的对象存储里。
        assert "private-image-canary" not in page.locator("#dock-extra").inner_text()
        assert "private-image-canary" not in page.evaluate("JSON.stringify({...localStorage, ...sessionStorage})")

        page.locator("#draft").fill("带图消息")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        assert sent and len(sent[-1].get("image_ids") or []) == 1, sent[-1]
        expect(drafts).to_be_hidden()
        page.wait_for_function("() => document.querySelector('.message-image-thumb')?.naturalWidth === 80")

        # 运行结束后读图片回执：预算用量、附加状态与免责句对齐旧工作台。
        expect(page.locator("#composer-status")).to_contain_text("图片请求次数 1/12", timeout=20000)
        expect(page.locator("#composer-status")).to_contain_text("已附加到完成的请求 1 次")
        expect(page.locator("#composer-status")).to_contain_text("这不代表模型已理解图片")

        # 16 MiB 前置拦截：超大文件不发起上传，草稿保持空（更多面板仍展开着）。
        page.locator("#image-file").set_input_files(
            {
                "name": "huge.png",
                "mimeType": "image/png",
                "buffer": b"\x89PNG\r\n\x1a\n" + b"\x00" * (16 * 1024 * 1024 + 1),
            }
        )
        expect(page.locator("#composer-status")).to_contain_text("16 MiB")
        expect(drafts).to_be_hidden()
    finally:
        context.close()


def test_message_bubble_shows_registered_images(ui_browser, workweb_server):
    """消息行携带 images 时气泡显示缩略图与尺寸说明。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)
        # 先真实建一次会话；空会话不拉取消息，拦截不生效。
        page.locator("#draft").fill("先建一次会话")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")

        def fake_messages(route):
            route.fulfill(
                json={
                    "items": [
                        {
                            "id": "visual-image-msg",
                            "role": "user",
                            "content": "看这张图",
                            "created_at": "2026-12-01T10:00:00+08:00",
                            "images": [
                                {
                                    "part_id": "part-1",
                                    "message_id": "visual-image-msg",
                                    "position": 0,
                                    "object_id": "0b1e6f2e-0000-4000-8000-000000000001",
                                    "width": 80,
                                    "height": 40,
                                    "media_type": "image/png",
                                    "bytes": len(png()),
                                }
                            ],
                        }
                    ]
                }
            )

        def fake_object(route):
            route.fulfill(status=200, content_type="image/png", body=png())

        page.route("**/api/v1/agents/*/sessions/*/messages*", fake_messages)
        page.route("**/api/v1/agents/*/objects/*/content", fake_object)
        page.reload()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        bubble = page.locator("#thread-log .message-user").first
        expect(bubble).to_contain_text("看这张图")
        expect(bubble).to_contain_text("图片 80 × 40")
        expect(page.locator(".message-image-thumb").first).to_be_visible()
        page.wait_for_function("() => document.querySelector('.message-image-thumb')?.naturalWidth > 0")
    finally:
        context.close()


def test_object_image_prepare_attaches_to_the_draft(ui_browser, workweb_server):
    """W11.3 视觉来源：实例对象的图片经「校验并附加到消息」进草稿并发送；
    非图片对象不显示按钮、API 直探 422；按钮随详情显隐。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        # 真实上传两类对象：真 PNG 与纯文本
        png_request = page.request.post(base + "/objects", headers={**headers, "Content-Type": "image/png"}, data=png())
        assert png_request.ok, png_request.text()
        image_object = png_request.json()
        text_request = page.request.post(
            base + "/objects", headers={**headers, "Content-Type": "text/markdown"}, data="# 不是图片".encode("utf-8")
        )
        assert text_request.ok, text_request.text()
        text_object = text_request.json()
        # 对象卡片只显示元数据（sha256 前 12 位等），不含 id——按 sha256 前缀定位。
        image_tag = image_object["sha256"][:12]
        text_tag = text_object["sha256"][:12]
        assert image_tag != text_tag, (image_object, text_object)
        assert text_object["media_type"] != "image/png", text_object
        # 非图片对象：API 直探 prepare 合同 422（内容不是可校验的图像）
        rejected = page.request.post(base + "/images/" + text_object["id"] + "/prepare", headers=headers)
        assert rejected.status == 422, rejected.text()
        assert "image_invalid" in rejected.text(), rejected.text()
        # fixture 模型默认无图像协议，带图发送前显式配置 image_policy（同上传专项）。
        settings = page.request.get(base + "/settings", headers=headers).json()
        profile_url = base + "/configurations/" + settings["value"]["model_profile_id"]
        profile = page.request.get(profile_url, headers=headers).json()
        put = page.request.put(
            profile_url,
            headers=headers,
            data={
                "name": profile["name"],
                "enabled": True,
                "revision": profile["revision"],
                "value": {**profile["value"], "model": "gpt-4o"},
                "image_policy": {"protocol": "openai_low", "per_call_limit": 4, "run_budget": 12},
            },
        )
        assert put.ok, put.text()

        _connect(page, origin, token)
        sent = []
        page.route(
            "**/api/v1/agents/*/turns",
            lambda route: (sent.append(route.request.post_data_json), route.continue_()),
        )

        # 打开工具与文件页对象区块，选中文本对象：不显示附加按钮
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#objects-section")).to_be_visible()
        text_card = page.locator("#objects-list article", has_text=text_tag)
        text_card.get_by_role("button", name="查看详情").click()
        expect(page.locator("#objects-detail")).to_contain_text("对象 " + text_object["id"])
        expect(page.locator("#objects-attach")).to_be_hidden()
        # 选中图片对象：按钮出现，点击走 prepare 校验并进图片草稿
        image_card = page.locator("#objects-list article", has_text=image_tag)
        image_card.get_by_role("button", name="查看详情").click()
        expect(page.locator("#objects-detail")).to_contain_text("对象 " + image_object["id"])
        attach = page.locator("#objects-attach")
        expect(attach).to_be_visible()
        attach.click()
        expect(page.locator("#objects-status")).to_contain_text("图片已校验登记")
        expect(page.locator("#objects-status")).to_contain_text("随下一条消息附加")
        # 切回主会话：草稿区出现登记行，发送带 image_ids
        page.get_by_role("navigation", name="工作区").get_by_role("button", name="主会话", exact=True).click()
        expect(page.locator("#draft")).to_be_visible()
        _open_dock(page)
        drafts = page.locator("#image-drafts")
        expect(drafts).to_contain_text("80 × 40")
        page.locator("#draft").fill("看这张图")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply", timeout=30000)
        assert sent and len(sent[-1].get("image_ids") or []) == 1, sent[-1]
        expect(drafts).to_be_hidden()
        # 重复附加同一对象：如实提示已在校验列表，不重复登记。
        # 该对象此前已选中，按钮文案为「刷新详情」而非「查看详情」。
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#objects-section")).to_be_visible()
        image_card_again = page.locator("#objects-list article", has_text=image_tag)
        expect(image_card_again).to_have_count(1, timeout=15000)
        image_card_again.get_by_role("button", name=re.compile("查看详情|刷新详情")).click()
        # 再次附加同一对象：发送后草稿已清空，这是一次新的合法登记（prepare 幂等）。
        page.locator("#objects-attach").click()
        expect(page.locator("#objects-status")).to_contain_text("图片已校验登记")
        expect(page.locator("#objects-status")).to_contain_text("随下一条消息附加")
    finally:
        context.close()


def test_vision_subagent_compose_entry_prefills(ui_browser, workweb_server):
    """W11.3 视觉子代理：compose 会话入口按参数预填草稿，不自动发送。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)
        page.locator("#open-directory").click()
        page.locator('[data-feature="vision.subagent"]').click()
        expect(page.locator("#directory-detail-title")).to_have_text("视觉子代理")
        detail = page.locator("#directory-detail-body")
        expect(detail).to_contain_text("没有独立 HTTP 合同")
        form = page.locator(".directory-compose")
        inputs = form.get_by_role("textbox")
        expect(inputs).to_have_count(2)
        inputs.nth(0).fill("这张截图里的报错是什么")
        form.get_by_role("button", name="在主会话发起").click()
        expect(page.locator("#draft")).to_have_value(
            "请用视觉子代理分析附加的图片，回答：这张截图里的报错是什么（无补充说明）。回读结论与依据。"
        )
        assert page.locator("#thread-log .message-user").count() == 0
    finally:
        context.close()


def test_parallel_prepare_and_upload_keep_the_latest_draft(ui_browser, workweb_server):
    origin, token = workweb_server
    with ui_browser.new_context(viewport={"width": 390, "height": 844}) as context:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        uploaded = page.request.post(
            base + "/objects",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "image/png"},
            data=png(),
        )
        assert uploaded.ok, uploaded.text()
        row = uploaded.json()
        _connect(page, origin, token)
        page.get_by_role("button", name="会话与工作").click()
        page.get_by_role("button", name="工具与文件", exact=True).click()
        card = page.locator("#objects-list article", has_text=row["sha256"][:12])
        card.get_by_role("button", name="查看详情").click()
        expect(page.locator("#objects-detail")).to_contain_text(row["id"])
        held = []
        endpoint = f"**/images/{row['id']}/prepare"
        page.route(endpoint, lambda route: held.append(route))
        page.locator("#objects-attach").click()
        page.get_by_role("button", name="会话与工作").click()
        page.get_by_role("navigation", name="工作区").get_by_role("button", name="主会话", exact=True).click()
        _open_dock(page)
        page.locator("#image-file").set_input_files(
            {"name": "second.png", "mimeType": "image/png", "buffer": png((96, 48))}
        )
        drafts = page.locator("#image-drafts")
        expect(drafts).to_contain_text("96 × 48")
        assert len(held) == 1
        page.locator("#dock-more").click()
        with page.expect_response(endpoint) as pending:
            held[0].continue_()
        assert pending.value.ok
        expect(drafts.get_by_role("listitem")).to_have_count(2)
        expect(drafts).to_contain_text("80 × 40")
        expect(drafts).to_contain_text("96 × 48")

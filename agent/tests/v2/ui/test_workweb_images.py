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
        assert page.request.put(profile_url, headers=headers, data={
            "name": profile["name"], "enabled": True, "revision": profile["revision"],
            "value": {**profile["value"], "model": "gpt-4o"},
            "image_policy": {"protocol": "openai_low", "per_call_limit": 4, "run_budget": 12},
        }).ok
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
        page.locator("#image-file").set_input_files(
            {"name": "source.png", "mimeType": "image/png", "buffer": png()}
        )
        drafts = page.locator("#image-drafts")
        expect(drafts).to_contain_text("80 × 40")
        expect(drafts).to_contain_text("已登记，待附加")
        # 内容不进页面存储或 DOM：canary 只存在于实例的对象存储里。
        assert "private-image-canary" not in page.locator("#dock-extra").inner_text()
        assert "private-image-canary" not in page.evaluate(
            "JSON.stringify({...localStorage, ...sessionStorage})"
        )

        page.locator("#draft").fill("带图消息")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        assert sent and len(sent[-1].get("image_ids") or []) == 1, sent[-1]
        expect(drafts).to_be_hidden()

        # 运行结束后读图片回执：预算用量、附加状态与免责句对齐旧工作台。
        expect(page.locator("#composer-status")).to_contain_text(
            "图片请求次数 1/12", timeout=20000
        )
        expect(page.locator("#composer-status")).to_contain_text("已附加到完成的请求 1 次")
        expect(page.locator("#composer-status")).to_contain_text("这不代表模型已理解图片")

        # 16 MiB 前置拦截：超大文件不发起上传，草稿保持空（更多面板仍展开着）。
        page.locator("#image-file").set_input_files(
            {"name": "huge.png", "mimeType": "image/png",
             "buffer": b"\x89PNG\r\n\x1a\n" + b"\x00" * (16 * 1024 * 1024 + 1)}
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
            route.fulfill(json={"items": [{
                "id": "visual-image-msg",
                "role": "user",
                "content": "看这张图",
                "created_at": "2026-12-01T10:00:00+08:00",
                "images": [{
                    "part_id": "part-1", "message_id": "visual-image-msg",
                    "position": 0, "object_id": "0b1e6f2e-0000-4000-8000-000000000001",
                    "width": 80, "height": 40, "media_type": "image/png", "bytes": len(png()),
                }],
            }]})

        def fake_object(route):
            route.fulfill(status=200, content_type="image/png", body=png())

        page.route("**/api/v1/agents/*/sessions/*/messages", fake_messages)
        page.route("**/api/v1/agents/*/objects/*/content", fake_object)
        page.reload()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        bubble = page.locator("#thread-log .message-user").first
        expect(bubble).to_contain_text("看这张图")
        expect(bubble).to_contain_text("图片 80 × 40")
        expect(page.locator(".message-image-thumb").first).to_be_visible()
    finally:
        context.close()

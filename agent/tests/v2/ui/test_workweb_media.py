"""Official WorkWeb entry uses the owner media routes with isolated local substitutes."""

from omni_test_support.v2.media_ui import BV, CHANNEL, FakeProcessor, serve_media, wait_job_done, wait_job_id
from omni_test_support.v2.media_ui import media_server as media_server
from playwright.sync_api import expect


def open_media(page, origin, feature):
    page.goto(origin)
    expect(page).to_have_url(origin + "/workweb/")
    expect(page.locator("#connection-status")).to_have_text("已连接实例")
    page.get_by_role("button", name="全部功能").click()
    page.locator(f'[data-feature="{feature}"]').click()
    page.get_by_role("button", name="进入面板").click()
    expect(page.locator("#media-title")).to_be_focused()
    expect(page.locator("#media-status")).to_contain_text("还没有媒体来源")
    expect(page.locator("#media-title")).to_be_in_viewport()


def test_media_upload_windows_and_cancel(ui_browser, tmp_path):
    processor = FakeProcessor()
    with (
        serve_media(tmp_path, processor) as (origin, token),
        ui_browser.new_context(viewport={"width": 390, "height": 844}) as context,
    ):
        page = context.new_page()
        headers = {"Authorization": "Bearer " + token}
        agent = page.request.get(origin + "/api/v1/agents", headers=headers).json()["items"][0]["id"]
        base = f"{origin}/api/v1/agents/{agent}"
        open_media(page, origin, "media.upload")
        page.locator("#media-upload-file").set_input_files(
            {"name": "fixture.wav", "mimeType": "audio/wav", "buffer": b"isolated-audio"}
        )
        page.locator("#media-upload-title").fill("本地采访")
        page.get_by_role("button", name="上传并登记").click()
        expect(page.locator("#media-status")).to_contain_text("已登记来源")
        expect(page.locator("#media-source-detail")).to_contain_text("本地采访")
        source = page.locator("#media-source-list").input_value()
        expect(page.locator("#media-operation")).to_have_value("transcribe")
        expect(page.locator("#media-operation option[value='frames']")).to_have_attribute("disabled", "")
        page.get_by_role("button", name="提交媒体作业").click()
        job = wait_job_id(page, base, headers, source, "transcribe")
        assert wait_job_done(page, base, headers, job)["state"] == "done"
        page.locator("#media-window-length").fill("19")
        page.get_by_role("button", name="读取最新转写").click()
        expect(page.locator("#media-window-text")).to_contain_text("你好世界")
        page.get_by_role("button", name="下一段").click()
        expect(page.locator("#media-window-text")).to_contain_text("19–38")
        expect(page.locator("#media-window-text")).to_contain_text("第二句锚点")
        page.get_by_role("button", name="上一段").click()
        expect(page.locator("#media-window-text")).to_contain_text("你好世界")

        processor.hang = True
        page.get_by_role("button", name="提交媒体作业").click()
        expect(page.locator("#media-status")).to_contain_text("作业已受理")
        active_id = page.locator("#media-job-list").input_value()
        assert active_id and active_id != job
        page.get_by_role("button", name="取消所选作业").click()
        expect(page.locator("#media-job-detail")).to_contain_text("已取消")
        expect(page.locator("#media-cancel")).to_be_disabled()
        assert page.request.get(base + "/media/jobs/" + active_id, headers=headers).json()["state"] == "cancelled"
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_media_register_frames_probe_and_delete(ui_browser, media_server):
    origin, token = media_server
    with ui_browser.new_context(viewport={"width": 1440, "height": 900}) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        headers = {"Authorization": "Bearer " + token}
        agent = page.request.get(origin + "/api/v1/agents", headers=headers).json()["items"][0]["id"]
        base = f"{origin}/api/v1/agents/{agent}"
        result = page.request.post(
            base + "/configurations",
            headers=headers,
            data={"kind": "channel", "name": "Bili fixture", "enabled": True, "value": CHANNEL},
        )
        assert result.ok, result.text()
        open_media(page, origin, "media.sources")
        page.locator("#media-config").select_option(result.json()["id"])
        page.locator("#media-target").fill(BV)
        page.get_by_role("button", name="登记 B 站来源").click()
        expect(page.locator("#media-source-detail")).to_contain_text(BV)
        source = page.locator("#media-source-list").input_value()
        page.locator("#media-operation").select_option("frames")
        page.locator("#media-frame-count").fill("3")
        page.get_by_role("button", name="提交媒体作业").click()
        job = wait_job_id(page, base, headers, source, "frames")
        assert wait_job_done(page, base, headers, job)["state"] == "done"
        page.get_by_role("button", name="读取最新帧拼图").click()
        expect(page.locator("#media-frame-image")).to_be_visible()
        page.wait_for_function("() => document.querySelector('#media-frame-image').naturalWidth > 0")
        expect(page.locator("#media-frame-description")).to_contain_text("3 帧")
        page.get_by_role("button", name="检查本地组件").click()
        expect(page.locator("#media-processor-status")).to_have_text("组件齐备")

        delete = page.get_by_role("button", name="删除所选来源")
        delete.click()
        dialog = page.get_by_role("dialog")
        expect(dialog.get_by_role("button", name="取消")).to_be_focused()
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        assert page.request.get(base + "/media/sources/" + source, headers=headers).ok
        delete.click()
        dialog.get_by_role("button", name="删除", exact=True).click()
        expect(page.locator("#media-status")).to_have_text("来源已删除。")
        expect(page.locator("#media-frame-image")).to_be_hidden()
        assert page.request.get(base + "/media/sources/" + source, headers=headers).status == 404
        page.get_by_role("button", name="返回工具与文件", exact=True).click()
        page.get_by_role("button", name="打开媒体面板", exact=True).click()
        expect(page.locator("#work-title")).to_have_text("媒体")
        expect(page.locator("#media-status")).to_have_text("来源已删除。")
        assert not errors

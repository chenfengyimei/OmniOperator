"""人物常驻文档与擦除（WorkWeb 工具与文件页人物与账号区块，W08.2）。

三项覆盖：
1. 档案/常驻文档保存与修订回读；外部先改后旧快照提交 409：草稿保留、重读后以最新修订再提交；清空正文保存即清除文档；修订历史复用「来源与修订」对话框。
2. 从已上传对象导入（含脏草稿拦截、未选对象拦截、非 UTF-8 与超限 422）。
3. 擦除人物：所有者受保护、确认框默认取消与 Esc、快照修订 409 后重读再擦、擦除后列表与详情回读清理。
"""

from __future__ import annotations

import time

import pytest
from omni_test_support.v2.http import LocalModel
from playwright.sync_api import expect
from test_workweb_people import create_person_api, headers, open_people
from test_workweb_ui import _serve_workweb, configure_fixture_model


@pytest.fixture
def docs_server(tmp_path):
    """与 workweb_server 相同的隔离实例；常驻文档不需要本地向量。"""
    with _serve_workweb(tmp_path, LocalModel()) as value:
        yield value


def upload_object(page, base, token, payload: bytes, media="text/plain"):
    uploaded = page.request.post(base + "/objects", headers=headers(token) | {"Content-Type": media}, data=payload)
    assert uploaded.status == 201, uploaded.text()
    return uploaded.json()["id"]


def wait_doc_history_ready(page):
    """来源与修订对话框按需回读；轮询至出现修订条目或超时。"""
    deadline = time.monotonic() + 120
    while True:
        try:
            expect(page.locator("#memory-source-history li").first).to_be_visible(timeout=800)
            return
        except AssertionError:
            if time.monotonic() >= deadline:
                raise


def test_person_documents_save_conflict_clear_and_history(docs_server, ui_browser):
    """保存回读、409 留草稿并以最新修订再提交、清空即清除、历史对话框回读。"""
    origin, token = docs_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        logs = []
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        person = create_person_api(page, base, token, "文档人物")
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_people(page)
        page.locator("#people-select").select_option(person["id"])
        expect(page.locator("#doc-profile-status")).to_contain_text("还没有这份文档")
        # 保存档案正文并回读
        page.locator("#doc-profile-content").fill("背景：长期合作的测试伙伴。")
        expect(page.locator("#doc-profile-discard")).to_be_visible()
        page.locator("#doc-profile-save").click()
        expect(page.locator("#doc-profile-status")).to_contain_text("已保存，修订 1")
        expect(page.locator("#doc-profile-discard")).to_be_hidden()
        doc = page.request.get(base + "/people/" + person["id"] + "/documents/profile", headers=headers(token)).json()
        assert doc["content"] == "背景：长期合作的测试伙伴。" and doc["revision"] == 1, doc
        # 写脏草稿；外部先用正确快照保存（修订 1→2）
        page.locator("#doc-profile-content").fill("背景：长期合作的测试伙伴，偏好周报。")
        external = page.request.put(
            base + "/people/" + person["id"] + "/documents/profile",
            headers=headers(token),
            data={
                "content": "外部先改的正文。",
                "entry_id": doc["entry_id"],
                "revision": doc["revision"],
            },
        )
        assert external.status == 200, external.text()
        # 旧快照提交 → 409：草稿保留
        page.locator("#doc-profile-save").click()
        expect(page.locator("#doc-profile-status")).to_contain_text("文档已被其他人修改，草稿已保留")
        expect(page.locator("#doc-profile-content")).to_have_value("背景：长期合作的测试伙伴，偏好周报。")
        # 刷新回读：草稿保留、基准随服务端刷新并如实提示
        page.locator("#people-refresh").click()
        page.locator("#people-select").select_option(person["id"])
        expect(page.locator("#doc-profile-content")).to_have_value("背景：长期合作的测试伙伴，偏好周报。")
        expect(page.locator("#doc-profile-status")).to_contain_text("你的草稿保留；再次保存将以最新修订提交")
        # 再次保存以最新修订提交成功
        page.locator("#doc-profile-save").click()
        expect(page.locator("#doc-profile-status")).to_contain_text("已保存，修订 3")
        doc = page.request.get(base + "/people/" + person["id"] + "/documents/profile", headers=headers(token)).json()
        assert doc["content"] == "背景：长期合作的测试伙伴，偏好周报。" and doc["revision"] == 3, doc
        # 放弃草稿回读服务端
        page.locator("#doc-profile-content").fill("未提交的另一版。")
        expect(page.locator("#doc-profile-discard")).to_be_visible()
        page.locator("#doc-profile-discard").click()
        expect(page.locator("#doc-profile-content")).to_have_value("背景：长期合作的测试伙伴，偏好周报。")
        # 修订历史复用来源与修订对话框
        page.locator("#doc-profile-history").click()
        expect(page.locator("#memory-source-dialog")).to_be_visible()
        wait_doc_history_ready(page)
        expect(page.locator("#memory-source-history")).to_contain_text("修订 3")
        page.locator("#memory-source-close").click()
        expect(page.locator("#memory-source-dialog")).not_to_be_visible()
        # 清空正文保存即清除文档
        page.locator("#doc-profile-content").fill("")
        page.locator("#doc-profile-save").click()
        expect(page.locator("#doc-profile-status")).to_contain_text("文档已清除")
        expect(page.locator("#doc-profile-history")).to_be_disabled()
        doc = page.request.get(base + "/people/" + person["id"] + "/documents/profile", headers=headers(token)).json()
        assert doc["entry_id"] is None and doc["revision"] == 0 and doc["content"] == "", doc

    finally:
        context.close()


def test_person_document_import_and_limits(docs_server, ui_browser):
    """对象导入成功回读；未选对象与脏草稿被拦截；非 UTF-8 与超限对象 422 如实提示。"""
    origin, token = docs_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        person = create_person_api(page, base, token, "导入人物")
        good = upload_object(page, base, token, "导入的常驻资料正文".encode("utf-8"))
        bad = upload_object(page, base, token, b"\xff\xfe\x00bad")
        big = upload_object(page, base, token, b"x" * 32001)
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_people(page)
        page.locator("#people-select").select_option(person["id"])
        # 未选对象被拦截
        page.locator("#person-doc-import-save").click()
        expect(page.locator("#person-doc-import-status")).to_contain_text("请选择要导入的文件对象")
        # 导入到常驻资料并回读
        page.locator("#person-doc-kind").select_option("resident")
        page.locator("#person-doc-object").select_option(good)
        page.locator("#person-doc-import-save").click()
        expect(page.locator("#person-doc-import-status")).to_contain_text("导入完成")
        expect(page.locator("#doc-resident-status")).to_contain_text("已导入，修订 1")
        expect(page.locator("#doc-resident-content")).to_have_value("导入的常驻资料正文")
        doc = page.request.get(base + "/people/" + person["id"] + "/documents/resident", headers=headers(token)).json()
        assert doc["content"] == "导入的常驻资料正文" and doc["revision"] == 1, doc
        # 脏草稿拦截导入
        page.locator("#doc-resident-content").fill("未保存的草稿")
        page.locator("#person-doc-object").select_option(good)
        page.locator("#person-doc-import-save").click()
        expect(page.locator("#person-doc-import-status")).to_contain_text("有未保存草稿")
        page.locator("#doc-resident-discard").click()
        expect(page.locator("#doc-resident-content")).to_have_value("导入的常驻资料正文")
        # 非 UTF-8 对象 422
        page.locator("#person-doc-object").select_option(bad)
        page.locator("#person-doc-import-save").click()
        expect(page.locator("#person-doc-import-status")).to_contain_text("UTF-8")
        # 超限对象 422
        page.locator("#person-doc-object").select_option(big)
        page.locator("#person-doc-import-save").click()
        expect(page.locator("#person-doc-import-status")).to_contain_text("32000 字节")
        doc = page.request.get(base + "/people/" + person["id"] + "/documents/resident", headers=headers(token)).json()
        assert doc["content"] == "导入的常驻资料正文", doc
    finally:
        context.close()


def test_person_erase_flow(docs_server, ui_browser):
    """所有者受保护；确认框默认取消与 Esc；快照修订 409 后重读再擦；擦除后回读清理。"""
    origin, token = docs_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        owner = page.request.get(base + "/people?limit=1", headers=headers(token)).json()["items"][0]
        person = create_person_api(page, base, token, "待擦除人物")
        bound = page.request.post(
            base + "/people/" + person["id"] + "/accounts",
            headers=headers(token),
            data={"channel": "qq", "external_id": "erase-1"},
        )
        assert bound.status == 201, bound.text()
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_people(page)
        page.locator("#people-refresh").click()
        # 所有者：勾选不可用、按钮禁用
        page.locator("#people-select").select_option(owner["id"])
        expect(page.locator("#person-erase-consent")).to_be_disabled()
        expect(page.locator("#person-erase")).to_be_disabled()
        # 非所有者：勾选后按钮可用，确认框默认取消
        page.locator("#people-select").select_option(person["id"])
        expect(page.locator("#person-rename-name")).to_have_value("待擦除人物")
        page.locator("#person-erase-consent").check()
        page.locator("#person-erase").click()
        expect(page.locator("#person-erase-dialog")).to_be_visible()
        expect(page.locator("#person-erase-copy")).to_contain_text("待擦除人物")
        page.locator("#person-erase-cancel").click()
        expect(page.locator("#person-erase-dialog")).not_to_be_visible()
        assert page.request.get(base + "/people/" + person["id"], headers=headers(token)).status == 200
        # Esc 关闭同样不删除
        page.locator("#person-erase").click()
        expect(page.locator("#person-erase-dialog")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#person-erase-dialog")).not_to_be_visible()
        # 外部先改（绑定账号已推进人物修订，取服务端最新值）：旧快照擦除 409 框内提示，不删除
        current = page.request.get(base + "/people/" + person["id"], headers=headers(token)).json()
        external = page.request.put(
            base + "/people/" + person["id"],
            headers=headers(token),
            data={"name": "外部改过名", "revision": current["revision"]},
        )
        assert external.status == 200, external.text()
        page.locator("#person-erase").click()
        page.locator("#person-erase-confirm").click()
        expect(page.locator("#person-erase-status")).to_contain_text("人物已被其他人修改或受保护")
        assert page.request.get(base + "/people/" + person["id"], headers=headers(token)).status == 200
        page.locator("#person-erase-cancel").click()
        # 重读后再擦：列表与详情清理，账号级联解除，服务端 404
        page.locator("#people-refresh").click()
        page.locator("#people-select").select_option(person["id"])
        expect(page.locator("#person-rename-name")).to_have_value("外部改过名")
        page.locator("#person-erase-consent").check()
        page.locator("#person-erase").click()
        page.locator("#person-erase-confirm").click()
        expect(page.locator("#person-erase-dialog")).not_to_be_visible()
        expect(page.locator("#people-status")).to_contain_text("已擦除人物「外部改过名」")
        assert page.request.get(base + "/people/" + person["id"], headers=headers(token)).status == 410
        accounts = page.request.get(base + "/people/" + person["id"] + "/accounts", headers=headers(token))
        assert accounts.status == 410, accounts.status
        rows = page.request.get(base + "/people?limit=100", headers=headers(token)).json()["items"]
        assert all(row["id"] != person["id"] for row in rows), rows
        # 界面选项同步移除，选中回落到其余人物
        values = page.locator("#people-select option").evaluate_all("els => els.map(e => e.value)")
        assert person["id"] not in values, values
        expect(page.locator("#person-erase")).to_be_disabled()
    finally:
        context.close()

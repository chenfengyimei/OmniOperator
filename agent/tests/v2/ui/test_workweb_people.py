"""人物、档案与账号关联（WorkWeb 工具与文件页人物与账号区块，W08.1）。

三项覆盖：
1. 人物列表按 id 游标分页、新建人物对话框（默认取消）与重命名回读。
2. 重命名 409 冲突：草稿保留、重读后基准与修订刷新，再次保存成功；切换人物内容清理。
3. 账号绑定幂等、身份被他人绑定 409、解除关联原生确认框（默认取消、Esc 可关）与回读。

人物常驻文档/导入/擦除仍在 W08.2，不在本批范围。
"""

from __future__ import annotations

import pytest
from omni_test_support.v2.http import LocalModel
from playwright.sync_api import expect
from test_workweb_ui import _serve_workweb, configure_fixture_model


@pytest.fixture
def people_server(tmp_path):
    """与 workweb_server 相同的隔离实例；人物与账号不需要本地向量。"""
    with _serve_workweb(tmp_path, LocalModel()) as value:
        yield value


def headers(token):
    return {"Authorization": "Bearer " + token}


def open_people(page):
    page.get_by_role("button", name="工具与文件", exact=True).click()
    expect(page.locator("#work-title")).to_have_text("工具与文件")
    expect(page.locator("#people-section")).to_be_visible()


def create_person_api(page, base, token, name):
    """隔离实例偶发 SQLite 写锁（503 database_unavailable）：短退避重试，最终状态断言不放宽。"""
    import time

    deadline = time.monotonic() + 120
    while True:
        created = page.request.post(base + "/people", headers=headers(token), data={"name": name})
        if created.status == 201:
            return created.json()
        if created.status == 503 and time.monotonic() < deadline:
            time.sleep(0.2)
            continue
        assert created.status == 201, created.text()


def test_people_create_rename_and_pagination(people_server, ui_browser):
    """新建对话框默认取消；创建后自动选中；重命名回读修订；列表按游标分页无重复。"""
    origin, token = people_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_people(page)
        # 所有者人物在列表里并如实标注
        owner = page.request.get(base + "/people?limit=1", headers=headers(token)).json()["items"][0]
        expect(page.locator("#people-select")).to_contain_text("所有者 · ")
        # 新建对话框默认取消：取消后不产生人物
        page.locator("#people-add").click()
        expect(page.locator("#people-add-dialog")).to_be_visible()
        page.locator("#people-add-name").fill("王工")
        page.locator("#people-add-cancel").click()
        expect(page.locator("#people-add-dialog")).not_to_be_visible()
        rows = page.request.get(base + "/people?limit=100", headers=headers(token)).json()
        assert all(row["name"] != "王工" for row in rows["items"]), rows
        # 再开并创建；空名称先被界面拦截
        page.locator("#people-add").click()
        page.locator("#people-add-submit").click()
        expect(page.locator("#people-add-status")).to_contain_text("请填写人物名称")
        page.locator("#people-add-name").fill("王工")
        page.locator("#people-add-submit").click()
        expect(page.locator("#people-add-dialog")).not_to_be_visible()
        expect(page.locator("#people-status")).to_contain_text("已创建人物「王工」")
        # 创建后自动选中新人物：详情回读名称与修订 1
        expect(page.locator("#person-role")).to_contain_text("普通人物 · 修订 1")
        expect(page.locator("#person-rename-name")).to_have_value("王工")
        # 重命名：保存后回读修订 2，服务端一致
        page.locator("#person-rename-name").fill("王小工")
        page.locator("#person-rename-save").click()
        expect(page.locator("#person-detail-status")).to_contain_text("已保存名称，修订 2")
        expect(page.locator("#person-rename-name")).to_have_value("王小工")
        person_id = page.locator("#people-select").input_value()
        detail = page.request.get(base + "/people/" + person_id, headers=headers(token)).json()
        assert detail["name"] == "王小工" and detail["revision"] == 2, detail
        # 列表选项同步为新名称且无重复
        options = page.locator("#people-select option").all_inner_texts()
        assert options.count("王小工") == 1, options
        with page.expect_response(lambda item: item.url.endswith("/people/owner")) as owner_response:
            page.locator("#people-owner").click()
        assert owner_response.value.ok, owner_response.value.text()
        assert owner_response.value.json()["id"] == owner["id"]
        expect(page.locator("#people-select")).to_have_value(owner["id"])
        expect(page.locator("#person-role")).to_contain_text("所有者")
        # 分页：批量造 120 个人物 → 第一页 100 条，出现「更多人物」；加载后收敛且无重复
        for index in range(120):
            create_person_api(page, base, token, f"批量人物{index:03d}")
        page.locator("#people-refresh").click()
        expect(page.locator("#people-more")).to_be_visible()
        first_page = page.locator("#people-select option").count()
        assert first_page == 101, first_page  # 占位 + 100 条
        page.locator("#people-more").click()
        expect(page.locator("#people-more")).to_be_hidden()
        values = page.locator("#people-select option").evaluate_all("els => els.map(e => e.value)")
        assert len(values) == len(set(values)) and "" in values, values
        assert len(values) - 1 == 122, len(values)  # owner + 王小工 + 120 批量
    finally:
        context.close()


def test_people_rename_conflict_keeps_draft_and_switch_cleanup(people_server, ui_browser):
    """旧快照提交 409：草稿保留；重读后基准刷新，再次保存以最新修订提交成功。"""
    origin, token = people_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        owner = page.request.get(base + "/people?limit=1", headers=headers(token)).json()["items"][0]
        person = create_person_api(page, base, token, "草稿人物")
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_people(page)
        page.locator("#people-refresh").click()
        page.locator("#people-select").select_option(person["id"])
        expect(page.locator("#person-rename-name")).to_have_value("草稿人物")
        # 写草稿但不提交；外部先用正确修订改名（修订 1→2）
        page.locator("#person-rename-name").fill("界面改名")
        external = page.request.put(
            base + "/people/" + person["id"],
            headers=headers(token),
            data={"name": "别人先改", "revision": person["revision"]},
        )
        assert external.status == 200, external.text()
        # 界面旧快照提交 → 409：草稿保留，提示重读后再保存
        page.locator("#person-rename-save").click()
        expect(page.locator("#person-detail-status")).to_contain_text("名称已被其他人修改，草稿已保留")
        expect(page.locator("#person-rename-name")).to_have_value("界面改名")
        expect(page.locator("#person-rename-discard")).to_be_visible()
        detail = page.request.get(base + "/people/" + person["id"], headers=headers(token)).json()
        assert detail["name"] == "别人先改", detail
        # 刷新回读：脏草稿内容保留，基准随服务端刷新并如实提示服务端名称
        page.locator("#people-refresh").click()
        page.locator("#people-select").select_option(person["id"])
        expect(page.locator("#person-rename-name")).to_have_value("界面改名")
        expect(page.locator("#person-detail-status")).to_contain_text("名称已被其他人改为「别人先改」")
        expect(page.locator("#person-role")).to_contain_text("修订 2")
        # 再次保存以最新修订提交成功
        page.locator("#person-rename-save").click()
        expect(page.locator("#person-detail-status")).to_contain_text("已保存名称，修订 3")
        detail = page.request.get(base + "/people/" + person["id"], headers=headers(token)).json()
        assert detail["name"] == "界面改名" and detail["revision"] == 3, detail
        # 切换人物：输入框换为另一人的当前名称，旧人物的详情与提示清理
        page.locator("#people-select").select_option(owner["id"])
        expect(page.locator("#person-rename-name")).to_have_value(owner["name"])
        expect(page.locator("#person-detail-status")).to_have_text("")
        # 放弃草稿：回到该人物后草稿不残留
        page.locator("#people-select").select_option(person["id"])
        expect(page.locator("#person-rename-name")).to_have_value("界面改名")  # 保存后草稿已干净
        page.locator("#person-rename-name").fill("未提交的草稿")
        expect(page.locator("#person-rename-discard")).to_be_visible()
        page.locator("#person-rename-discard").click()
        expect(page.locator("#person-rename-name")).to_have_value("界面改名")
        expect(page.locator("#person-rename-discard")).to_be_hidden()
    finally:
        context.close()


def test_people_accounts_bind_unbind_and_conflict(people_server, ui_browser):
    """绑定幂等回读；身份被别人绑定 409 如实提示；解除关联确认框默认取消并绑定快照修订。"""
    origin, token = people_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        person_a = create_person_api(page, base, token, "人物甲")
        person_b = create_person_api(page, base, token, "人物乙")
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_people(page)
        page.locator("#people-refresh").click()
        page.locator("#people-select").select_option(person_a["id"])
        # 缺字段先被界面拦截
        page.locator("#account-bind-save").click()
        expect(page.locator("#accounts-status")).to_contain_text("请填写通道与外部标识")
        # 绑定成功并回读
        page.locator("#account-channel").fill("qq")
        page.locator("#account-external").fill("openid-1")
        page.locator("#account-bind-save").click()
        expect(page.locator("#accounts-status")).to_contain_text("已绑定账号 qq · openid-1")
        expect(page.locator("#accounts-list")).to_contain_text("qq · openid-1")
        expect(page.locator("#accounts-list")).to_contain_text("人工记录")
        # 重复绑定幂等：不产生第二行
        page.locator("#account-channel").fill("qq")
        page.locator("#account-external").fill("openid-1")
        page.locator("#account-bind-save").click()
        expect(page.locator("#accounts-status")).to_contain_text("已绑定在当前人物，未重复创建")
        assert page.locator("#accounts-list li").count() == 1
        # 确认框默认取消：保留关联不发起 DELETE
        page.locator("#accounts-list").get_by_role("button", name="解除关联", exact=True).click()
        expect(page.locator("#account-unbind-dialog")).to_be_visible()
        expect(page.locator("#account-unbind-copy")).to_contain_text("qq · openid-1")
        page.locator("#account-unbind-cancel").click()
        expect(page.locator("#account-unbind-dialog")).not_to_be_visible()
        assert page.locator("#accounts-list li").count() == 1
        # Esc 同样只关闭确认框，且不发请求
        page.locator("#accounts-list").get_by_role("button", name="解除关联", exact=True).click()
        expect(page.locator("#account-unbind-dialog")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#account-unbind-dialog")).not_to_be_visible()
        assert page.locator("#accounts-list li").count() == 1
        # 切到人物乙绑定同一身份 → 409 如实提示；账号列表不显示别人的账号
        page.locator("#people-select").select_option(person_b["id"])
        expect(page.locator("#person-rename-name")).to_have_value("人物乙")
        expect(page.locator("#accounts-list li")).to_have_count(0)
        page.locator("#account-channel").fill("qq")
        page.locator("#account-external").fill("openid-1")
        page.locator("#account-bind-save").click()
        expect(page.locator("#accounts-status")).to_contain_text("已绑定到别的人物")
        # 切回人物甲：账号列表完整重建，只有甲的一行
        page.locator("#people-select").select_option(person_a["id"])
        expect(page.locator("#accounts-list")).to_contain_text("openid-1")
        assert page.locator("#accounts-list li").count() == 1
        # 确认解除：回读列表清空，服务端一致
        page.locator("#accounts-list").get_by_role("button", name="解除关联", exact=True).click()
        page.locator("#account-unbind-confirm").click()
        expect(page.locator("#account-unbind-dialog")).not_to_be_visible()
        expect(page.locator("#accounts-status")).to_contain_text("已解除关联")
        expect(page.locator("#accounts-list li")).to_have_count(0)
        accounts = page.request.get(base + "/people/" + person_a["id"] + "/accounts", headers=headers(token)).json()
        assert accounts["items"] == [], accounts
        # 非法通道 422 如实提示（小写字母开头）
        page.locator("#account-channel").fill("1qq")
        page.locator("#account-external").fill("openid-2")
        page.locator("#account-bind-save").click()
        expect(page.locator("#accounts-status")).to_contain_text("通道需要小写字母开头")
    finally:
        context.close()


def test_people_conflict_notice_survives_refresh_and_reselect(people_server, ui_browser):
    """W08.1 并发回归：重读已发现服务端改名后，提示不能被并发的第二次详情回读抹掉。

    刷新列表与选择人物都会触发 loadPersonDetail；两次回读重叠时，
    草稿基准若被第一次回读改写，第二次就会把「名称已被其他人改为…」清空。
    """
    origin, token = people_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        base = origin + "/api/v1/agents/" + agents[0]["id"]
        owner = page.request.get(base + "/people?limit=1", headers=headers(token)).json()["items"][0]
        person = create_person_api(page, base, token, "草稿人物")
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_people(page)
        page.locator("#people-refresh").click()
        page.locator("#people-select").select_option(person["id"])
        expect(page.locator("#person-rename-name")).to_have_value("草稿人物")
        page.locator("#person-rename-name").fill("界面改名")
        external = page.request.put(
            base + "/people/" + person["id"],
            headers=headers(token),
            data={"name": "别人先改", "revision": person["revision"]},
        )
        assert external.status == 200, external.text()
        page.locator("#person-rename-save").click()
        expect(page.locator("#person-detail-status")).to_contain_text("名称已被其他人修改，草稿已保留")
        # 刷新回读后以最新服务端名称说明冲突，草稿仍在。
        page.locator("#people-refresh").click()
        expect(page.locator("#person-detail-status")).to_contain_text("名称已被其他人改为「别人先改」")
        expect(page.locator("#person-rename-name")).to_have_value("界面改名")
        # 切到别的人物再切回：草稿与冲突提示都应恢复，而不是悄悄清空。
        page.locator("#people-select").select_option(owner["id"])
        expect(page.locator("#person-detail-status")).to_have_text("")
        page.locator("#people-select").select_option(person["id"])
        expect(page.locator("#person-rename-name")).to_have_value("界面改名")
        expect(page.locator("#person-detail-status")).to_contain_text("名称已被其他人改为「别人先改」")
        expect(page.locator("#person-role")).to_contain_text("修订 2")
        # 再次保存以最新修订提交成功。
        page.locator("#person-rename-save").click()
        expect(page.locator("#person-detail-status")).to_contain_text("已保存名称，修订 3")
        detail = page.request.get(base + "/people/" + person["id"], headers=headers(token)).json()
        assert detail["name"] == "界面改名" and detail["revision"] == 3, detail
    finally:
        context.close()

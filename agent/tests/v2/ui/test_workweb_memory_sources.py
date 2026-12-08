"""记忆来源与修订（WorkWeb 工具与文件页长期记忆区块）。

三项覆盖：
1. 修订历史按服务端游标分页（超过单页上限后「加载更早修订」），人工来源如实回读。
2. 资料修订来源的依据摘录回读；外部忘记后重读显示正文与来源已清除，不残留原文。
3. 切换对象后对话框内容整体重建；对象已被删除时重读给出 404 如实提示。
"""

from __future__ import annotations

import uuid

import pytest
from omni_test_support.v2.http import LocalModel
from playwright.sync_api import expect
from test_workweb_ui import _serve_workweb, configure_fixture_model

from omni.adapters.persistence.sqlalchemy_access import database_engine


@pytest.fixture
def memory_server(tmp_path):
    with _serve_workweb(tmp_path, LocalModel()) as value:
        yield (*value, tmp_path)


def headers(token):
    return {"Authorization": "Bearer " + token}


def open_files(page):
    page.get_by_role("button", name="工具与文件", exact=True).click()
    expect(page.locator("#work-title")).to_have_text("工具与文件")
    expect(page.locator("#memory-section")).to_be_visible()


def bridge_engine(home):
    return database_engine(home / "data/omni.db")


def seed_fact(page, base, token, content):
    created = page.request.post(base + "/memory", headers=headers(token), data={"content": content})
    assert created.status == 201, created.text()
    return created.json()


def open_memory_source(page, fact_id):
    row = page.locator("#memory-list > li").filter(
        has=page.get_by_role("checkbox", name=f"选择事实 {fact_id}", exact=True)
    )
    row.get_by_role("button", name="来源与修订", exact=True).click()
    expect(page.locator("#memory-source-dialog")).to_be_visible()
    expect(page.locator("#memory-source-meta")).not_to_have_text("正在读取…")


def test_memory_source_history_paginates_with_server_cursor(memory_server, ui_browser):
    """修订超过单页上限：先载入最近一页，再按游标续载更早修订；人工来源随修订返回。"""
    origin, token, home = memory_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        fact = seed_fact(page, base, token, "项目例会固定在每周三上午。")
        # 桥接种子：追加 55 条修订，使总数 56 超过服务端单页 50 条上限。
        engine = bridge_engine(home)
        try:
            with engine.connect() as connection:
                connection.info["omni_write"] = True
                with connection.begin():
                    sample = (
                        connection.exec_driver_sql(
                            "SELECT agent_id, created_at FROM memory_revisions WHERE memory_id=? LIMIT 1",
                            (fact["id"],),
                        )
                        .mappings()
                        .one()
                    )
                    for i in range(2, 57):
                        revision_id = f"ffffdd00-{i:04x}-4abc-8abc-{i:04x}00000000"
                        assert len(revision_id) == 36
                        connection.exec_driver_sql(
                            "INSERT INTO memory_revisions (id, agent_id, created_at, memory_id, revision, content)"
                            " VALUES (?,?,?,?,?,?)",
                            (
                                revision_id,
                                sample["agent_id"],
                                sample["created_at"],
                                fact["id"],
                                i,
                                f"合成分页修订 {i:02d}",
                            ),
                        )
        finally:
            engine.dispose()
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_files(page)
        expect(page.locator("#memory-list")).to_contain_text("项目例会固定在每周三上午。")
        open_memory_source(page, fact["id"])
        expect(page.locator("#memory-source-meta")).to_have_text("已载入 50 条修订记录。")
        expect(page.locator("#memory-source-note")).to_contain_text("已显示较早的修订")
        # 服务端按修订号升序返回第一页（修订 1–50），界面按修订号倒序渲染。
        expect(page.locator("#memory-source-history")).to_contain_text("修订 50")
        expect(page.locator("#memory-source-history")).to_contain_text("修订 1")
        expect(page.locator("#memory-source-history")).to_contain_text("项目例会固定在每周三上午。")
        expect(page.locator("#memory-source-history")).not_to_contain_text("修订 56")
        expect(page.locator("#memory-source-history")).not_to_contain_text("合成分页修订 56")
        page.locator("#memory-source-more").click()
        expect(page.locator("#memory-source-meta")).to_have_text("已载入 56 条修订记录。")
        expect(page.locator("#memory-source-history")).to_contain_text("修订 56")
        expect(page.locator("#memory-source-history")).to_contain_text("合成分页修订 56")
        # 人工登记来源只在事实最初的修订上；桥接修订无来源记录。
        expect(page.locator("#memory-source-history")).to_contain_text("来源 · 人工登记")
        expect(page.locator("#memory-source-history")).to_contain_text("这一修订没有保留来源记录")
        expect(page.locator("#memory-source-more")).to_be_hidden()
        expect(page.locator("#memory-source-note")).to_be_hidden()
        # 关闭后重开回到第一页，状态整体重建。
        page.locator("#memory-source-close").click()
        expect(page.locator("#memory-source-dialog")).not_to_be_visible()
        open_memory_source(page, fact["id"])
        expect(page.locator("#memory-source-meta")).to_have_text("已载入 50 条修订记录。")
        # 服务端回读一致：游标续载第二页无重复、无遗漏。
        first = page.request.get(base + "/memory/" + fact["id"] + "/revisions?limit=50", headers=headers(token)).json()
        second = page.request.get(
            base + "/memory/" + fact["id"] + "/revisions?limit=50&after=" + str(first["next_after"]),
            headers=headers(token),
        ).json()
        assert len(first["items"]) == 50 and len(second["items"]) == 6, (first, second)
        assert first["next_after"] == 50 and second["next_after"] is None
        revisions = [row["revision"] for row in first["items"]] + [row["revision"] for row in second["items"]]
        assert revisions == list(range(1, 57)), revisions
    finally:
        context.close()


def test_memory_sources_readback_and_forget_clearing(memory_server, ui_browser):
    """资料修订来源回读依据摘录；外部忘记后重读如实显示正文与来源已清除。"""
    origin, token, home = memory_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        document_content = "本季度交付节奏：周一评审，周五发布，节点不得顺延。"
        created = page.request.post(
            base + "/documents",
            headers=headers(token),
            data={
                "title": "交付节奏备忘",
                "content": document_content,
                "revision": 0,
            },
        )
        assert created.status == 201, created.text()
        engine = bridge_engine(home)
        try:
            with engine.connect() as connection:
                revision_id = connection.exec_driver_sql(
                    "SELECT id FROM document_revisions ORDER BY created_at DESC LIMIT 1"
                ).scalar_one()
        finally:
            engine.dispose()
        quote = "周一评审，周五发布"
        fact = seed_fact(page, base, token, "交付节奏以备忘为准。")
        quoted = page.request.post(
            base + "/memory",
            headers=headers(token),
            data={
                "content": "交付节点不得顺延。",
                "quote": quote,
                "document_revision_id": revision_id,
            },
        )
        assert quoted.status == 201, quoted.text()
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_files(page)
        open_memory_source(page, quoted.json()["id"])
        expect(page.locator("#memory-source-meta")).to_have_text("已载入 1 条修订记录。")
        expect(page.locator("#memory-source-history")).to_contain_text("修订 1")
        expect(page.locator("#memory-source-history")).to_contain_text("交付节点不得顺延。")
        expect(page.locator("#memory-source-history")).to_contain_text("来源 · 资料修订")
        expect(page.locator("#memory-source-history")).to_contain_text(quote)
        expect(page.locator("#memory-source-more")).to_be_hidden()
        # 外部（另一会话）忘记这条事实；对话框仍打开时重读，正文与来源已清除。
        forgotten = page.request.delete(base + "/memory/" + quoted.json()["id"] + "?revision=1", headers=headers(token))
        assert forgotten.status == 200, forgotten.text()
        page.locator("#memory-source-refresh").click()
        expect(page.locator("#memory-source-status")).to_have_text("")
        expect(page.locator("#memory-source-history")).to_contain_text("正文已清除")
        expect(page.locator("#memory-source-history")).to_contain_text("遗忘时正文与来源已一并清除")
        expect(page.locator("#memory-source-history")).not_to_contain_text("交付节点不得顺延")
        expect(page.locator("#memory-source-history")).not_to_contain_text("来源 ·")
        # 服务端回读：修订正文为空、来源锚点已删除。
        report = page.request.get(base + "/memory/" + quoted.json()["id"] + "/revisions", headers=headers(token)).json()
        assert report["items"][0]["erased"] is True and report["items"][0]["content"] == ""
        assert report["items"][0]["sources"] == []
    finally:
        context.close()


def test_memory_source_switch_object_rebuilds_and_missing_reports_404(memory_server, ui_browser):
    """切换对象后对话框整体重建；对象被删除时重读给出 404 如实提示。"""
    origin, token, home = memory_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        first = seed_fact(page, base, token, "用户偏好深色界面。")
        second = seed_fact(page, base, token, "用户常用周末整理资料。")
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_files(page)
        open_memory_source(page, first["id"])
        expect(page.locator("#memory-source-history")).to_contain_text("用户偏好深色界面。")
        page.locator("#memory-source-close").click()
        expect(page.locator("#memory-source-dialog")).not_to_be_visible()
        open_memory_source(page, second["id"])
        expect(page.locator("#memory-source-history")).to_contain_text("用户常用周末整理资料。")
        expect(page.locator("#memory-source-history")).not_to_contain_text("用户偏好深色界面。")
        # 桥接删除这条记忆的全部行；行仍在列表上（列表早于删除载入），重读应 404。
        engine = bridge_engine(home)
        try:
            with engine.connect() as connection:
                connection.info["omni_write"] = True
                with connection.begin():
                    connection.exec_driver_sql("DELETE FROM source_anchors WHERE memory_id=?", (second["id"],))
                    connection.exec_driver_sql("DELETE FROM memory_revisions WHERE memory_id=?", (second["id"],))
                    connection.exec_driver_sql("DELETE FROM memory_entries WHERE id=?", (second["id"],))
        finally:
            engine.dispose()
        page.locator("#memory-source-refresh").click()
        expect(page.locator("#memory-source-status")).to_have_text("这条记忆已不存在，或已被忘记。")
        expect(page.locator("#memory-source-history")).not_to_contain_text("用户常用周末整理资料。")
        # 服务端同样 404，不返回半份数据。
        report = page.request.get(base + "/memory/" + second["id"] + "/revisions", headers=headers(token))
        assert report.status == 404, report.text()
    finally:
        context.close()

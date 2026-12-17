"""文本技能新建与保存为修订（WorkWeb 工具与文件页文本技能区块，W09.1）。

三项覆盖：
1. 新建（frontmatter 模板）→ 保存为停用新修订 → 列表与详情回读一致；再次编辑保存推进
   内容修订与编辑修订，服务端 GET 详情与界面一致。
2. 修订冲突（外部以相同编辑修订先保存，UI 再提交撞 409 revision_conflict）：草稿保留在
   编辑框，详情自动重读推进到最新编辑修订，以最新修订再提交成功并回读核对。
3. 非法正文 422 如实提示且草稿保留；列表按 id 游标分页（51 个技能两页读完）；
   脏草稿切换技能走原生确认框（默认取消不发请求，确认后草稿清空并回读新技能）。

种子沿既有 fixture 先例：隔离实例 + 离线 fixture 模型；外部变化一律走真实 HTTP 合同，
不直写数据库。
"""

from __future__ import annotations

import re
import socket
import runpy
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from omni_test_support.paths import REPOSITORY_ROOT
from omni_test_support.v2.http import LocalModel
from playwright.sync_api import expect

WORKWEB_DEV = REPOSITORY_ROOT / "WorkWeb/dev.py"


def skill_markdown(name: str, description: str = "描述这个技能适用的流程", extra: str = "") -> str:
    return (
        "---\n"
        f"name: {name}\n"
        f"description: {description}\n"
        "platforms: [windows, macos, linux]\n"
        "---\n\n"
        "## When to Use\n说明适用条件。\n\n"
        "## Procedure\n写出可执行并需要逐步验证的流程，所有操作仍遵守原有权限与审批。\n"
        + extra
        + "\n## Pitfalls\n列出失败、未知状态和停止条件。\n\n"
        "## Verification\n说明如何核验真实结果。\n"
    )


@pytest.fixture
def skill_server(tmp_path):
    """启动 WorkWeb 隔离实例（离线 fixture 模型，空技能库）。"""
    from omni.composition.http import http_app

    app = http_app(tmp_path, model=LocalModel())
    dev = runpy.run_path(str(WORKWEB_DEV))
    dev["mount_workweb"](app)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                loop="omni.adapters.platform.runtime.event_loop:create_event_loop",
                log_config=None,
                access_log=False,
            )
        )

        def run_server():
            server.run(sockets=[listener])

        thread = threading.Thread(target=run_server, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 180
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert server.started, "WorkWeb development server failed to start"
            token = (tmp_path / "run/owner.token").read_text(encoding="utf-8").strip()
            yield origin, token
        finally:
            server.should_exit = True
            thread.join(15)
            assert not thread.is_alive(), "WorkWeb server leaked its runtime"


def headers(token):
    return {"Authorization": "Bearer " + token}


def open_skills(page):
    page.wait_for_function("() => !document.querySelector('[data-page=\"files\"]').disabled", timeout=60000)
    page.get_by_role("button", name="工具与文件", exact=True).click()
    expect(page.locator("#work-title")).to_have_text("工具与文件")
    expect(page.locator("#skill-section")).to_be_visible()


def save_via_api(page, base, token, content, skill_id=None, revision=0):
    body = {"content": content, "skill_id": skill_id, "revision": revision}
    return page.request.post(base + "/skills", headers=headers(token), data=body)


def seed_skill(page, base, token, content, skill_id=None, revision=0):
    """种子走真实合同；同机常驻实例争抢 SQLite 时偶发 503 readonly 抖动，重试自愈（不涉断言放宽）。"""
    import time as _time

    response = None
    for _ in range(6):
        response = save_via_api(page, base, token, content, skill_id=skill_id, revision=revision)
        if response.status != 503:
            return response
        _time.sleep(0.4)
    return response


def test_skill_create_save_and_readback(skill_server, ui_browser):
    """新建模板 → 保存为停用修订 → 列表/详情回读；再次保存推进两个修订号。"""
    from test_workweb_ui import configure_fixture_model

    origin, token = skill_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_skills(page)
        # 空列表如实提示；「新建技能」给模板草稿
        expect(page.locator("#skill-status")).to_contain_text("还没有文本技能")
        page.locator("#skill-new").click()
        expect(page.locator("#skill-content")).to_have_value(re.compile("name: my-skill"))
        expect(page.locator("#skill-status")).to_contain_text("新技能草稿")
        # 改名改描述后保存：保存即停用新修订
        draft = page.locator("#skill-content").input_value()
        draft = draft.replace("name: my-skill", "name: ui-probe-skill").replace(
            "description: 说明适用的流程", "description: 描述这个技能适用的流程"
        )
        page.locator("#skill-content").fill(draft)
        expect(page.locator("#skill-discard")).to_be_visible()
        page.locator("#skill-save").click()
        expect(page.locator("#skill-status")).to_contain_text("已保存为停用的新修订（内容修订 1，编辑修订 1）")
        expect(page.locator("#skill-list")).to_contain_text("ui-probe-skill · 已停用")
        expect(page.locator("#skill-detail")).to_contain_text("ui-probe-skill · 已停用 · 内容修订 1 · 编辑修订 1")
        expect(page.locator("#skill-detail")).to_contain_text("清单 ")
        expect(page.locator("#skill-detail")).to_contain_text("文件：SKILL.md（")
        expect(page.locator("#skill-discard")).to_be_hidden()
        # 服务端回读与界面一致
        row = page.request.get(base + "/skills", headers=headers(token)).json()["items"][0]
        assert row["name"] == "ui-probe-skill" and row["state"] == "disabled", row
        detail = page.request.get(base + "/skills/" + row["id"], headers=headers(token)).json()
        assert detail["content_revision"] == 1 and detail["revision"] == 1, detail
        assert detail["content"] == draft, detail["content"][:80]
        # 再编辑保存：内容修订 2 / 编辑修订 2，回读正文为编辑后文本
        second = draft + "\n补充：先核对再执行。\n"
        page.locator("#skill-content").fill(second)
        page.locator("#skill-save").click()
        expect(page.locator("#skill-status")).to_contain_text("已保存为停用的新修订（内容修订 2，编辑修订 2）")
        expect(page.locator("#skill-detail")).to_contain_text("内容修订 2 · 编辑修订 2")
        after = page.request.get(base + "/skills/" + row["id"], headers=headers(token)).json()
        assert after["content"] == second and after["content_revision"] == 2, after["content"][-60:]
    finally:
        context.close()


def test_skill_conflict_keeps_draft_then_resave(skill_server, ui_browser):
    """外部先保存推进修订 → UI 提交 409 保留草稿 → 以最新修订再提交成功。"""
    from test_workweb_ui import configure_fixture_model

    origin, token = skill_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        first = seed_skill(page, base, token, skill_markdown("ui-conflict-skill"))
        assert first.status == 201, first.text()
        skill_id = first.json()["id"]
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_skills(page)
        page.locator("#skill-list").select_option(skill_id)
        expect(page.locator("#skill-status")).to_contain_text("已读取「ui-conflict-skill」")
        expect(page.locator("#skill-detail")).to_contain_text("内容修订 1 · 编辑修订 1")
        # 本地草稿（未保存）
        draft = page.locator("#skill-content").input_value() + "\n本地草稿尚未保存。\n"
        page.locator("#skill-content").fill(draft)
        # 外部以相同编辑修订保存 → 编辑修订推进到 2
        external = seed_skill(
            page, base, token, skill_markdown("ui-conflict-skill", extra="外部补充。\n"), skill_id=skill_id, revision=1
        )
        assert external.status == 201, external.text()
        # UI 提交旧修订 → 409；草稿保留，详情重读推进到编辑修订 2
        page.locator("#skill-save").click()
        expect(page.locator("#skill-status")).to_contain_text("保存冲突（409）")
        expect(page.locator("#skill-status")).to_contain_text("草稿已保留")
        assert page.locator("#skill-content").input_value() == draft
        expect(page.locator("#skill-detail")).to_contain_text("内容修订 2 · 编辑修订 2")
        # 以最新修订再提交：成功且服务端正文等于本地草稿
        page.locator("#skill-save").click()
        expect(page.locator("#skill-status")).to_contain_text("已保存为停用的新修订（内容修订 3，编辑修订 3）")
        after = page.request.get(base + "/skills/" + skill_id, headers=headers(token)).json()
        assert after["content"] == draft and after["content_revision"] == 3, after["content"][-60:]
    finally:
        context.close()


def test_skill_invalid_pagination_and_switch_guard(skill_server, ui_browser):
    """非法正文 422 草稿保留；51 个技能两页读完；脏草稿切换走原生确认框。"""
    from test_workweb_ui import configure_fixture_model

    origin, token = skill_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        # 先种 51 个技能（真实 HTTP 合同），保证列表分页有两页
        for index in range(1, 52):
            response = seed_skill(page, base, token, skill_markdown(f"ui-bulk-{index:03d}"))
            assert response.status == 201, (index, response.text())
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_skills(page)
        # 非法正文：缺 Verification 小节 → 422 如实提示且草稿保留
        page.locator("#skill-list").select_option("")
        invalid = (
            "---\nname: ui-invalid-skill\ndescription: 描述这个技能适用的流程\n"
            "platforms: [windows]\n---\n\n## When to Use\n说明适用条件。\n\n"
            "## Procedure\n写出可执行并需要逐步验证的流程，所有操作仍遵守原有权限与审批。\n\n"
            "## Pitfalls\n列出失败、未知状态和停止条件。\n"
        )
        page.locator("#skill-content").fill(invalid)
        page.locator("#skill-save").click()
        expect(page.locator("#skill-status")).to_contain_text("实例拒绝了这份正文（422）")
        expect(page.locator("#skill-status")).to_contain_text("草稿已保留")
        assert page.locator("#skill-content").input_value() == invalid
        assert page.request.get(base + "/skills", headers=headers(token)).json()["next_after"] is not None
        # 第一页 50 个技能 +「新建技能」；加载更多读完第二页
        expect(page.locator("#skill-list option")).to_have_count(51)
        expect(page.locator("#skill-more")).to_be_visible()
        page.locator("#skill-more").click()
        expect(page.locator("#skill-list option")).to_have_count(52)
        expect(page.locator("#skill-more")).to_be_hidden()
        # 脏草稿切换：确认框默认取消（不发请求），保留草稿；确认后才切换并清空
        page.locator("#skill-list").select_option("")
        page.locator("#skill-content").fill(skill_markdown("ui-switch-draft"))
        page.locator("#skill-list").select_option(page.locator("#skill-list option").nth(1).get_attribute("value"))
        expect(page.locator("#skill-switch-dialog")).to_be_visible()
        page.locator("#skill-switch-cancel").click()
        expect(page.locator("#skill-switch-dialog")).not_to_be_visible()
        assert page.locator("#skill-content").input_value() == skill_markdown("ui-switch-draft")
        target = page.locator("#skill-list option").nth(2).get_attribute("value")
        target_name = page.locator("#skill-list option").nth(2).text_content().split(" · ")[0]
        page.locator("#skill-list").select_option(target)
        page.locator("#skill-switch-confirm").click()
        expect(page.locator("#skill-switch-dialog")).not_to_be_visible()
        expect(page.locator("#skill-status")).to_contain_text("已读取「" + target_name + "」")
        assert page.locator("#skill-content").input_value() == skill_markdown(target_name)
        expect(page.locator("#skill-detail")).to_contain_text(target_name + " · 已停用 · 内容修订 1 · 编辑修订 1")
    finally:
        context.close()


def state_via_api(page, base, token, skill_id, revision, state, revision_id, manifest):
    body = {"revision": revision, "state": state, "revision_id": revision_id, "manifest_sha256": manifest}
    return page.request.put(base + "/skills/" + skill_id + "/state", headers=headers(token), data=body)


def test_skill_state_lifecycle_and_conflict(skill_server, ui_browser):
    """审阅启用/停用/归档/恢复走确认框（Esc 取消不改状态）；外部先决定后 UI 提交 409 重读。"""
    from test_workweb_ui import configure_fixture_model

    origin, token = skill_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        first = seed_skill(page, base, token, skill_markdown("ui-state-skill"))
        assert first.status == 201, first.text()
        skill_id = first.json()["id"]
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_skills(page)
        page.locator("#skill-list").select_option(skill_id)
        expect(page.locator("#skill-status")).to_contain_text("已读取「ui-state-skill」")
        # 确认框 Esc 取消：状态不变
        page.locator("#skill-enable").click()
        expect(page.locator("#skill-action-dialog")).to_be_visible()
        expect(page.locator("#skill-action-copy")).to_contain_text("清单 ")
        page.keyboard.press("Escape")
        expect(page.locator("#skill-action-dialog")).not_to_be_visible()
        row = page.request.get(base + "/skills/" + skill_id, headers=headers(token)).json()
        assert row["state"] == "disabled", row["state"]
        # 确认启用：绑定详情快照三件套，成功后编辑修订推进
        page.locator("#skill-enable").click()
        expect(page.locator("#skill-action-dialog")).to_be_visible()
        page.locator("#skill-action-confirm").click()
        expect(page.locator("#skill-status")).to_contain_text("审阅启用：「ui-state-skill」现在是已启用（编辑修订 2）")
        expect(page.locator("#skill-detail")).to_contain_text("已启用 · 内容修订 1 · 编辑修订 2")
        after = page.request.get(base + "/skills/" + skill_id, headers=headers(token)).json()
        assert after["state"] == "enabled" and after["revision"] == 2, after
        # 脏草稿禁用全部动作按钮
        page.locator("#skill-content").fill(page.locator("#skill-content").input_value() + "\n草稿。\n")
        expect(page.locator("#skill-enable")).to_be_disabled()
        expect(page.locator("#skill-disable")).to_be_disabled()
        expect(page.locator("#skill-import")).to_be_disabled()
        page.locator("#skill-discard").click()
        expect(page.locator("#skill-status")).to_contain_text("已读取「ui-state-skill」")
        # 外部先停用（用详情快照三件套，合法推进到修订 3）→ UI 停用提交撞 409 → 详情重读
        detail = page.request.get(base + "/skills/" + skill_id, headers=headers(token)).json()
        external = state_via_api(
            page,
            base,
            token,
            skill_id,
            detail["revision"],
            "disabled",
            detail["revision_id"],
            detail["manifest_sha256"],
        )
        assert external.status == 200, external.text()
        page.locator("#skill-disable").click()
        page.locator("#skill-action-confirm").click()
        expect(page.locator("#skill-status")).to_contain_text("状态决定冲突（409）")
        expect(page.locator("#skill-detail")).to_contain_text("已停用 · 内容修订 1 · 编辑修订 3")
        # 归档 → 恢复为停用；归档态保存被合同拒绝（revision_conflict）
        page.locator("#skill-archive").click()
        page.locator("#skill-action-confirm").click()
        expect(page.locator("#skill-status")).to_contain_text("归档：「ui-state-skill」现在是已归档")
        expect(page.locator("#skill-restore")).to_be_enabled()
        expect(page.locator("#skill-enable")).to_be_disabled()
        page.locator("#skill-restore").click()
        page.locator("#skill-action-confirm").click()
        expect(page.locator("#skill-status")).to_contain_text("恢复为停用：「ui-state-skill」现在是已停用")
    finally:
        context.close()


def test_skill_history_pagination_and_rollback(skill_server, ui_browser):
    """修订历史游标分页（55 个修订两页）；回滚复制为新停用修订；409 后重读再提交。"""
    from test_workweb_ui import configure_fixture_model

    origin, token = skill_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        first = seed_skill(page, base, token, skill_markdown("ui-history-skill"))
        assert first.status == 201, first.text()
        skill_id = first.json()["id"]
        first_content = skill_markdown("ui-history-skill")
        # 经真实合同推进到 3 个修订
        for index in range(2, 4):
            head = page.request.get(base + "/skills/" + skill_id, headers=headers(token)).json()
            saved = seed_skill(
                page,
                base,
                token,
                skill_markdown("ui-history-skill", extra=f"第 {index} 版补充。\n"),
                skill_id=skill_id,
                revision=head["revision"],
            )
            assert saved.status == 201, saved.text()
        errors = []
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        # 冲突用例会触发预期的 409 资源日志，不算页面错误；其余控制台错误仍要记录。
        page.on(
            "console",
            lambda m: errors.append("console: " + m.text) if m.type == "error" and "409" not in m.text else None,
        )
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_skills(page)
        page.locator("#skill-list").select_option(skill_id)
        expect(page.locator("#skill-status")).to_contain_text("已读取「ui-history-skill」")
        expect(page.locator("#skill-history option")).to_have_count(3)
        # 回滚到修订 1：确认框 → 新内容修订 4，正文等于修订 1
        page.locator("#skill-history").select_option(
            page.locator("#skill-history option").nth(0).get_attribute("value")
        )
        page.locator("#skill-rollback").click()
        expect(page.locator("#skill-action-dialog")).to_be_visible()
        expect(page.locator("#skill-action-copy")).to_contain_text("把修订 1 复制为新修订")
        page.locator("#skill-action-confirm").click()
        expect(page.locator("#skill-status")).to_contain_text("已复制为新修订（内容修订 4，编辑修订 4，保持停用）")
        expect(page.locator("#skill-content")).to_have_value(first_content)
        rolled = page.request.get(base + "/skills/" + skill_id, headers=headers(token)).json()
        assert rolled["content"] == first_content and rolled["content_revision"] == 4, rolled["content"][-50:]
        # 外部先保存推进到修订 5 → UI 回滚撞 409 → 重读后再提交成功（内容修订 6）
        head = page.request.get(base + "/skills/" + skill_id, headers=headers(token)).json()
        external = seed_skill(
            page,
            base,
            token,
            skill_markdown("ui-history-skill", extra="外部先保存。\n"),
            skill_id=skill_id,
            revision=head["revision"],
        )
        assert external.status == 201, external.text()
        page.locator("#skill-rollback").click()
        page.locator("#skill-action-confirm").click()
        expect(page.locator("#skill-status")).to_contain_text("回滚冲突（409）")
        expect(page.locator("#skill-detail")).to_contain_text("编辑修订 5")
        page.locator("#skill-rollback").click()
        page.locator("#skill-action-confirm").click()
        expect(page.locator("#skill-status")).to_contain_text("已复制为新修订（内容修订 6，编辑修订 6，保持停用）")
        # 继续种到 55 个修订：历史分页两页读完
        for index in range(7, 56):
            head = page.request.get(base + "/skills/" + skill_id, headers=headers(token)).json()
            saved = seed_skill(
                page,
                base,
                token,
                skill_markdown("ui-history-skill", extra=f"第 {index} 版。\n"),
                skill_id=skill_id,
                revision=head["revision"],
            )
            assert saved.status == 201, (index, saved.text())
        # 经另一个技能往返触发历史重读（回滚成功会把该技能行前置，同值再选不触发 change）
        second = seed_skill(page, base, token, skill_markdown("ui-history-other"))
        assert second.status == 201, second.text()
        page.locator("#skill-refresh").click()
        expect(page.locator("#skill-list option")).to_have_count(3, timeout=60000)
        options = page.locator("#skill-list option")
        other = next(
            options.nth(i).get_attribute("value")
            for i in range(1, options.count())
            if options.nth(i).get_attribute("value") != skill_id
        )
        page.locator("#skill-list").select_option(other)
        expect(page.locator("#skill-status")).to_contain_text("已读取「ui-history-other」")
        page.locator("#skill-list").select_option(skill_id)
        expect(page.locator("#skill-history option")).to_have_count(50)
        expect(page.locator("#skill-history-more")).to_be_visible()
        page.locator("#skill-history-more").click()
        expect(page.locator("#skill-history option")).to_have_count(55)
        expect(page.locator("#skill-history-more")).to_be_hidden()
        assert not errors, errors
    finally:
        context.close()


def test_skill_import_and_export(skill_server, ui_browser):
    """导入 .md 为新技能/替换所选（422 与 409 如实提示）；导出 ZIP 下载文件名与内容。"""
    from test_workweb_ui import configure_fixture_model

    origin, token = skill_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_skills(page)
        # 非法扩展名客户端拦截，不开确认框
        page.locator("#skill-import-file").set_input_files(
            files=[{"name": "skill.txt", "mimeType": "text/plain", "buffer": b"not a skill"}]
        )
        page.locator("#skill-import").click()
        expect(page.locator("#skill-import-status")).to_contain_text("请选择不超过 1 MiB")
        expect(page.locator("#skill-action-dialog")).not_to_be_visible()
        # 合法 .md：新技能停用导入
        package = skill_markdown("ui-import-skill").encode("utf-8")
        page.locator("#skill-import-file").set_input_files(
            files=[{"name": "SKILL.md", "mimeType": "text/markdown", "buffer": package}]
        )
        page.locator("#skill-import").click()
        page.locator("#skill-action-confirm").click()
        expect(page.locator("#skill-import-status")).to_contain_text("已导入为停用修订（内容修订 1）")
        expect(page.locator("#skill-list")).to_contain_text("ui-import-skill · 已停用")
        expect(page.locator("#skill-content")).to_have_value(skill_markdown("ui-import-skill"))
        row = page.request.get(base + "/skills", headers=headers(token)).json()["items"][0]
        assert row["name"] == "ui-import-skill" and row["state"] == "disabled", row
        skill_id = row["id"]
        # 修订 422：缺 Verification 小节
        bad = (
            "---\nname: ui-import-skill\ndescription: 描述这个技能适用的流程\n"
            "platforms: [windows]\n---\n\n## When to Use\n说明适用条件。\n\n"
            "## Procedure\n写出可执行并需要逐步验证的流程，所有操作仍遵守原有权限与审批。\n\n"
            "## Pitfalls\n列出失败、未知状态和停止条件。\n"
        ).encode("utf-8")
        page.locator("#skill-import-file").set_input_files(
            files=[{"name": "SKILL.md", "mimeType": "text/markdown", "buffer": bad}]
        )
        page.locator("#skill-import").click()
        page.locator("#skill-action-confirm").click()
        expect(page.locator("#skill-import-status")).to_contain_text("实例拒绝了这个包（422）")
        # 外部先保存推进修订 → 再次导入撞 409 → 重读后再导入成功（内容修订 3）
        head = page.request.get(base + "/skills/" + skill_id, headers=headers(token)).json()
        external = seed_skill(
            page,
            base,
            token,
            skill_markdown("ui-import-skill", extra="外部补充。\n"),
            skill_id=skill_id,
            revision=head["revision"],
        )
        assert external.status == 201, external.text()
        page.locator("#skill-import-file").set_input_files(
            files=[{"name": "SKILL.md", "mimeType": "text/markdown", "buffer": package}]
        )
        page.locator("#skill-import").click()
        page.locator("#skill-action-confirm").click()
        expect(page.locator("#skill-import-status")).to_contain_text("导入冲突（409）")
        expect(page.locator("#skill-detail")).to_contain_text("内容修订 2 · 编辑修订 2")
        page.locator("#skill-import-file").set_input_files(
            files=[{"name": "SKILL.md", "mimeType": "text/markdown", "buffer": package}]
        )
        page.locator("#skill-import").click()
        page.locator("#skill-action-confirm").click()
        expect(page.locator("#skill-import-status")).to_contain_text("已导入为停用修订（内容修订 3）")
        imported = page.request.get(base + "/skills/" + skill_id, headers=headers(token)).json()
        assert imported["content"] == skill_markdown("ui-import-skill"), imported["content"][-50:]
        # 导出 ZIP：文件名按名称与内容修订，内容为 ZIP 字节
        page.locator("#skill-detail").wait_for(state="visible")
        page.locator("#skill-status").wait_for(state="visible")
        page.locator("#skill-export").click()
        with page.expect_download() as download_info:
            pass
        download = download_info.value
        assert download.suggested_filename == "ui-import-skill-r3.zip", download.suggested_filename
        payload = bytes(download.path().read_bytes())
        assert payload.startswith(b"PK"), payload[:8]
    finally:
        context.close()

"""W01.3 的去向守卫：每条目录都必须能实际抵达。

守卫对着真实源码核对，而不是对着目录自己的声明：

- 原生条目的面板必须是 WorkWeb 真的有的 ``data-page``，焦点元素必须是
  ``WorkWeb/ui/index.html`` 里真的有的控件 id；
- 旧页条目的页 ID 必须在旧壳 ``web/ui/v2/index.html`` 的导航按钮里；
- 旧壳消费页 ID 的白名单必须只认导航里的页，裸 ``/`` 与未知片段不算抵达；
- 离线条目必须写明操作条件与结果核对；待合同与缺控件必须写明原因与可用下一步；
- 旧页条目声明的页必须真的含有该功能要的控件，否则绑定是假的。

删掉一条去向绑定应让守卫指出遗漏的 ID。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from omni_test_support.paths import REPOSITORY_ROOT as REPOSITORY_ROOT

DIRECTORY = REPOSITORY_ROOT / "WorkWeb/ui/feature-directory.json"
WORKBENCH_HTML = REPOSITORY_ROOT / "WorkWeb/ui/index.html"
LEGACY_HTML = REPOSITORY_ROOT / "web/ui/v2/index.html"
LEGACY_MAIN = REPOSITORY_ROOT / "web/ui/v2/main.js"

DESTINATION_KINDS = {"native", "readonly", "legacy", "offline", "pending", "gap"}


def feature_directory() -> dict:
    return json.loads(DIRECTORY.read_text(encoding="utf-8"))


def workbench_panels() -> set[str]:
    html = WORKBENCH_HTML.read_text(encoding="utf-8")
    return set(re.findall(r'data-page="([a-z-]+)"', html))


def workbench_controls() -> set[str]:
    html = WORKBENCH_HTML.read_text(encoding="utf-8")
    return set(re.findall(r'\bid="([a-z0-9-]+)"', html))


def legacy_pages() -> dict[str, set[str]]:
    """The old shell's pages and the controls each one holds."""
    html = LEGACY_HTML.read_text(encoding="utf-8")
    pages: dict[str, set[str]] = {}
    for match in re.finditer(r'<section id="([a-z-]+)" class="page"[^>]*>(.*?)</section>', html, re.S):
        pages[match.group(1)] = set(re.findall(r'\bid="([a-z0-9-]+)"', match.group(2)))
    return pages


def legacy_navigation() -> set[str]:
    """The page ids the old shell can actually switch to."""
    html = LEGACY_HTML.read_text(encoding="utf-8")
    return set(re.findall(r'<button[^>]*data-page="([a-z-]+)"', html))


def legacy_controls_by_page() -> dict[str, set[str]]:
    """Every control the old shell puts on a page, by page id."""
    html = LEGACY_HTML.read_text(encoding="utf-8")
    controls: dict[str, set[str]] = {}
    for match in re.finditer(r'<section id="([a-z-]+)" class="page"[^>]*>(.*?)</section>', html, re.S):
        controls.setdefault(match.group(1), set()).update(
            re.findall(r'\bid="([a-z0-9-]+)"', match.group(2))
        )
    return controls


def missing_destination_ids(features: list[dict]) -> list[str]:
    return [feature["id"] for feature in features if not feature.get("destination")]


def pages_without_destination(features: list[dict], pages: set[str]) -> list[str]:
    """V2 pages that no feature reaches any more."""
    owned = {
        source["ref"]
        for feature in features
        if feature.get("destination")
        for source in feature["sources"]
        if source["kind"] == "v2_page"
    }
    return sorted(pages - owned)


def test_every_feature_declares_a_destination():
    features = feature_directory()["features"]
    assert missing_destination_ids(features) == []


def test_every_destination_kind_is_one_the_catalog_publishes():
    catalog = feature_directory()
    published = {value["id"] for value in catalog["destination_kinds"]}
    assert published == DESTINATION_KINDS
    kinds = {feature["destination"]["kind"] for feature in catalog["features"]}
    assert kinds <= published, f"目录用了没公布���去向类型：{kinds - published}"


def test_native_destinations_point_at_real_panels_and_controls():
    panels = workbench_panels()
    controls = workbench_controls()
    problems = []
    for feature in feature_directory()["features"]:
        destination = feature["destination"]
        if destination["kind"] not in ("native", "readonly"):
            continue
        if destination["panel"] not in panels:
            problems.append((feature["id"], "面板不存在", destination["panel"]))
        if destination["focus"] not in controls:
            problems.append((feature["id"], "焦点控件不存在", destination["focus"]))
    assert not problems, f"原生去向指向不存在的东西：{problems}"


def test_legacy_destinations_name_a_page_the_old_shell_can_open():
    navigation = legacy_navigation()
    problems = []
    for feature in feature_directory()["features"]:
        destination = feature["destination"]
        if destination["kind"] != "legacy":
            continue
        if destination["page"] not in navigation:
            problems.append((feature["id"], destination["page"]))
        if not destination.get("page_label"):
            problems.append((feature["id"], "没有页面名称"))
    assert not problems, f"旧页去向不是旧壳能打开的页：{problems}"


def test_legacy_destinations_reach_the_control_they_promise():
    """A legacy entry must land on a page that really holds its control."""
    controls = legacy_controls_by_page()
    promised = {
        "skills.enable": "skills-enable",
        "skills.import": "skills-import",
        "skills.rollback": "skills-rollback",
        "skills.export": "skills-export",
        "schedules.create_interval": "schedule-interval",
        "schedules.create_once": "schedule-start",
        "terminals.input": "terminal-input",
        "mcp.oauth": "mcp-oauth-start",
        "chat.action_review": "action-review-submit",
        "people.list": "person-select",
        "memory.semantics": "semantic-search",
    }
    features = {feature["id"]: feature for feature in feature_directory()["features"]}
    problems = []
    for feature_id, control in promised.items():
        feature = features.get(feature_id)
        if feature is None:
            problems.append((feature_id, "目录里没有这一条"))
            continue
        destination = feature["destination"]
        if destination["kind"] != "legacy":
            problems.append((feature_id, "不是旧页条目"))
            continue
        if control not in controls.get(destination["page"], set()):
            problems.append((feature_id, destination["page"], control))
    assert not problems, f"旧页去向没有落到承诺的控件：{problems}"


def test_offline_destinations_state_the_conditions_and_the_verification():
    problems = []
    for feature in feature_directory()["features"]:
        destination = feature["destination"]
        if destination["kind"] != "offline":
            continue
        for field in ("conditions", "verify", "command"):
            if not destination.get(field):
                problems.append((feature["id"], field))
    assert not problems, f"离线去向没有写清条件或核对方式：{problems}"


def test_pending_and_gap_destinations_state_the_reason_and_the_next_step():
    problems = []
    for feature in feature_directory()["features"]:
        destination = feature["destination"]
        if destination["kind"] not in ("pending", "gap"):
            continue
        for field in ("reason", "next"):
            if not destination.get(field):
                problems.append((feature["id"], field))
    assert not problems, f"缺合同或缺控件的去向没有写清原因与下一步：{problems}"


def test_every_destination_explains_how_to_read_the_result_back():
    problems = []
    for feature in feature_directory()["features"]:
        destination = feature["destination"]
        if not destination.get("readback"):
            problems.append(feature["id"])
    assert not problems, f"去向没有写明怎么回读：{problems}"


def test_the_old_shell_only_accepts_a_whitelisted_page_id():
    source = LEGACY_MAIN.read_text(encoding="utf-8")
    assert "requestedPageId" in source
    assert "LEGACY_PAGE_IDS.has(candidate)" in source, "旧壳没有校验页 ID 白名单"
    assert "openRequestedPage" in source
    # The whitelist must come from the navigation, not from any element that
    # merely carries data-page: the body gains one when a page is shown.
    assert "nav [data-page]" in source, "白名单没有限定在导航按钮里"


def test_the_old_shell_consumes_the_page_only_after_it_is_initialised():
    source = LEGACY_MAIN.read_text(encoding="utf-8")
    body = source.split("async function selectAgentBody", 1)[1]
    assert "openRequestedPage" in body, "旧壳没有在初始化完成后打开指定页"
    # The call must sit after the event stream starts, otherwise the page
    # would load before the instance is usable.
    assert body.index("eventStream.start()") < body.index("openRequestedPage()")


def test_the_guard_names_the_missing_id_when_a_destination_is_removed():
    features = feature_directory()["features"]
    broken = [
        {key: value for key, value in feature.items() if key != "destination"}
        if feature["id"] == "skills.enable"
        else feature
        for feature in features
    ]
    assert missing_destination_ids(broken) == ["skills.enable"]
    assert missing_destination_ids(features) == []


def test_the_guard_names_the_page_that_lost_its_destination():
    features = feature_directory()["features"]
    pages = set(legacy_navigation())
    broken = [
        feature
        for feature in features
        if not any(
            source["kind"] == "v2_page" and source["ref"] == "skills"
            for source in feature["sources"]
        )
    ]
    assert pages_without_destination(broken, pages) == ["skills"]
    assert pages_without_destination(features, pages) == []


def test_a_broken_native_destination_is_reported_with_the_feature_id():
    features = feature_directory()["features"]
    broken = []
    for feature in features:
        copy = dict(feature)
        if copy["id"] == "chat.send":
            copy["destination"] = {**copy["destination"], "focus": "not-a-real-control"}
        broken.append(copy)
    controls = workbench_controls()
    reported = [
        feature["id"]
        for feature in broken
        if feature["destination"]["kind"] in ("native", "readonly")
        and feature["destination"]["focus"] not in controls
    ]
    assert reported == ["chat.send"]

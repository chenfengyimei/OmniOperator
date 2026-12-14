"""Deterministic tool-discovery domain regressions (no model calls)."""

from __future__ import annotations

import pytest

from omni.domain.contracts import BusinessError, ToolSpec
from omni.domain.routing import DISCOVER_TOOLS, REQUEST_MODE, discover, select_tools, tool_window


def _spec(name: str, description: str, writes: bool = False) -> ToolSpec:
    return ToolSpec(name, description, {"type": "object"}, writes=writes)


def test_discover_exact_name_wins() -> None:
    specs = (_spec("find_fixture", "Find the artifact"), _spec("other_tool", "unrelated"))
    found = discover(specs, "find_fixture", 32768)
    assert [spec.name for spec in found] == ["find_fixture"]


def test_discover_matches_description_keywords() -> None:
    specs = (_spec("lookup_tool", "Find the required artifact"), _spec("other_tool", "unrelated"))
    found = discover(specs, "artifact", 32768)
    assert [spec.name for spec in found] == ["lookup_tool"]


def test_discover_matches_chinese_bigrams() -> None:
    specs = (
        _spec("bilibili_search", "搜索哔哩哔哩视频并返回结果"),
        _spec("other_tool", "Unrelated English description"),
    )
    found = discover(specs, "帮我搜索哔哩哔哩视频", 32768)
    assert [spec.name for spec in found] == ["bilibili_search"]


def test_discover_mixed_language_query() -> None:
    specs = (
        _spec("bilibili_search", "搜索哔哩哔哩视频并返回结果"),
        _spec("file_lookup_tool", "Find an artifact file"),
    )
    found = discover(specs, "find 视频 artifact", 32768)
    assert "file_lookup_tool" in [spec.name for spec in found]


def test_discover_never_returns_request_mode() -> None:
    specs = (REQUEST_MODE, _spec("other_tool", "request_mode helper"))
    found = discover(specs, "request_mode", 32768)
    assert all(spec.name != REQUEST_MODE.name for spec in found)


def test_discover_without_words_returns_nothing() -> None:
    specs = (_spec("find_fixture", "Find the artifact"),)
    assert discover(specs, "   ", 32768) == ()
    assert discover(specs, "!!!", 32768) == ()


def test_discover_surfaces_hidden_tool_when_context_allows() -> None:
    padding = tuple(_spec(f"fixture_{index}", "describe unrelated tool " + "word " * 110) for index in range(56))
    specs = (*padding, _spec("find_fixture", "Find the artifact"))
    hidden = {spec.name for spec in tool_window(specs, 1024)}
    assert "find_fixture" not in hidden
    found = discover(specs, "find_fixture", 32768)
    assert [spec.name for spec in found] == ["find_fixture"]


def test_tool_window_keeps_small_sets_unchanged() -> None:
    specs = (_spec("a_tool", "small"), _spec("b_tool", "small"))
    assert tool_window(specs, 32768) == specs


def test_tool_window_hides_large_sets_behind_discover_tools() -> None:
    padding = tuple(_spec(f"fixture_{index}", "describe unrelated tool " + "word " * 110) for index in range(56))
    specs = (*padding, _spec("find_fixture", "Find the artifact"))
    window = tool_window(specs, 1024)
    names = [spec.name for spec in window]
    assert DISCOVER_TOOLS.name in names
    assert len(names) < len(specs)


def test_select_tools_filters_writes_for_chat_and_retrieval() -> None:
    specs = (_spec("memory_search", "read only"), _spec("write_tool", "write", writes=True))
    chat = select_tools("chat", specs, escalate=False)
    assert {spec.name for spec in chat} == {"memory_search"}
    retrieval = select_tools("retrieval", specs, escalate=False)
    assert {spec.name for spec in retrieval} == {"memory_search"}
    agent = select_tools("agent", specs, escalate=False)
    assert {spec.name for spec in agent} == {spec.name for spec in specs}


def test_select_tools_rejects_request_mode_collision() -> None:
    specs = (_spec("request_mode", "caller supplied escalation tool"),)
    with pytest.raises(BusinessError):
        select_tools("chat", specs, escalate=False)

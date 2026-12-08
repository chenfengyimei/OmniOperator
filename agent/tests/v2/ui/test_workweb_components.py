"""统一组件语言守卫：真实 Chromium 计算样式钉住几何/状态/扁平红线。

类名是契约（不改名），本守卫钉的是「配方」：高度尺、圆角尺、焦点环、
disabled 透明度、投影只准浮层、顶栏无玻璃。改皮肤先过这里再过业务专项。
"""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from test_workweb_ui import workweb_preview  # noqa: F401 - pytest fixtures


def _css(page, selector: str, prop: str) -> str:
    return page.eval_on_selector(selector, f"el => getComputedStyle(el).{prop}")


def test_buttons_share_one_geometry_and_disabled_language(workweb_preview, ui_browser):
    page = ui_browser.new_page()
    try:
        page.goto(f"{workweb_preview}/ui/")
        for selector in ("#open-settings", "#connection-status"):
            assert _css(page, selector, "minHeight") in ("36px", "28px"), selector
        quiet = page.eval_on_selector(
            "#disconnect",
            "el => { const s = getComputedStyle(el);"
            "return [s.minHeight, s.borderRadius, s.fontSize, s.fontWeight]; }",
        )
        assert quiet == ["36px", "6px", "13px", "600"], quiet
        primary = page.eval_on_selector(
            "#connect",
            "el => { const s = getComputedStyle(el); return [s.minHeight, s.borderRadius]; }",
        )
        assert primary == ["36px", "6px"], primary
        disabled = page.evaluate(
            "() => { const el = document.querySelector('button:disabled');"
            "return el ? getComputedStyle(el).opacity : 'missing'; }"
        )
        assert disabled == "0.55", disabled
    finally:
        page.close()


def test_inputs_and_selects_share_one_recipe(workweb_preview, ui_browser):
    page = ui_browser.new_page()
    try:
        page.goto(f"{workweb_preview}/ui/")
        for selector, height in (
            ("#owner-token", "40px"),
            ("#agent-select", "40px"),
            ("#configuration-name", "36px"),
            ("#model-select", "36px"),
            (".ticket-control select", "36px"),
            (".review-form textarea", "84px"),
        ):
            got = page.eval_on_selector(
                selector,
                "el => { const s = getComputedStyle(el);"
                "return [s.minHeight, s.borderRadius, s.borderTopWidth]; }",
            )
            assert got == [height, "6px", "1px"], (selector, got)
        search = page.eval_on_selector(
            ".session-browser .search-field",
            "el => { const s = getComputedStyle(el); return [s.minHeight, s.borderRadius]; }",
        )
        assert search == ["36px", "6px"], search
    finally:
        page.close()


def test_focus_ring_is_single_source_and_keyboard_visible(workweb_preview, ui_browser):
    page = ui_browser.new_page()
    try:
        page.goto(f"{workweb_preview}/ui/")
        page.keyboard.press("Tab")
        ring = page.evaluate(
            "() => { const s = getComputedStyle(document.activeElement);"
            "return [s.outlineStyle, s.outlineWidth]; }"
        )
        assert ring == ["solid", "2px"], ring
    finally:
        page.close()


def test_flat_redlines_no_glass_no_card_shadow(workweb_preview, ui_browser):
    page = ui_browser.new_page()
    try:
        page.goto(f"{workweb_preview}/ui/")
        assert _css(page, ".topbar", "backdropFilter") == "none"
        assert _css(page, ".composer-card", "boxShadow") == "none"
        assert _css(page, ".empty-state", "boxShadow") == "none"
        assert _css(page, ".session-menu", "boxShadow") != "none"
        assert _css(page, "#settings-dialog", "boxShadow") != "none"
        assert _css(page, ".session-menu", "borderRadius") == "6px"
    finally:
        page.close()


def test_micro_widgets_and_chips_use_the_token_scale(workweb_preview, ui_browser):
    page = ui_browser.new_page()
    try:
        page.goto(f"{workweb_preview}/ui/")
        assert _css(page, ".rail-count", "fontSize") == "10px"
        assert _css(page, ".session-browser .session-note", "fontSize") == "11px"
        assert _css(page, ".session-more", "width") == "28px"
        assert _css(page, ".theme-option", "width") == "32px"
    finally:
        page.close()


@pytest.mark.parametrize("width", [390, 760])
def test_touch_tier_at_narrow_viewports(workweb_preview, ui_browser, width):
    page = ui_browser.new_page(viewport={"width": width, "height": 844})
    try:
        page.goto(f"{workweb_preview}/ui/")
        small = page.evaluate(
            "() => [...document.querySelectorAll('.topbar button')]"
            ".map(el => Math.min(el.getBoundingClientRect().height, el.getBoundingClientRect().width))"
        )
        assert small and min(small) >= 36, small
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    finally:
        page.close()
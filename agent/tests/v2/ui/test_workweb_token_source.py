"""W02.1 的令牌来源守卫：主题色板单源，两个入口读同一份文件。

WorkWeb 的主题色板（白色／黑色／青瓷）真源是仓库公共文件 ``web/ui/tokens.css``，
按 ``<html data-workweb>`` 根标记限定，变量名带 ``--workweb-`` 前缀，不与 V2
自己的令牌冲突。``WorkWeb/ui/tokens.css`` 只保留结构令牌与旧变量名映射。

两个入口必须读到同一份公共文件：

- 实例入口 ``/assets/ui/tokens.css`` 由 V2 静态挂载（``web_assets()/ui/``）提供；
- 静态预览入口（fixture 与 ``WorkWeb/preview.py``）只映射这一个公共文件。

组件样式表不得散落主题色板色值；mask 渐变里的 ``#000`` 是形状模板而非颜色，
登记为唯一例外。
"""

from __future__ import annotations

import re
import urllib.request

from omni_test_support.paths import REPOSITORY_ROOT as REPOSITORY_ROOT
from test_workweb_ui import workweb_preview as workweb_preview

PUBLIC_TOKENS = REPOSITORY_ROOT / "web/ui/tokens.css"
WORKWEB_TOKENS = REPOSITORY_ROOT / "WorkWeb/ui/tokens.css"
WORKBENCH_HTML = REPOSITORY_ROOT / "WorkWeb/ui/index.html"
COMPONENT_STYLESHEETS = [
    REPOSITORY_ROOT / "WorkWeb/ui/components.css",
    REPOSITORY_ROOT / "WorkWeb/ui/workspace.css",
    REPOSITORY_ROOT / "WorkWeb/ui/workspace-nav.css",
    REPOSITORY_ROOT / "WorkWeb/ui/board.css",
    REPOSITORY_ROOT / "WorkWeb/ui/configuration.css",
    REPOSITORY_ROOT / "WorkWeb/ui/ticket.css",
    REPOSITORY_ROOT / "WorkWeb/ui/review.css",
    REPOSITORY_ROOT / "WorkWeb/ui/owner-controls.css",
]

# 主题色板变量（去掉 --workweb- 前缀）。三套主题的公共块必须各定义一份。
PALETTE = [
    "paper",
    "paper-deep",
    "surface",
    "surface-raised",
    "surface-muted",
    "ink",
    "ink-strong",
    "muted",
    "faint",
    "line",
    "line-strong",
    "teal",
    "teal-deep",
    "teal-soft",
    "teal-ink",
    "teal-contrast",
    "danger",
    "danger-soft",
    "warning",
    "warning-soft",
    "running",
    "running-soft",
    "ambient-left",
    "ambient-right",
    "focus",
    "overlay",
    "shadow",
    "shadow-subtle",
]
# 主题块：light 由默认块 html[data-workweb] 承载（data-theme="light" 时它仍
# 匹配），dark 与 celadon 各有显式覆盖块。celadon 原本就不覆盖 warning 两项
# （继承白色），保真迁移后同样缺席。
SCOPED_BLOCKS = {
    None: PALETTE,
    "dark": PALETTE,
    "celadon": [name for name in PALETTE if name not in ("warning", "warning-soft")],
}

# 组件样式表里唯一允许的十六进制值：mask 渐变的形状模板，不是颜色。
ALLOWED_COMPONENT_HEXES = {"linear-gradient(#000 0 0)"}


def public_source() -> str:
    return PUBLIC_TOKENS.read_text(encoding="utf-8")


def workweb_source() -> str:
    return WORKWEB_TOKENS.read_text(encoding="utf-8")


def public_workweb_block(theme: str | None) -> str:
    """The scoped palette block of the public source for one theme."""
    source = public_source()
    if theme is None:
        match = re.search(r"^html\[data-workweb\] \{(.*?)^\}", source, re.S | re.M)
    else:
        match = re.search(rf"^html\[data-workweb\]\[data-theme=\"{theme}\"\] \{{(.*?)^\}}", source, re.S | re.M)
    assert match, f"公共源没有 WorkWeb 的主题块：data-theme={theme}"
    return match.group(1)


def test_the_public_source_scopes_the_workweb_palette_behind_the_root_marker():
    for theme, names in SCOPED_BLOCKS.items():
        block = public_workweb_block(theme)
        for name in names:
            assert f"--workweb-{name}:" in block, f"公共源主题块缺 --workweb-{name}（theme={theme}）"
    # 根标记限定意味着 V2 页面（html 上没有 data-workweb）读不到这些值。
    scoped = re.findall(r"^html\[data-workweb\]", public_source(), re.M)
    assert len(scoped) >= 3


def test_workweb_tokens_map_legacy_names_to_the_public_source():
    source = workweb_source()
    for name in PALETTE:
        mapping = re.search(rf"^  --{name}: var\(--workweb-{name}\);$", source, re.M)
        assert mapping, f"WorkWeb 令牌没有把 --{name} 映射到公共变量"
    # 旧变量名只出现映射，不再出现主题色板色值：映射行之外不得再定义这些名字。
    for name in PALETTE:
        definitions = re.findall(rf"^  --{name}:", source, re.M)
        assert len(definitions) == 1, f"--{name} 在 WorkWeb 令牌里定义了 {len(definitions)} 次"


def test_the_workbench_marks_its_root_and_loads_the_public_tokens():
    html = WORKBENCH_HTML.read_text(encoding="utf-8")
    assert "data-workweb" in html.split("<body", 1)[0], "WorkWeb 壳没有打根标记"
    public_pos = html.find('href="/assets/ui/tokens.css')
    local_pos = html.find('href="tokens.css')
    assert public_pos != -1, "WorkWeb 壳没有引用公共令牌真源"
    assert local_pos != -1, "WorkWeb 壳没有引用本地结构与映射令牌"
    assert public_pos < local_pos, "公共令牌必须先于本地映射加载"


def test_both_entries_serve_the_same_public_tokens(workweb_preview):
    expected = public_source().replace("\r\n", "\n")
    with urllib.request.urlopen(f"{workweb_preview}/assets/ui/tokens.css") as response:
        served = response.read().decode("utf-8")
    assert served.replace("\r\n", "\n") == expected, "静态预览的公共令牌与真源不一致"
    # 真实入口：V2 静态挂载 /assets/ui/ 指向 web/ui/，同一份文件。
    from omni.composition.http import web_assets

    assert (web_assets() / "ui/tokens.css").resolve() == PUBLIC_TOKENS.resolve(), "实例入口的令牌路径没有指向公共真源"


def test_no_component_stylesheet_carries_a_theme_hex():
    problems = []
    for path in COMPONENT_STYLESHEETS:
        source = path.read_text(encoding="utf-8")
        for hex_value in re.findall(r"#[0-9a-fA-F]{3,8}\b", source):
            context = re.search(rf"[^\n]*{re.escape(hex_value)}[^\n]*", source).group(0).strip()
            if not any(allowed in context for allowed in ALLOWED_COMPONENT_HEXES):
                problems.append((path.name, hex_value, context))
        for rgb_value in re.findall(r"\brgba?\([^)]*\)", source):
            problems.append((path.name, rgb_value, "裸 rgb 色值绕过令牌单源"))
    assert not problems, f"组件样式散落十六进制色值：{problems}"


def test_component_layer_loads_between_tokens_and_workspace():
    html = WORKBENCH_HTML.read_text(encoding="utf-8")
    local_pos = html.find('href="tokens.css')
    components_pos = html.find('href="components.css')
    workspace_pos = html.find('href="workspace.css')
    assert components_pos != -1, "WorkWeb 壳没有引用统一组件层"
    assert local_pos < components_pos < workspace_pos, "组件层必须位于本地令牌之后、页面样式之前"

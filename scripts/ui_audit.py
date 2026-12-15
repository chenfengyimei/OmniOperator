"""Automated WorkWeb UI audit: horizontal overflow, accessible names, page errors.

Runs Playwright Chromium against a temporary clean-HEAD instance for four
viewports and the three built-in themes (URL ``?theme=`` preview, no preference
is persisted). Screenshots are optional and stay under ``output/``.

Usage:
    uv run --no-sync python scripts/ui_audit.py --write
    uv run --no-sync python scripts/ui_audit.py --check
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/ui-audit-baseline.json")
VIEWPORTS = ((1440, 900), (1024, 768), (760, 900), (390, 844))
THEMES = ("dark", "light", "celadon")
AUDIT_SCRIPT = """
() => {
  const visible = (el) => {
    const style = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
  };
  const name = (el) => (el.getAttribute('aria-label') || el.getAttribute('title') || el.textContent || '').trim();
  const buttons = [...document.querySelectorAll('button')].filter(visible);
  const unnamedButtons = buttons.filter((button) => !name(button)).map((button) => button.outerHTML.slice(0, 120));
  const links = [...document.querySelectorAll('a[href]')].filter(visible);
  const unnamedLinks = links.filter((link) => !name(link)).map((link) => link.outerHTML.slice(0, 120));
  const images = [...document.querySelectorAll('img')];
  const imagesWithoutAlt = images.filter((image) => !image.hasAttribute('alt')).length;
  const labelled = new Set([...document.querySelectorAll('label[for]')].map((label) => label.getAttribute('for')));
  const controls = [...document.querySelectorAll('input, select, textarea')]
    .filter(visible)
    .filter((el) => !(el instanceof HTMLInputElement && el.type === 'hidden'));
  const hasControlName = (el) =>
    Boolean(
      el.getAttribute('aria-label') ||
        el.getAttribute('aria-labelledby') ||
        el.getAttribute('title') ||
        el.getAttribute('placeholder') ||
        (el.id && labelled.has(el.id)) ||
        el.closest('label'),
    );
  const controlsWithoutLabel = controls
    .filter((el) => !hasControlName(el))
    .map((el) => el.outerHTML.slice(0, 120));
  const roleControls = [...document.querySelectorAll('[role=button],[role=link],[role=tab],[role=menuitem],[role=checkbox],[role=switch]')].filter(visible);
  const unfocusableRoleControls = roleControls
    .filter((el) => {
      if (el.matches('button, a[href], input, select, textarea')) return false;
      const tabindex = el.getAttribute('tabindex');
      return tabindex === null || Number(tabindex) < 0;
    })
    .map((el) => el.outerHTML.slice(0, 120));
  const ids = [...document.querySelectorAll('[id]')].map((el) => el.id);
  const duplicateIds = [...new Set(ids.filter((id, index) => ids.indexOf(id) !== index))].slice(0, 10);
  const emptyStates = [...document.querySelectorAll('[id$="-empty"]')].map((element) => ({
    id: element.id,
    text: (element.textContent || '').trim(),
    visible: visible(element),
  }));
  const emptyStatesWithoutText = emptyStates
    .filter((entry) => entry.visible && !entry.text)
    .map((entry) => entry.id);
  const root = document.documentElement;
  return {
    overflow: root.scrollWidth > root.clientWidth + 1,
    scrollWidth: root.scrollWidth,
    clientWidth: root.clientWidth,
    theme: root.getAttribute('data-theme'),
    domNodes: document.querySelectorAll('*').length,
    visibleButtons: buttons.length,
    unnamedButtons,
    unnamedLinks,
    imagesWithoutAlt,
    controlsWithoutLabel,
    unfocusableRoleControls,
    duplicateIds,
    emptyStates,
    emptyStatesWithoutText,
  };
}
"""


def _load_frontend_perf():
    spec = importlib.util.spec_from_file_location("frontend_perf", ROOT / "scripts" / "frontend_perf.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


frontend_perf = _load_frontend_perf()


def audit_page(page) -> dict:
    return page.evaluate(AUDIT_SCRIPT)


def audit_problems(result: dict) -> list[str]:
    problems: list[str] = []
    label = f"{result.get('width')}x{result.get('height')}/{result.get('theme')}"
    if result.get("overflow"):
        problems.append(f"{label}: horizontal overflow ({result.get('scrollWidth')}>{result.get('clientWidth')})")
    if result.get("unnamedButtons"):
        problems.append(f"{label}: {len(result['unnamedButtons'])} button(s) without accessible name")
    if result.get("unnamedLinks"):
        problems.append(f"{label}: {len(result['unnamedLinks'])} link(s) without accessible name")
    if result.get("imagesWithoutAlt", 0) > 0:
        problems.append(f"{label}: {result['imagesWithoutAlt']} image(s) without alt")
    if result.get("controlsWithoutLabel"):
        problems.append(f"{label}: {len(result['controlsWithoutLabel'])} form control(s) without label/aria-label")
    if result.get("unfocusableRoleControls"):
        problems.append(f"{label}: {len(result['unfocusableRoleControls'])} role control(s) not keyboard focusable")
    if result.get("duplicateIds"):
        problems.append(f"{label}: duplicate id(s): {', '.join(result['duplicateIds'])}")
    if result.get("emptyStatesWithoutText"):
        problems.append(
            f"{label}: empty states without explanatory text: {', '.join(result['emptyStatesWithoutText'])}"
        )
    if len(result.get("emptyStates") or []) < 5:
        problems.append(f"{label}: fewer than 5 registered empty-state containers")
    if result.get("page_errors", 0) > 0:
        problems.append(f"{label}: {result['page_errors']} uncaught page error(s)")
    return problems


def measure(root: Path, keep: bool, screenshot_dir: Path | None) -> dict:
    work = root / "temp" / "ui-audit" / uuid.uuid4().hex
    home = work / "home"
    try:
        source = frontend_perf.export_head_tree(root, work)
        home.mkdir(parents=True, exist_ok=True)
        # First start initializes the schema and is not measured.
        port = frontend_perf.free_port()
        process = frontend_perf.start_server(root, home, port, source)
        try:
            frontend_perf.wait_ready(port, process)
        finally:
            frontend_perf.stop(process)

        port = frontend_perf.free_port()
        process = frontend_perf.start_server(root, home, port, source)
        try:
            frontend_perf.wait_ready(port, process)
            from playwright.sync_api import sync_playwright

            results: list[dict] = []
            with sync_playwright() as runtime:
                browser = runtime.chromium.launch(headless=True)
                try:
                    for width, height in VIEWPORTS:
                        for theme in THEMES:
                            context = browser.new_context(viewport={"width": width, "height": height})
                            page = context.new_page()
                            errors: list[str] = []
                            page.on("pageerror", lambda error, bucket=errors: bucket.append(str(error)))
                            page.goto(
                                f"http://127.0.0.1:{port}/workweb/?theme={theme}",
                                wait_until="load",
                                timeout=30000,
                            )
                            page.wait_for_timeout(1500)
                            result = audit_page(page)
                            result.update({"width": width, "height": height, "page_errors": len(errors)})
                            results.append(result)
                            if screenshot_dir is not None:
                                screenshot_dir.mkdir(parents=True, exist_ok=True)
                                page.screenshot(path=str(screenshot_dir / f"{width}x{height}-{theme}.png"))
                            context.close()
                finally:
                    browser.close()
            return {"source_commit": _head(root), "results": results}
        finally:
            frontend_perf.stop(process)
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


def _head(root: Path) -> str:
    import subprocess

    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
    ).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--screenshots", type=Path, default=None)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    try:
        payload = measure(root, False, args.screenshots)
    except (RuntimeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    payload = {"schema": 1, **payload}
    problems = [problem for result in payload["results"] for problem in audit_problems(result)]
    payload["problems"] = problems
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    if args.check:
        if problems:
            for problem in problems:
                print(f"error: {problem}", file=sys.stderr)
            return 1
        if not target.is_file():
            print(f"missing UI audit baseline: {target}", file=sys.stderr)
            return 1
        print(f"ui audit: ok ({len(payload['results'])} viewport/theme combinations)")
        return 0
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    print(json.dumps(payload, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

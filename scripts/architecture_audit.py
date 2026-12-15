"""Architecture ratchet: V2 module import graph and cycle allowlist.

Builds the static import graph of the V2 four layers (domain, application,
adapters, composition), detects cycles and compares them with a committed
baseline. ``--check`` fails when a new cycle appears; existing cycles are an
explicit, reviewable allowlist that can only shrink.

Usage:
    uv run --no-sync python scripts/architecture_audit.py --write
    uv run --no-sync python scripts/architecture_audit.py --check
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from collections.abc import Iterable
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/architecture-baseline.json")
LAYERS = ("domain", "application", "adapters", "composition")
SOURCE = Path("agent/src/omni")


def module_name(relative: Path) -> str:
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return "omni." + ".".join(parts)


def edges_for(path: Path, relative: Path, nodes: set[str]) -> set[str]:
    package = "omni." + ".".join(relative.with_suffix("").parts[:-1])
    targets: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8"))

    def is_type_checking(node: ast.AST) -> bool:
        return (isinstance(node, ast.Name) and node.id == "TYPE_CHECKING") or (
            isinstance(node, ast.Attribute) and node.attr == "TYPE_CHECKING"
        )

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.If) and is_type_checking(node.test):
            # TYPE_CHECKING imports are static-analysis only; they are not runtime edges.
            for child in node.orelse:
                visit(child)
            return
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [item.name for item in node.names]
            else:
                base = (
                    resolve_name("." * node.level + (node.module or ""), package) if node.level else (node.module or "")
                )
                names = [base]
                for alias in node.names:
                    names.append(f"{base}.{alias.name}")
            for name in names:
                if not name.startswith("omni."):
                    continue
                for option in (name, name.rsplit(".", 1)[0] if "." in name else name):
                    if option in nodes:
                        targets.add(option)
                        break
            return
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return targets


def graph(root: Path) -> dict[str, set[str]]:
    base = root / SOURCE
    nodes: set[str] = set()
    for layer in LAYERS:
        for path in (base / layer).rglob("*.py"):
            nodes.add(module_name(path.relative_to(base)))
    result: dict[str, set[str]] = {}
    for layer in LAYERS:
        for path in (base / layer).rglob("*.py"):
            name = module_name(path.relative_to(base))
            result[name] = edges_for(path, path.relative_to(base), nodes)
    return result


def _cycle_key(cycle: list[str]) -> tuple[str, ...]:
    if not cycle:
        return ()
    nodes = cycle[:-1] if cycle[0] == cycle[-1] else cycle
    rotations = [tuple(nodes[index:] + nodes[:index]) for index in range(len(nodes))]
    return min(rotations)


def find_cycles(imports: dict[str, Iterable[str]]) -> list[list[str]]:
    adjacency = {name: sorted(targets) for name, targets in imports.items()}
    color: dict[str, int] = {}
    stack: list[str] = []
    found: set[tuple[str, ...]] = set()

    def visit(name: str) -> None:
        color[name] = 1
        stack.append(name)
        for target in adjacency.get(name, ()):
            if color.get(target, 0) == 0:
                visit(target)
            elif color.get(target) == 1:
                index = stack.index(target)
                cycle = stack[index:] + [target]
                found.add(_cycle_key(cycle))
        stack.pop()
        color[name] = 2

    for name in sorted(adjacency):
        if color.get(name, 0) == 0:
            visit(name)
    return [list(cycle) + [cycle[0]] for cycle in sorted(found)]


def build_report(root: Path) -> dict:
    imports = graph(root)
    cycles = find_cycles(imports)
    return {
        "schema": 1,
        "layers": list(LAYERS),
        "modules": len(imports),
        "edges": sum(len(targets) for targets in imports.values()),
        "cycles": cycles,
    }


def compare(current: dict, baseline: dict) -> list[str]:
    known = {_cycle_key(list(cycle)) for cycle in baseline.get("cycles") or []}
    current_keys = {_cycle_key(list(cycle)) for cycle in current.get("cycles") or []}
    errors: list[str] = []
    for cycle in sorted(current_keys - known):
        errors.append("new import cycle: " + " -> ".join([*cycle, cycle[0]]))
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    report = build_report(root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    if args.write:
        if report["modules"] == 0:
            print("no V2 modules found", file=sys.stderr)
            return 1
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target} ({report['modules']} modules, {len(report['cycles'])} cycles)")
        return 0
    if args.check:
        if not target.is_file():
            print(f"missing architecture baseline: {target}", file=sys.stderr)
            return 1
        baseline = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(report, baseline)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(
            f"architecture: ok ({report['modules']} modules, {report['edges']} internal edges, "
            f"{len(report['cycles'])} known cycles, no new cycle)"
        )
        return 0
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

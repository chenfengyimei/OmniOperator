"""Validate the WorkWeb provider/model preset catalog and snapshot its fingerprint.

The catalog lives in ``WorkWeb/ui/panels/model-presets.js`` (native ES module).
Node is used only to import it and print JSON; the validation and digest are
deterministic and offline.

Usage:
    uv run --no-sync python scripts/provider_catalog.py --write
    uv run --no-sync python scripts/provider_catalog.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/provider-catalog.json")
CATALOG = Path("WorkWeb/ui/panels/model-presets.js")
NODE_IMPORT = (
    "import('./WorkWeb/ui/panels/model-presets.js').then((m) => process.stdout.write(JSON.stringify(m.PROVIDERS)))"
)


def load_catalog(root: Path) -> list[dict]:
    result = subprocess.run(
        ["node", "--input-type=module", "-e", NODE_IMPORT],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"node import failed: {result.stderr.strip()[-500:]}")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"catalog is not JSON: {exc}") from exc
    if not isinstance(payload, list):
        raise TypeError("catalog must be an array")
    return payload


def validate(providers: list[dict]) -> list[str]:
    issues: list[str] = []
    provider_ids: set[str] = set()
    for provider in providers:
        if not isinstance(provider, dict):
            issues.append("provider entry is not an object")
            continue
        identity = str(provider.get("id") or "")
        if not identity:
            issues.append("provider without id")
            continue
        if identity in provider_ids:
            issues.append(f"duplicate provider id: {identity}")
        provider_ids.add(identity)
        if not str(provider.get("name") or "").strip():
            issues.append(f"provider {identity} has no name")
        models = provider.get("models")
        if not isinstance(models, list):
            issues.append(f"provider {identity} models is not an array")
            models = []
        if identity != "custom":
            if not models:
                issues.append(f"provider {identity} has no models")
            if not str(provider.get("base") or "").strip():
                issues.append(f"provider {identity} has no base URL")
        local_ids: set[str] = set()
        for model in models:
            if not isinstance(model, dict):
                issues.append(f"provider {identity} has a non-object model")
                continue
            model_id = str(model.get("id") or "")
            if not model_id:
                issues.append(f"provider {identity} has a model without id")
                continue
            if model_id in local_ids:
                issues.append(f"duplicate model id in provider {identity}: {model_id}")
            local_ids.add(model_id)
            context = model.get("ctx")
            output = model.get("out")
            if not isinstance(context, int) or not isinstance(output, int):
                issues.append(f"model {model_id} needs integer ctx/out")
            elif not (context > output > 0):
                issues.append(f"model {model_id} needs ctx > out > 0")
            if not str(model.get("label") or "").strip():
                issues.append(f"model {model_id} has no label")
    return issues


def shared_model_ids(providers: list[dict]) -> list[str]:
    """Model ids offered by more than one provider (aggregators reuse first-party ids)."""
    owners: dict[str, set[str]] = {}
    for provider in providers:
        if not isinstance(provider, dict):
            continue
        identity = str(provider.get("id") or "")
        for model in provider.get("models") or []:
            if isinstance(model, dict) and model.get("id"):
                owners.setdefault(str(model["id"]), set()).add(identity)
    return sorted(model_id for model_id, providers_with_id in owners.items() if len(providers_with_id) > 1)


def canonical(providers: list[dict]) -> dict:
    entries = []
    for provider in sorted(providers, key=lambda item: str(item.get("id"))):
        models = sorted(
            (
                {"id": str(model.get("id")), "ctx": model.get("ctx"), "out": model.get("out")}
                for model in (provider.get("models") or [])
                if isinstance(model, dict)
            ),
            key=lambda item: item["id"],
        )
        entries.append(
            {
                "id": str(provider.get("id")),
                "name": str(provider.get("name")),
                "base": str(provider.get("base") or ""),
                "ref": str(provider.get("ref") or ""),
                "models": models,
            }
        )
    return {"providers": entries}


def digest(providers: list[dict]) -> str:
    text = json.dumps(canonical(providers), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_report(root: Path) -> dict:
    providers = load_catalog(root)
    issues = validate(providers)
    model_count = sum(len(provider.get("models") or []) for provider in providers if isinstance(provider, dict))
    return {
        "schema": 1,
        "catalog": str(CATALOG),
        "providers": len(providers),
        "models": model_count,
        "digest": digest(providers),
        "issues": issues,
        "shared_model_ids": shared_model_ids(providers),
        "provider_ids": [str(provider.get("id")) for provider in providers if isinstance(provider, dict)],
    }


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
    try:
        report = build_report(root)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    if args.check:
        errors = list(report["issues"])
        if target.is_file():
            baseline = json.loads(target.read_text(encoding="utf-8"))
            if baseline.get("digest") != report["digest"]:
                errors.append("provider catalog changed; regenerate the baseline")
        else:
            errors.append(f"missing provider catalog baseline: {target}")
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(
            f"provider catalog: ok ({report['providers']} providers, {report['models']} models, "
            f"digest {report['digest'][:12]}…)"
        )
        return 0
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

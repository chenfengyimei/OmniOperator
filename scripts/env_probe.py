"""Probe the host for 1.1.0 external-platform prerequisites and write a receipt.

Read-only: no service is started, no secret value is read or printed. Each check
records ``pass`` / ``unavailable`` / ``not-applicable`` plus the exact repro
command so W1 items without conditions stay auditable as env-blocked evidence.

Usage:
    uv run --no-sync python scripts/env_probe.py --output docs/v/evidence/env-probe-2026-12-14.json
    uv run --no-sync python scripts/env_probe.py --skip-browser --json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_ENV_NAMES = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "DEEPSEEK_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "OMNI_MODEL_API_KEY",
)


def run(command: list[str], timeout: int = 15) -> tuple[int, str]:
    try:
        result = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        output = (result.stdout + result.stderr).strip()
        return result.returncode, output
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)


def check(name: str, status: str, detail: str, repro: str) -> dict:
    return {"name": name, "status": status, "detail": detail, "repro": repro}


def check_git() -> dict:
    code, output = run(["git", "rev-parse", "--short", "HEAD"])
    if code != 0:
        return check("git", "unavailable", output[:300], "git rev-parse HEAD")
    code, branch = run(["git", "branch", "--show-current"])
    code, dirty = run(["git", "status", "--porcelain"])
    state = "dirty" if dirty else "clean"
    return check(
        "git", "pass", f"HEAD {output}, branch {branch or 'detached'}, worktree {state}", "git status --short --branch"
    )


def check_docker() -> dict:
    executable = shutil.which("docker")
    if not executable:
        return check("container-engine", "unavailable", "docker CLI not on PATH", "docker version")
    code, output = run(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20)
    if code == 0 and output:
        return check("container-engine", "pass", f"engine {output}", "docker version")
    return check(
        "container-engine",
        "unavailable",
        output.splitlines()[0][:300] if output else "docker engine unreachable",
        "docker build -f deploy/v2/Dockerfile -t omnioperator:rc . && uv run --no-sync python scripts/check_v2_container.py --image omnioperator:rc --output <dir>",
    )


WSL_DISTROS = ("UbuntuCustom", "Ubuntu", "Ubuntu-24.04", "Ubuntu-22.04", "Debian")
WSL_DESKTOP_SCRIPT = (
    "uname -r; "
    "test -S /tmp/.X11-unix/X0 && echo wslg-x11 || echo no-x11; "
    "test -d /run/systemd/system && echo systemd || echo no-systemd; "
    "ls /usr/libexec/xdg-desktop-portal 2>/dev/null | wc -l"
)


def check_wsl() -> dict:
    if sys.platform != "win32":
        return check("wsl", "not-applicable", "not a Windows host", "wsl -l -v")
    executable = shutil.which("wsl")
    if not executable:
        return check("wsl", "unavailable", "wsl.exe not on PATH", "wsl -l -v")
    code, output = run(["wsl.exe", "-l", "-v"], timeout=20)
    if code == 0 and output:
        return check("wsl", "pass", output.replace("\x00", "").strip()[:500], "wsl -l -v")
    return check("wsl", "unavailable", output[:300] or "no WSL distribution", "wsl --install")


def check_browser() -> dict:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        return check("browser", "unavailable", f"playwright import failed: {exc}", "uv sync --frozen")
    try:
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(headless=True)
            version = browser.version
            browser.close()
        return check("browser", "pass", f"chromium {version}", "uv run --no-sync python -m playwright install chromium")
    except Exception as exc:  # noqa: BLE001 - report the actual launch failure
        return check(
            "browser",
            "unavailable",
            str(exc)[:300],
            "uv run --no-sync python -m playwright install chromium",
        )


def check_model_config() -> dict:
    configured = [name for name in MODEL_ENV_NAMES if os.environ.get(name)]
    config_paths = [ROOT / "config" / "config.yaml", ROOT / ".env"]
    existing = [str(path.relative_to(ROOT)) for path in config_paths if path.is_file()]
    if configured:
        return check(
            "model-endpoint",
            "pass",
            f"{len(configured)} API key env var(s) present: {', '.join(configured)}; config files: {existing}",
            "verify with an authorized endpoint and budget before KERNEL-EVAL collect",
        )
    return check(
        "model-endpoint",
        "env-blocked",
        f"no model API key env var present; config files: {existing or 'none'}",
        "configure an authorized model endpoint/profile and rerun",
    )


def check_signing() -> dict:
    if sys.platform == "win32":
        signtool = shutil.which("signtool")
        certutil = shutil.which("certutil")
        return check(
            "signing",
            "pass" if signtool else "env-blocked",
            f"signtool={'present' if signtool else 'missing'}, certutil={'present' if certutil else 'missing'}",
            "obtain owner-approved Authenticode certificate, then sign the release wheel",
        )
    if sys.platform == "darwin":
        codesign = shutil.which("codesign")
        return check(
            "signing",
            "pass" if codesign else "env-blocked",
            f"codesign={'present' if codesign else 'missing'}",
            "obtain Developer ID + notarization credentials, then sign and notarize",
        )
    return check("signing", "env-blocked", "no desktop signing toolchain detected", "install platform signing tools")


def check_native_service() -> dict:
    if sys.platform == "win32":
        executable = shutil.which("sc")
        return check(
            "native-service",
            "pass" if executable else "unavailable",
            "Windows service manager available; clean VM/system-scope target not verified here",
            "clean Windows VM: scripts/install_v2.py + service capture/plan/apply-operation",
        )
    if sys.platform == "darwin":
        launchctl = shutil.which("launchctl")
        return check(
            "native-service",
            "pass" if launchctl else "unavailable",
            "launchctl available; TCC/LaunchAgent receipts come from the Mac mini session",
            "macOS: agent/scripts/accept_macos_services.py",
        )
    return check(
        "native-service",
        "unavailable",
        "no systemd/logind session detected by this probe",
        "native Linux: systemd user service acceptance with logind session",
    )


def check_wsl_desktop() -> dict:
    """Probe a WSL distro for WSLg X11 / systemd / portal prerequisites."""
    if sys.platform != "win32":
        return check("wsl-desktop", "not-applicable", "not a Windows host", "wsl -d <distro> -- sh -c 'uname -r'")
    last_error = "no WSL distribution matched"
    for distro in WSL_DISTROS:
        code, output = run(["wsl.exe", "-d", distro, "--", "sh", "-c", WSL_DESKTOP_SCRIPT], timeout=90)
        if code != 0:
            last_error = output[:200]
            continue
        lines = [line.strip() for line in output.replace("\x00", "").splitlines() if line.strip()]
        text = " ".join(lines)
        kernel = lines[0] if lines else "unknown"
        x11 = "wslg-x11" in text
        systemd = "systemd" in text and "no-systemd" not in text
        portal = next((line for line in lines if line.isdigit()), "0")
        detail = (
            f"{distro}: kernel {kernel}; WSLg X11={'yes' if x11 else 'no'}; "
            f"systemd/logind={'yes' if systemd else 'no'}; xdg-desktop-portal entries={portal}"
        )
        status = "pass" if x11 else "unavailable"
        return check(
            "wsl-desktop",
            status,
            detail,
            "formal HOST-06/07 still needs logind-managed session + portal: "
            f"wsl -d {distro} -- bash -lc 'echo $XDG_SESSION_TYPE; ls /tmp/.X11-unix'",
        )
    return check("wsl-desktop", "unavailable", last_error, "wsl --install -d Ubuntu")


CHECKS = (
    ("git", check_git),
    ("container-engine", check_docker),
    ("wsl", check_wsl),
    ("wsl-desktop", check_wsl_desktop),
    ("browser", check_browser),
    ("model-endpoint", check_model_config),
    ("signing", check_signing),
    ("native-service", check_native_service),
)


def summarize(checks: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for item in checks:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--skip-browser", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    checks = []
    for name, probe in CHECKS:
        if args.skip_browser and name == "browser":
            checks.append(check("browser", "skipped", "--skip-browser", "rerun without --skip-browser"))
            continue
        checks.append(probe())
    code, uv_version = run(["uv", "--version"])
    payload = {
        "format": "omni-env-probe-1",
        "date": datetime.now(UTC).astimezone().isoformat(timespec="seconds"),
        "host": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "uv": uv_version if code == 0 else "unavailable",
        },
        "checks": checks,
        "summary": summarize(checks),
        "remaining_gaps": [
            "HOST-03 clean Windows system-scope service (needs clean VM + admin)",
            "HOST-06/07/08 native Linux X11/Wayland/portal and user service",
            "HOST-09/10 AUTH-05 container build/run/isolation",
            "MODEL/BIZ/WEB-10/E2E real models, accounts, devices and media",
            "Windows Authenticode and macOS Developer ID/notarization",
        ],
    }
    text = json.dumps(payload, ensure_ascii=False, indent=1) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {args.output}")
    if args.json:
        print(text, end="")
    print("env probe: " + ", ".join(f"{key}={value}" for key, value in sorted(payload["summary"].items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

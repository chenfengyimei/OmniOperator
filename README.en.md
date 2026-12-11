# OmniOperator ("Little Fish")

**A resident personal agent for local execution and persistent multi-agent collaboration.**

[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12%2B-3776AB)](https://www.python.org/)
[![Status](https://img.shields.io/badge/status-alpha-orange)](docs/v/reference/ACCEPTANCE.md)

WorkWeb is where you start tasks, review tool actions, inspect runs, and receive results. The V2 runtime brings memory, models, scheduling, and authorized local tools together in one instance.

[Chinese README](README.md) · [Project overview](docs/README.md) · [Feature map](docs/v/index/FEATURES.md)

## OmniWeave Architecture (OWA)

**OmniWeave is OmniOperator's single-session orchestration architecture for persistent Worker collaboration and digital-body execution.** A Router plans work from the owner's main session and delegates it to research, coding, verification, or documentation Workers. A Ticket tracks the goal revision, dependencies, progress, and delivery while the owner can continue the conversation.

- **Independent Workers** run in scoped sessions and workspaces. Tasks can run in parallel or wait for dependencies. Repository tasks can produce patch candidates for an independent verification Worker to inspect.
- **Durable collaboration** uses a directed mailbox and versioned artifacts. Queued work and receipts survive restarts and can resume or move to review according to their recorded state.
- **Managed execution** uses scoped mandates, resource authorization, approval, and action receipts. Workers can use managed terminals, browsers, desktop adapters, or Android when the instance and policy grant access.
- **Delivery in the main session** includes results, artifacts, supporting receipts, and decisions that need the owner's attention.

OWA shares the V2 queue, approvals, budget accounting, and `omni.db`. It is off by default. With the `enabled` mode, the owner can designate a private Web session as the main session.

[Enable OWA](docs/README.md#启用-owa) · [Runtime reference](docs/v/reference/OMNIWEAVE.md) · [Architecture specification](docs/v/architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md)

## WorkWeb and capabilities

WorkWeb is the active workbench at `/workweb/`. Sessions, Tickets, approvals, run events, delivery, development queues, files, skills, and tools share the instance's owner API at `/api/v1`. The server publishes its OpenAPI description at `/openapi.json`, and run streams can resume from a cursor.

The V2 runtime supports model routing and budget accounting, memory and retrieval, scheduling and delivery receipts, scoped file and process tools, extensible capabilities, and platform adapters. Available features depend on the host, installed components, credentials, and approval settings. The previous V1 and V2 interfaces are archived, and their bookmarks redirect to WorkWeb.

[Feature directory](WorkWeb/ui/feature-directory.json) · [API map](docs/v/WORKWEB_API_MAP.md) · [Workbench entry points](docs/v/WORKWEB_ARCHIVE.md)

## Quick start

Use [uv](https://docs.astral.sh/uv/) and Python 3.12+.

```sh
git clone --branch master https://gitee.com/chenfengloveyuri/OmniOperator.git
cd OmniOperator
uv sync --frozen
uv run --no-sync python -m omni serve --open-browser
```

On Windows, `start.bat` opens the same workbench after dependency installation. Open [local WorkWeb](http://127.0.0.1:8766/workweb/) and register a model in Settings. Use `omni-web --open-browser` from an installed package. Browser automation uses Playwright Chromium, installed with `uv run --no-sync python -m playwright install chromium`.

[Packaging and recovery](docs/v/reference/V2_PACKAGING.md) · [Operations and diagnostics](docs/v/reference/OPERATIONS.md)

## Validation and development

OmniOperator is in Alpha. The frozen Windows candidate passed the segmented offline gate and has user-service, isolated installation, and upgrade and recovery records. The Mac candidate has separate native arm64, TCC permission, and LaunchAgent records. The acceptance records track remaining checks for native Linux desktops, containers, live models, connected accounts, physical devices, and production signing by environment and candidate.

`master` is the primary branch and `v2` is the development integration branch. Gitee hosts the primary repository, with a GitHub mirror. Python product code is in `agent/` and WorkWeb is in `WorkWeb/ui/`.

[Windows acceptance](docs/v/evidence/windows-final-followup-2026-12-11.json) · [macOS acceptance](docs/v/MAC-MINI-FINAL-DELIVERY-2026-12-10.md) · [Architecture](docs/v/reference/ARCHITECTURE.md) · [Handoff](docs/v/HANDOFF.md) · [Contributing](CONTRIBUTING.md)

## License and usage

OmniOperator is released under [Apache-2.0](LICENSE). Model requests follow the configured provider and instance settings. Follow the terms of any connected services and applicable law. Report vulnerabilities through the channels listed in the [security policy](SECURITY.md).

<h1 align="center">OmniOperator ("Little Fish")</h1>

<div align="center">

**A resident embodied personal agent for local work and persistent multi-agent collaboration.**

[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12%2B-3776AB)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-0078D6)](#quick-start)
[![Status](https://img.shields.io/badge/release-1.0.0-brightgreen)](docs/v/reference/ACCEPTANCE.md)

</div>

> The [Chinese README](README.md) is the authoritative project introduction.

OmniOperator brings conversation, long-term memory, scheduled work, and authorized action into one local V2 instance. In WorkWeb, you can give an instruction, follow a tool call, approve a change, and inspect the resulting files or receipts.

## OmniWeave Architecture (OWA)

**OmniWeave is OmniOperator's single-session orchestration architecture for persistent Worker collaboration and digital-body execution.** The owner uses one private WorkWeb session to start a task, clarify or revise its goal, approve actions, cancel work, and receive the delivery.

| Component | Responsibility |
|---|---|
| **Thread, Trigger, and Ticket** | Associate the source input, main session, goal revisions, task dependencies, and delivery record. |
| **Router** | Plan and assign work, receive clarifications, and assemble the result and unresolved decisions. |
| **Workers and mandates** | Research, coding, verification, and documentation Workers run in scoped sessions and workspaces, with separate tool scopes, budgets, durations, and resource grants. |
| **Durable mailbox and artifacts** | Workers can request and reply to authorized peers, share versioned artifacts, subscribe to updates, and resume from stored receipts. |
| **Managed tools and recovery** | Terminals, browsers, desktop adapters, Android, and long-running jobs use scoped execution, approvals, and leases. Recovery follows recorded dispatch and outcome state. |
| **Engineering delivery** | Coding Workers can produce patches from a fixed Git baseline. Verification Workers inspect candidates in independent copies. The original session keeps the resulting receipts, conflicting paths, and owner decisions. |

### Why it holds together

Multi-agent work is not "let a few models talk to each other" — it is keeping collaboration under control with
real side effects, real failures and real permissions:

- **The main session never goes dark.** The Router yields its execution slot right after submitting a plan, and
  one slot stays reserved for control turns at the default capacity of four. You can add requirements, read
  status or cancel while three Workers are busy. Internal sessions, Worker text and private reports never appear
  in public lists, details or search.
- **Permission is an intersection, not a prompt.** A model's plan proposal grants nothing:
  `policy ∩ root & execution Mandate ∩ Worker Profile and per-turn capture ∩ target body and resource lease`,
  re-checked at admission, capture, before each model call, before each dispatch and on every read. Mandates are
  immutable versioned snapshots binding the main session, owner, goal digest, policy and history epoch, tool
  specs and write risk, budget and deadline; an expired mandate blocks even an already-approved action.
- **Isolation is structural.** Each Worker has its own internal session and private workspace, does not inherit
  the owner's global private memory or skill prompts, does not inherit extensions, MCP or skill catalogs, and
  cannot delegate further. Cost, call counts, per-action approval, receipts and cleanup stay in the kernel ledgers.
- **Collaboration is scoped.** Directed requests reach only authorized peers under the same root Ticket, and only
  the actual recipient may reply. Dependencies and blocking requests are checked for cycles together, requests
  carry deadlines and produce resumable timeouts, and artifacts are immutable, versioned and granted per reader —
  the owner can revoke a reader's access to a version, and erasing a source removes it from every projection.
- **One physical resource, one writer.** Two Workers competing for the same phone or desktop input produce one
  valid holder. A lost receipt leaves an unresolved action that blocks the second approved writer — fail-closed
  with zero device effect — until an independent review resolves it and a fresh observation resumes dispatch.
- **Conflicts go to the owner; delivery happens once.** Overlapping patch candidates on the same baseline are
  never auto-merged or overwritten. Each goal version has exactly one final delivery receipt, reduced from real
  action, cost and delivery ledgers plus verification read receipts to completed / partial / not completed.
  Unknown outcomes are never auto-replayed; failures and gaps are stated explicitly.

Bounds are enforced at runtime independently of model output: up to 8 tasks per root Ticket, 3 concurrent
Workers, a 24-hour root deadline and up to 64 consecutive goal versions per task. Recovery covers admission,
queueing, claiming, dispatch, reporting and mailbox acknowledgement: un-dispatched claims can be re-queued,
settled external actions resume from recorded receipts instead of repeating, and stale generations cannot settle
new claims.

OWA shares the V2 queue, budget ledger, approval flow, and `omni.db`. The default mode is `off`. Use `observe` to record admissions while ordinary V2 turns continue, or `enabled` and designate a private main session to run the Router and Workers.

[Enable OWA](docs/README.md#启用-owa) · [Runtime reference](docs/v/reference/OMNIWEAVE.md) · [Architecture specification](docs/v/architecture/OMNIWEAVE-ARCHITECTURE-SPEC-V1.0.md)

<p align="center">
  <img src="docs/v/assets/workbench.png" alt="OmniOperator web workbench: chat, expanded tool-call chain and side panels (staged demo data)" width="100%">
</p>

*Repository demo showing conversation and tool traces. The current workbench entry is WorkWeb at `/workweb/`.*

## Core capabilities

| Area | What the instance supports |
|---|---|
| **WorkWeb and Agent runtime** | Main sessions, Worker and Ticket status, resumable events, input queues, tasks, clarification, approvals, cancellation, bounded recovery, and engineering delivery. |
| **Models, context, and memory** | Model profiles, routing, token and monetary budgets, context compaction, conversation history, facts, source documents, personas, reflections, and retrieval. |
| **Files, engineering, and terminal** | Scoped file tools, artifact storage, Git baselines, isolated repository copies, patch verification, managed processes, and an opt-in paired executor. |
| **Browser, devices, and media** | Managed Playwright, desktop observations and window leases, ADB Android controls, image grants, video transcription, and storyboards. |
| **Scheduling and channels** | One-off and cron schedules, explicit time zones, run dependencies, QQ via NapCat, Bilibili reading and drafts, durable delivery, and outcome review. |
| **Skills and extensions** | Revisable text skills, trusted plugins, lifecycle Hooks, MCP stdio / Streamable HTTP, tool grants, and explicit OAuth. |
| **Data and operations** | Instance and Agent scopes, credentials, diagnostics, a single SQLite store, backups, recovery, installations, upgrades, and user-service lifecycle. |

WorkWeb presents these capabilities through the authenticated `/api/v1` interface. `/openapi.json` describes HTTP contracts. The feature directory records native controls, read-only views, offline maintenance entry points, and pending public contracts. Older V1 and V2 interfaces are archived, and their bookmarks redirect to WorkWeb.

[Workbench feature directory](WorkWeb/ui/feature-directory.json) · [Full capability map](docs/v/index/FEATURES.md) · [API mapping](docs/v/WORKWEB_API_MAP.md)

## Safety model

- **Action scope and approval** bind permissions, workspace roots, observations, and human consent to the action being dispatched. Fixed commands and defined workspaces are checked by the runtime.
- **Unattended runs and accounts** follow configured rules, tool grants, and channel allowlists. Requests without the required permission enter a denied or review state.
- **Durable action receipts** retain applied, failed, and unknown outcomes. Unknown external effects are held for review to avoid duplicate action.
- **Model budgets and data grants** apply at request assembly and settlement. Image transfer follows the model's authorization, and group-channel access follows its own memory scope.
- **Context, files, and received results** enter the run as scoped data. Tools, workers, and connected devices use limits captured and rechecked by the instance.

[Architecture](docs/v/reference/ARCHITECTURE.md) · [Kernel verification and recovery](docs/v/reference/KERNEL.md) · [Security](SECURITY.md)

## Module map

The [generated module index](docs/v/index/MODULES.md) links source, tests, and interfaces. The [feature map](docs/v/index/FEATURES.md) covers the V2 domains, shared development tooling, and compatibility entries.

| Category | Modules and responsibilities |
|---|---|
| **Platform and data** | Instance paths, scoped data, SQLite transactions and migrations, releases, services, updates, diagnostics, and backup and recovery. |
| **Web APIs** | Owner authentication, session and run routes, WorkWeb, OWA and approvals, memory and artifacts, MCP and capabilities, channels, and devices. |
| **Core and models** | V2 domain and application contracts, instance composition, Agent runtime, context, model adapters, routing, budgets, and approval policies. |
| **Entrances and terminal** | WorkWeb, CLI, scheduling and channel adapters, managed terminal sessions, and compatibility entry points. |
| **Tool capabilities** | Repository and file tools, shell, Playwright, desktop, Android, media, vision, personal memory, scheduling, delegation, and channel tools. |
| **Plugins and extensions** | Skills, MCP, capability providers, plugin lifecycle and Hooks, and historical community compatibility. |
| **Development and validation** | AST indexes, architecture guards, tests, package checks, segmented Windows acceptance, and platform receipts. |

## Quick start

Use [uv](https://docs.astral.sh/uv/) and Python 3.12+. Windows x64 is the primary integration platform. macOS arm64 has separate native and user-service evidence, and Linux support is recorded by environment and feature.

```sh
git clone --branch master https://gitee.com/chenfengloveyuri/OmniOperator.git
cd OmniOperator
uv sync --frozen
uv run --no-sync python -m omni serve --open-browser
```

On Windows, `start.bat` opens the same WorkWeb entry after dependency installation. Open [local WorkWeb](http://127.0.0.1:8766/workweb/) and register a model or a local endpoint in Settings. The installed package exposes `omni-web --open-browser`. Use `--home` to select an independent instance, which stores its database at `data/omni.db`.

Optional components include Playwright Chromium (`uv run --no-sync python -m playwright install chromium`), ADB and an authorized Android device, NapCat for QQ, and local vector or media runtimes. [Packaging and recovery](docs/v/reference/V2_PACKAGING.md) · [Device and channel guides](docs/README.md#能力与使用场景)

## Platform and validation scope

OmniOperator 1.0.0 is the first official release. The frozen Windows candidate passed the segmented offline gate and has user-service, isolated installation, and upgrade and recovery records. The Mac candidate has separate native arm64, TCC, and LaunchAgent records. The acceptance ledger tracks native Linux desktop sessions, containers, live models, accounts and devices, and production signing by environment.

`master` is the primary branch. `v2` is used for development integration. Gitee hosts the primary repository and GitHub mirrors it.

[Windows acceptance](docs/v/evidence/windows-final-followup-2026-12-11.json) · [macOS acceptance](docs/v/MAC-MINI-FINAL-DELIVERY-2026-12-10.md) · [Acceptance criteria](docs/v/reference/ACCEPTANCE.md) · [Handoff](docs/v/HANDOFF.md) · [Contributing](CONTRIBUTING.md)

## License & usage notice

OmniOperator is released under [Apache-2.0](LICENSE). Model requests use the configured provider and instance grants. Follow the terms of connected services and applicable law, and review approvals and receipts for high-impact operations. Report vulnerabilities through the [security policy](SECURITY.md).

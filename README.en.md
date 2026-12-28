<div align="center">

# NX-Agent-Kit

**Let your AI Agent self-adapt to and drive Siemens NX (UG) on your own machine**

An open-source, pure-Python + local MCP framework for Siemens NX automation: describe mechanical parts in natural language, and your Agent inspects your local NX environment, queries matching NXOpen APIs, executes modeling, and reopens the saved `.prt` to verify geometry.

[![CI](https://github.com/wzsgdb-gth/NX-Agent-Kit/actions/workflows/ci.yml/badge.svg)](https://github.com/wzsgdb-gth/NX-Agent-Kit/actions/workflows/ci.yml)
[![Windows x64](https://img.shields.io/badge/Platform-Windows%20x64-0078D6?logo=windows&logoColor=white)](#quick-start)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B%20(No%20Build)-3776AB?logo=python&logoColor=white)](#architecture)
[![MCP Dual Server](https://img.shields.io/badge/MCP-nx__api%20%2B%20nx__runtime-6E56CF)](#architecture)
[![Verified NX 1872](https://img.shields.io/badge/Verified-NX%201872-009999)](docs/RELEASE.md)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE-GPL-3.0)

[中文文档](README.md) · [Quick Start](#quick-start) · [Why NX-Agent-Kit](#why-nx-agent-kit) · [Architecture](#architecture) · [Validation Status](#validation-status) · [Contributing](CONTRIBUTING.md)

</div>

<p align="center">
  <img src="docs/showcase/nx-workpiece.png" alt="Flanged sleeve modeled in Siemens NX 1872 with feature tree" width="92%">
</p>
<p align="center">
  <em>Real Siemens NX 1872 showcase: flanged sleeve with stepped bore, bolt-hole pattern, and full feature tree. For your first smoke test, use the parametric block example below.</em>
</p>

---

## Why NX-Agent-Kit

Traditional NX plugins are compiled for specific releases and break across upgrades. **NX-Agent-Kit stays 100% Python with zero plugin compilation**, shifting version adaptation to your local AI Agent:

| Pillar | What It Means |
|---|---|
| **Autonomous Setup** | One prompt lets your Agent inspect local Python & NX installations, install isolated dependencies, and generate MCP configs. |
| **Local API Adaptation** | Queries NXOpen API declarations directly from the NX version installed on your machine instead of hardcoding guesses. |
| **Safe Self-Repair** | When a Builder signature differs on your NX build, the Agent edits an isolated local variant, verifies it, and keeps instant rollback. |
| **Dual Execution Paths** | Run standalone / batch parts headless via `run_journal.exe`, or interact with an open NX session via the Python live bridge. |
| **Geometry Verification** | Reopens saved `.prt` files in NX to verify body count and bounding box rather than trusting command exit codes alone. |

> Requires **Windows x64**, your own licensed Siemens NX installation, and an AI Agent with local terminal, file, and MCP support (WorkBuddy, Codex, Claude Code, Cursor).

---

## Quick Start

### 1. Send this prompt to your Agent

~~~text
Install https://github.com/wzsgdb-gth/NX-Agent-Kit from main in a new persistent directory or use the current checkout.
Read AGENTS.md and docs/AGENT-SETUP.md. Review the scripts and run `.\setup.ps1 -CheckOnly` first.
Reuse compatible Python. If missing, you may install it for the current user from official sources.
Install dependencies, back up my client configuration and merge nx_api and nx_runtime without overwriting other services.
Ask me to choose if multiple NX installations are found. Leave NX and licensing unchanged.
Report each check separately: environment, dual-server self-check, client tool call, and live NX bridge status.
~~~

The installer generates standard stdio configs for **WorkBuddy, Codex, Claude Code, and Cursor** (restart WorkBuddy after merging `mcp.json` to load newly added servers; see [docs/AGENT-SETUP.md](docs/AGENT-SETUP.md)).

### 2. Verify headless modeling (no NX window required)

> Use `nx_background_submit` to create a 100 × 60 × 20 mm block and wait for completion. Report the saved PRT path, reopened body count, and bounding box. If interrupted, check job status and artifacts before retrying.

Expected result: **1 solid body** with a reopened bounding box of **100 × 60 × 20 mm**.

### 3. Connect to an open NX window (Live Bridge)

To inspect or edit an open, unsaved work part:
1. Sync your workspace following [docs/RUNTIME.md](docs/RUNTIME.md).
2. In a dedicated test NX session, press **Alt+F8** and run the `setimer_host.py` path shown by `agent.py status`.
3. Call `nx_status` and `nx_toolbox` to inspect the active work part and dynamically available tools.

---

## Architecture

```mermaid
flowchart TD
    A["Natural Language Request"] --> B["Local AI Agent (WorkBuddy / Codex / Claude / Cursor)"]

    subgraph SK["Skill Guidance Layer · Engineering Playbooks"]
        S1["nx-local · Setup, Routing & Reopen Verification"]
        S2["nx-mechanical · Shaft / Flange / Baseplate Modeling & QA"]
        S3["nx-journal · Recording Analysis & Local Reuse"]
        S4["Optional External Skills · Drawing Review / GB/T / ISO 286 / Fasteners"]
    end

    SK -.->|Engineering rules & QA checklists| B

    B --> C["Detect Local Python & NX Installation (setup.ps1 / agent.py doctor)"]
    C --> D["Configure Isolated Env & Dual MCP Servers"]
    D --> E["nx_api · Eyes (Env Probe & Local NXOpen API Lookup)"]
    D --> F["nx_runtime · Hands (Dynamic Tool Discovery & Execution)"]
    E --> G["Agent Planning & Local Adaptation"]
    F --> G
    G -->|New / Batch Parts| H["Background Journal Runner (run_journal.exe)"]
    G -->|Open Work Part| I["Live Python Bridge (setimer_host.py)"]
    H --> J["NXOpen Execution"]
    I --> J
    J --> K["Reopen PRT & Geometry Verification"]
    K -->|Passed| L["Deliver PRT / STEP & Measured Report"]
    K -->|API Mismatch| M["Patch Isolated Variant & Re-verify"]
    M --> G
```

- **Skill Guidance Layer**: Built-in project skills ([nx-local](.agents/skills/nx-local/SKILL.md), [nx-mechanical](.agents/skills/nx-mechanical/SKILL.md), [nx-journal](.agents/skills/nx-journal/SKILL.md)) plus optional mechanical engineering skills guide planning, geometry checks, and safe local adaptation.
- **Dual MCP Servers**: External Python hosts `nx_api` (local API lookup) and `nx_runtime` (modeling tools); **NX's embedded Python** executes the actual geometry code.
- **126 tool declarations** are cataloged in [docs/tools.json](docs/tools.json) and dynamically filtered per session via `nx_toolbox`.
- See [docs/architecture.md](docs/architecture.md), [AGENTS.md](AGENTS.md), [docs/LEARNING.md](docs/LEARNING.md), and [docs/EXTERNAL-SKILLS.md](docs/EXTERNAL-SKILLS.md).

---

## Validation Status

This project is in **developer preview** and tracks verified vs. pending items transparently (see [docs/RELEASE.md](docs/RELEASE.md)):

| Capability | Status | Notes |
|---|---|---|
| Python isolated setup & config generation | ✅ Verified | Tested on Windows x64 with existing Python 3.12; official installer verified by SHA-256 & signature |
| Local NXOpen API lookup (`nx_api`) | ✅ Implemented | Queries .NET declarations & C++ class hints from local NX installation |
| Dual MCP servers (`nx_api` + `nx_runtime`) | ✅ Verified | Stdio handshake, tool discovery, and 10 automated tests passing |
| Headless modeling + PRT reopen verification | ✅ Verified | Verified on **NX 1872** (block creation, save, reopen, body count & bounding box) |
| Isolated variant adaptation & rollback | ✅ Implemented | `agent.py init / verify / activate / rollback` with simulated regression tests |
| 126 tool declarations | 🟡 Partially tested | Dynamically probed per session via `nx_toolbox` |
| WorkBuddy setup & modeling | 🟡 Mostly verified | Verified merging `workbuddy.json` into `~/.workbuddy/mcp.json`, dual-server check, and NX 1872 headless block reopen; full WorkBuddy restart required to load native MCP tools |
| Clean Windows install (no Python) | ⏳ Pending | WinGet & python.org fallback flow awaiting clean-machine test |
| Additional NX versions | ⏳ Testing welcome | Contributions & compatibility reports welcome via [CONTRIBUTING.md](CONTRIBUTING.md) |

---

## Safety & Licensing

- Always test on disposable parts first. Never overwrite unique production files.
- This repository provides no LLM service or Siemens NX license. Keep local configs, license details, and customer models private when using cloud agents.
- Licensed under [GPL-3.0](LICENSE-GPL-3.0) (following the [original baseline](BASELINE.md)). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [LICENSE](LICENSE) for component-level notices.

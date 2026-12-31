<div align="center">

# NX-Agent-Kit

**Connect an AI agent to the Siemens NX installation you already use.**

Describe a part, look up NXOpen interfaces on your machine, and check the geometry NX saves. The V1 preview has [verified a background block and PRT reopen on NX 1872](docs/RELEASE.md).

[![CI](https://github.com/wzsgdb-gth/NX-Agent-Kit/actions/workflows/ci.yml/badge.svg)](https://github.com/wzsgdb-gth/NX-Agent-Kit/actions/workflows/ci.yml)
[![Windows x64](https://img.shields.io/badge/Platform-Windows%20x64-0078D6?logo=windows&logoColor=white)](#quick-start)
[![V1 Python 3.10+](https://img.shields.io/badge/V1_Python-3.10%2B%20(No%20Build)-3776AB?logo=python&logoColor=white)](#architecture)
[![MCP Dual Server](https://img.shields.io/badge/MCP-nx__api%20%2B%20nx__runtime-6E56CF)](#architecture)
[![NX 1872 block test](https://img.shields.io/badge/NX%201872-Block%20tested-009999)](docs/RELEASE.md)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE-GPL-3.0)

[中文文档](README.md) · [Quick Start](#quick-start) · [Why NX-Agent-Kit](#why-nx-agent-kit) · [Architecture](#architecture) · [Validation Status](#validation-status) · [Extensions](#extensions) · [FAQ](#faq) · [Contributing](CONTRIBUTING.md)

</div>

## [V2 public preview 2 · 07.54](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-preview.2)

[Download the Windows bundle](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-preview.2/NXAK-07.54-V2.zip) · [SHA-256 checksums](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-preview.2/SHA256SUMS.txt) · [Report an issue](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues)

Connect a local AI agent to Siemens NX (UG) through MCP. V2 includes an independent core, an optional plugin host and background modeling. Tests on NX 1872.1500 and Designcenter 2612.1700 covered creating a block, saving and reopening a PRT, exporting STEP and measuring a sample part.

1. Install external Python 3.12 with the Windows py launcher and Tcl/Tk. Extract the entire ZIP into a writable folder.
2. Open `v2/Start-V2.cmd` and select **2** to set up dependencies. Internet access or a local package source is required.
3. Reopen the menu, choose **6** and select **一键预览四件套** to preview four examples without NX. Creating actual parts requires a licensed local NX installation.

Use a separate client profile and disposable test parts. Production use and full V1 compatibility have not been validated. The optional Siemens MCP connection and tool discovery were verified, data retrieval is pending. Keep your existing V1 installation.

---

## V1 setup and examples

<p align="center">
  <img src="docs/showcase/nx-workpiece.png" alt="Flanged sleeve modeled in Siemens NX 1872 with feature tree" width="92%">
</p>
<p align="center">
  <em>Real Siemens NX 1872 showcase: flanged sleeve with stepped bore, bolt-hole pattern, and full feature tree. For your first smoke test, use the parametric block example below.</em>
</p>

---

## Why NX-Agent-Kit

Siemens describes its own MCP server in the [Designcenter 2612 announcement](https://blogs.sw.siemens.com/designcenter/designcenter-2612-release-design-without-limits/). This project uses Python and NXOpen to reach installations such as NX 1872 directly through its own local services. It does not require or currently integrate the official server.

Keep the core unchanged while you choose the engineering instructions, reference material and external tools for each task.

| Component | What you can do |
|---|---|
| Core | Look up local APIs, submit a background block or inspect an active work part through the live bridge. |
| [Skills and references](resources/skills/README.md) | Search 55 external skill texts and 165 bibliographic entries. Bring your own reference material. Standards are not bundled in full. |
| [External MCP sources](resources/mcp/README.md) | Adapt selected sources from five servers or connectors and one process manager. None are installed or enabled automatically. |

Start with Windows x64, licensed Siemens NX, an agent with local shell and MCP access, and preferably 64-bit CPython 3.12. Other Python 3.10+ environments must pass dependency checks. Initial installation requires network access.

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

The installer generates configuration files. Merge them into your client before reloading. Configuration templates cover **WorkBuddy, Codex, Claude Code, and Cursor** (restart WorkBuddy after merging `mcp.json` to load newly added servers; see [docs/AGENT-SETUP.md](docs/AGENT-SETUP.md)).

Two PASS lines only verify server startup. In a fresh client session, call `dev_environment` and check the NX build and availability of `nx_status` before proceeding.

### 2. Verify headless modeling (no NX window required)

> Use `nx_background_submit` to create a 100 × 60 × 20 mm block and wait for completion. Report the saved PRT path, reopened body count, and bounding box. If interrupted, check job status and artifacts without automatically resubmitting.

Keep the MCP session open until the job finishes. The built-in background submission accepts only length, width and height in millimeters. For other shapes, use a separately reviewed Journal or available live tools.

Expected result: **1 solid body** with a reopened bounding box of **100 × 60 × 20 mm**.

### 3. Connect to an open NX window (Live Bridge)

To inspect or edit an open, unsaved work part:
1. Sync your workspace following [the environment setup](docs/SETUP.md).
2. In a dedicated test NX session, press **Alt+F8** and run the `setimer_host.py` path shown by `agent.py status`.
3. Call `nx_status` and `nx_toolbox` to inspect the active work part and dynamically available tools.

---

## Architecture

Solid arrows show the core paths. Dashed arrows indicate optional lookups and external tools.

```mermaid
flowchart TB
    A(["Local AI agent"]):::agent
    A -. Look up .-> S["Skills and references<br/>Drawings and fits"]:::skill
    A --> C["Core framework<br/>Two MCP servers"]:::core
    A -. On demand .-> M["External MCP manager<br/>One-shot calls"]:::ext
    C --> D["nx_api<br/>Local NXOpen docs"]:::core
    C --> R["nx_runtime<br/>Execution route"]:::core
    R --> B["Batch Journal<br/>New part"]:::core
    R --> W["Live bridge<br/>Active work part"]:::core
    B --> N["Siemens NX · NXOpen"]:::agent
    W --> N
    N --> V["Verify the result"]:::result
    classDef agent fill:#153353,color:#ffffff,stroke:#153353
    classDef core fill:#eaf3ff,color:#153353,stroke:#5683b5
    classDef skill fill:#f1ecff,color:#492c78,stroke:#9875ca
    classDef ext fill:#fff3db,color:#724509,stroke:#ca9038
    classDef result fill:#e2f6ec,color:#14513d,stroke:#439578
```

External Python runs `nx_api` for local documentation and `nx_runtime` for tool selection. NX's own interpreter runs NXOpen code. A background Journal cannot see unsaved edits in a live session. The three built-in Skills cover setup, mechanical modeling and recorded Journal reuse. See [runtime details](docs/RUNTIME.md) and [Journal learning](docs/LEARNING.md).

## Validation Status

| Scope | Evidence and limitations |
|---|---|
| NX 1872 | A 100 × 60 × 20 mm block was saved and reopened with one solid and the expected bounding box. This does not establish arbitrary part generation. |
| Clients | WorkBuddy configuration merge, service checks and a background job through the configured services were recorded. A native call after restarting WorkBuddy remains unverified. Config generation alone does not confirm a client works. |
| [126 tool declarations](docs/tools.json) | Use `nx_toolbox` to check actual availability. Build, active part, handlers and licenses matter. A .NET or C++ declaration alone cannot confirm a Python binding. |
| Drawing, CAM and CAE | Some drawing operations require unavailable handlers. Troubleshooting notes are not a validated toolpath, drawing or simulation pipeline. |
| Other builds and fresh PCs | Test separately. Include the full Build and execution path in [compatibility reports](CONTRIBUTING.md). |

## Extensions

```mermaid
flowchart TD
    A["Define acceptance criteria"] --> B{"Tool available?"}
    B -->|Yes| C["Run on a test copy"]
    B -->|No| D["Check APIs and catalog"]
    D --> E{"Extension feasible?"}
    E -->|Yes| F["Adapt a local copy<br/>Enable with permission"]
    E -->|No| G["Report missing API<br/>Leave core intact"]
    F --> C
    C --> H{"Result verified?"}
    H -->|Yes| I["Keep evidence and config"]
    H -->|No| J["Check side effects<br/>Restore configuration"]
    classDef good fill:#e2f6ec,color:#14513d,stroke:#439578
    classDef stop fill:#fff3db,color:#724509,stroke:#ca9038
    class I good
    class G,J stop
```

This is a recommended workflow. Only edit copies under `.local/extensions/` and authorized configuration. Reserve `.local/variants/` for separately authorized framework maintenance. A configuration rollback cannot undo edits to a part.

- **Skills.** Skip external sources for simple tasks. Run `python resources/skills/lookup.py "tolerance-stackup"`. At most three suggestions are returned. Use the ID with `--outline` or `--line 1` for up to 30 lines and 1,800 characters per excerpt. Use `--standards` for bibliography searches.
- **External tools.** Run `python tools/mcp-manager/manage.py find STEP`. [The manager](tools/mcp-manager/README.md) searches tags without starting a service. Configure approved tools in `.local/mcp-manager/servers.json` with a separate manager environment. Each call uses a fresh connection. Results show five tool names per page or a 1,200-character preview for large responses. Existing direct registrations need separate migration. Token savings depend on the client.
- **Full upstream sources.** Run `python tools/external-sources/fetch.py --list` and select one with `--repo OWNER/REPO`. This downloads an archive without executing it. Check [adaptation instructions](tools/external-sources/AGENT.md) and licenses before use.

> Ask your agent to find one suitable extension, check dependencies and licenses, adapt a local copy and report what still needs testing. Keep the core unchanged. Confirm before sending data externally, paying or escalating privileges.

## FAQ

**Can I use a local model?** Yes, if its host supports the needed tools and local commands. The framework has no separate dedicated GPU requirement. NX and your model have their own requirements. You provide licensing and any inference or service fees.

**Do I need Alt+F8 every time?** Only load the bridge once per target interactive session. A background job can run without it. For a missing bridge, check the workspace and the selected window.

**How do I update or disconnect?** Back up local extensions, parts and client settings. Regenerate configuration after moving to a new checkout. To disable a backend set its enabled flag to false. Remove only this project's client entries, finish active jobs and save work before deleting local files.

**What comes next?** Priorities include more build and client reports, reproducible feature tests and independent extensions. Official MCP interoperability remains exploratory.

## Safety & Licensing

- Always test on disposable parts first. Never overwrite unique production files.
- This repository provides no LLM service or Siemens NX license. Cloud agents may receive prompts and tool output. Keep local configs, license details, and customer models private when using cloud agents.
- Licensed under [GPL-3.0](LICENSE-GPL-3.0) (following the [original baseline](BASELINE.md)). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [LICENSE](LICENSE) for component-level notices.

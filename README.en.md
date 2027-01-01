# NX-Agent-Kit V2

> **0.7.73 development branch** · [Standard setup and optional packs](docs/V2-STANDARD-0773.md) · [Migration audit](docs/V2-AUDIT-0773.md). The download and prompt below still target Beta 5.

**Build parts in Siemens NX with your AI agent.** Connect to a local NX installation over MCP. Watch features take shape in an interactive session or generate and verify PRT files in the background.

**[Install with your agent](#install-with-your-agent)** · **[Download for Windows · Beta 5 · 0.7.72](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-beta.5/NX-Agent-Kit-v2.0.0-beta.5.zip)** · [Quick start](#first-run) · [Drawing setup](v2/DRAWING771.md) · [Tested configurations](#beta-coverage) · [简体中文](README.md)

> [!WARNING]
> **WorkBuddy only — use background modeling by default.** In local testing, building parts step by step through the live bridge was very slow in WorkBuddy. For new parts, generate the PRT in the background and open it in NX for review. Reserve interactive modeling for live demos or work on the current part.

![Kart-shaped part in NX with extrusions, cylinders, unions and subtractions in the feature tree](https://raw.githubusercontent.com/wzsgdb-gth/NX-Agent-Kit/main/docs/showcase/kart-nx.png)

**Interactive modeling in NX · Kart-shaped part**

The feature tree on the left shows how the body, wheels and holes took shape. This drawing-based example uses estimated dimensions in parts of the cockpit and a plain bore in place of the M30 thread. Check dimensions and tolerances against the drawing before machining.

| Goal | Start here |
| --- | --- |
| Test the installation | [Build a test block](#verify-a-test-part) and verify its volume, file digest and saved geometry |
| Model from a drawing | Configure the [drawing service](v2/DRAWING771.md) separately and review the plan in NX |
| Add specialized tools | Browse the [community catalog](community/README.md), [optional extensions](docs/EXTERNAL-SKILLS.md) and [plugin isolation guide](v2/PLUGINS.md) |

## Install with your agent

Copy the entire prompt into a local agent such as Codex or WorkBuddy. You may need to select an NX version or approve client access. Prefer [manual setup](#first-run)?

~~~text
Install NX-Agent-Kit V2 on this Windows PC and connect it to the current MCP client.
From https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.5
download NX-Agent-Kit-v2.0.0-beta.5.zip and SHA256SUMS.txt. Verify SHA-256 and
stop on mismatch. Extract the full archive to a fresh permanent writable ASCII path.
Preserve older installs and settings. Read 00-使用说明.txt and README.en.md and review
the scripts. Reuse Python 3.12 with Tcl/Tk. Ask me if missing.
Run .\01-安装V2.cmd --no-pause from the extracted root. Stop on failure.
From v2 run .\.venv\Scripts\python.exe -I -B auto_setup69.py --menu
to generate and verify the compact MCP profile. Ask me to choose between multiple
NX versions. If none is found, report it and stop.
Check Selected UG and Profile. Back up the client settings, then merge only the new
V2 services. Ask before replacing any entry. If import requires me, give the profile
path and next steps. Report setup checks, NX version, MCP handshake and actual client
calls separately. Mark unverified steps. Do not launch or modify NX, change licenses,
create models or run V1 installers.
~~~

## First run

[SHA256SUMS.txt](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-beta.5/SHA256SUMS.txt) · [Beta 4 rollback](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.4)

1. Use Windows x64 and Python 3.12 with Tcl/Tk, preferably with the Python launcher. Verify the archive checksum and extract all files to a fresh writable local ASCII path. Keep older installs and profiles separate.
2. Run **01-安装V2.cmd**. It installs dependencies and checks the environment. Press **Y** to create a compact profile, choosing the NX installation by number if prompted. Use **N** to skip. Offline preview is option 6 in v2/Start-V2.cmd.
3. Check the selected build and the printed Profile path. Merge the entries into your local stdio MCP client and open a new session. Option 8 regenerates a profile. **02-检查V2.cmd** repeats diagnostics. Modeling requires a suitable NX installation and license.

**Optional features** · Core modeling needs neither Git nor community plugins. On Windows, the managed pure-compute MCP worker requires an AppContainer. After testing and activating a local profile, run **03-社区投稿.cmd** to preview a contribution. Source publication requires Git, [GitHub CLI](https://cli.github.com/), gh auth login and explicit confirmation of a new public repository. Sharing a profile alone needs no CLI.

The [drawing service](v2/DRAWING771.md) requires separate setup even with the [WorkBuddy plugin](docs/V2-WORKBUDDY.md). Review the plan in NX before creating an unsaved part. A verified undo permits one equivalent retry per step, up to three per part. Stop on uncertain results. See [native features](v2/NATIVE703.md) and [optional plugins](v2/PLUGINS.md).

> Licenses vary by component. [Listed sources](LICENSE-SCOPE.json) on main follow the [personal and small-scale license](LICENSE-PERSONAL.md). The original Beta 1 retains its release terms.

## Verify a test part

Once the V2 background service is available, try this prompt.

> Submit one 20 × 12 × 5 mm block job. Keep the task ID, poll that same service for status and results, and report the volume, relative file path and artifact integrity. If the state is uncertain, stop and return the task ID. Do not submit again.

Expect **1,200 mm³**. After completion, check the file digest and reopen the PRT in NX to verify the solid and dimensions. For interactive work, connect the matching V2 Journal on a disposable metric test part first. Verify the NX version, active part and requested permissions.

## Beta coverage

| Area | Evidence and limitations |
|---|---|
| Version selection | NX 1872.1500 and Designcenter 2612.1700 were tested on one Windows machine. A profile binds to an installation. Switching windows does not change that binding. |
| Modeling | Isolated processes on both versions exercised polygon extrusion, a revolved tube, a box shell with one open face, a seven-groove pulley and rollback after a conflicting cut. Tests included PRT save and reopen and STEP export. |
| Tools | Use keyed_pulley for keyways and optional axial holes, array_plate for chamfered hole arrays and vpulley for a grooved blank. Foreground writes require separate review. |
| Clients | WorkBuddy 0.7.68 adds nxak2-live for NX selection and version-bound background jobs. The ZIP excludes machine-specific configurations. |

See the [development and validation log](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/docs/V2-DEVELOPMENT-PLAN.md). When [reporting a problem](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues), include the NX build, client version, reproduction steps and sanitized errors. Keep client files, license details, customer models and proprietary NX documents private. Cloud agents may receive prompts and tool output.

## Community

[Share an NX adapter](v2/LOCAL_ADAPTERS.md) · [Submit an independent extension](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues/new?template=community-extension.md) · [Community credits](CONTRIBUTORS.md) · [Contributing](CONTRIBUTING.md)

## Return to V1

For [Beta 1](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.1) use a separate folder and restore its matching client configuration after stopping active jobs. Do not mix engines or plugins.

Finish active jobs and save your work. Disable V2 connectors and restore your previous V1 client settings. To reinstall, extract the [V1 archive](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v1-archive/NX-Agent-Kit-V1.zip) separately and follow the [legacy/v1 instructions](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/legacy/v1/README.en.md). The public archive excludes personal profiles. Restoring settings does not undo changes saved to a part.

## Licensing and credits

V1 and its derivatives follow the [original baseline](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/BASELINE.md) under [GPL-3.0](LICENSE-GPL-3.0). The [MIT notice](LICENSE), Copyright (c) 2026 火条猴, applies only to components licensed under MIT by their rights holders. See [third-party notices](THIRD_PARTY_NOTICES.md) for sources, credits and component licenses. NX software, licenses, development documentation and model inference services are supplied separately.

**Source-available components with redistribution restrictions** · See the [file list](LICENSE-SCOPE.json) and [audit](docs/LICENSE-AUDIT.md). Only components explicitly marked `LicenseRef-NXAK-Personal-1.1` use the [personal and small-scale use license](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/LICENSE-PERSONAL.md). Individuals may take paid design work free of license fees. Organizations and affiliates may use the software internally for business with up to 10 actual users combined. Larger deployments require prior written permission from 火条猴, who decides whether a fee applies. Regardless of team size or price, reusing covered code in other products, external redistribution and offering software functionality to third parties require prior written permission. Existing GPL, MIT and third-party licenses and previous releases remain unchanged.

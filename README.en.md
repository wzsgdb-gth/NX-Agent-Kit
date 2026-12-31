# NX-Agent-Kit V2

**07.71 development build** adds a separate [drawing-driven live service](v2/DRAWING771.md). A vision agent interprets the drawing and supplies the features. NX requires confirmation before creating a new unsaved test part. The bundled WorkBuddy generator remains at 0.7.70.

See [fully constrained sketches, associative bearing supports, feature patterns, mirrors and editing copies of existing parts](v2/NATIVE703.md). This branch adds [native NX expressions for hubs and shafts](v2/NATIVE702.md) and [07.70 parametric part families](v2/PARAMETRIC.md). The published Beta 3 download below predates these features.

**V2 Beta 3 · 0.7.69** — Run the [standalone core](v2/CORE_BUNDLE.md) separately from the [optional MCP and Skill host](v2/PLUGINS.md). See the [audit](docs/CORE-INDEPENDENCE-0769.md).

[Optional extensions (Chinese)](docs/EXTERNAL-SKILLS.md) · Browse engineering references, skills, drawing tools and MCP servers. Download only what you need.

> Licenses vary by component. [Listed sources](LICENSE-SCOPE.json) on main follow the [personal and small-scale license](LICENSE-PERSONAL.md). The original Beta 1 retains its release terms.

Connect a local AI agent to Siemens NX (UG) over MCP. Preview parameters offline, select an installed NX build, then verify the geometry of a test part after saving and reopening it. **V2 Beta is the main development line. V1 remains available on a separate rollback branch.**

**[Download V2 Beta 3 for Windows](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-beta.3/NX-Agent-Kit-v2.0.0-beta.3.zip)** · [Release notes](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.3) · [简体中文](README.md) · [Return to V1](#return-to-v1) · [Beta 2](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.2)

[Optional local WorkBuddy plugin](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.3/docs/V2-WORKBUDDY.md)

**Quick setup** — After installation and checks, choose **8** in v2/Start-V2.cmd. One NX installation is selected automatically. With multiple installations, choose a number. Review the 13-tool profile before importing it. Preview the [six compound parts](v2/COMPOUND.md) offline first. See [setup and recovery](docs/V2-BETA3.md).

## First run

Compare the ZIP hash with [SHA256SUMS.txt](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-beta.3/SHA256SUMS.txt) before extraction. Use a fresh, writable local ASCII path such as D:\NXAK\beta3\engine

~~~powershell
Get-FileHash .\NX-Agent-Kit-v2.0.0-beta.3.zip -Algorithm SHA256
~~~

Use Windows x64 and an external Python 3.12 installation with the Windows Python Launcher and Tcl/Tk. You need access to a Python package source. Modeling requires an installed, licensed copy of NX. To use an agent, choose a client with local stdio MCP support.

1. Extract the entire `NX-Agent-Kit-v2.0.0-beta.3.zip` archive into a new, writable folder you intend to keep. If upgrading, retain your V1 folder and back up client settings and parts.
2. Run **`01-安装V2.cmd`** to install dependencies into `v2/.venv`. Run **`02-检查V2.cmd`** to check the environment. You can preview sample parts without NX.
3. Open **`v2/Start-V2.cmd`** and select **6** for the desktop manager. Click **一键预览四件套** to preview a four-hole plate, a profile extrusion, a revolved sleeve and an extruded sector. This displays parameters and theoretical volumes without creating PRT files or consuming an NX license.
4. With NX installed, choose the installation folder containing `NXBIN` or `UGII`. Select **检查环境** (check environment), **验证 MCP 服务** (verify services) and **新建独立配置** (create a separate profile). Import the JSON into a dedicated test profile in your MCP client. Choose explicitly when multiple installations are detected.
5. For background modeling, reopen the menu and select **7**. Choose the target installation if prompted and review the generated `nxak-profile.json` before importing it. Enable only one NX profile in the test environment. Submitting a job attempts to launch a separate licensed NX process.

The installer includes Python dependencies for WorkBuddy. Register plugins, import client settings and review in-session permissions separately. Regenerate the profile after moving the installation or switching NX builds.

[First steps](v2/FIRST_RUN.md) · [Manager](v2/MANAGER.md) · [Version selection](v2/PROFILE_CANDIDATE.md) · [Foreground permissions](v2/EXECUTION_MODES.md) · [Plugin SDK](v2/PLUGIN_SDK.md) (guides in Chinese)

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

## Return to V1

For [Beta 1](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.1) use a separate folder and restore its matching client configuration after stopping active jobs. Do not mix engines or plugins.

Finish active jobs and save your work. Disable V2 connectors and restore your previous V1 client settings. To reinstall, extract the [V1 archive](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v1-archive/NX-Agent-Kit-V1.zip) separately and follow the [legacy/v1 instructions](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/legacy/v1/README.en.md). The public archive excludes personal profiles. Restoring settings does not undo changes saved to a part.

## Licensing and credits

V1 and its derivatives follow the [original baseline](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/BASELINE.md) under [GPL-3.0](LICENSE-GPL-3.0). The [MIT notice](LICENSE), Copyright (c) 2026 火条猴, applies only to components licensed under MIT by their rights holders. See [third-party notices](THIRD_PARTY_NOTICES.md) for sources, credits and component licenses. NX software, licenses, development documentation and model inference services are supplied separately.

**Source-available components with redistribution restrictions** · See the [file list](LICENSE-SCOPE.json) and [audit](docs/LICENSE-AUDIT.md). Only components explicitly marked `LicenseRef-NXAK-Personal-1.1` use the [personal and small-scale use license](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/LICENSE-PERSONAL.md). Individuals may take paid design work free of license fees. Organizations and affiliates may use the software internally for business with up to 10 actual users combined. Larger deployments require prior written permission from 火条猴, who decides whether a fee applies. Regardless of team size or price, reusing covered code in other products, external redistribution and offering software functionality to third parties require prior written permission. Existing GPL, MIT and third-party licenses and previous releases remain unchanged.

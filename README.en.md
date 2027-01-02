<h1 align="center">NX-Agent-Kit · Siemens NX MCP for CAD automation</h1>

<p align="center"><strong>Turn engineering drawings into native Siemens NX parts with Codex or WorkBuddy.</strong></p>

<p align="center">
  <a href="#install-with-your-agent"><strong>Install with your agent</strong></a> ·
  <a href="https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.1.1/NX-Agent-Kit-v2.1.1.zip"><strong>Windows v2.1.1</strong></a> ·
  <a href="#capabilities">Capabilities</a> · <a href="#first-run">Manual setup</a> · <a href="README.md">简体中文</a>
</p>

Review the dimensions with your agent, then approve the build. Local MCP servers use NXOpen to create a `.prt` in the background and reopen it to check the geometry.

[![AI modeling in Siemens NX. Read the drawing, extrude the plate, cut a bore, inspect and rebuild a new PRT](docs/showcase/nx-drawing-to-prt.gif)](docs/NX-MODELING-EXAMPLES.md)

**The volume matched. The bore was 1.118 mm off.** This illustrated replay shows a deliberate offset measured in two NX versions. [Try the plate without a drawing](docs/NX-MODELING-EXAMPLES.md#try-it-with-your-agent) · [Inspect a three-slot disc](docs/NX-MODELING-EXAMPLES.md#02--three-slot-disc-with-stepped-undercuts)

| Three-slot disc | Twin-opening surface | Double-sided ribbed part |
| :---: | :---: | :---: |
| [![Stepped slots and center bore](docs/showcase/three-slot-disc.png)](docs/showcase/nx-three-slot-disc.png) | [![Gold control-net preview of a freeform part](docs/showcase/twin-opening.png)](docs/showcase/nx-twin-opening.png) | [![Toothed ring and center boss](docs/showcase/radial-ring.png)](docs/showcase/radial-ribs.png) |
| [NX feature tree](docs/showcase/nx-three-slot-disc.png) | [Surface patches in NX](docs/showcase/nx-twin-opening.png) | [Ribs on the reverse](docs/showcase/radial-ribs.png) |

## Capabilities

The standard toolkit connects your AI agent to NX for part modeling and inspection. For CNC toolpaths and machine-specific NC output, bring your own CAM tools, tool library and postprocessor. [Define your workflow in a Skill and connect tools through MCP](docs/EXTERNAL-SKILLS.md).

| Task | What you get | What to check |
|---|---|---|
| [Read a drawing](v2/DRAWING771.md) | A vision agent lists dimensions and proposes modeling steps. | Resolve unclear dimensions before approval. |
| [Check a recipe](#install-with-your-agent) | Validate parameters and estimate volume without launching NX. | Preflight alone cannot confirm a working NX license or journal runner. |
| [Build in the background](#verify-a-test-part) | Save a native PRT and get a job ID to retrieve the result. | Check the selected NX version. C# supports 23 of 29 background recipes. |
| [Edit features](v2/NATIVE703.md) | Work with supported sketches, mirrors and patterns. | Test changes on a copy and verify regeneration. |
| [Inspect a saved part](docs/NX-MODELING-EXAMPLES.md) | Compare bore centers and diameters against the drawing at specified sections. | Review threads, tolerances and unmeasured details manually. |
| [Use an open NX window](#tested-configurations) | Watch approved steps in a test part through the live bridge. | Load the matching Journal and confirm the active part before making changes. |

**Try this with your agent after installation** · No drawing required.

> Build a 61 × 43 × 17 mm plate with one Ø16 through hole parallel to Z at X34, Y21. Use the lower-left corner of the base as the origin and extrude along +Z. Show the plan and wait for approval. Submit once in the background, keep the job ID and reopen the saved PRT. Report the measured hole center and diameter, any checks you skipped and the file path.

**Requirements** · Windows x64, a licensed local NX installation and Python 3.12. Selected cases were tested on NX 1872.1500 and Designcenter 2612.1700. [Tested configurations](#tested-configurations) · [Runtime diagnostics](v2/RUNTIME774.md) · [Licensing](#licensing-and-credits)

> [!TIP]
> **Prefer background modeling in WorkBuddy.** In local tests, step-by-step execution over the live bridge was slow. Open the resulting PRT in NX for inspection.

<details>
<summary><strong>View NX screenshots and case limitations</strong></summary>

### Three-slot disc

![Extrusions and Boolean features in Siemens NX](docs/showcase/nx-three-slot-disc.png)

The disc measures 80 mm across and 20 mm thick, with an 18 mm bore and slots spaced 120° apart. Section checks can identify an offset bore even if volume matches.

### Twin-opening surface

![Surface patch boundaries in NX 1872](docs/showcase/nx-twin-opening.png)

The gold image above is a control-net preview. The NX screenshot shows the patch boundaries. Check seams and local contours manually.

### Double-sided CNC exercise

| Ribs and posts | Ring and shoulders |
| :---: | :---: |
| ![Underside with radial ribs](docs/showcase/radial-ribs.png) | ![Toothed ring and bosses](docs/showcase/radial-ring.png) |

Only part of this example was verified. The drawing left the teeth, rear divisions and some steps unclear. Confirm them before machining.

### Interactive modeling in NX

![Kart-shaped part and feature tree in Siemens NX](docs/showcase/kart-nx.png)

The cockpit uses some estimated dimensions and the M30 thread is represented by a plain bore. Check dimensions, threads and tolerances manually.

</details>

## Install with your agent

**New in v2.1.1** · Setup explains which drawing review, preflight and background modeling tools come with Standard and where to connect your own CAM tools for CNC toolpaths, postprocessing and NC output. The modeling engine remains at 0.7.76.

Copy this prompt into a local agent. To install from a local copy, provide the release ZIP and its trusted checksum file or specify their folder. You may need to select an installation, approve connectors or refresh your client.

~~~text
Install NX-Agent-Kit v2.1.1 Standard (internal version 0.7.76) for my current agent on Windows x64.
If I supplied NX-Agent-Kit-v2.1.1.zip or its folder, use only that package
and its trusted SHA256SUMS.txt. Stop if either is missing or the choice is ambiguous.
Only when I specified no local package, download NX-Agent-Kit-v2.1.1.zip and
SHA256SUMS.txt from https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.1.1
Match exactly one checksum entry by full ZIP filename. Use Get-FileHash -Algorithm SHA256.
Stop on mismatch. Extract to a fresh permanent writable private ASCII path.
Keep old installs, jobs and settings. In the folder containing 01-安装V2.cmd, read
00-使用说明.txt and docs/V2-STANDARD-0773.md. Check the first line of 00-使用说明.txt for both v2.1.1 and
internal version 0.7.76. Stop on a mismatch. Review the scripts.
Check Python 3.12, the py launcher, Tcl/Tk and a package source. If all checks pass, run these commands in order.
.\01-安装V2.cmd --no-pause
.\v2\.venv\Scripts\python.exe -I -B .\v2\auto_setup69.py --standard
For ambiguous status ask me to choose NX, then rerun the second command with
--root "selected installation path". Stop on missing NX or failed checks.
Confirm selected_root and build. Proceed only if status is staged or verified and
verification.ok is true. Back up client settings and merge the services from
nxak-profile.json at profile. Keep unrelated entries. Ask about conflicts or multiple
background services. Never enable both versions together. Give manual import or reload steps if needed.
For Codex with a known project folder, copy v2/skills/nxak-modeling to the project's
.agents/skills/nxak-modeling. Stop on conflicting content. Verify discovery in a new session.
In a new session confirm nxak2_background offers nx_background_submit with shape and params.
Confirm nxak2_drawing offers nxak_drawing_review with image_base64, batch_repair, outline_crops and projection_scan.
Check that nx_background_submit accepts drawing_json and plan_digest, and nx_background_inspect supports survey and projection.
If any are missing, check which installation the session loaded before submitting anything.
Call nxak2_adapt dev_discover_nx with {"shape":"box"}. Report requested_runtime channel, reason and next_action.
Call nxak2_preflight773 nxak_check_model with
{"shape":"box","params":{"length":20,"width":12,"height":5}}.
Expect expected_mm3 = 1200. Report package version, service and tool counts, setup
checks, actual client calls and unverified steps separately.
Finish with two or three sentences on what works locally and what requires extensions.
Distinguish preflight from actual NX modeling. CNC toolpaths, postprocessing and NC output
require separate CAM tools. Mention Skills for workflows and MCP for tool access.
Point to docs/EXTERNAL-SKILLS.md without installing extensions. Do not launch NX,
change embedded Python or licenses, submit jobs, enable legacy adapters or run V1 installers.
~~~

## First run

[v2.1.1 SHA256SUMS.txt](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.1.1/SHA256SUMS.txt) · [Roll back to v2.1.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.1.0)

Use Windows x64 and Python 3.12 with Tcl/Tk and the Python launcher. You need a Python package source and a client supporting local stdio MCP. Modeling requires an NX installation and license.

1. **Extract the ZIP.** Compare the SHA-256 of `NX-Agent-Kit-v2.1.1.zip` with its entry in the release checksum file. If they match, extract all files to a new private, writable ASCII path such as `D:\NXAK\v2.1.1`. Keep older installs, settings and parts backed up.
2. **Generate a profile.** Run **01-安装V2.cmd**. After dependency checks, press **Y** for Standard. Choose the NX version if prompted. **C** selects Compact, **P** lets you pick packs and **N** installs dependencies only.
3. **Connect your client.** Check Selected UG and Profile. Back up the client settings, merge the services from nxak-profile.json and open a new session. The initial nxak-capabilities.json records local checks. Verify client access with the preflight at the end of the prompt above.
4. **Adjust the setup.** Run **02-检查V2.cmd** for diagnostics. In v2/Start-V2.cmd, option 8 regenerates Standard, 3 selects packs and 6 opens offline preview without NX.

**Optional packs** · Select solids for solid features, features for parameters and surfaces, sketch for sketch operations and inspect for geometry checks. Import the [modeling Skill](v2/skills/nxak-modeling/SKILL.md) manually or ask your agent to read it. Browse the [community catalog](community/README.md), [optional extensions](docs/EXTERNAL-SKILLS.md) and [plugin isolation guide](v2/PLUGINS.md).

**Job storage** · If the user home contains non-ASCII characters, Standard and Compact use .local under the installation directory. To share jobs across clients, use the same job directory. Preserve it when upgrading. Existing jobs do not migrate automatically.

**Optional features** · Core modeling needs neither Git nor community plugins. On Windows, the managed pure-compute MCP worker requires an AppContainer. After testing and activating a local profile, run **03-社区投稿.cmd** to preview a contribution. Source publication requires Git, [GitHub CLI](https://cli.github.com/), gh auth login and explicit confirmation of a new public repository. Sharing a profile alone needs no CLI.

Standard includes the [drawing service](v2/DRAWING771.md). Interactive execution still requires the matching Journal. Compact and the separate [WorkBuddy plugin](docs/V2-WORKBUDDY.md) require manual drawing service setup. Review the plan in NX before creating an unsaved part. A verified undo permits one equivalent retry per step, up to three per part. Stop on uncertain results. See [native features](v2/NATIVE703.md) and [optional plugins](v2/PLUGINS.md).

> Licenses vary by component. [Listed sources](LICENSE-SCOPE.json) on main follow the [personal and small-scale license](LICENSE-PERSONAL.md). The original Beta 1 retains its release terms.

## Modeling and inspection

**New in v2.1.0** · Check bore positions against specified cross sections after reopening a part, including separate walls on a two-lug bracket. This can catch a misplaced hole even when volume matches. Approve a correction in a separate job to keep the original.

**The C# backend supports 23 of the 29 background recipes.** Check embedded Python and NXOpen .NET availability for the requested shape. NX 12.0.2.9 has not been verified on a real installation. See [runtime diagnostics](v2/RUNTIME774.md).

**Release v2.1.1 uses internal version 0.7.76.** You can review a drawing, generate a part in the background and inspect a reopened copy before approving a correction.

- **Drawing to background PRT.** A vision agent reads dimensions and three views independently from the drawing. Supported plans can run after review and authorization. Examples include angled holes, sloped cuts and spherical pockets. C# compound recipes also support oriented extrusions, arc profiles and a Bézier surface defined by a 4×4 grid of control heights.
- **Inspection and corrections.** Reopen a copy to check declared geometry and holes. Comparing outer silhouettes requires separate crops of the three views from the original PNG. Eligible through-hole or polygon corrections allow one approved rebuild while preserving the source. Check threads, tolerances and unresolved details manually. See [drawing workflow and limits](v2/DRAWING771.md).

**Standard profile recommended.** On installations with local documentation and an NX journal runner, we tested 8 services and 44 tools (counts vary by environment), including in-memory sketches, parameter checks and drawing tools. See [optional modeling packs](docs/V2-STANDARD-0773.md) and [V1 compatibility limits](docs/V2-AUDIT-0773.md).

## Verify a test part

Use nxak2_background in Standard or nxak2-background in the WorkBuddy plugin. Confirm nx_background_submit accepts shape and params. If only length, width and height appear, check for the older runtime connector.

> Use the verified V2 background service to submit one 20 × 12 × 5 mm block job. Keep the task ID, poll that same service for status and results, and report the volume, relative file path and artifact integrity. If the state is uncertain, stop and return the task ID. Do not submit again.

Expect **1,200 mm³**. After completion, check the file digest and reopen the PRT in NX to verify the solid and dimensions. For interactive work, connect the matching V2 Journal on a disposable metric test part first. Verify the NX version, active part and requested permissions.

## Tested configurations

| Area | Evidence and limitations |
|---|---|
| Version selection | NX 1872.1500 and Designcenter 2612.1700 were tested on one Windows machine. A profile binds to an installation. Switching windows does not change that binding. |
| Live bridge | Read-only checks passed on both NX 1872.1500 and Designcenter 2612.1700. These checks did not exercise interactive writes. |
| Blends | NX 1872 and Designcenter 2612 were tested with an R6 to R2 variable-radius blend on one straight convex edge and selected face blends. Review complex junctions manually. |
| Follow-up benchmark | An independent set of 50 unseen drawings is planned. None have been tested yet. The earlier results below are separate. |
| Earlier blind drawing test | On NX 1872.1500, a frozen development build passed 10 of 10 standard and 10 of 10 complex drawings on the first attempt. This single set of 20 drawings does not establish a general success rate or measure correction performance. |
| Modeling | Isolated processes on both versions exercised polygon extrusion, a revolved tube, a box shell with one open face, a seven-groove pulley and rollback after a conflicting cut. Tests included PRT save and reopen and STEP export. |
| Tools | Use keyed_pulley for keyways and optional axial holes, array_plate for chamfered hole arrays and vpulley for a grooved blank. Foreground writes require separate review. |
| Clients | On NX 1872, Codex generated a three-hole plate in the background. WorkBuddy retrieved the same task and confirmed the volume and file digest. See the [V1 audit](docs/V2-AUDIT-0773.md) for limits on execution with legacy inputs. |

See the [development and validation log](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/docs/V2-DEVELOPMENT-PLAN.md). When [reporting a problem](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues), include the NX build, client version, reproduction steps and sanitized errors. Keep client files, license details, customer models and proprietary NX documents private. Cloud agents may receive prompts and tool output.

## Community

[Share an NX adapter](v2/LOCAL_ADAPTERS.md) · [Submit an independent extension](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues/new?template=community-extension.md) · [Community credits](CONTRIBUTORS.md) · [Contributing](CONTRIBUTING.md)

## Roll back

**From v2.1.1 to v2.1.0** · Finish active jobs and save your parts. Disable the v2.1.1 connectors, then restore the separate [v2.1.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.1.0) installation, client settings, job directory and matching Journal. Start a new session and repeat the background schema check and 1,200 mm³ box preflight. Keep the v2.1.1 directory for its job records.

**From v2.1.0 to v2.0.0** · Finish active jobs and save your parts. Disable the v2.1.0 connectors. Restore the [v2.0.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0) installation, client settings, job directory and matching Journal. Open a fresh session and repeat the background schema check and box preflight above. Keep the v2.1.0 folder for its job records.

**From Beta 7 to Beta 6** · Finish active tasks and save your work. Disable the Beta 7 connectors, then restore the separate [Beta 6](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.6) installation, matching client settings and original job directory. [Beta 4](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.4) remains available.

## Return to V1

For [Beta 1](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.1) use a separate folder and restore its matching client configuration after stopping active jobs. Do not mix engines or plugins.

Finish active jobs and save your work. Disable V2 connectors and restore your previous V1 client settings. To reinstall, extract the [V1 archive](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v1-archive/NX-Agent-Kit-V1.zip) separately and follow the [legacy/v1 instructions](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/legacy/v1/README.en.md). The public archive excludes personal profiles. Restoring settings does not undo changes saved to a part.

## Licensing and credits

V1 and its derivatives follow the [original baseline](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/BASELINE.md) under [GPL-3.0](LICENSE-GPL-3.0). The [MIT notice](LICENSE), Copyright (c) 2026 火条猴, applies only to components licensed under MIT by their rights holders. See [third-party notices](THIRD_PARTY_NOTICES.md) for sources, credits and component licenses. NX software, licenses, development documentation and model inference services are supplied separately.

**Source-available components with redistribution restrictions** · See the [file list](LICENSE-SCOPE.json) and [audit](docs/LICENSE-AUDIT.md). Only components explicitly marked `LicenseRef-NXAK-Personal-1.1` use the [personal and small-scale use license](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/LICENSE-PERSONAL.md). Individuals may take paid design work free of license fees. Organizations and affiliates may use the software internally for business with up to 10 actual users combined. Larger deployments require prior written permission from 火条猴, who decides whether a fee applies. Regardless of team size or price, reusing covered code in other products, external redistribution and offering software functionality to third parties require prior written permission. Existing GPL, MIT and third-party licenses and previous releases remain unchanged.

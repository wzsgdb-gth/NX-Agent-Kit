# NX-Agent-Kit

[中文](README.md) · [Agent setup](docs/AGENT-SETUP.md) · [Architecture](docs/architecture.md) · [Validation notes](docs/RELEASE.md)

Use a local AI agent to inspect Siemens NX, create parts and verify saved geometry on Windows x64. Bring your own licensed NX installation and an agent with local file, terminal and MCP access. The Python workflow requires no native plugin build.

## Start with your agent

> Install https://github.com/wzsgdb-gth/NX-Agent-Kit from main in a new persistent directory or use the current checkout. Read AGENTS.md and docs/AGENT-SETUP.md. Review the scripts and run `.\setup.ps1 -CheckOnly` first. Reuse compatible Python. If missing, you may install it for the current user from official sources. Install dependencies, back up my client configuration and merge nx_api and nx_runtime without overwriting other services. Ask me to choose if multiple NX installations are found. Leave NX and licensing unchanged. Report each check separately.

The installer generates configuration for WorkBuddy, Codex, Claude Code and Cursor. Actual import depends on the client. WorkBuddy integration and a full installation on Windows without Python still need validation.

## Choose an execution path

- **New part**. Ask for a 100 × 60 × 20 mm block through `nx_background_submit`. Wait for completion and check the saved PRT, body count and bounding box after reopening. This path uses the NX Journal Runner without an open GUI.
- **Current part**. Follow the [runtime guide](docs/RUNTIME.md). Load the bridge Journal identified by `agent.py status` with Alt+F8 in a test session. Verify the work part with `nx_status` before editing.
- **Version differences**. Query the installed NXOpen documentation with `nx_api`. Test changes in a separate local variant before activation. Tool availability varies by session.

The NX 1872 background block example has been verified. Check other builds locally. Review [Journal learning](docs/LEARNING.md), [optional resources](docs/EXTERNAL-SKILLS.md) and [third-party notices](THIRD_PARTY_NOTICES.md). Keep local configurations, license details and customer models private.

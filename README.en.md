# NX-Agent-Kit

Use a local coding agent to discover Siemens NX, search installed NXOpen documentation and operate NX through MCP or a background Journal. You supply Windows, a licensed NX installation, an external Python 3.10+ environment and your agent.

Open the repository and ask your agent to follow AGENTS.md and docs/SETUP.md. Run setup.ps1, merge the generated MCP entries, reload your client and inspect the selected installation. For an open model, play the selected bridge Journal in a disposable session. For standalone work, use the local Journal runner.

The learning preview adds static Python Journal analysis, candidate folders, execution records and local export. See [the workflow](docs/LEARNING.md). Never run unreviewed recordings. This branch has not been tested. See [licensing and attribution](THIRD_PARTY_NOTICES.md).
See [optional drawing, tolerance and fastener resources](docs/EXTERNAL-SKILLS.md). These external tools are not bundled or tested with NX.

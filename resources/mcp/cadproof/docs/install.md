# Installation

[Cadproof](../README.md) · [Installation](install.md) · [Design guide](design.md) · [Verification](checks.md)

Choose one integration per project to avoid duplicate MCP tools.

| Goal | Setup |
|---|---|
| Generate a mounting plate in Claude Code | [Lite](#try-it-in-claude-code) |
| Compile a device or revise a saved build | [Source build](design.md#generate-an-enclosure-from-kicad) and [full plugin](#claude-code-plugin) |
| Use a desktop MCP client | [MCP bundle](#install-cadproof) |
| Use the terminal or register stdio directly | [Native CLI](#install-the-cli-and-mcp-server) |

## Try it in Claude Code

With Node.js and Claude Code 2.1.275 or newer, run this once in Claude Code and approve the plugin when prompted.

```text
/plugin install cadproof-lite --marketplace aishasalim/cadproof
```

Restart Claude Code in a trusted project and ask “Make a 90 × 60 × 3 mm mounting plate with four M3 holes inset 5 mm. Save it as STEP and check the spacing.” Expect an 80 × 50 mm hole pattern. Lite downloads the v0.2.1 MCP bundle automatically. For device compilation, use the [full plugin](#claude-code-plugin) with a source build instead.

## Install Cadproof

[Download the MCP bundle](https://github.com/aishasalim/cadproof/releases/latest/download/cadproof.mcpb) for clients that support MCPB, or [get a native binary](https://github.com/aishasalim/cadproof/releases/latest) for the CLI and Claude Code. The [MCP Registry entry](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.aishasalim%2Fcadproof/versions/latest) lists the current bundle and checksum.

The bundle includes macOS and Linux binaries for ARM64 and x86-64, and Windows x86-64. A Node launcher selects the local executable. For advanced geometry, set `CADPROOF_PYTHON` to a Python interpreter with the [hardware dependencies](../requirements-hardware.txt).

### Claude Code plugin

For the compiler on this branch, run `cargo install --locked --path .` from a checkout and [configure the hardware environment](design.md#generate-an-enclosure-from-kicad). For released features, use the published CLI.

Make sure `cadproof` is on Claude Code’s PATH, then run the following in Claude Code.

```text
/plugin install cadproof --marketplace aishasalim/cadproof
/reload-plugins
```

Try asking Claude to make a 90 × 60 × 3 mm mounting plate with four M3 holes inset 5 mm. For enclosures, set `CADPROOF_PYTHON` in the shell that starts Claude Code.

## Install the CLI and MCP server

You can ask your agent to install the CLI.

> Install cadproof from https://github.com/aishasalim/cadproof and register it as an MCP server. Read AGENTS.md first.

On macOS or Linux, run these commands in a terminal.

```sh
curl -fsSL https://raw.githubusercontent.com/aishasalim/cadproof/main/install.sh | sh
claude mcp add --scope user cadproof -- ~/.local/bin/cadproof mcp
```

On Windows, download the archive from [Releases](https://github.com/aishasalim/cadproof/releases). From source: `cargo install --git https://github.com/aishasalim/cadproof`.

<details><summary>Other MCP clients</summary>

Use this configuration with a client that starts stdio servers.

```json
{ "mcpServers": { "cadproof": { "command": "/absolute/path/to/cadproof", "args": ["mcp"] } } }
```

</details>

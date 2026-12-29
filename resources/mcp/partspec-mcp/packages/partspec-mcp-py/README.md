# partspec-mcp

mcp-name: dev.partspec/partspec

Zero-dependency Python stdio-to-HTTP MCP proxy for [PartSpec](https://partspec.dev), which serves 13,635 STEP models and 80 parametric generators at `https://mcp.partspec.dev/mcp`. By verification tier, the catalog holds 1,366 `standard_parametric` parts, 53 `datasheet_verified` parts, and 12,216 `open_normalized` imports (1,419 returned by default search). No login or API key is needed.

## Usage

```json
{
  "mcpServers": {
    "partspec": {
      "command": "uvx",
      "args": ["partspec-mcp"]
    }
  }
}
```

Clients that support Streamable HTTP can skip the bridge:

```bash
claude mcp add --transport http partspec https://mcp.partspec.dev/mcp
codex mcp add partspec --url https://mcp.partspec.dev/mcp
```

For REST agents, read `https://partspec.dev/llms.txt` or `https://partspec.dev/agent-prompt`, browse `https://partspec.dev/catalog`, and use `POST /api/parts/search/batch`, `POST /api/parts/batch`, and `POST /api/place/batch` for single-round-trip workflows.

Set `PARTSPEC_MCP_URL` to override the endpoint. The default is `https://mcp.partspec.dev/mcp`.

Requires Python 3.11 or later.

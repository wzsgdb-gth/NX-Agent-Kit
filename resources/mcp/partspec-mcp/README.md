# PartSpec MCP

[![PartSpec MCP connector](https://glama.ai/mcp/connectors/dev.partspec/partspec/badges/score.svg)](https://glama.ai/mcp/connectors/dev.partspec/partspec)

[![Install in Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](cursor://anysphere.cursor-deeplink/mcp/install?name=partspec&config=eyJ1cmwiOiJodHRwczovL21jcC5wYXJ0c3BlYy5kZXYvbWNwIn0%3D)
[![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_PartSpec-0098FF?logo=visualstudiocode&logoColor=white)](vscode:mcp/install?%7B%22name%22%3A%22partspec%22%2C%22type%22%3A%22http%22%2C%22url%22%3A%22https%3A%2F%2Fmcp.partspec.dev%2Fmcp%22%7D)

Stdio MCP bridges and an agent skill for [PartSpec](https://partspec.dev). The live catalog holds 13,635 STEP models and 80 on-demand parametric OpenCASCADE generators. By verification tier, the catalog contains 1,366 `standard_parametric` parts, 53 `datasheet_verified` parts, and 12,216 `open_normalized` imports. Default search returns the 1,419 trusted parts (`standard_parametric` and `datasheet_verified`), and `include_unverified=1` exposes the 12,216 `open_normalized` imports marked `trust: "unverified_import"`. Each part ships a `part.json` with a canonical coordinate frame, mounting holes, mating faces, keep-out zones, fit checks, and an SPDX license. Studio 3D renders are served at `preview.png` when available. No login and no API key are needed.

PartSpec (`partspec.dev`, `mcp.partspec.dev/mcp`, `dev.partspec/partspec`) is a STEP CAD parts catalog and parametric generator hub. It is unrelated to standalone CAD verifier or lint tools that inspect user-submitted drawings or meshes.

- Landing page and zero-JS connect guide: https://partspec.dev
- Full catalog browser: https://partspec.dev/catalog
- Remote Streamable HTTP MCP: `https://mcp.partspec.dev/mcp`
- Official MCP Registry name: `dev.partspec/partspec`
- Agent documentation index: https://partspec.dev/llms.txt
- One-page agent prompt: https://partspec.dev/agent-prompt
- REST API schema: https://partspec.dev/openapi.json

## One-click install

- Cursor: use the Install in Cursor badge above.
- VS Code: use the Install in VS Code badge above.

## Command line install

Claude Code:

```bash
claude mcp add --transport http partspec https://mcp.partspec.dev/mcp
```

Codex:

```bash
codex mcp add partspec --url https://mcp.partspec.dev/mcp
```

Stdio bridges, for clients that cannot speak HTTP:

```bash
npx -y partspec-mcp
uvx partspec-mcp
```

Agent skill:

```bash
npx skills add rrrrrremy/partspec-mcp
```

Claude Code also reads the plugin manifests in `.claude-plugin/`, which bundle the skill and the remote server.

## JSON configuration

Remote Streamable HTTP, recommended:

```json
{
  "mcpServers": {
    "partspec": {
      "type": "http",
      "url": "https://mcp.partspec.dev/mcp"
    }
  }
}
```

Node.js stdio bridge, published on npm as [`partspec-mcp`](https://www.npmjs.com/package/partspec-mcp):

```json
{
  "mcpServers": {
    "partspec": {
      "command": "npx",
      "args": ["-y", "partspec-mcp"]
    }
  }
}
```

Python stdio bridge, published on PyPI as [`partspec-mcp`](https://pypi.org/project/partspec-mcp/):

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

Set `PARTSPEC_MCP_URL` to override the endpoint. The default is `https://mcp.partspec.dev/mcp`.

## Drop into `CLAUDE.md`, `AGENTS.md`, or `.cursorrules`

Copy this block into your CAD project rules so your agent fetches measured parts instead of inventing dimensions:

```markdown
## Standard CAD parts

Use PartSpec (`https://mcp.partspec.dev/mcp` or REST `https://partspec.dev`) for fasteners, bearings, extrusions, motors, connectors, and COTS envelopes. Do not guess dimensions or scrape login-gated supplier portals.

- Read `https://partspec.dev/llms.txt` or `https://partspec.dev/agent-prompt` for endpoints.
- Search with `search_parts` (or `POST /api/parts/search/batch`) using engineering designations such as `m3x10 shcs` or `608zz`. Pass `permissive_only: true` when share-alike licenses are not allowed.
- When `no_trusted_match` is true, do not treat fallback hits as verified. Retry with `include_unverified: true`, generate a standard size with `generate_standard_part`, or call `request_missing_part`.
- Call `place_part` (or `POST /api/place/batch`) to get 4x4 placement transforms from each part's `frame.origin_definition` and datums.
- Download `detail=envelope` for layout and `detail=full` for mating checks, renders, and manufacturing exports. Follow HTTP 302 redirects and record each part's SPDX license.
```

## REST fast paths for agents

The REST API requires no key and uses millimetres. It supports HTTP/1.1 keep-alive connections and returns `ETag`, `Cache-Control`, and `CDN-Cache-Control` headers. Send `If-None-Match` with a previous `ETag` to receive `304 Not Modified` when nothing changed.

- Batch search: `POST /api/parts/search/batch` with `{"queries": ["m3x10 shcs", {"q": "608 bearing", "limit": 5}]}` runs 1 to 20 searches in one round trip.
- Batch fetch: `POST /api/parts/batch` with `{"ids": ["iso4762-m3x10-shcs", "dgbb-6806-open"], "detail": "summary"}` fetches 1 to 50 parts in one round trip. `GET /api/parts/batch?ids=...` accepts comma-separated IDs.
- Batch placement: `POST /api/place/batch` with `{"placements": [...]}` resolves 1 to 50 placement transforms in one round trip.
- Markdown output: `GET /`, `GET /catalog`, `GET /parts/<id>`, and `GET /generators/<name>` return compact Markdown when you send `Accept: text/markdown` or `?format=md`. Direct `.md` routes also work at `/parts/<id>.md` and `/generators/<name>.md`.
- Sparse search: `GET /api/parts/search` returns compact hits by default; pass `fields=part_id,envelope.size_mm` or `detail=summary|full` when you need more fields.

## Agent skill

[`skills/partspec/SKILL.md`](skills/partspec/SKILL.md) teaches CAD coding agents to search the catalog, filter by license with `permissive_only`, generate standard sizes, resolve a BOM with fit checks, call `place_part` or batch placement, and choose between `envelope` and `full` STEP files. It works with build123d, CadQuery, FreeCAD, and SolidCraft.

## Examples

All Python scripts use only the standard library for HTTP. Pass `--no-log` so test requests stay out of PartSpec traffic metrics.

- [`examples/quick_bom_and_place.py`](examples/quick_bom_and_place.py) runs the batch workflow against `https://partspec.dev`: `POST /api/parts/search/batch`, `POST /api/parts/batch`, `POST /api/place/batch`, Markdown negotiation at `/parts/<id>.md`, and conditional caching with `ETag` and `If-None-Match`.
- [`examples/nema17_drive_assembly.py`](examples/nema17_drive_assembly.py) fetches a Pololu NEMA 17 bracket, an SK12 shaft support, a 6806 bearing, and an M3x10 screw found by search. It reads each datum name, requests placement transforms from `POST /api/place`, and downloads the envelope STEP files. When build123d is installed, it also writes one combined assembly STEP file.
- [`examples/cadquery_bracket_bom.py`](examples/cadquery_bracket_bom.py) sends four needs to `POST /api/bom` and prints part IDs, licenses, fit check notes, and CadQuery placement hints.
- [`examples/agent_configs/`](examples/agent_configs/) holds ready-to-copy MCP JSON configs pairing PartSpec with `build123d-mcp`, `freecad-mcp`, or `cadquery-mcp`, plus an `AGENTS.md` snippet.
- [`examples/freecad_mcp_pairing.md`](examples/freecad_mcp_pairing.md) walks through pairing PartSpec with a CAD MCP server and includes an end-to-end prompt.

```bash
python3 examples/quick_bom_and_place.py --no-log
python3 examples/cadquery_bracket_bom.py --no-log
python3 examples/nema17_drive_assembly.py --no-log --out ./out
```

## License

MIT. See [`LICENSE`](LICENSE). Each catalog STEP file carries its own SPDX license in `part.json`.

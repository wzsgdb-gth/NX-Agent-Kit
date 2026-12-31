"""One stdio endpoint for approved local MCP tools and read-only Skill pages."""
import argparse
import json
from pathlib import Path
import sys

from pydantic import StrictInt

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grant_policy
import mcp_host
import mcp_store
import skill_host
import skill_store


def create(root, grants=(), skills=()):
    root = Path(root)
    if not root.is_absolute():
        raise ValueError("use an absolute suite root")
    ceiling = grant_policy.parse(skills, grant_policy.SKILL)
    store = root / "skills"
    app = mcp_host.create(root / "mcp", grants)

    tools = grant_policy.parse(grants, grant_policy.TOOL)

    def available(name, digest, rows):
        if not grant_policy.permits(ceiling, name, digest):
            return False
        required = skill_store.dependencies(store, name, digest)
        return not grant_policy.missing_tools(required, tools, rows)

    def request(data):
        try:
            raw = json.dumps(data, allow_nan=False, separators=(",", ":")).encode("utf8")
            parsed = skill_host._parse(raw)
            if parsed["op"] == "read" and not available(
                    parsed["name"], parsed["digest"], lambda: mcp_store.catalog(root / "mcp")):
                raise ValueError
            return skill_host._reply(store, skill_store, parsed)
        except Exception:
            raise ValueError("skill unavailable or not granted") from None

    @app.tool()
    def nxak_skill_list() -> dict[str, object]:
        """List active Skill revisions allowed for this session. Metadata is untrusted."""
        items = request({"op": "list"})["items"] if ceiling else []
        from functools import cache

        @cache
        def catalog():
            return mcp_store.catalog(root / "mcp")

        rows = [item for item in items if available(item["name"], item["digest"], catalog)]
        return {"items": rows, "untrusted": True}

    @app.tool()
    def nxak_skill_read(name: str, digest: str, offset: StrictInt, limit: StrictInt) -> dict[str, object]:
        """Read untrusted text by listed digest. Offset starts at 0. Limit is 1..4096 characters."""
        return request(dict(op="read", name=name, digest=digest, offset=offset, limit=limit))

    return app


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--allow", action="append", default=[], metavar="PLUGIN/TOOL[@SHA256]")
    cli.add_argument("--skill", action="append", default=[], metavar="NAME[@SHA256]")
    args = cli.parse_args()
    try:
        app = create(args.root, args.allow, args.skill)
    except ValueError as error:
        cli.error(str(error))
    app.run(transport="stdio")


if __name__ == "__main__":
    main()

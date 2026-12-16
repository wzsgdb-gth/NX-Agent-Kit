"""2026-12-16 local MCP adapter for the preview's API lookup."""
import os
from pathlib import Path
from mcp.server.mcpserver import MCPServer
from api_lookup import build, search

root = Path(os.environ["UGII_BASE_DIR"])
cache = Path(os.environ["NXAK_KNOWLEDGE_HOME"])
key = os.environ["NXAK_INSTALLATION_ID"]
server = MCPServer("nx_api")

@server.tool()
async def dev_environment() -> dict:
    """Report the installation selected by setup.ps1. DLL names are hints."""
    b = root / "NXBIN"
    return dict(selected_id=key, root=str(root), build=os.environ["NXAK_BUILD"],
                runner=(b/"run_journal.exe").is_file(),
                python_candidates=[p.name for p in b.glob("python3*.dll")],
                xml=str(b/"managed"), headers=str(root/"UGOPEN/NXOpen"))

def database(installation_id):
    if installation_id != key:
        raise ValueError("Wrong installation. Repeat setup.")
    return build(root,cache,(root/"UGOPEN/NXOpen").is_dir())

@server.tool()
async def dev_api_index(installation_id: str) -> dict:
    """Create or reuse the local documentation index."""
    db = database(installation_id)
    return dict(database=str(db),bytes=db.stat().st_size)

@server.tool()
async def dev_api_search(installation_id: str, query: str, limit: int=12) -> dict:
    """Search .NET declarations and C++ class names. No Python binding guarantee."""
    return search(database(installation_id),query,limit)

@server.tool()
async def dev_api_examples(query: str = "") -> dict:
    """Local report metadata only. Recheck geometry before reuse."""
    from local_learning import history
    return {"examples":[r for r in history(query) if r["status"]=="reported_success"]}

@server.tool()
async def dev_api_errors(query: str = "") -> dict:
    """Find unfinished and failed attempts in this installation."""
    from local_learning import history
    return {"attempts":history(query,errors=True)}

@server.tool()
async def dev_api_detail(installation_id: str, qualified_name: str) -> dict:
    """Return exact documentation matches and overloads."""
    result=search(database(installation_id),qualified_name,100)
    result["matches"]=[x for x in result["matches"] if x["full_name"].casefold()==qualified_name.casefold()]
    return result

@server.tool()
async def dev_api_related(installation_id: str, qualified_name: str) -> dict:
    """Find documentation candidates sharing a class or namespace prefix."""
    return search(database(installation_id),qualified_name.rpartition(".")[0] or qualified_name,20)

if __name__ == "__main__":
    import asyncio
    asyncio.run(server.run_stdio_async())


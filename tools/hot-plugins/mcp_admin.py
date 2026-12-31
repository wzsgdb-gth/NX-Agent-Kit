"""Operator-only management of trusted, self-contained MCP tools."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mcp_store
from registry_admin import main


if __name__ == "__main__":
    sys.exit(main(mcp_store))

"""Launch the NX MCP sidecar (stdio) from this workspace.

Why a launcher instead of `pip install -e .`:
  - third_party/ stays byte-for-byte as downloaded (no .egg-info, no edits)
  - the package is injected through sys.path, so we can override a module later
    by dropping a file earlier in the path, without touching the original

Registered in ~/.workbuddy/mcp.json as command=this venv python, args=this file.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG_SRC = ROOT / "third_party" / "nx12bridge" / "src"

if not PKG_SRC.is_dir():
    sys.stderr.write("[nx-mcp] package source missing: %s\n" % PKG_SRC)
    raise SystemExit(1)

# Overrides (optional): a local module shadows the third-party one.
OVERRIDES = ROOT / "src" / "overrides"
if OVERRIDES.is_dir():
    sys.path.insert(0, str(OVERRIDES))
sys.path.insert(0, str(PKG_SRC))

# Workspace boundary for all file operations (must be an absolute dir).
os.environ.setdefault("NX_MCP_WORKSPACE", str(ROOT / "workspace"))
os.environ["NX_MCP_BACKEND"] = "python"

from nx_mcp.server import main  # noqa: E402

if __name__ == "__main__":
    main()


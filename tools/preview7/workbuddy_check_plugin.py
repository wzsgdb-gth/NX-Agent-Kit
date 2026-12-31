"""Render a machine-local WorkBuddy check plugin. Does not install or enable it."""
import argparse
import json
from pathlib import Path
import zipfile

import workbuddy_project as project

NAME = "nxak-v2-check"
SCHEMA = "https://agent-plugins.org/schemas/1.0.0/"


def label(text):
    return dict(zh=text, en=text)


def render(out):
    meta, stage = project.state(out)
    project.require(stage in (1, 2))
    source = json.loads(project.config(out, meta, stage))["mcpServers"]
    connectors = []
    servers = {}
    for role in project.ROLES:
        name = "nxak760-" + role
        servers[name] = dict(source["nxak760_" + role], type="stdio", cwd="${PLUGIN_ROOT}")
        connectors.append(dict(id=NAME + "." + name, name=name, provider=NAME,
                               displayName=label("NXAK V2 " + role),
                               description=label("Read-only " + role + " check for NXAK 07.60")))
    desc = "Local read-only WorkBuddy acceptance check for NXAK V2. No model access."
    display = dict(displayName=label("NXAK V2 Check"), description=label(desc))
    ext = dict(schemaVersion="1.0.0", display=display, connectors=connectors)
    manifest = {"$schema": SCHEMA + "plugin.schema.json", "name": NAME,
                "version": "0.7.60" if stage == 1 else "0.7.61",
                "description": desc, "author": {"name": "NXAK"},
                "extensions": {"ai.workbuddy": ext}}
    mcp = {"$schema": SCHEMA + "mcp.schema.json", "mcpServers": servers}
    return {".codebuddy-plugin/plugin.json": project.encode(manifest),
            "mcp.json": project.encode(mcp),
            "README.md": b"NXAK 07.60 local acceptance only. Remove after verification. Requires the local test installation."}


def build(out, dest):
    files = render(out)
    project.local(dest.parent)
    project.require(dest.name == NAME + ".zip")
    with zipfile.ZipFile(dest, "x") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    with zipfile.ZipFile(dest) as archive:
        project.require(archive.namelist() == list(files)
                        and all(archive.read(k) == v for k, v in files.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--out", type=Path, required=True, help="Dedicated plugin check state directory")
    parser.add_argument("--dest", type=Path, required=True, help="New local nxak-v2-check.zip")
    args = parser.parse_args()
    build(args.out, args.dest)

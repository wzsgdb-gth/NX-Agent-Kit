"""Local NX installation discovery and minimal, non-destructive MCP configuration."""

import argparse
import hashlib
import json
import os
import re
import sys
from importlib.metadata import version
from pathlib import Path

from catalog import documents
from channel import query, state_path

REQUIRED = {
    "model": ["Features.CreateBlockFeatureBuilder"],
    "sketch": [
        "Features.CreateExtrudeBuilder",
        "Sketches.CreateNewSketchInPlaceBuilder",
    ],
    "direct": ["Features.CreateMoveFaceBuilder", "Features.CreateDatumPlaneBuilder"],
    "assembly": ["ComponentAssembly", "GetUserAttributes", "SetUserAttribute"],
}


def installed(path):
    path = Path(path).resolve()
    return any(
        (path / s).is_file()
        for s in ("NXBIN/ugraf.exe", "UGII/ugraf.exe", "NXBIN/run_journal.exe")
    )


def discover(root=None, env=None):
    env = os.environ if env is None else env
    candidates = []
    if root:
        candidates.append(Path(root))
    else:
        for name in ("UGII_BASE_DIR", "UGII_ROOT_DIR"):
            if env.get(name):
                path = Path(env[name].strip('"'))
                candidates.extend([path, path.parent])
        for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            if env.get(var):
                parent = Path(env[var]) / "Siemens"
                if parent.is_dir():
                    candidates.extend(parent.glob("NX*"))
    return sorted({path.resolve() for path in candidates if installed(path)})


def identifier(root):
    return hashlib.sha256(os.path.normcase(str(root.resolve())).encode()).hexdigest()[
        :16
    ]


def describe(root):
    docs = {p.suffix.lower() for p in documents(root)}
    hint = re.fullmatch(r"NX[ _-]?(\d+(?:[.]\d+)*)", root.name, re.IGNORECASE)
    return {
        "installation_id": identifier(root),
        "directory_version_hint": hint.group(1) if hint else None,
        "runner": (root / "NXBIN/run_journal.exe").is_file(),
        "xml": ".xml" in docs,
        "hxx": ".hxx" in docs,
    }


def report(root=None, live=False):
    choices = discover(root)
    selected = choices[0] if len(choices) == 1 else None
    result = {
        "python": sys.version.split()[0],
        "mcp": version("mcp"),
        "installations": [describe(r) for r in choices],
        "selection": "unique" if selected else "ambiguous" if choices else "missing",
        "live": "not_requested",
        "verified_actions": [],
    }
    if live:
        try:
            envelope = query(state_path("default"), "nx_live_capabilities")
            caps = envelope["result"]
            if not isinstance(caps, dict) or not isinstance(
                caps.get("members_present"), dict
            ):
                raise TypeError("invalid probe")
            result["live"] = caps
            result["session_matches_selection"] = bool(
                selected and caps.get("installation_id") == identifier(selected)
            )
            if result["session_matches_selection"]:
                result["candidate_roles"] = [
                    role
                    for role, members in REQUIRED.items()
                    if all(
                        caps["members_present"].get(member) is True
                        for member in members
                    )
                ]
        except (KeyError, ValueError, OSError, EOFError, TypeError, AttributeError):
            result["live"] = "unavailable"
    return result


def config(root=None, background=False, enable=(), probe=None, *, guide=False):
    choices = discover(root)
    if len(choices) != 1:
        raise ValueError("select exactly one valid NX installation with --root")
    path = choices[0]
    script = str(Path(__file__).resolve().with_name("serve.py"))
    roles = ["adapt", "runtime"]
    if guide:
        roles.append("guide")
    if next(documents(path), None):
        roles.append("api")
    for role in dict.fromkeys(enable):
        if (
            role not in REQUIRED
            or not probe
            or role not in probe.get("candidate_roles", [])
            or probe["live"].get("installation_id") != identifier(path)
        ):
            raise ValueError("requested service needs a matching live capability check")
        roles.append(role)
    if background:
        if not root:
            raise ValueError("background requires an explicit trusted --root")
        if not (path / "NXBIN/run_journal.exe").is_file():
            raise ValueError("run_journal.exe unavailable")
        roles.append("background")
    servers = {}
    for role in roles:
        args = [script, role]
        if role not in ("runtime", "guide"):
            args.extend(["--root", str(path)])
        if role == "api":
            db = Path.home() / ".nxak-v2" / ("docs-" + identifier(path) + ".sqlite")
            args.extend(["--db", str(db)])
        servers["nxak2_" + role] = {"command": sys.executable, "args": args}
    return {"mcpServers": servers}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--write", type=Path)
    parser.add_argument(
        "--guide", action="store_true", help="include local V2 examples and error hints"
    )
    parser.add_argument("--background", action="store_true")
    parser.add_argument(
        "--enable", choices=sorted(REQUIRED), action="append", default=[]
    )
    args = parser.parse_args()
    result = report(args.root, args.live or bool(args.enable))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.write:
        try:
            if args.live and result.get("session_matches_selection") is not True:
                raise ValueError("NX session missing or installation mismatch")
            data = config(
                args.root, args.background, args.enable, result, guide=args.guide
            )
            with args.write.open("x", encoding="utf8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))


if __name__ == "__main__":
    main()

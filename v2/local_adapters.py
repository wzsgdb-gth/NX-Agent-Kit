"""Per-installation, declarative NX role profiles. Never run saved user code."""

import argparse
import hashlib
import json
import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path

import adapt

REMEDIES = {
    "binding": "check_live_python_signature",
    "license": "check_nx_license",
    "session": "reopen_matching_journal",
    "geometry": "inspect_test_part_and_dimensions",
    "client": "verify_mcp_profile",
    "other": "inspect_redacted_local_report",
}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def diagnose(root, role, live=False, guide=False, compare_root=None):
    report = adapt.report(root, live, role, compare_root)
    details = report["api_diagnostics"]
    session = report["live"] if report.get("session_matches_selection") else {}
    steps = []
    for name, member in details["members"].items():
        step = {"member": name, "binding": member["python"], "next": member["next"]}
        if "delta" in member:
            step["delta"] = member["delta"]
        if member["python"] == "missing":
            step["lookup"] = name.split(".")[-1]
        steps.append(step)
    # Scope feedback to observed behavior, not just the installation directory.
    observation = {
        "format": 1,
        "installation": report["installations"][0],
        "role": role,
        "nx_build": session.get("version_env"),
        "internal_python": session.get("embedded_python"),
        "python": report["python"],
        "mcp": report["mcp"],
        "xml": details["target_xml"],
        "bindings": {s["member"]: s["binding"] for s in steps},
    }
    key = fingerprint(observation)
    plan = {
        "evidence": key,
        "revision": fingerprint([key, guide]),
        "role": role,
        "installation_id": observation["installation"]["installation_id"],
        "candidate": bool(report["mcp"]) and role in report.get("candidate_roles", []),
        "guide": guide,
        "steps": steps,
        "findings": [
            f for f in report["plan"]["findings"] if f["code"] != "binding_gaps"
        ],
        "xml": details["target_xml"],
        "automatic_write_retry": False,
        "execution_verified": False,
    }
    if compare_root:
        plan["reference_id"] = details["reference_id"]
        plan["reference_xml"] = details["reference_xml"]
    return report, plan


def db_path(create):
    folder = Path.home()
    for name in (".nxak-v2", "adapters"):
        folder = folder / name
        if create:
            folder.mkdir(mode=0o700, exist_ok=True)
        try:
            info = folder.lstat()
        except FileNotFoundError:
            return None
        if (
            not stat.S_ISDIR(info.st_mode)
            or folder.is_junction()
            or os.name == "posix"
            and (info.st_uid != os.getuid() or info.st_mode & 0o022)
        ):
            raise ValueError("unsafe adapter directory")
    db = folder / "profiles.sqlite"
    if create:
        try:
            os.close(os.open(db, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            pass
    try:
        info = db.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("unsafe adapter database")
    return db


def open_store(path, write):
    con = sqlite3.connect(
        path.as_uri() + ("?mode=rw" if write else "?mode=ro"), uri=True
    )
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA trusted_schema=OFF")
        con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            con.execute("""CREATE TABLE IF NOT EXISTS plans (
                scope TEXT, version INTEGER, revision TEXT, evidence TEXT,
                guide INTEGER, candidate INTEGER, successes INTEGER DEFAULT 0,
                failures INTEGER DEFAULT 0, latest TEXT DEFAULT 'untried', reason TEXT,
                PRIMARY KEY(scope, version), UNIQUE(scope, revision))""")
            con.execute("""CREATE TABLE IF NOT EXISTS active (
                scope TEXT PRIMARY KEY, current INTEGER, previous INTEGER)""")
        return con
    except Exception:
        con.close()
        raise


def selected(con, scope, version):
    row = con.execute(
        "SELECT * FROM plans WHERE scope=? AND version=?", (scope, version)
    ).fetchone()
    if row is None:
        raise ValueError("unknown revision for this installation and role")
    return row


def operation(args):
    roots = adapt.discover(args.root)
    if len(roots) != 1:
        raise ValueError("select an installed NX root")
    root = roots[0]
    scope = adapt.identifier(root) + "/" + args.role
    cmd = args.command
    write = cmd in ("save", "enable", "disable", "rollback", "record")
    plan = None
    if cmd in ("plan", "save"):
        _, plan = diagnose(root, args.role, args.live, args.guide, args.compare_root)
    db = db_path(cmd == "save")
    if db is None:
        if cmd == "plan":
            return {**plan, "experience": []}
        if cmd == "status":
            return {"active": None, "previous": None, "recent": []}
        raise ValueError("save a plan first")
    with closing(open_store(db, write)) as con, con:
        state = con.execute(
            "SELECT current,previous FROM active WHERE scope=?", (scope,)
        ).fetchone()
        current, previous = state or (None, None)
        if cmd == "status":
            rows = con.execute(
                """SELECT version,guide,candidate,successes,failures,latest,reason
                FROM plans WHERE scope=? ORDER BY version DESC LIMIT 20""",
                (scope,),
            )
            return {
                "active": current,
                "previous": previous,
                "recent": [dict(r) for r in rows],
            }
        if plan:
            if cmd == "save":
                con.execute(
                    """INSERT INTO plans (scope,version,revision,evidence,guide,candidate)
                    SELECT ?,COALESCE(MAX(version),0)+1,?,?,?,? FROM plans WHERE scope=?
                    ON CONFLICT(scope,revision) DO NOTHING""",
                    (
                        scope,
                        plan["revision"],
                        plan["evidence"],
                        plan["guide"],
                        plan["candidate"],
                        scope,
                    ),
                )
                plan["version"] = con.execute(
                    "SELECT version FROM plans WHERE scope=? AND revision=?",
                    (scope, plan["revision"]),
                ).fetchone()[0]
            history = con.execute(
                """SELECT version,guide,successes,failures,latest,reason
                FROM plans WHERE scope=? AND evidence=? AND latest!='untried'
                ORDER BY version DESC LIMIT 2""",
                (scope, plan["evidence"]),
            )
            plan["experience"] = [dict(row) for row in history]
            for item in plan["experience"]:
                if item["latest"] == "failure":
                    item["next"] = REMEDIES.get(item["reason"], REMEDIES["other"])
                else:
                    item["next"] = "recheck_live_before_reuse"
            return plan
        if cmd == "record":
            row = selected(con, scope, args.version)
            good = args.outcome == "success"
            if good and args.reason:
                raise ValueError("reason only applies to failures")
            if good and not row["candidate"]:
                raise ValueError(
                    "offline or incomplete evidence cannot be marked successful"
                )
            con.execute(
                """UPDATE plans SET successes=successes+?, failures=failures+?,latest=?,reason=?
                WHERE scope=? AND version=?""",
                (
                    int(good),
                    int(not good),
                    args.outcome,
                    None if good else (args.reason or "other"),
                    scope,
                    args.version,
                ),
            )
            if not good and current == args.version:
                current = None
        elif cmd == "disable":
            current = None
        else:
            version = {
                "enable": getattr(args, "version", None),
                "rollback": previous,
                "profile": current,
            }[cmd]
            row = selected(con, scope, version)
            if not row["candidate"] or row["latest"] != "success":
                raise ValueError("requires a candidate and latest manual test success")
            report, fresh = diagnose(root, args.role, True, bool(row["guide"]))
            if not fresh["candidate"] or fresh["revision"] != row["revision"]:
                raise ValueError(
                    "live evidence changed or unavailable; recheck the plan"
                )
            if cmd == "profile":
                return adapt.config(
                    root, False, [args.role], report, guide=fresh["guide"]
                )
            if current != version:
                if current is not None or previous == version:
                    previous = current
                current = version
        con.execute(
            "INSERT OR REPLACE INTO active VALUES(?,?,?)", (scope, current, previous)
        )
        return {
            "active": current,
            "previous": previous,
            "existing_clients_modified": False,
        }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--role", choices=sorted(adapt.REQUIRED), required=True)
    commands = cli.add_subparsers(dest="command", required=True)
    for name in ("plan", "save"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--live", action="store_true")
        cmd.add_argument("--guide", action="store_true")
        cmd.add_argument("--compare-root", type=Path)
    for name in ("status", "disable", "rollback", "profile"):
        commands.add_parser(name)
    commands.add_parser("enable").add_argument("version", type=int)
    record = commands.add_parser("record")
    record.add_argument("version", type=int)
    record.add_argument("outcome", choices=["success", "failure"])
    record.add_argument("--reason", choices=sorted(REMEDIES))
    args = cli.parse_args()
    try:
        result = operation(args)
    except (OSError, RuntimeError, sqlite3.Error, OverflowError):
        cli.exit(2, "cannot access local adapter data or installation\n")
    except ValueError as exc:
        cli.exit(2, str(exc) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

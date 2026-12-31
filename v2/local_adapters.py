"""Per-installation, declarative NX role profiles. Never run saved user code."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import webbrowser
from urllib.parse import urlencode
import stat
import subprocess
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


def git_environment():
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return env


def read_snapshot(repo, source):
    """Inspect committed blobs only. Never import the adapter or run a build."""
    if repo is None or not (repo / ".git").is_dir():
        raise ValueError("provide the root of your independent Git repository")

    def git(*args):
        try:
            return subprocess.check_output(
                ["git", "--no-replace-objects", "-C", str(repo.resolve()), *args],
                env=git_environment(),
                timeout=10, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            raise ValueError("cannot read local Git commit") from None

    commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    if source and commit != source.rsplit("/", 1)[1]:
        raise ValueError("source URL must match local HEAD")
    entries = git("ls-tree", "-rlz", commit).rstrip(b"\0").split(b"\0")
    if len(entries) > 64:
        raise ValueError("use manual review for larger repositories")
    files = {}
    total = 0
    for entry in entries:
        fields, _, name = entry.partition(b"\t")
        if not fields:
            raise ValueError("empty repository")
        mode, kind, oid, size = fields.split()
        if (mode not in (b"100644", b"100755") or kind != b"blob" or int(size) > 131072
                or any(part.startswith(b".") for part in name.split(b"/"))
                or not (name in (b"LICENSE", b"LICENSE.txt") or name.endswith((b".md", b".py")))):
            raise ValueError("only small Python, Markdown and license files supported")
        total += int(size)
        if total > 1024 * 1024:
            raise ValueError("snapshot exceeds 1 MiB")
        try:
            path = name.decode("utf-8")
        except UnicodeError:
            raise ValueError("expected UTF-8 paths") from None
        if path in files:
            raise ValueError("duplicate file")
        files[path] = git("cat-file", "blob", oid.decode("ascii"))
    return commit, files


def community_draft(report, plan, source=None, audit=None):
    build = report["installations"][0].get("build")
    if not isinstance(build, str) or not re.fullmatch(r"[0-9]{1,5}(?:[.][0-9]{1,5}){3}", build):
        raise ValueError("unknown NX build")
    if source is not None and not re.fullmatch(
        r"https://github[.]com/[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/"
        r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,99}/commit/[0-9a-f]{40}", source
    ):
        raise ValueError("expected a public GitHub commit URL with full SHA")
    role = plan["role"]
    recipe = dict(format="nxak-role-v1", build=build, role=role,
                  guide=bool(plan["guide"]), required=sorted(adapt.REQUIRED[role]))
    title = f"[UG 适配] {build} / {role}"
    body = "\n".join([
        "本机接口复查通过，功能由投稿人报告成功。未经维护者复核。",
        "```json", json.dumps(recipe, sort_keys=True), "```",
        f"独立源码（投稿人本机静态检查，未执行） {source}\n快照 SHA256 {audit['sha256']}"
        if source else "无独立源码，仅分享配置",
        "请提交前补充客户端、测试步骤、预期与实测、权限、停用方法、许可及已知限制。",
        "贡献者署名（默认不列名，Issue 账号公开）",
    ])
    draft = dict(title=title, body=body)
    return dict(**draft, preview_sha256=fingerprint(draft), execution_verified=False)


def issue_url(draft):
    query = urlencode({k: draft[k] for k in ("title", "body")})
    return "https://github.com/wzsgdb-gth/NX-Agent-Kit/issues/new?" + query


def share_checked(report, plan, args):
    # No network until the exact public target, snapshot and profile are confirmed.
    draft = community_draft(report, plan)
    if not args.source and not args.target:
        if args.repo or args.publish is not None:
            raise ValueError("expected --source or --target with --repo")
        return draft
    if args.publish is not None and not args.target:
        raise ValueError("--publish requires --target")
    if args.target and args.open is not None:
        raise ValueError("upload and issue submission are separate actions")
    import community_review
    commit, files = read_snapshot(args.repo, args.source)
    audit = community_review.review(files)
    if args.source:
        return community_draft(report, plan, args.source, audit)
    import community_upload
    proposed = community_upload.prepare(files, args.target)
    approval = fingerprint([draft, proposed, audit, commit])
    if args.publish is None:
        return dict(profile=draft["title"], snapshot=proposed, audit=audit,
                    local_commit=commit, publish_sha256=approval, uploaded=False)
    if approval != args.publish:
        raise ValueError("public upload preview changed, review again")
    try:
        url = community_upload.upload(files, args.target, proposed["digest"])
    except community_upload.PublicationError as exc:
        raise ValueError("中断阶段：" + exc.stage) from None
    except (RuntimeError, OSError):
        raise ValueError("upload not confirmed; check GitHub CLI login and target "
                         "repository before retrying, it may already exist") from None
    final = community_draft(report, plan, url, audit)
    return dict(uploaded=True, source=url, draft=final,
                issue_editor=issue_url(final), issue_submitted=False)


def open_draft(draft, digest):
    if digest != draft["preview_sha256"]:
        raise ValueError("preview changed, review again")
    if not webbrowser.open(issue_url(draft)):
        raise ValueError("cannot open browser")
    draft["browser_requested"] = True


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
                "share": current,
            }[cmd]
            row = selected(con, scope, version)
            if not row["candidate"] or row["latest"] != "success":
                raise ValueError("requires a candidate and latest manual test success")
            report, fresh = diagnose(root, args.role, True, bool(row["guide"]))
            if not fresh["candidate"] or fresh["revision"] != row["revision"]:
                raise ValueError(
                    "live evidence changed or unavailable; recheck the plan"
                )
            if cmd == "share":
                return report, fresh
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
    share = commands.add_parser("share", help="preview a public community issue locally")
    destination = share.add_mutually_exclusive_group()
    destination.add_argument("--target", help="new public GitHub owner/repository")
    share.add_argument("--publish", metavar="PUBLISH_SHA256", help="publish reviewed snapshot publicly")
    destination.add_argument("--source", help="optional public GitHub commit URL")
    share.add_argument("--repo", type=Path, help="independent local repository for --source or --target")
    share.add_argument("--open", metavar="PREVIEW_SHA256", help="send preview to GitHub issue editor")
    args = cli.parse_args()
    try:
        result = operation(args)
        if args.command == "share":
            result = share_checked(*result, args)
            if args.open is not None:
                open_draft(result, args.open)
    except (OSError, RuntimeError, sqlite3.Error, OverflowError):
        cli.exit(2, "cannot access local adapter data or installation\n")
    except ValueError as exc:
        cli.exit(2, str(exc) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

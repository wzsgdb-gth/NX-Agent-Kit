"""Read WorkBuddy's V2 menu counts. Never launch tools, change settings or infer authorization."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
import re
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_full_catalog as catalog


HANDSHAKES = ("unknown", "passed", "failed")


def recent(lines, since):
    """Filter before grouping so a pre-update role cannot complete a post-update snapshot."""
    if since.tzinfo is not None:
        raise ValueError("expected a local timestamp")
    for line in lines:
        row = catalog.ROW.fullmatch(line.rstrip(b"\r\n"))
        if row:
            try:
                when = datetime.strptime(row[1].decode("ascii"), "%Y/%m/%d %H:%M:%S.%f")
            except ValueError:
                continue
            if when >= since:
                yield line


STARTING = re.compile(
    rb'^\[(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d\.\d{3})\] \[Warning\] \[pid=(\d+)\] '
    rb'\[cbc-kw=MCP\] \[MCP\] \[SDK MCP\] Failed to listTools from server "(nxak2-(?:api|runtime|background|live))": '
    rb'(?:MCP error -32603: ){1,3}MCP server \3 is (starting|unavailable); tool catalog unavailable$'
)


def client_rows(folder, since):
    for path in folder.rglob("*.log"):
        if path.is_symlink() or not path.is_file() or path.stat().st_mtime < since:
            continue
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 2_000_000))
            for row in stream:
                if len(row) < 768 and b"nxak2-" in row and (
                        b"[CapabilityPreparation] catalog session=" in row or
                        b"[SDK MCP] Failed to listTools" in row):
                    yield row


def availability(lines, since, snapshot):
    """SDK warnings lack session IDs. Only correlate an unambiguous same-process snapshot."""
    if not snapshot["observed"]:
        return {}
    stamp = datetime.fromisoformat(snapshot["observed_local"])
    rows = [catalog.ROW.fullmatch(line.rstrip(b"\r\n")) for line in recent(lines, since)]
    sources = {(m[2], m[3]) for m in rows
               if abs((datetime.strptime(m[1].decode(), "%Y/%m/%d %H:%M:%S.%f") - stamp).total_seconds()) <= 2}
    if len(sources) != 1:
        return {}
    pid, _ = sources.pop()
    signals = {}
    for line in lines:
        m = STARTING.fullmatch(line.rstrip(b"\r\n"))
        if not m or m[2] != pid or snapshot["counts"].get(m[3].decode()) != 0:
            continue
        try:
            when = datetime.strptime(m[1].decode(), "%Y/%m/%d %H:%M:%S.%f")
        except ValueError:
            continue
        if since <= when <= stamp and (stamp - when).total_seconds() <= 2:
            signals.setdefault(m[3].decode(), set()).add(m[4].decode())
    return {k: next(iter(v)) for k, v in signals.items() if len(v) == 1}


def diagnose(lines, since, handshake="unknown", *, version="0.7.64"):
    """handshake is a caller-reported independent stdio result for this same build."""
    if handshake not in HANDSHAKES:
        raise ValueError("unexpected handshake result")
    lines = list(lines)
    snapshot = catalog.latest(recent(lines, since))
    counts = snapshot["counts"]
    expected = dict(catalog.EXPECTED)
    if version in ("0.7.68", "0.7.69", "0.7.70", "0.7.71", "0.7.72"):
        expected["nxak2-live"] = 7
    if version in ("0.7.67", "0.7.68", "0.7.69", "0.7.70", "0.7.71", "0.7.72"):
        expected["nxak2-runtime"] = 45
    elif version != "0.7.64":
        raise ValueError("unknown WorkBuddy target")
    snapshot["menu_matches"] = counts == expected
    if not snapshot["observed"]:
        menu = "no_evidence"
    elif not any(counts.values()):
        menu = "catalog_missing"
    elif snapshot["menu_matches"]:
        menu = "catalog_complete"
    else:
        menu = "catalog_partial"

    state = "handshake_failed" if handshake == "failed" else menu
    if state == "handshake_failed":
        action = "check_local_launcher_and_engine"
    elif state == "no_evidence":
        action = "observe_new_workbuddy_session"
    elif state == "catalog_complete":
        action = "check_schema_and_read_existing_result"
    elif handshake == "passed":
        action = "check_workbuddy_registration_and_session_policy"
    else:
        action = "verify_same_build_stdio"
    signals = availability(lines, since, snapshot)
    if state != "handshake_failed" and signals:
        if "unavailable" in signals.values():
            action = "check_workbuddy_service_availability"
        elif set(signals) == {k for k, n in expected.items() if counts.get(k) != n}:
            action = "wait_then_refresh_catalog_only"
    return dict(**snapshot, target=version, service_signals=signals, state=state, catalog_state=menu, reported_handshake=handshake,
                missing=[key for key in expected if key not in counts],
                empty=[key for key in counts if not counts[key]],
                mismatched=[key for key in counts if counts[key] and counts[key] != expected.get(key)],
                next_action=action, client_call_verified=False, cutover_allowed=False)


CALLS = {
    "nxak2-api": "dev_environment",
    "nxak2-runtime": "nx_toolbox",
    "nxak2-background": "nx_background_result",
}
RECEIPT = re.compile(
    rb'^\[(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z)\] \[pid=\d+\] rpc.notifyToolCallUpdate '
    rb'toolCallId=\S{1,180} sessionId=\S{1,180} prefixedToolName=mcp__(nxak2-[a-z]+)__(\w+) '
    rb'result=\{"isError":(true|false)(?=[,}])'
)


def receipts(lines, since, *, methods=CALLS):
    """Only retain role and transport success. Do not combine these calls into a catalog."""
    latest = {}
    for line in lines:
        m = RECEIPT.match(line[:768])
        if not m or methods.get(m[2].decode()) != m[3].decode():
            continue
        try:
            when = datetime.fromisoformat(m[1].decode()).astimezone().replace(tzinfo=None)
        except ValueError:
            continue
        if when < since:
            continue
        name = m[2].decode()
        previous = latest.get(name)
        ok = m[4] == b"false"
        if not previous or when > previous[0]:
            latest[name] = (when, ok)
        elif when == previous[0]:
            latest[name] = (when, previous[1] and ok)
    return {name: ok for name, (_, ok) in latest.items()}


def receipt_rows(folder, since):
    for path in folder.rglob("mcp-apps-diag.log"):
        if path.is_symlink() or not path.is_file() or path.stat().st_mtime < since:
            continue
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 2_000_000))
            for line in stream:
                if b"prefixedToolName=mcp__nxak2-" in line[:768]:
                    yield line[:768]


def with_calls(report, rows, since):
    methods = dict(CALLS)
    if report.get("target") in ("0.7.68", "0.7.69", "0.7.70", "0.7.71", "0.7.72"):
        methods["nxak2-live"] = "nxak_live_select"
    calls = receipts(rows, since, methods=methods)
    report["last_read_calls"] = calls
    report["client_call_verified"] = all(calls.get(role) for role in methods)
    if (report["client_call_verified"] and report["reported_handshake"] != "failed"
            and report["state"] in ("catalog_partial", "catalog_missing", "catalog_complete")
            and not report["missing"] and not report["mismatched"]
            and all(report["service_signals"].get(k) == "starting" for k in report["empty"])):
        report["next_action"] = "read_calls_observed_review_payloads"
    return report


def installation(home, *, version_target="0.7.64"):
    """Use the installed build, not the mutable marketplace card, as the evidence boundary."""
    from workbuddy_project import local, read, require
    from workbuddy_python_plugin import NAME, MANIFEST, EXE

    plugins = local(home / "plugins")
    index = local(plugins / "installed_plugins.json", True)
    require(index.stat().st_size <= 4_000_000)
    rows = json.loads(index.read_bytes())["plugins"][NAME + "@workbuddy-plugins-local"]
    require(len(rows) == 1 and rows[0]["scope"] == "user")
    row = rows[0]
    version = row["version"]
    require(isinstance(version, str) and len(version) <= 32 and version.isascii()
            and len(version.split(".")) == 3 and all(v.isdecimal() for v in version.split(".")))
    cache = local(plugins / "cache/workbuddy-plugins-local" / NAME / version)
    require(Path(row["installPath"]) == cache)
    manifest = json.loads(read(cache / MANIFEST))
    require(manifest["name"] == NAME and manifest["version"] == version)
    servers = json.loads(read(cache / "mcp.json"))["mcpServers"]
    require(set(servers) == set(catalog.EXPECTED) | ({"nxak2-live"} if version in ("0.7.68", "0.7.69", "0.7.70", "0.7.71", "0.7.72") else set()))
    direct = all(item.get("command") == "./" + EXE for item in servers.values())
    if direct:
        local(cache / EXE, True)
    updated = datetime.fromisoformat(row["lastUpdated"])
    require(updated.tzinfo is not None)
    return updated.astimezone().replace(tzinfo=None), dict(
        installed_version=version, expected_version=version_target, direct_python=direct)


def observe(fetch, seconds):
    """Only re-read local evidence. Never reconnect, send tools or repeat work."""
    deadline = time.monotonic() + seconds
    while True:
        state = fetch()
        remaining = deadline - time.monotonic()
        if remaining <= 0 or state["next_action"] not in (
                "wait_then_refresh_catalog_only", "observe_new_workbuddy_session"):
            return state
        time.sleep(min(2, remaining))


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--target", choices=("0.7.64", "0.7.67", "0.7.68", "0.7.69", "0.7.70", "0.7.71", "0.7.72"), default="0.7.67")
    parser.add_argument("--since", type=datetime.fromisoformat,
                        help="local start time, YYYY-MM-DDTHH:MM:SS")
    parser.add_argument("--handshake", choices=HANDSHAKES, default="unknown",
                        help="reported independent stdio result for this build, not a live probe")
    parser.add_argument("--wait", type=int, default=0, metavar="SECONDS",
                        help="watch for a fresh client catalog for up to 60 seconds")
    args = parser.parse_args()
    if not 0 <= args.wait <= 60:
        parser.error("wait must be between 0 and 60")
    if args.since and args.since.tzinfo is not None:
        parser.error("use local time without an offset")
    details = {}
    if args.since is None:
        try:
            args.since, details = installation(Path.home() / ".workbuddy", version_target=args.target)
        except (OSError, KeyError, ValueError, TypeError, AttributeError, IndexError):
            print(json.dumps(dict(state="installation_unverified", cutover_allowed=False)))
            return 3
    try:
        def fetch():
            lines = client_rows(Path.home() / ".workbuddy/logs", args.since.timestamp())
            report = diagnose(lines, args.since, args.handshake, version=args.target)
            if details and details["installed_version"] == details["expected_version"] and details["direct_python"]:
                rows = receipt_rows(Path.home() / ".workbuddy/logs", args.since.timestamp())
                return with_calls(report, rows, args.since)
            return report
        report = observe(fetch, args.wait)
    except OSError:
        print(json.dumps(dict(state="logs_unreadable", cutover_allowed=False)))
        return 3
    report.update(details)
    if details and details["installed_version"] != details["expected_version"]:
        report.update(state="version_mismatch", next_action="check_plugin_update")
    elif details and not details["direct_python"]:
        report.update(state="launcher_mismatch", next_action="check_installed_plugin")
    print(json.dumps(report, sort_keys=True))
    return 0 if report["state"] == "catalog_complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())

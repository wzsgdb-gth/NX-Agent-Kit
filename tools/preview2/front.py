"""Preview one fixed flange or shaft on an explicitly selected rollback-only bridge."""
import argparse
import json
from pathlib import Path
import re
import secrets
import sys
import time

HERE = Path(__file__).resolve().parent
BASE = HERE if (HERE / "v2").is_dir() else HERE.parents[1]
sys.path[:0] = [str(HERE), str(BASE / "v2")]
import front_checks
import plan
import prepare
from p9.client import Writer
from resident import session


def validate_preview_key(value):
    if value is not None and (type(value) is not str or not re.fullmatch("[a-f0-9]{64}", value)):
        raise ValueError("invalid_preview_key")


class PreviewWriter(Writer):
    expected_preview_key = None
    publication_status = None

    def status(self):
        # Keep P9 checks and build identity on the same reply, including submit's recheck.
        key = self.expected_preview_key
        validate_preview_key(key)
        reply = self.live.ask("nx_status")
        if type(reply) is not dict or "error" in reply:
            raise ValueError("preview_bridge_required")
        if key is not None and (type(reply.get("preview_key")) is not str or reply["preview_key"] != key):
            raise ValueError("preview_key_mismatch")
        data = reply.get("result")
        if type(data) is not dict or not data.get("work_part") or data.get("writer") != "p9-v2":
            raise ValueError("Select the approved P9 test part and matching p9-v2 writer")
        if (data.get("preview_only") is not True or data.get("hole_measurement") is not True
                or self.live.pinned.get("protocol") != 2):
            raise ValueError("preview_bridge_required")
        if self.publication_status is not None and data != self.publication_status:
            raise ValueError('target_changed')
        return data


def preview(raw, writer, *, allow_preview=False, timeout=15, expected_status=None):
    request = prepare.prepare(raw, "foreground")
    result = {"protocol": "nxak.front/1", "request_id": request["request_id"],
              "engine": "foreground", "status": "rejected", "changes": [],
              "measured": None, "error": request["error"], "retry_allowed": False,
              "recovery": "check_request"}
    if request["status"] != "prepared":
        return result
    if allow_preview is not True or type(timeout) not in (int, float) or not 0 < timeout <= 60:
        return {**result, "error": "check_preview_permission_or_timeout"}
    try:
        shape = request["plan"]["operation"]
        if shape not in ("flange", "shaft") or request["payload"] != {"step": shape}:
            raise ValueError("preview_shape_mismatch")
        before = writer.status()
        front_checks.validate_before(before, shaft=shape == "shaft")
        if expected_status is not None and before != expected_status:
            raise ValueError("target_changed")
    except Exception:
        return {**result, "error": "check_preview_session"}
    key, seq = secrets.token_hex(16), before["seq"]
    result.update(status="uncertain", seq=seq, operation_id=key, changes=None,
                  recovery="inspect_session_do_not_replay", error="publication_unconfirmed")
    try:
        # Writer.submit obtains the part tag for publication from one last status read.
        if isinstance(writer, PreviewWriter):
            writer.publication_status = before
        try:
            ack = writer.submit(key, seq, "preview", [{"shape": shape}])
        finally:
            if isinstance(writer, PreviewWriter):
                writer.publication_status = None
        if ack != {"id": key, "seq": seq, "state": "submitted"} or type(ack["seq"]) is not int:
            return result
        result["error"] = "rollback_unconfirmed"
        deadline = time.monotonic() + timeout
        while True:
            receipt = writer.recover(seq)
            if receipt.get("state") != "unconfirmed":
                break
            if receipt.get("id") != key or receipt.get("seq") != seq or time.monotonic() >= deadline:
                return result
            time.sleep(0.05)
        measured = front_checks.measurement(receipt, key, seq, request["plan"]["expected"], shape=shape)
        result["error"] = "postcheck_unconfirmed"
        front_checks.validate_after(before, writer.status())
        return {**result, "status": "rolled_back", "changes": [], "measured": measured,
                "error": None, "recovery": "none"}
    except Exception:
        return result


def main():
    cli = argparse.ArgumentParser(description="Local fixed flange or shaft preview, no keep or save")
    modes = cli.add_subparsers(dest="command", required=True)
    for name in ("list", "preview", "release"):
        parser = modes.add_parser(name)
        parser.add_argument("--root", type=Path, required=True)
        if name != "list":
            parser.add_argument("--profile", required=True)
        if name == "preview":
            parser.add_argument("source")
            parser.add_argument("--allow-preview", action="store_true")
    args = cli.parse_args()
    try:
        if args.command == "list":
            candidates = session.discover(args.root)
            ready = []
            for entry in candidates["candidates"]:
                try:
                    status = PreviewWriter(args.root, entry["profile"]).status()
                    front_checks.validate_before(status)
                    ready.append({"profile": entry["profile"], "pid": status["session_pid"]})
                except (OSError, RuntimeError, ValueError, KeyError, TypeError):
                    continue
            result = {"ready": ready, "partial": candidates["partial"]}
        else:
            writer = PreviewWriter(args.root, args.profile)
            if args.command == "release":
                writer.status()
                result = writer.release()
            else:
                result = preview(plan.read_source(args.source), writer, allow_preview=args.allow_preview)
    except (OSError, RuntimeError, ValueError, TypeError, KeyError):
        result = {"status": "rejected", "error": "check_input_or_session", "retry_allowed": False}
    print(json.dumps(result, allow_nan=False))
    return {"uncertain": 3, "rejected": 2}.get(result.get("status"), 0)


if __name__ == "__main__":
    sys.exit(main())

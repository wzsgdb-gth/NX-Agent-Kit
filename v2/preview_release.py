"""End one explicitly selected rollback-only grant without submitting modelling work."""
from pathlib import Path
import re
import time

import bridge_registrations
import model
from resident import lifecycle, session


def check(root: Path, pid: int, profile: str, build_key: str, expected_sequence: int) -> dict:
    """Verify an unchanged empty part, send one release, then prove endpoint removal."""
    try:
        if (type(pid) is not int or not 0 < pid <= 2147483647
                or type(profile) is not str or not re.fullmatch("res[a-f0-9]{24}", profile)
                or type(build_key) is not str or not re.fullmatch("[a-f0-9]{64}", build_key)
                or type(expected_sequence) is not int or not 0 <= expected_sequence <= 255
                or bridge_registrations.snapshot(root, pid) != (profile,)):
            raise ValueError()
        path = session.channel.state_path(profile)
        writer = model.dispatch.front.PreviewWriter(root, profile)
        writer.expected_preview_key = build_key

        def read():
            state = writer.status()
            # Ending an exhausted grant needs no remaining modelling attempts.
            model.dispatch.front.front_checks._status(state)
            if (state.get("shaft_measurement") is not True or state["session_pid"] != pid
                    or state["seq"] != expected_sequence
                    or writer.live.pinned["protocol"] != 2 or writer.live.pinned["pid"] != pid):
                raise ValueError()
            return state.copy()

        first = read()
        if read() != first or bridge_registrations.snapshot(root, pid) != (profile,):
            raise ValueError()
        reply = writer.live.ask("nx_release")
        if (type(reply) is not dict or "error" in reply or "preview_key" in reply
                or type(reply.get("result")) is not dict
                or reply["result"]["release_requested"] is not True
                or reply["result"]["model_modified"] is not False):
            raise ValueError()

        # NX deletes the registration asynchronously. Scanning the whole directory
        # during removal can invalidate the consistency check of an otherwise valid scan.
        deadline = time.monotonic() + 5
        while path.exists():
            if time.monotonic() >= deadline:
                raise ValueError()
            time.sleep(0.05)
        lifecycle._removed(root, writer.live)
        if bridge_registrations.snapshot(root, pid) != ():
            raise ValueError()
        return dict(sequence=first["seq"], remaining=first["remaining"], bodies=first["bodies"],
                    consistent_reads=2, endpoint_removed=True, new_request_rejected=True)
    except Exception:
        raise ValueError("preview_release_unverified") from None

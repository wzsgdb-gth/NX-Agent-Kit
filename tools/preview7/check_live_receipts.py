"""Negative tests for front acceptance. Mutate only in-memory copies of real evidence."""
from copy import deepcopy
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assess_live as live


def check(folder, pid, version):
    baseline = live.front(folder, pid, version)
    live.require(baseline["final_bodies"] == 0)
    cases = [
        ("readonly", "verify-and-release", ("observation", "endpoint_removed"), False),
        ("preview", "verify-and-release", ("observation", "bodies"), 1),
        ("preview", "verify-and-release", ("observation", "new_request_rejected"), False),
        ("preview", "heartbeat", ("binding",), "changed"),
        ("preview", "shaft-receipt", ("dispatch", "receipt", "seq"), 0),
        ("preview", "shaft-receipt", ("dispatch", "receipt", "status"), "failed"),
        ("preview", "flange-plan", ("plan", "pid"), pid+1),
        ("preview", "flange-review", ("preview_mm3",), 1.0),
    ]
    original = live.evidence
    for kind, tag, path, invalid in cases:
        def changed(root, name):
            evidence = deepcopy(original(root, name))
            if name == f"{kind}-{pid}-{tag}.json":
                target = evidence
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = invalid
            return evidence

        with patch.object(live, "evidence", changed):
            try:
                live.front(folder, pid, version)
            except ValueError:
                continue
            raise AssertionError("accepted inconsistent evidence: " + tag)
    print(version, len(cases), "inconsistent receipts rejected")


if __name__ == "__main__":
    check(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3])

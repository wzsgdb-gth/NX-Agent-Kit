"""Select a running NX and stage a local bridge only for the reviewed build."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_local
import adapt_local
import bridge_route68


def run(channel, roots, *, pid=None, fingerprint=None, binding=None, store=None):
    if channel not in ("readonly", "preview") or (store is not None and binding is None):
        raise agent_local.Stop("scan_before_prepare")
    opts = dict(pid=pid, fingerprint=fingerprint)
    target = bridge_route68.inspect(roots, **opts)
    if target["status"] != "selected":
        return dict(target, status="stale" if binding is not None else target["status"],
                    next_action="inspect_candidates_and_select_one_pid")
    proc, row = target["process"], target["installation"]
    pins = dict(pid=proc["pid"], fingerprint=row["fingerprint"])
    route, _ = adapt_local.resolve(channel, roots, **pins)
    if route["process"] != proc or route["installation"] != row:
        raise agent_local.Stop("rescan_changed_target")
    if binding is None:
        result = dict(route, next_action="review_target_then_prepare")
    else:
        if binding != route["binding"]:
            raise agent_local.Stop("rescan_changed_target")
        result = agent_local.run(channel, roots, **pins, started=proc["started"], store=store)
        if any(result[k] != route[k] for k in ("binding", "installation", "process", "build_key")):
            raise agent_local.Stop("rescan_changed_target")
    if bridge_route68.inspect(roots, **opts, binding=target["binding"])["status"] != "selected":
        raise agent_local.Stop("rescan_changed_target")
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("channel", choices=("readonly", "preview"))
    cli.add_argument("--root", dest="roots", type=Path, action="append", default=[])
    cli.add_argument("--pid", type=int)
    cli.add_argument("--fingerprint")
    cli.add_argument("--binding")
    cli.add_argument("--store", type=Path)
    try:
        result = run(**vars(cli.parse_args()))
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, OverflowError,
            subprocess.SubprocessError) as exc:
        result = dict(agent_local.FLAGS, status="rejected",
                      next_action=str(exc) if isinstance(exc, (agent_local.Stop, adapt_local.Stop))
                      else "inspect_local_cache_and_session")
    print(json.dumps(result, allow_nan=False))
    return 0 if result["status"] in ("selected", "prepared", "registered") else 2


if __name__ == "__main__":
    sys.exit(main())

"""Reconstruct an existing background claim without dispatching or granting approval."""
import json
import os
from pathlib import Path
import re

import model


def reconstruct(raw: bytes, row: dict, output: Path) -> dict:
    """Return the claim to compare with saved records, never a submission decision."""
    try:
        if (not isinstance(output, Path) or not output.name or ":" in output.name
                or output.name.endswith((" ", "."))):
            raise ValueError()
        model._local(output.parent)
        model._local(output)
        if not output.is_dir():
            raise ValueError()
        parent = output.parent.stat()
        directory = output.stat()

        root = Path(row["root"])
        fingerprint = row["fingerprint"]
        if (not root.is_absolute() or row["runner_present"] is not True
                or type(fingerprint) is not str or not re.fullmatch("[0-9a-f]{64}", fingerprint)):
            raise ValueError()
        dispatch = model.dispatch
        route = dispatch.route_plan.resolve(raw, "create")
        grouped = dispatch.plan.plan_receipt.parse(raw)["protocol"] == "nxak.batch/1"
        selected, files = dispatch.installation(root, "background")
        if (selected != root or files["inventory_fingerprint"] != fingerprint
                or route["intent"] != "create" or route["engine"] != "background"):
            raise ValueError()

        # Reproduce dispatch/1 before status and fingerprint are appended. Keep its
        # JSON whitespace: model.encode deliberately uses a different encoding.
        result = dict(route, protocol="nxak.dispatch/1", root=str(selected), batch=grouped,
                      retry_allowed=False, error=None, output=str(output))
        binding = dict(files=files, source=model.digest(raw), parent=[parent.st_dev, parent.st_ino])
        encoded = json.dumps([result, binding], allow_nan=False, sort_keys=True).encode()
        claim = model.binding(raw, dict(result, fingerprint=model.digest(encoded), status="prepared"))
        model._local(output)
        if (not os.path.samestat(parent, output.parent.stat())
                or not os.path.samestat(directory, output.stat())):
            raise ValueError()
        return claim
    except (ValueError, KeyError, TypeError, OverflowError, RuntimeError, OSError):
        raise ValueError("background_binding_unverified") from None

"""Prepare a reviewable background request without an execution or approval path."""
import os
from pathlib import Path
import subprocess

import adapt_local
import model


def _source(path):
    before = model._regular(path)
    if before.st_size > 16384:
        raise ValueError()
    raw = model.dispatch.plan.read_source(path)
    after = model._regular(path)
    if (not os.path.samestat(before, after) or before.st_size != len(raw)
            or after.st_size != len(raw) or before.st_mtime_ns != after.st_mtime_ns):
        raise ValueError()
    return before.st_dev, before.st_ino, before.st_mtime_ns, raw


def prepare(roots, source: Path, output: Path, *, fingerprint=None) -> dict:
    """Return the original local route and artifact plus ordered theoretical volumes."""
    try:
        if not isinstance(source, Path) or not isinstance(output, Path) or not output.is_absolute():
            raise ValueError()
        path = Path(os.path.abspath(source))
        initial = _source(path)
        raw = initial[-1]
        offline = model.offline(raw, "create")
        route, _ = adapt_local.resolve("background", roots, fingerprint=fingerprint)
        row = route["installation"]
        runner = model.dispatch.runner_path.select(Path(row["root"]))
        report = adapt_local.run("background", roots, fingerprint=fingerprint,
                                 binding=route["binding"], source=path, output=output)
        artifact = report["artifact"]
        if (route["channel"] != "background" or route["execution_authorized"] is not False
                or report != dict(route, status="prepared", artifact=artifact)
                or artifact["status"] != "prepared" or artifact["execution_authorized"] is not False
                or (fingerprint is not None and row["fingerprint"] != fingerprint)):
            raise ValueError()

        # Recompute the whole review key from the original bytes. Comparing only
        # visible fields would miss a transient source edit with identical geometry.
        expected = model.submit(raw, "create", Path(row["root"]), output=output)
        if (model.encode(artifact) != model.encode(expected) or _source(path) != initial
                or model.dispatch.runner_path.select(Path(row["root"])) != runner):
            raise ValueError()
        return dict(report, runner=str(runner), estimates_mm3=offline["expected_mm3"], source_sha256=model.digest(raw))
    except adapt_local.Stop:
        raise
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, OverflowError,
            subprocess.SubprocessError):
        raise ValueError("background_preparation_failed") from None

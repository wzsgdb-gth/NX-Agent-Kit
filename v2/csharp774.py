"""Run one fixed C# solid Journal through the selected NX runner, independent of NX Python."""

import json
import os
from pathlib import Path
import re
import subprocess

import background_shapes as shapes
import nx_process
from runtime774 import CSHARP_SHAPES as SHAPES


def _dimensions(data, shape):
    if shape == "box":
        return shapes.dimensions(data)
    fields = {"sphere": ("d",), "cylinder": ("d", "h"), "cone": ("d1", "d2", "h")}
    return tuple(shapes.ops.length(data["params"][key]) for key in fields[shape])


def run(exe, path, env, expected_digest):
    """Called by the pinned background worker. Never retry an uncertain NX run."""
    key = env.get("NXAK_BLOCK_JOB", "")
    home = Path(env["NXAK_JOB_HOME"]) if "NXAK_JOB_HOME" in env else Path.home()
    if (not re.fullmatch("[a-f0-9]{32}", key)
            or path != home / ".nxak-v2" / "jobs" / key
            or not path.is_absolute() or path.resolve(strict=True) != path
            or env.get("TEMP") != str(path / "temp")
            or env.get("NXAK_REQUEST_DIGEST") != expected_digest
            or nx_process.runner(exe.parent.parent) != exe):
        raise ValueError("unexpected C# job binding")
    request = path / "request.json"
    data = shapes.read_json(request)
    shape = data.get("shape", "box")
    if shape not in SHAPES or shapes.digest(data) != expected_digest:
        raise ValueError("unsupported or changed C# request")
    plan, _, expected_volume = shapes.recipe(data)
    dims = _dimensions(data, shape)
    filename = "model.prt" if plan else "block.prt"
    journal = Path(__file__).resolve().with_name("Box774.cs")
    if journal.is_symlink() or not journal.is_file() or journal.stat().st_nlink != 1:
        raise ValueError("missing or redirected C# journal")
    proof, artifact, receipt = (path / name for name in ("csharp.json", filename, "saved.json"))
    if any(os.path.lexists(item) for item in (proof, artifact, receipt)):
        raise ValueError("expected a fresh solid job")
    child = dict(env, NXAK_SHAPE=shape, NXAK_BOX_DIR=str(path), NXAK_BOX_MM=",".join(dims))
    subprocess.run([str(exe), str(journal)], cwd=path, env=child,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=600, check=True)
    report = shapes.read_json(proof)
    if (report.get("digest") != expected_digest or report.get("reopened") is not True
            or shapes.digest(shapes.read_json(request)) != expected_digest
            or artifact.is_symlink() or not artifact.is_file()
            or artifact.stat().st_nlink != 1 or artifact.stat().st_size == 0):
        raise ValueError("invalid C# solid result")
    volume = report["volume_mm3"]
    shapes.verify_volume(volume, expected_volume)
    saved = dict(request=data, volume_mm3=volume, reopened=True, channel="csharp")
    with receipt.open("x", encoding="utf8") as stream:
        json.dump(saved, stream, allow_nan=False)
    return saved

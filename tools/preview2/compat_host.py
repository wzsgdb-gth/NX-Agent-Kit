"""Run the isolated NX preview verifier and retain only portable evidence."""
import ast
import math
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
_PASS = b"PASS normal rolled_back_preview no saved part or live endpoint"


def _record(lines, prefix):
    records = [line[len(prefix):] for line in lines if line.startswith(prefix)]
    if len(records) != 1 or len(records[0]) > 16384:
        raise ValueError("missing or ambiguous host evidence")
    return ast.literal_eval(records[0].decode("ascii"))


def run_host(root: Path, part: Path) -> dict:
    """Exercise only the disposable normal-mode host, with a required PRT comparison."""
    if not root.is_absolute() or not part.is_absolute() or part.suffix.lower() != ".prt":
        raise ValueError("absolute NX root and PRT paths required")
    command = [sys.executable, "-I", "-S", "-B", str(HERE / "verify_front.py"),
               "--root", str(root), "--dispatch", "--mode", "normal", "--compare-part", str(part)]
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=600)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("isolated host unavailable or timed out") from None
    lines = result.stdout.splitlines()
    if result.returncode != 0 or not lines or lines[-1] != _PASS or lines.count(_PASS) != 1:
        raise RuntimeError("isolated preview verification failed")
    # verify_front validates the measured geometry and cleanup before emitting PASS.
    try:
        measured = _record(lines, b"measured ")
        holes = _record(lines, b"verified holes ")
        volume = measured["volume_mm3"]
        if (type(volume) not in (int, float) or not math.isfinite(volume) or volume <= 0
                or type(holes) is not list or len(holes) != 4
                or any(type(h) is not dict or set(h) != {"center_mm", "diameter_mm", "pcd_mm"}
                       for h in holes)):
            raise ValueError()
    except (ValueError, TypeError, KeyError, SyntaxError, OverflowError, RecursionError):
        raise RuntimeError("invalid isolated preview evidence") from None
    return {"status": "rolled_back", "compared_front": True, "hole_count": len(holes),
            "volume_mm3": volume, "saved_part": False, "live_endpoint": False}

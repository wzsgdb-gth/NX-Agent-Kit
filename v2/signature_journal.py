"""Inspect NXOpen Python signatures in a fresh batch session. Never invoke a target."""

import importlib.util
import inspect
import json
import os
from pathlib import Path
import sys
import uuid


def _inspect(part, method, binding, root, installation):
    try:
        bound = part
        for member in method.split("."):
            bound = getattr(bound, member)
    except AttributeError:
        return {"status": "missing"}
    except Exception:  # noqa: BLE001 - native exceptions can contain private paths
        return {"status": "access_failed"}
    if not callable(bound):
        return {"status": "not_callable"}
    try:
        params = inspect.signature(bound, follow_wrapped=False).parameters.values()
    except (ValueError, TypeError):
        return {"status": "no_signature"}
    except Exception:  # noqa: BLE001 - unsupported native callables vary by release
        return {"status": "unavailable"}
    evidence = {
        "source": "NXOpen.Python.inspect.signature.v1",
        "installation_id": installation,
        "method": method,
        "parameters": [[param.name, param.kind.name] for param in params],
    }
    try:
        binding.signature(evidence, root)
    except (TypeError, ValueError):
        return {"status": "unsupported"}
    return {"status": "valid", "evidence": evidence}


def _run(nx, binding, folder):
    target = folder / "signatures.json"
    if target.exists() or target.is_symlink():
        raise ValueError("fresh output directory required")
    root = os.environ.get("UGII_BASE_DIR")
    installation = binding.identity(root)
    parts = nx.Session.GetSession().Parts
    if parts.Work is not None or parts.Display is not None:
        raise RuntimeError("fresh batch session required")
    path = folder / (uuid.uuid4().hex + ".prt")
    part = parts.NewDisplay(str(path), nx.Part.Units.Millimeters)
    if (
        part is None
        or part != parts.Work
        or part != parts.Display
        or part.PartUnits != nx.BasePart.Units.Millimeters
        or path.exists()
    ):
        raise RuntimeError("expected unsaved metric test part")
    report = {
        "embedded_python": sys.version.split()[0],
        "installation_id": installation,
        "methods": {
            method: _inspect(part, method, binding, root, installation)
            for method in binding.METHODS
        },
    }
    with target.open("x", encoding="utf8") as stream:
        json.dump(report, stream, allow_nan=False)


def main():
    import NXOpen

    folder = Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location(
        "nxak_signature_binding", str(folder / "binding_repair.py")
    )
    binding = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(binding)
    _run(NXOpen, binding, folder)


if __name__ == "__main__":
    main()

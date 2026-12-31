"""Offline wrapper trial using only the supplied signature and synthetic source."""
import json
import tempfile
from pathlib import Path

if __package__:
    from . import binding_repair as repair
else:
    import binding_repair as repair


def _alternate(name):
    for candidate in (name.swapcase(), name.upper(), name.lower(), name.capitalize()):
        if candidate != name and repair.valid_name(candidate):
            return candidate
    raise ValueError("cannot construct a case variant")


def _wrapper(method, local, keywords):
    params = ", ".join(["part", *local])
    args = ", ".join(keywords)
    return f"def trial_call({params}):\r\n    return part.{method}({args})\r\n".encode()


def _check_order(raw, method, local):
    tree, call = repair.wrapper(raw.decode(), method)
    declared = [p.arg for p in tree.body[0].args.args]
    if (
        declared != ["part", *local]
        or call.keywords
        or [arg.id for arg in call.args] != local
    ):
        raise ValueError("candidate changed argument order")


def trial(root: Path, evidence: dict, folder: Path) -> dict:
    """Leave a restored disposable revision under a new private trial directory."""
    sig = repair.signature(evidence, root)
    method = evidence["method"]
    local = [f"value{i}" for i in range(len(sig.parameters))]
    keywords = [
        f"{_alternate(name)}={arg}" for name, arg in zip(sig.parameters, local)
    ]
    raw = _wrapper(method, local, keywords)
    if len(local) > 1:
        reversed_call = _wrapper(method, local, keywords[::-1])
        try:
            repair.rewrite(reversed_call, evidence, root)
        except ValueError:
            pass
        else:
            raise ValueError("ambiguous keyword order accepted")

    if not folder.is_absolute() or not folder.is_dir() or folder.resolve() != folder:
        raise ValueError("expected an existing absolute trial directory")
    work = Path(tempfile.mkdtemp(prefix="binding-trial-", dir=folder))
    proof = work / "signature.json"
    source = work / "wrapper.py"
    encoded = json.dumps(evidence, sort_keys=True).encode()
    for file, content in ((proof, encoded), (source, raw)):
        with file.open("xb") as stream:
            stream.write(content)
    plan = repair.prepare(source, proof, root, store=work)
    token = plan["id"]
    if plan["saved"] or (work / token).exists():
        raise ValueError("preview unexpectedly saved a revision")
    expected = plan["candidate"].encode()
    _check_order(expected, method, local)
    saved = repair.prepare(source, proof, root, token, store=work)
    candidate = work / token / "candidate.py"
    current = repair.read(candidate)
    if (
        saved != {**plan, "saved": True}
        or current != expected
        or repair.read(source) != raw
        or repair.read(proof) != encoded
    ):
        raise ValueError("saved revision differs from preview or source changed")
    _check_order(current, method, local)
    result = repair.rollback(token, store=work)
    if (
        result.get("restored_local_copy") is not True
        or repair.read(candidate) != raw
        or repair.read(source) != raw
        or repair.read(proof) != encoded
    ):
        raise ValueError("rollback or original verification failed")
    return {
        "method": method,
        "parameter_count": len(local),
        "signature_checked": True,
        "order_verified": True,
        "reverse_rejected": True if len(local) > 1 else None,
        "original_unchanged": True,
        "restored_local_copy": True,
        "nx_executed": False,
    }

"""Versioned JSON part templates for the manually reviewed production batch."""

import argparse
import hashlib
import json
import math
import re
import stat
from pathlib import Path

import adapt
import production
import solid_ops
import task_journal
from doctor import unique_object

MAX_BYTES = 32768
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,47}")


def example():
    return {
        "schema": 1,
        "name": "step_shaft",
        "version": "1.0.0",
        "parameters": {
            "main_d": {"min": 14, "default": 20, "max": 60},
            "tip_l": {"min": 5, "default": 20, "max": 100},
        },
        "max_total_mm3": 50000,
        "ops": [
            {
                "op": "shaft",
                "params": {
                    "origin": [0, 0, 0],
                    "dir": [1, 0, 0],
                    "segments": [{"d": "$main_d", "l": 10}, {"d": 12, "l": "$tip_l"}],
                },
            }
        ],
    }


def dumps(data):
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def read_template(file):
    path = Path(file)
    if not stat.S_ISREG(path.lstat().st_mode) or path.suffix.lower() != ".json":
        raise ValueError("expected a regular JSON file")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("template exceeds 32 KiB")
    result = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_object)
    preview(result)
    return result


def export_template(template, file):
    preview(template)
    path = Path(file)
    if path.suffix.lower() != ".json":
        raise ValueError("choose a JSON filename")
    with path.open("xb") as stream:
        stream.write(dumps(template))


def parameters(template, overrides):
    production.fields(template, "schema name version parameters max_total_mm3 ops")
    if type(template["schema"]) is not int or template["schema"] != 1:
        raise ValueError("unsupported schema")
    if not isinstance(template["name"], str) or not NAME.fullmatch(template["name"]):
        raise ValueError("invalid plugin name")
    version = template["version"]
    if not isinstance(version, str) or not re.fullmatch(
        r"[0-9]{1,5}(?:\.[0-9]{1,5}){2}", version
    ):
        raise ValueError("expected numeric major.minor.patch")
    definitions = template["parameters"]
    if not isinstance(definitions, dict) or len(definitions) > 64:
        raise ValueError("expected up to 64 parameter definitions")
    if not isinstance(overrides, dict) or overrides.keys() - definitions.keys():
        raise ValueError("unknown parameter")
    values = {}
    for name, spec in definitions.items():
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise ValueError("invalid parameter name")
        production.fields(spec, "min default max")
        low, default, high = (
            solid_ops.scalar(spec[k]) for k in ("min", "default", "max")
        )
        value = solid_ops.scalar(overrides.get(name, default))
        if not low <= default <= high or not low <= value <= high:
            raise ValueError("parameter outside declared range")
        values[name] = value
    return values


def preview(template, overrides=None):
    """Compile to a new batch without touching NX, its queues or the input."""
    values = parameters(template, {} if overrides is None else overrides)
    if len(dumps(template)) > MAX_BYTES:
        raise ValueError("template exceeds 32 KiB")
    used = set()

    def expand(value, depth=0):
        if depth > 6:
            raise ValueError("nested parameter limit")
        if isinstance(value, dict):
            return {k: expand(v, depth + 1) for k, v in value.items()}
        if isinstance(value, list):
            return [expand(v, depth + 1) for v in value]
        if isinstance(value, str) and value.startswith("$") and value[1:] in values:
            used.add(value[1:])
            return values[value[1:]]
        return solid_ops.scalar(value)

    items = template["ops"]
    if not isinstance(items, list) or not 1 <= len(items) <= 12:
        raise ValueError("expected 1..12 independent new bodies")
    rows = []
    for item in items:
        production.fields(item, "op params")
        if not isinstance(item["op"], str) or item["op"] not in (
            *solid_ops.SHAPES,
            *production.ROTARY,
        ):
            raise ValueError("only supported independent shapes are allowed")
        rows.append({"op": item["op"], "params": expand(item["params"])})
    if used != values.keys():
        raise ValueError("unused parameters")
    job = {"op": "production", "kind": "batch", "params": {"ops": rows}}
    volumes = production.validate(solid_ops, job)
    cap = template["max_total_mm3"]
    if type(cap) not in (int, float) or not 0 < cap <= 12 * 100000**3:
        raise ValueError("invalid total volume bound")
    total = math.fsum(volumes)
    if any(not math.isfinite(v) or v <= 0 for v in volumes) or total > cap:
        raise ValueError("invalid or excessive expected volume")
    if len(json.dumps(job, allow_nan=False).encode()) > MAX_BYTES - 256:
        raise ValueError("batch exceeds ticket budget")
    return {
        "name": template["name"],
        "version": template["version"],
        "preview_id": hashlib.sha256(dumps([template, values])).hexdigest(),
        "parameters": values,
        "job": job,
        "expected_volumes_mm3": volumes,
        "total_mm3": total,
        "model_modified": False,
    }


def stage(template, root, preview_id, overrides=None):
    checked = preview(template, overrides)
    if preview_id != checked["preview_id"]:
        raise ValueError("preview changed; review again")
    if not root or not adapt.installed(root):
        raise ValueError("provide a trusted installed NX root")
    binding = adapt.identifier(root)
    if task_journal.bound_installation.get() not in (None, binding):
        raise ValueError("conflicting installation binding")
    token = task_journal.bound_installation.set(binding)
    try:
        return {
            **task_journal.stage(checked["job"]),
            "preview_id": preview_id,
            "installation_id": binding,
        }
    finally:
        task_journal.bound_installation.reset(token)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    for name in ("init", "preview", "stage", "export"):
        cmd = commands.add_parser(name)
        cmd.add_argument("file", type=Path)
        if name in ("preview", "stage"):
            cmd.add_argument(
                "--values", default="{}", help="JSON object with numeric overrides"
            )
        if name == "stage":
            cmd.add_argument("--root", required=True, type=Path)
            cmd.add_argument("--preview-id", required=True)
        if name == "export":
            cmd.add_argument("output", type=Path)
    args = cli.parse_args()
    try:
        template = example() if args.command == "init" else read_template(args.file)
        if args.command in ("init", "export"):
            export_template(
                template, args.file if args.command == "init" else args.output
            )
            result = {
                "exported": True,
                "name": template["name"],
                "version": template["version"],
            }
        else:
            values = json.loads(args.values, object_pairs_hook=unique_object)
            if not isinstance(values, dict):
                raise ValueError("expected a JSON object")
            if args.command == "stage":
                result = stage(template, args.root, args.preview_id, values)
            else:
                result = preview(template, values)
    except FileExistsError:
        cli.exit(2, "file or pending task already exists; nothing overwritten\n")
    except (OSError, RuntimeError, OverflowError):
        cli.exit(2, "cannot access template, installation or local task queue\n")
    except (TypeError, ValueError) as exc:
        cli.exit(2, str(exc) + "\n")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

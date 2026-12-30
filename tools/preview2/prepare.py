"""NXAK 03.2. Compile one offline preview from the original request only."""
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from . import plan, engine_views, flange_steps
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import plan
    import engine_views
    import flange_steps


def prepare(raw: bytes, engine: str) -> dict:
    validated = plan.evaluate(raw)
    known = engine in ("foreground", "background")
    reply = {**validated, "protocol": "nxak.prepare/1", "status": "rejected",
             "plan": None, "engine": engine if known else None, "payload": None,
             "steps": [], "requirements": [], "recovery": "correct_request"}
    if not known:
        return {**reply, "error": "invalid_engine"}
    if validated["status"] != "validated":
        return reply
    normalized = validated["plan"]
    params = normalized["params"]
    try:
        if normalized["operation"] == "shaft":
            if __package__:
                from . import shaft_spec
            else:
                import shaft_spec
            if engine == "foreground":
                if params != {"segments": [{"d": 20, "l": 10}, {"d": 12, "l": 20}]}:
                    raise ValueError("unsupported_geometry")
                view = {"step": "shaft"}
            else:
                view = {"shape": "shaft", "params": shaft_spec.normalize(params, "mm")}
            steps = shaft_spec.steps(params)
        else:
            view = engine_views.payload(engine, params)
            steps = flange_steps.steps(params)
    except ValueError:
        return {**reply, "error": "unsupported_geometry"}
    requirements = ["explicit_write_grant", "new_empty_mm_part"]
    if engine == "foreground":
        requirements.extend(["bound_test_session", "work_equals_display",
                             "unsaved_test_part", "single_preview_step"])
    else:
        requirements.extend(["isolated_session", "fresh_output", "reopen_and_measure"])
    return {**reply, "status": "prepared", "plan": normalized, "payload": view,
            "steps": steps, "requirements": requirements,
            "recovery": "none"}


def main():
    cli = argparse.ArgumentParser(description="Prepare an offline flange or shaft preview. No NX execution.")
    cli.add_argument("engine", help="foreground or background")
    cli.add_argument("source", help="original UTF-8 plan file or - for stdin")
    args = cli.parse_args()
    try:
        raw = plan.read_source(args.source)
    except OSError:
        print("Cannot read input", file=sys.stderr)
        return 1
    result = prepare(raw, args.engine)
    print(json.dumps(result, allow_nan=False, separators=(",", ":")))
    return 0 if result["status"] == "prepared" else 2


if __name__ == "__main__":
    sys.exit(main())

"""Generate an offline batch of dimension variants without launching NX."""
import argparse
import copy
import json
from pathlib import Path

import background_batch as batch
import parametric70


def family(template, variants):
    if not isinstance(template, dict) or template.get("shape") != "parametric":
        raise ValueError("select a parametric template")
    batch.normalize(template)
    if not isinstance(variants, list) or not 1 <= len(variants) <= batch.MAX_ITEMS:
        raise ValueError("expected 1..12 sets of overrides")
    out, seen = [], set()
    for index, edits in enumerate(variants, 1):
        request = copy.deepcopy(template)
        params = request["params"]
        inputs = params["variables"]
        if not isinstance(edits, dict) or edits.keys() - inputs.keys():
            raise ValueError(f"variant {index}: change declared variables only")
        inputs.update(edits)
        try:
            batch.normalize(request)
            steps = parametric70.expand(params)["steps"]
            # Reject duplicate geometry even when labels or derived values differ.
            def freeze(value):
                if isinstance(value, dict):
                    return tuple(sorted((key, freeze(v)) for key, v in value.items()))
                if isinstance(value, list):
                    return tuple(map(freeze, value))
                return (bool, value) if isinstance(value, bool) else value

            signature = freeze(steps)
            if signature in seen:
                raise ValueError("duplicate expanded steps")
            seen.add(signature)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"variant {index}: {exc}") from exc
        out.append(request)
    data = json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    if len(data) > batch.LIMIT:
        raise ValueError("split this family into smaller batches")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("templates", type=Path)
    parser.add_argument("--item", type=int, required=True, help="1-based template number")
    parser.add_argument("--variants", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="new JSON file")
    args = parser.parse_args()
    try:
        items = batch.read_input(args.templates)
        if not 1 <= args.item <= len(items):
            raise ValueError("invalid template number")
        data = family(items[args.item - 1], batch.read_input(args.variants))
        with args.out.open("xb") as stream:
            stream.write(data)
        print(json.dumps(batch.preview(args.out), allow_nan=False))
    except (OSError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

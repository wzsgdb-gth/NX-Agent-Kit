"""Opt-in serial check of trusted repository examples. Never packaged with the client."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bridge_probe as probe
import measure
import measure_background

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    row, _, _ = probe.detect(args.root, separate=True)
    if not args.root.is_absolute() or not row or Path(row["root"]) != args.root.resolve():
        raise ValueError("select trusted root")
    samples = Path(__file__).resolve().parents[2] / "NX1872-Samples"
    manifest = dict(line.split()[::-1] for line in (samples/"SHA256SUMS.txt").read_text(
        encoding="utf-8-sig").splitlines() if line.strip())
    rows = [line.split("|") for line in (samples / "README.md").read_text(
        encoding="utf-8-sig").splitlines() if line.startswith("| [")]
    if len(rows) != 13:
        raise ValueError("missing sample metadata")
    for i, columns in enumerate(rows, 1):
        expected = [float(n) for n in columns[3].split("×")]
        path, = samples.glob(f"{i:02}-*.prt")
        if len(expected) != 3 or "(" + path.name + ")" not in columns[1]:
            raise ValueError("unexpected sample entry")
        checksum = manifest[path.name].lower()
        if probe.digest(path) != checksum:
            raise ValueError("sample changed before test")
        result = measure.normalize(measure_background.measure(args.root, path))
        print(path.name, result["solid_count"], result["size_mm"], flush=True)
        if (probe.digest(path) != checksum or result["solid_count"] != 1 or result["units"] != "mm"
                or any(abs(n-m) > .001 for n,m in zip(result["size_mm"],expected))):
            raise ValueError("sample mismatch")


if __name__ == "__main__":
    main()

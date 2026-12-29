"""Resolve explicit inputs in a user-selected local workspace."""

import stat
from pathlib import Path, PureWindowsPath


EXAMPLES = Path(__file__).resolve().parent / "examples"


def read(root: Path, name: str, extensions: set[str], mib: int = 32) -> bytes:
    parts = name.replace("\\", "/").split("/")
    if len(name) > 512 or any(
        not p or p.startswith(".") or p.endswith((" ", ".")) or ":" in p
        or "\x00" in p or PureWindowsPath(p).is_reserved()
        for p in parts
    ):
        raise ValueError("Choose a relative path inside the configured root.")
    path = root
    if Path(name).suffix.lower() not in extensions:
        raise ValueError("Unsupported file extension.")
    try:
        for part in parts:
            path = path / part
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise ValueError("Links and reparse points are disabled.")
        if not stat.S_ISREG(info.st_mode) or not path.resolve(strict=True).is_relative_to(root):
            raise ValueError("Expected a regular file under the configured root.")
        if info.st_size > mib << 20:
            raise ValueError(f"File exceeds {mib} MiB.")
        with path.open("rb") as stream:
            data = stream.read((mib << 20) + 1)
    except OSError:
        raise ValueError("File unavailable under the configured root.") from None
    if len(data) > mib << 20 or b"\0" in data:
        raise ValueError(f"Expected text input up to {mib} MiB.")
    return data

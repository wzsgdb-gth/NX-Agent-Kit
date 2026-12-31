"""Nonblocking, kernel-owned exclusion for one existing local bridge cache."""
from contextlib import contextmanager
import os
from pathlib import Path
import stat

from resident import candidates

LOCK = ".nxak-bridge.lock"


def _identity(info):
    candidates._check(info)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != 0:
        raise ValueError("invalid bridge lock file")
    return info.st_dev, info.st_ino


def _open(path):
    flags = (os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_NONBLOCK", 0))
    try:
        return os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        _identity(path.lstat())
        return os.open(path, flags)


def _acquire(fd):
    if os.name == "nt":
        import msvcrt
        # Windows permits locking one byte past EOF. The file stays empty.
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def exclusive(store: Path):
    """Keep the empty lock file across calls. Closing its descriptor releases the lock."""
    fd = None
    try:
        try:
            root = candidates._local(store)[:2]
            path = store / LOCK
            fd = _open(path)
            identity = _identity(os.fstat(fd))
            _acquire(fd)
            if candidates._local(store)[:2] != root or _identity(path.lstat()) != identity:
                raise ValueError()
        except (OSError, RuntimeError, TypeError, ValueError):
            raise ValueError("bridge_cache_busy_or_invalid") from None
        yield
    finally:
        if fd is not None:
            os.close(fd)

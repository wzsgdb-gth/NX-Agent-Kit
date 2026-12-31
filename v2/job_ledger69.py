"""Crash-safe dynamic background submissions, scoped to one trusted local jobs home.

Reservations are intentionally never recycled. A missing receipt after a crash
is evidence of uncertainty, not permission to start a second worker.
"""
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from resident import candidates


def _digest(value):
    data = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf8")).hexdigest()


def _identifier(value, pattern):
    if type(value) is not str or not re.fullmatch(pattern, value):
        raise ValueError("invalid_model_identifier")
    return value


def request_token(request_id):
    return _digest(["explicit", _identifier(request_id, r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")])


def _numbers(value):
    # JSON clients may alternate 20 and 20.0. Validate the recipe first;
    # never convert a non-integral dimension or a boolean into another input.
    if isinstance(value, dict):
        return {k: _numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_numbers(v) for v in value]
    if type(value) is float and value.is_integer():
        return int(value)
    return value


@dataclass(frozen=True)
class Attempt:
    token: str
    intent: str
    root: str
    fingerprint: str
    version: str
    runner: str
    epoch: str
    task_id: str | None = None
    request_sha: str | None = None

    @classmethod
    def make(cls, target, request, request_id):
        root = str(target.root)
        intent = _digest(_numbers(request))
        token = (request_token(request_id) if request_id is not None
                 else _digest(["automatic", os.path.normcase(root), intent]))
        return cls(token, intent, root, target.fingerprint, target.version, target.runner, target.epoch)

    def verify(self):
        for field in (self.token, self.intent, self.fingerprint, self.runner):
            _identifier(field, r"[a-f0-9]{64}")
        _identifier(self.epoch, r"[a-f0-9]{32}")
        if self.task_id is not None or self.request_sha is not None:
            _identifier(self.task_id, r"[a-f0-9]{32}")
            _identifier(self.request_sha, r"[a-f0-9]{64}")
        root = Path(self.root)
        if (not root.is_absolute() or ".." in root.parts or str(root).startswith(("\\", "//"))
                or not isinstance(self.version, str) or not self.version or len(self.version) > 128):
            raise ValueError("invalid_model_binding")

    def matches(self, other):
        return replace(self, epoch=other.epoch, task_id=None, request_sha=None) == other


def _record(row):
    if row is None:
        raise ValueError("unknown_task_for_this_store")
    try:
        item = Attempt(*row[:-1])
        item.verify()
        if _digest(asdict(item)) != row[-1]:
            raise ValueError()
        return item
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError("changed_model_ledger_do_not_replay") from exc


class Ledger:
    def __init__(self, home):
        self.home = Path(home)
        self.directory = self.home / ".nxak-v2" / "model-ledger69"
        self.path = self.directory / "requests.sqlite3"

    @contextmanager
    def _open(self, *, reserve=False, bind=False):
        try:
            candidates._local(self.home)
            parent = self.directory.parent
            if reserve:
                parent.mkdir(mode=0o700, exist_ok=True)
            elif not os.path.lexists(parent):
                yield None
                return
            candidates._local(parent)
            fresh = False
            if reserve:
                try:
                    self.directory.mkdir(mode=0o700)
                    fresh = True
                except FileExistsError:
                    pass
            elif not os.path.lexists(self.directory):
                yield None
                return
            candidates._local(self.directory)
            for suffix in ("", "-journal", "-wal", "-shm"):
                try:
                    info = self.path.with_name(self.path.name + suffix).lstat()
                except FileNotFoundError:
                    continue
                candidates._check(info)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError("unsafe_model_ledger")

            # Only the process creating the directory may initialize a DB.
            # A missing or damaged DB in an existing store must never reset it.
            mode = "rwc" if fresh else "rw"
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=" + mode,
                                         uri=True, timeout=3, isolation_level=None)) as db:
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 65536)
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("PRAGMA synchronous=FULL")
                # Take the writer lock before reading user_version. A deferred
                # read-to-write upgrade can fail immediately against a second
                # reservation even with busy_timeout configured.
                db.execute("BEGIN IMMEDIATE" if reserve or bind else "BEGIN")
                if fresh:
                    db.execute("""CREATE TABLE attempts(
                        token TEXT PRIMARY KEY NOT NULL, intent TEXT NOT NULL,
                        root TEXT NOT NULL, fingerprint TEXT NOT NULL, version TEXT NOT NULL,
                        runner TEXT NOT NULL, epoch TEXT NOT NULL, task_id TEXT UNIQUE,
                        request_sha TEXT, checksum TEXT NOT NULL)""")
                    db.execute("PRAGMA user_version=69")
                if db.execute("PRAGMA user_version").fetchone() != (69,):
                    raise ValueError("invalid_model_ledger_do_not_replay")
                yield db
                db.commit()
        except (sqlite3.Error, OSError, RuntimeError) as exc:
            raise ValueError("model_ledger_unavailable_do_not_replay") from exc

    def reserve(self, attempt):
        attempt.verify()
        with self._open(reserve=True) as db:
            row = db.execute("SELECT * FROM attempts WHERE token=?", (attempt.token,)).fetchone()
            if row is not None:
                old = _record(row)
                if not old.matches(attempt):
                    raise ValueError("model_request_conflict_do_not_replay")
                if old.task_id is None:
                    raise ValueError("uncertain_or_rejected_submission_do_not_replay")
                return old
            data = asdict(attempt)
            db.execute("INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (*data.values(), _digest(data)))
        return None

    def bind(self, attempt, key, digest):
        item = replace(attempt, task_id=key, request_sha=digest)
        item.verify()
        with self._open(bind=True) as db:
            if db is None:
                raise ValueError("model_ledger_unavailable_do_not_replay")
            cursor = db.execute("""UPDATE attempts SET task_id=?,request_sha=?,checksum=?
                WHERE token=? AND checksum=? AND task_id IS NULL AND request_sha IS NULL""",
                (key, digest, _digest(asdict(item)), attempt.token, _digest(asdict(attempt))))
            if cursor.rowcount != 1:
                raise ValueError("changed_model_ledger_do_not_replay")
            if _record(db.execute("SELECT * FROM attempts WHERE token=?", (attempt.token,)).fetchone()) != item:
                raise ValueError("changed_model_ledger_do_not_replay")
        return item

    def lookup(self, *, task_id=None, request_id=None):
        if task_id is not None and request_id is not None:
            raise ValueError("choose_task_or_request_id")
        if task_id is not None:
            query = "SELECT * FROM attempts WHERE task_id=?"
            key = _identifier(task_id, r"[a-f0-9]{32}")
        else:
            query = "SELECT * FROM attempts WHERE token=?"
            key = request_token(request_id)
        with self._open() as db:
            return _record(None if db is None else db.execute(query, (key,)).fetchone())

    def recent(self):
        with self._open() as db:
            if db is None:
                return []
            return [_record(row) for row in db.execute("SELECT * FROM attempts ORDER BY rowid DESC LIMIT 20")]

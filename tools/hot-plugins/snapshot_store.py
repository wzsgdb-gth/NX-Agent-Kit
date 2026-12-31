"""Transactional snapshots for separately packaged local components. Only the management process opens a writer."""
from contextlib import contextmanager, closing
import json
from pathlib import Path
import re
import sqlite3
import stat
import sys

SCHEMA = (
    "CREATE TABLE snapshots(digest TEXT PRIMARY KEY, name TEXT, meta TEXT, body BLOB, approved INTEGER)",
    "CREATE TABLE routes(name TEXT PRIMARY KEY, active TEXT, previous TEXT, enabled INTEGER)",
    "CREATE TABLE events(id INTEGER PRIMARY KEY, at_utc TEXT DEFAULT CURRENT_TIMESTAMP,"
    " action TEXT, name TEXT, digest TEXT, meta TEXT)",
    "PRAGMA user_version=4",
)


def _check(value, pattern):
    if type(value) is not str or not re.fullmatch(pattern, value):
        raise ValueError("invalid identifier")


def _event(db, action, name, digest, meta=None):
    db.execute("INSERT INTO events(action,name,digest,meta) VALUES(?,?,?,?)",
               (action, name, digest, json.dumps(meta, ensure_ascii=False) if meta else None))


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate metadata")
    return result


class SnapshotStore:
    def __init__(self, database, codec):
        self.database = database
        self.codec = codec

    def _path(self, store):
        store = Path(store)
        if (not store.is_absolute() or store.drive.startswith(chr(92))
                or ":" in str(store)[len(store.drive):] or not store.is_dir()
                or store.resolve(strict=True) != store):
            raise ValueError("use an existing local directory")
        if sys.platform == "win32":
            import ctypes
            if ctypes.windll.kernel32.GetDriveTypeW(store.anchor) not in (2, 3, 6):
                raise ValueError("local drive required")
        path = store / self.database
        for suffix in ("", "-journal", "-wal", "-shm"):
            f = path.with_name(path.name + suffix)
            # SQLite may unlink its journal between a reader's filesystem checks.
            # Validate each directory entry with one non-following metadata read.
            try:
                info = f.lstat()
            except FileNotFoundError:
                continue
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError("invalid store")
        return path


    @contextmanager
    def _open(self, store, mode="ro"):
        try:
            path = self._path(store)
            if mode == "ro" and not path.exists():
                yield None
                return
            fresh = mode == "rwc" and not path.exists()
            with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True,
                                         timeout=3, isolation_level=None)) as db:
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 262144)
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("BEGIN" if mode == "ro" else "BEGIN IMMEDIATE")
                if fresh:
                    for sql in SCHEMA:
                        db.execute(sql)
                if db.execute("PRAGMA user_version").fetchone() != (4,):
                    raise ValueError("unknown store format")
                yield db
                db.commit()
        except (sqlite3.Error, OSError, TypeError, OverflowError, RuntimeError, UnicodeError) as exc:
            raise ValueError("unavailable snapshot store") from exc


    def _snapshot(self, db, name, digest, *, staged=False):
        _check(name, r"[a-z][a-z0-9-]{0,47}")
        _check(digest, r"[0-9a-f]{64}")
        row = db.execute("SELECT meta,body,approved FROM snapshots WHERE name=? AND digest=?",
                         (name, digest)).fetchone()
        if not row or row[2] not in ((0, 1) if staged else (1,)):
            raise ValueError("snapshot unavailable")
        meta = json.loads(row[0], object_pairs_hook=_unique)
        if self.codec.fingerprint(meta, row[1]) != digest or meta["name"] != name:
            raise ValueError("snapshot mismatch")
        return meta, row[1]


    def _route(self, db, name):
        _check(name, r"[a-z][a-z0-9-]{0,47}")
        row = db.execute("SELECT active,previous,enabled FROM routes WHERE name=?", (name,)).fetchone()
        if not row or row[2] not in (0, 1):
            raise ValueError("unknown route")
        return row


    def discover(self, folder):
        """Validate a local candidate without executing, staging or approving it."""
        meta, _, digest = self.codec.read_candidate(folder)
        return {"meta": meta, "digest": digest, "untrusted": True}

    def stage(self, store, folder, *, if_digest=None):
        meta, body, digest = self.codec.read_candidate(folder)
        if if_digest is not None and digest != if_digest:
            raise ValueError("candidate changed")
        name = meta["name"]
        with self._open(store, "rwc") as db:
            db.execute("INSERT OR IGNORE INTO routes VALUES(?,NULL,NULL,0)", (name,))
            db.execute("INSERT OR IGNORE INTO snapshots VALUES(?,?,?,?,0)",
                       (digest, name, json.dumps(meta, ensure_ascii=False), body))
            self._snapshot(db, name, digest, staged=True)
            _event(db, "stage", name, digest, meta)
        return digest


    def inspect(self, store, name, digest):
        with self._open(store) as db:
            if db is None:
                raise ValueError("empty store")
            meta, body = self._snapshot(db, name, digest, staged=True)
            return {"meta": meta, "digest": digest, "text": body.decode("utf-8-sig"), "untrusted": True}


    def enable(self, store, name, digest, *, if_event=None):
        with self._open(store, "rw") as db:
            active, previous, enabled = self._route(db, name)
            self._revision(db, name, if_event)
            self._snapshot(db, name, digest, staged=True)
            if not enabled and db.execute("SELECT count(*) FROM routes WHERE enabled=1").fetchone()[0] >= 128:
                raise ValueError("catalog limit")
            if active != digest:
                previous = active
            db.execute("UPDATE snapshots SET approved=1 WHERE digest=?", (digest,))
            db.execute("UPDATE routes SET active=?,previous=?,enabled=1 WHERE name=?",
                       (digest, previous, name))
            _event(db, "enable", name, digest)


    @staticmethod
    def _revision(db, name, expected=None):
        # Events survive removal. An old operator request must not affect a
        # restaged component, even if it has the same name and content.
        event, = db.execute("SELECT max(id) FROM events WHERE name=?", (name,)).fetchone()
        if (type(event) is not int or event <= 0 or
                (expected is not None and (type(expected) is not int or expected != event))):
            raise ValueError("plugin revision changed")
        return event

    def inventory(self, store, after=None):
        """Page through installed snapshots, including staged and disabled ones."""
        name, digest = "", ""
        if after is not None:
            _check(after, r"[a-z][a-z0-9-]{0,47}@[0-9a-f]{64}")
            name, digest = after.split("@")
        page = {"items": [], "next": None, "untrusted": True}
        with self._open(store) as db:
            if db is None:
                return page
            rows = db.execute(
                "SELECT name,digest,approved FROM snapshots WHERE (name,digest) > (?,?) "
                "ORDER BY name,digest LIMIT 33", (name, digest))
            current = None
            for index, (name, digest, approved) in enumerate(rows):
                if index == 32:
                    last = page["items"][-1]
                    page["next"] = last["name"] + "@" + last["digest"]
                    break
                if current != name:
                    active, previous, enabled = self._route(db, name)
                    event = self._revision(db, name)
                    current = name
                meta, _ = self._snapshot(db, name, digest, staged=True)
                if digest == active:
                    state = "enabled" if enabled else "disabled"
                elif digest == previous:
                    state = "previous"
                else:
                    state = "retained" if approved else "staged"
                if not approved and state != "staged":
                    raise ValueError("invalid route")
                page["items"].append(dict(name=name, digest=digest, version=meta["version"],
                                          state=state, event=event, license=meta["license"]))
        return page

    def rollback(self, store, name, *, if_event=None):
        with self._open(store, "rw") as db:
            active, previous, enabled = self._route(db, name)
            self._revision(db, name, if_event)
            if not enabled or not previous or previous == active:
                raise ValueError("no prior active version")
            self._snapshot(db, name, previous)
            db.execute("UPDATE routes SET active=?,previous=? WHERE name=?", (previous, active, name))
            _event(db, "rollback", name, previous)


    def disable(self, store, name, *, if_event=None):
        with self._open(store, "rw") as db:
            active, _, _ = self._route(db, name)
            self._revision(db, name, if_event)
            db.execute("UPDATE routes SET enabled=0 WHERE name=?", (name,))
            _event(db, "disable", name, active)


    def remove(self, store, name, *, if_event=None):
        with self._open(store, "rw") as db:
            active, _, enabled = self._route(db, name)
            self._revision(db, name, if_event)
            if enabled:
                raise ValueError("disable before removing")
            db.execute("DELETE FROM routes WHERE name=?", (name,))
            db.execute("DELETE FROM snapshots WHERE name=?", (name,))
            _event(db, "remove", name, active)


    def catalog(self, store):
        with self._open(store) as db:
            if db is None:
                return []
            items = []
            routes = db.execute("SELECT name,active FROM routes WHERE enabled=1 ORDER BY name LIMIT 129")
            for index, (name, active) in enumerate(routes):
                if index == 128:
                    raise ValueError("catalog limit")
                meta, _ = self._snapshot(db, name, active)
                item = dict(name=name, version=meta["version"], digest=active)
                if "tool" in meta:
                    items.extend(dict(item, tool=tool) for tool in self.codec.tools(meta))
                else:
                    items.append(item)
            return items


    def fetch(self, store, name, digest):
        with self._open(store) as db:
            if db is None:
                raise ValueError("empty store")
            active, _, enabled = self._route(db, name)
            if not enabled or active != digest:
                raise ValueError("inactive snapshot")
            return self._snapshot(db, name, digest)


    def history(self, store):
        with self._open(store) as db:
            if db is None:
                return []
            return [dict(id=i, at_utc=t, action=a, name=n, digest=d, meta=json.loads(m) if m else None)
                    for i,t,a,n,d,m in db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 100")]

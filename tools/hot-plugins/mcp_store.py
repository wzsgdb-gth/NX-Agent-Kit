"""Reviewed local mcp snapshots."""
if __package__:
    from . import mcp_format, mcp_worker
    from .snapshot_store import SnapshotStore
else:
    import mcp_format, mcp_worker
    from snapshot_store import SnapshotStore


_registry = SnapshotStore("mcps.sqlite3", mcp_format)
stage = _registry.stage
inspect = _registry.inspect
rollback = _registry.rollback
disable = _registry.disable
remove = _registry.remove
catalog = _registry.catalog
history = _registry.history


def fetch(store, name, digest, tool):
    meta, body = _registry.fetch(store, name, digest)
    if meta["tool"] != tool:
        raise ValueError("tool not approved")
    return body

def enable(store, name, digest):
    # Operator approval covers one candidate. Keep serving the old version until
    # the candidate passes its own handshake. Recheck the digest on commit.
    with _registry._open(store) as db:
        if db is None:
            raise ValueError("empty store")
        meta, body = _registry._snapshot(db, name, digest, staged=True)
    mcp_worker.probe(body, meta["tool"])
    _registry.enable(store, name, digest)

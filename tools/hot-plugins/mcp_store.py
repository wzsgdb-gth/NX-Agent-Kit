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
    return resolve(store, name, digest, tool)[0]


def resolve(store, name, digest, tool):
    meta, body = _registry.fetch(store, name, digest)
    tools = mcp_format.tools(meta)
    if tool not in tools:
        raise ValueError("tool not approved")
    return body, tools


def enable(store, name, digest):
    # Operator approval covers one candidate. Keep serving the old version until
    # the candidate passes its own handshake. Recheck the digest on commit.
    with _registry._open(store) as db:
        if db is None:
            raise ValueError("empty store")
        meta, body = _registry._snapshot(db, name, digest, staged=True)
    mcp_worker.probe(body, meta["tool"], approved=mcp_format.tools(meta))
    _registry.enable(store, name, digest)

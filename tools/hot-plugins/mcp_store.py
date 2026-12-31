"""Reviewed local mcp snapshots."""
if __package__:
    from . import mcp_format, mcp_worker
    from .snapshot_store import SnapshotStore
else:
    import mcp_format, mcp_worker
    from snapshot_store import SnapshotStore


_registry = SnapshotStore("mcps.sqlite3", mcp_format)
discover = _registry.discover
inventory = _registry.inventory
stage = _registry.stage
rollback = _registry.rollback
disable = _registry.disable
remove = _registry.remove
catalog = _registry.catalog
history = _registry.history


def inspect(store, name, digest):
    result = _registry.inspect(store, name, digest)
    if "local_modules" in result["meta"]:
        files = mcp_format.sources(result["text"].encode("utf8"))
        result["sources"] = {key: value.decode("utf8") for key, value in files.items()}
    return result


def fetch(store, name, digest, tool):
    return resolve(store, name, digest, tool)[0]


def resolve(store, name, digest, tool):
    meta, body = _registry.fetch(store, name, digest)
    tools = mcp_format.tools(meta)
    if tool not in tools:
        raise ValueError("tool not approved")
    return body, tools


def enable(store, name, digest, *, if_event=None):
    # Operator approval covers one candidate. Keep serving the old version until
    # the candidate passes its own handshake. Recheck the digest on commit.
    with _registry._open(store) as db:
        if db is None:
            raise ValueError("empty store")
        meta, body = _registry._snapshot(db, name, digest, staged=True)
        event = _registry._revision(db, name, if_event)
    mcp_worker.probe(body, meta["tool"], approved=mcp_format.tools(meta))
    _registry.enable(store, name, digest, if_event=event)

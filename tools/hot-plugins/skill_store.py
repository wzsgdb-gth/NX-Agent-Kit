"""Reviewed local skill snapshots."""
if __package__:
    from . import skill_format
    from .snapshot_store import SnapshotStore
else:
    import skill_format
    from snapshot_store import SnapshotStore


_registry = SnapshotStore("skills.sqlite3", skill_format)
discover = _registry.discover
inventory = _registry.inventory
stage = _registry.stage
inspect = _registry.inspect
enable = _registry.enable
rollback = _registry.rollback
disable = _registry.disable
remove = _registry.remove
catalog = _registry.catalog
history = _registry.history


def fetch(store, name, digest):
    return _registry.fetch(store, name, digest)[1].decode("utf-8-sig")


def dependencies(store, name, digest):
    return _registry.fetch(store, name, digest)[0]["dependencies"]

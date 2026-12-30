"""Compare parsed inventory, release policy and observed tool names offline."""
import re


def _names(catalog):
    if type(catalog) is not dict or not 1 <= len(catalog) <= 4096:
        raise ValueError("invalid release catalog")
    for key, spec in catalog.items():
        if type(key) is not str or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", key):
            raise ValueError("invalid tool name")
        if spec is not None and type(spec) is not dict:
            raise ValueError("invalid parsed tool definition")
    return catalog.keys()


def compare(inventory, allowed, observed):
    """Only observed declarations can qualify an allowed tool for review."""
    known, policy, listed = map(_names, (inventory, allowed, observed))
    outside = sorted(policy - known)
    missing_schemas = sorted(key for key in listed if observed[key] is None)
    match = policy == listed
    return dict(inventory_count=len(known), allowed_count=len(policy), observed_count=len(listed),
                inventory_only=sorted(known - policy), allowed_outside_inventory=outside,
                missing=sorted(policy - listed), unexpected=sorted(listed - policy),
                schemas_missing=missing_schemas, names_match=match,
                ready_for_review=match and not outside and not missing_schemas)

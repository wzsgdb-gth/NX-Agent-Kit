"""Offline registration inventory and V1 parameter-name comparison. No tool calls."""
import asyncio
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
V1_COUNT = 133
# Explicit additions protect against accidental removal or substitution of a V2 tool.
ADDITIONS = {
    "nxak_check_surface": "guide",
    "nxak_operation_info": "guide",
    "nxak_plan_program": "guide",
    "nxak_journal_review": "guide",
    "nx_part_info": "runtime",
    "prepare_test_box": "model",
    "nx_task_status": "files",
    "discard_draft": "sketch",
    "nx_sheet_bodies": "surface",
    "check_dimension_tolerance": "drawings",
    "nx_task_history": "batch",
    "dev_discover_nx": "adapt",
    "nx_live_capabilities": "adapt",
    "nx_list_planes": "direct",
    "nx_background_inspect": "background",
    "nx_background_compare_holes": "background",
    "nx_background_select": "background",
    "nx_background_preview_chamfer": "background",
}


def migration(text):
    result = {}
    for line in text.splitlines():
        if not line.startswith("| `"):
            continue
        columns = [item.strip() for item in line.split("|")[1:-1]]
        if len(columns) != 4 or not re.fullmatch(r"`\w+`", columns[0]):
            raise ValueError("Invalid migration row")
        name = columns[0][1:-1]
        params = [] if columns[2] == "无" else [s.strip() for s in columns[2].split(",")]
        role = columns[3].partition(" · ")[0]
        if (name in result or len(set(params)) != len(params)
                or not all(p.isidentifier() for p in [name, role, *params])):
            raise ValueError("Duplicate or invalid migration entry")
        result[name] = (role, set(params))
    return result


async def audit(roles, factory, readme, matrix):
    errors = []
    old = migration(matrix)
    if len(old) != V1_COUNT or old.keys() & ADDITIONS.keys():
        errors.append("invalid_v1_inventory")
    documented = re.findall(
        r"^\| (\w+)(?: --root 安装目录)? \| (\d+) \|", readme, re.MULTILINE
    )
    counts = {role: int(n) for role, n in documented}
    if len(counts) != len(documented) or len(set(roles)) != len(roles):
        errors.append("duplicate_role")
    for role in sorted(counts.keys() ^ set(roles)):
        errors.append("role_mismatch:" + role)

    inventory = {}
    registered = {}
    for role in sorted(set(roles)):
        try:
            tools = await factory(role, HERE, HERE / "unused.sqlite").list_tools()
        except Exception as exc:
            errors.append(f"registration_failed:{role}:{type(exc).__name__}")
            continue
        if not tools or len(tools) != counts.get(role):
            errors.append("role_count_mismatch:" + role)
        inventory[role] = {}
        for tool in tools:
            name = tool.name
            if name in registered:
                errors.append("duplicate_tool:" + name)
                continue
            registered[name] = role
            schema = tool.inputSchema
            if (schema.get("type") != "object" or not isinstance(schema.get("properties"), dict)
                    or not isinstance(schema.get("required", []), list)
                    or not set(schema.get("required", [])) <= schema["properties"].keys()):
                errors.append("invalid_schema:" + name)
                continue
            inventory[role][name] = schema

    expected = {k: v[0] for k, v in old.items()} | ADDITIONS
    for name in sorted(expected.keys() | registered.keys()):
        if expected.get(name) != registered.get(name):
            errors.append("tool_mismatch:" + name)

    changes = {}
    for name in sorted(old.keys() & registered.keys()):
        schema = inventory[registered[name]].get(name)
        if schema is None:
            continue
        fields = schema["properties"].keys()
        previous = old[name][1]
        if fields != previous:
            changes[name] = {
                "added": sorted(fields - previous),
                "removed": sorted(previous - fields),
                "added_required": sorted(set(schema.get("required", [])) - previous),
            }

    return {
        "schema_version": 1,
        "ok": not errors,
        "errors": errors,
        "behavior_verified": False,
        "role_count": len(inventory),
        "tool_count": len(registered),
        "v1_count": len(old),
        "matched_count": len(old.keys() & registered.keys()),
        "parameter_change_count": len(changes),
        "parameter_changes": changes,
        "v2_only": sorted(registered.keys() - old.keys()),
        "roles": inventory,
    }


def main():
    if sys.flags.isolated:
        sys.path.insert(0, str(HERE))
    try:
        import serve

        result = asyncio.run(audit(
            serve.ROLES, serve.create,
            (HERE / "README.md").read_text(encoding="utf-8-sig"),
            (HERE / "MIGRATION.md").read_text(encoding="utf-8-sig"),
        ))
        payload = json.dumps(result, allow_nan=False, sort_keys=True)
    except Exception as exc:
        result = {"schema_version": 1, "ok": False, "behavior_verified": False,
                  "errors": ["audit_failed:" + type(exc).__name__]}
        payload = json.dumps(result)
    print(payload)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

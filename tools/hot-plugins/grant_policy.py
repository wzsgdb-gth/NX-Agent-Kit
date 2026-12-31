"""Session grants for reviewed plugin snapshots. No store or SDK access."""
import re


SKILL = r"[a-z][a-z0-9-]{0,47}"
TOOL = SKILL + r"/[a-z][a-z0-9_]{0,63}"
DIGEST = re.compile(r"[0-9a-f]{64}")


def parse(values, pattern):
    if isinstance(values, (str, bytes)):
        raise ValueError("expected a sequence of grants")
    policy = {}
    for value in values:
        if type(value) is not str:
            raise ValueError("invalid grant")
        key, sep, digest = value.partition("@")
        if not re.fullmatch(pattern, key) or (sep and not DIGEST.fullmatch(digest)):
            raise ValueError("invalid grant or digest")
        if key in policy:
            raise ValueError("duplicate grant")
        policy[key] = digest if sep else None
    return policy


def permits(policy, key, digest):
    return (key in policy and type(digest) is str and bool(DIGEST.fullmatch(digest))
            and (policy[key] is None or policy[key] == digest))


def pins(skills, grants, skill_rows, tool_rows):
    """Generate argv only for explicitly selected, currently enabled revisions."""
    args = []
    for option, pattern, values, rows in (
        ("--skill", SKILL, skills, skill_rows), ("--allow", TOOL, grants, tool_rows)
    ):
        selection = parse(values, pattern)
        if not selection:
            continue
        active = {}
        for row in rows():
            key = row["name"] if option == "--skill" else row["name"] + "/" + row["tool"]
            if key in active:
                raise ValueError("ambiguous catalog")
            active[key] = row["digest"]
        for key in selection:
            digest = active.get(key)
            if not permits(selection, key, digest):
                raise ValueError("selected revision unavailable")
            args.append(f"{option}={key}@{digest}")
    if not args:
        raise ValueError("select at least one plugin")
    return args


def missing_tools(required, policy, rows):
    """Only active, explicitly granted tools can satisfy a Skill dependency."""
    if not required:
        return []
    available = set()
    for row in rows():
        key = row["name"] + "/" + row["tool"]
        if permits(policy, key, row["digest"]):
            available.add(key)
    return sorted(set(required) - available)

"""WorkBuddy part-level string attributes via V2's reviewed engineering jobs."""
import re

from pydantic import StrictStr

import serve
import task_journal as tasks


SET = "nx_set_attribute"
NAMES = frozenset((SET,))


def validate_inputs(name, args):
    """Enforce the native limits without trimming a title or transforming its value."""
    if name != SET or type(args) is not dict or set(args) != {"name", "value"}:
        raise ValueError("expected exactly name and value")
    title, value = args["name"], args["value"]
    if type(title) is not str or not re.fullmatch(r"[A-Za-z0-9_\-\u4e00-\u9fff]{1,40}", title):
        raise ValueError("use 1..40 ASCII letters, digits, underscores, hyphens or CJK U+4E00..U+9FFF")
    if type(value) is not str or not 1 <= len(value) <= 80 or not value.isprintable():
        raise ValueError("use 1..80 printable characters; clearing an attribute is unsupported")


def register(service, root, resolve_work):
    native = serve.create("assembly", root, None)
    stage = native._tool_manager.get_tool(SET).fn

    @service.tool()
    def nx_set_attribute(name: StrictStr, value: StrictStr) -> dict[str, object]:
        """Call nx_list_attributes first. Stage one string attribute on the displayed metric part
        for manual review, even without bodies. Use 1..40 ASCII alphanumerics, _, - or CJK
        for the name and 1..80 printable characters for the value. No clearing or automatic save.
        """
        validate_inputs(SET, {"name": name, "value": value})
        with resolve_work() as snapshot:
            if (not native.expected or tasks.bound_installation.get() != native.expected
                    or not tasks.bound_work.get()):
                raise ValueError("expected the confirmed work part and installation")
            if not isinstance(snapshot, str) or not re.fullmatch("[a-f0-9]{64}", snapshot):
                raise ValueError("refresh nx_list_attributes for this work part")
            return stage(name=name, value=value, snapshot=snapshot)

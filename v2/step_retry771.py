"""NX drawing step transaction, independent of the outer whole-part undo mark."""
from math import isfinite


class RollbackUncertain(RuntimeError):
    def __init__(self, index):
        super().__init__("step %d rollback could not be verified" % index)
        self.step_index = index


def _body(part, blank):
    bodies = list(part.Bodies)
    if blank and not bodies:
        return None
    if blank or len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("expected blank part" if blank else "expected a single solid")
    return bodies[0]


def _tags(items):
    return tuple(sorted(obj.Tag for obj in items))


def _snapshot(part, body, measure):
    # Curves may already exist when a profile builder fails before creating
    # a feature. Capture values only, never use pre-undo NX proxies to retry.
    tags = (_tags(part.Features), _tags(part.Curves), _tags(part.Expressions))
    if body is None:
        return tags, None, 0
    data = measure(body)
    shape = (body.Tag, tuple(data["bounds_mm"]), data["area_mm2"],
             data["face_count"], data["edge_count"])
    return tags, shape, data["volume_mm3"]


def run(nx, session, part, index, steps, apply, repair, measure, guard, events):
    """Execute a reviewed step, allowing one diagnosed retry and three per plan.

    apply(candidate, current, set_phase) is the caller's NX feature builder.
    repair(steps, index, error, phase) is the trusted local diagnosis function.
    Any exception escapes to the caller's whole-plan rollback, never a skip.
    """
    if type(index) is not int or not 1 <= index <= len(steps):
        raise IndexError("invalid step index")
    step = steps[index - 1]
    tag = part.Tag

    def check():
        guard()
        if session.Parts.Work.Tag != tag or session.Parts.Display.Tag != tag:
            raise RuntimeError("part changed")

    def set_phase(name):
        nonlocal phase
        if name != "boolean" or phase != "create":
            raise ValueError("unexpected operation phase")
        check()
        phase = name

    check()
    before = _snapshot(part, _body(part, index == 1), measure)
    candidate = step
    event = None
    for attempt in range(2):
        check()
        current = _body(part, index == 1)
        mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK step %d" % index)
        phase = "create"
        try:
            apply(candidate, current, set_phase)
            phase = "verify"
            check()
            result = _body(part, False)
            volume = measure(result)["volume_mm3"]
            if not isfinite(volume) or volume <= 0 or (
                    volume <= before[2] if step[1] == "add" else volume >= before[2]):
                raise ValueError("unexpected step volume change")
        except Exception as exc:
            if not attempt:
                event = dict(index=index, phase=phase, error=type(exc).__name__,
                             reason="unclassified", strategy="none", outcome="no_retry")
                events.append(event)
            else:
                event.update(outcome="retry_failed", retry_error=type(exc).__name__, retry_phase=phase)
            try:
                check()
                session.UndoToMark(mark, None)
                check()
                if _snapshot(part, _body(part, index == 1), measure) != before:
                    raise RuntimeError("undo did not restore the step snapshot")
                session.DeleteUndoMark(mark, None)
            except Exception as undo_error:
                event["outcome"] = "rollback_uncertain"
                raise RollbackUncertain(index) from undo_error
            if attempt or phase == "verify" or isinstance(exc, (TimeoutError, MemoryError)):
                raise
            diagnosis = repair(steps, index, exc, phase)
            event.update(reason=diagnosis["reason"], strategy=diagnosis["strategy"])
            candidate = diagnosis["candidate"]
            if candidate is None or candidate == step:
                raise
            if len(events) > 3:
                event["outcome"] = "budget_exhausted"
                raise
        else:
            check()
            session.DeleteUndoMark(mark, None)
            if attempt:
                event["outcome"] = "recovered"
            return result

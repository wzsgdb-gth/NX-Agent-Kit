"""Play manually in an idle NX test session. Bounded, foreground, read only."""

from pathlib import Path


def inspect_session(session, method):
    if method not in ("nx_status", "nx_part_info"):
        raise ValueError("unknown read operation")
    part = session.Parts.Work
    out = {"connected": True, "work_part": part is not None}
    if method == "nx_part_info" and part is not None:
        out["body_count"] = sum(1 for _ in part.Bodies)
        out["feature_count"] = sum(1 for _ in part.Features)
    return out


def main():
    import importlib.util

    import NXOpen

    file = Path(__file__).resolve().with_name("channel.py")
    spec = importlib.util.spec_from_file_location("nxak2_channel", str(file))
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    session = NXOpen.Session.GetSession()
    bridge.host(
        bridge.state_path("default"),
        lambda method: inspect_session(session, method),
        seconds=30,
    )


if __name__ == "__main__":
    main()

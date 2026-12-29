"""Optional foreground NX preview with one scoped rollback request window."""

import importlib.util
import threading
from pathlib import Path


def sibling(name):
    path = Path(__file__).resolve().with_name(name + ".py")
    spec = importlib.util.spec_from_file_location("nxak2_preview_" + name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def review(bridge, key, confirm, seconds=20):
    requested = threading.Event()

    def dispatch(method):
        if method != "undo:" + key:
            raise ValueError("not this preview")
        requested.set()
        return {"task_id": key, "state": "requested", "requires_nx_confirmation": True}

    bridge.host(
        bridge.state_path("preview"),
        dispatch,
        seconds=seconds,
        stop=requested,
        installation_id=sibling("engineering").installation_id(),
    )
    return requested.is_set() and confirm(key)


def main():
    import NXOpen

    def confirm(key):
        return (
            NXOpen.UI.GetUI().NXMessageBox.Show(
                "NXAK preview",
                NXOpen.NXMessageBox.DialogType.Question,
                "Undo only this preview task?\n" + key + "\nNo keeps the result.",
            )
            == 1
        )

    bridge = sibling("channel")
    sibling("task_journal").main(lambda key: review(bridge, key, confirm))


if __name__ == "__main__":
    main()

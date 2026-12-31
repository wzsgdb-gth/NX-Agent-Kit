import sys
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import gui
import scripts


class Optional(TestCase):
    def setUp(self):
        self.menu = {}
        server = NS(tool=lambda: lambda fn: self.menu.setdefault(fn.__name__, fn))
        gui.register(server, None)
        self.rows = [(11, 88, 1.0, False), (12, 88, 1.0, True)]
        self.ui = Mock()
        self.ui.GetForegroundWindow.return_value = 12
        self.ui.GetWindowText.return_value = "打开"
        self.ui.GetWindow.return_value = 11
        self.ui.GetClassName.return_value = "Button"
        self.ui.GetParent.return_value = 12
        self.ui.GetDlgItem.side_effect = lambda _, key: 20 + key
        self.ui.IsWindowEnabled.side_effect = lambda h: h != 11
        self.proc = Mock()
        self.proc.GetWindowThreadProcessId.return_value = (9, 88)
        self.expected = (12, 88, 1.0, 11, 21, 22)

    def test_restricted_calls(self):
        self.assertEqual(
            scripts.parse("sphere(d=1,center=[0,-2,3])")[0]["params"]["center"],
            [0, -2, 3],
        )
        for bad in [
            "",
            "import math",
            "print(1)",
            "sphere(d=abs(1))",
            "a=1",
            "box(**{})",
            "box(l=1+1)",
            "sphere(d=2,d=3)",
            "sphere(d=1)\n" * 13,
            "x" * 4100,
        ]:
            with self.subTest(bad=bad), self.assertRaises((TypeError, ValueError)):
                scripts.parse(bad)

    def test_window_identity(self):
        self.assertEqual(gui.target(self.rows, self.ui, self.proc), self.expected)
        self.assertIsNone(gui.target(self.rows + self.rows, self.ui, self.proc))
        self.assertIsNone(gui.target(self.rows[1:], self.ui, self.proc))
        self.ui.GetWindowText.return_value = "Save As"
        self.assertIsNone(gui.target(self.rows, self.ui, self.proc))
        self.ui.GetWindowText.return_value = "Open"
        self.proc.GetWindowThreadProcessId.return_value = (9, 89)
        self.assertIsNone(gui.target(self.rows, self.ui, self.proc))

    def test_changed_after_confirm(self):
        with (
            patch.object(
                gui, "scan", side_effect=[(self.rows, self.expected), ([], None)]
            ),
            patch.object(gui, "confirm", return_value=True),
            self.assertRaises(ValueError),
        ):
            gui.cancel(None, self.expected)

    def test_decline(self):
        with (
            patch.object(gui, "scan", return_value=(self.rows, self.expected)),
            patch.object(gui, "confirm", return_value=False),
        ):
            self.assertEqual(gui.cancel(None, self.expected)["state"], "declined")

    def test_once(self):
        with (
            patch.object(gui, "scan", return_value=(self.rows, self.expected)),
            patch.object(gui, "confirm", return_value=True),
            patch.dict(sys.modules, {"win32gui": self.ui}),
        ):
            token = self.menu["nx_gui_observe"]()["dialog_token"]
            action = self.menu["nx_gui_cancel_open_dialog"]
            self.ui.SendMessageTimeout.side_effect = OSError("timeout")
            self.assertEqual(action(token)["state"], "unknown")
            with self.assertRaises(ValueError):
                action(token)
            self.ui.SendMessageTimeout.assert_called_once_with(12, 273, 2, 22, 2, 1500)

    def test_expired(self):
        with (
            patch.object(gui, "scan", return_value=(self.rows, self.expected)),
            patch.object(gui.time, "monotonic", side_effect=[1.0, 32.0]),
        ):
            token = self.menu["nx_gui_observe"]()["dialog_token"]
            with self.assertRaises(ValueError):
                self.menu["nx_gui_cancel_open_dialog"](token)

    def test_missing_root(self):
        for name in ("nx_gui_observe", "nx_gui_observe_pywinauto"):
            with self.assertRaises(ValueError):
                self.menu[name]()

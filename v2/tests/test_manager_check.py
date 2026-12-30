"""K checks with synthetic selections and service results. Never create Tk or run servers."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import manager_check as check


class ManagerCheck(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base / "NX"
        self.root.mkdir()
        (self.root / "NXBIN").mkdir()
        (self.root / "NXBIN" / "ugraf.exe").touch()
        self.output = self.base / "result.local.json"
        self.old = self.base / "old.local.json"
        self.old.write_bytes(b"original")
        self.enterContext(patch.object(check, "HERE", self.root))
        self.hidden = self.enterContext(patch.object(check, "_hidden"))
        self.rows = check.manager.run("sample").rows

    def test_all_four_volumes(self):
        values = check._preview(self.rows)
        self.assertEqual(list(values), ["plate", "extrude", "revolve", "arc_extrude"])
        for index in range(5):
            bad = self.rows.copy()
            bad[index] = ("wrong", bad[index][1])
            with self.assertRaises(ValueError):
                check._preview(bad)

    def test_service_evidence(self):
        config = {"mcpServers": {"nxak2_adapt": {}, "nxak2_runtime": {}}}
        rows = [("adapt", "2 个工具"), ("runtime", "3 个工具")]
        self.assertEqual(check._services(rows, config), {"adapt": 2, "runtime": 3})
        for bad in (rows[:1], rows * 2, [rows[0], ("runtime", "握手失败")]):
            with self.assertRaises(ValueError):
                check._services(bad, config)

    def test_existing_output_rejected(self):
        with self.assertRaisesRegex(ValueError, "^manager_check_failed$"):
            check.check(self.root, self.old)
        self.hidden.assert_not_called()
        self.assertEqual(self.old.read_bytes(), b"original")

    def test_existing_change_detected(self):
        self.hidden.side_effect = lambda *_: self.old.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "^manager_check_failed$"):
            check.check(self.root, self.output)

    def test_selection_branches(self):
        config = {"mcpServers": {"nxak2_adapt": {}, "nxak2_runtime": {}}}
        self.output.write_text(json.dumps(config))
        rows = [("adapt", "2 个工具"), ("runtime", "3 个工具")]
        for selection, values in [("scanned", [str(self.root)]), ("explicit", [])]:
            app = Mock()
            app.roots = {"values": values} if not values else Mock()
            if values:
                app.roots = Mock(__getitem__=Mock(return_value=values))
            app.root.get.return_value = str(self.root)
            app.note.get.return_value = "未绑定安装"
            diagnosis = [("安装标识", check.manager.adapt.identifier(self.root)), ("MCP SDK", "test")]
            actions = [[], diagnosis, rows, rows + [("本机文件", str(self.output))], self.rows]
            with (
                patch.object(check, "_action", side_effect=actions) as action,
                patch.object(check.manager.adapt, "config", return_value=config),
                patch.object(check.manager.doctor, "audit", return_value={"status": "match"}),
            ):
                result = check._exercise(app, self.root, self.output)
            self.assertEqual(result["selection"], selection)
            self.assertNotIn(str(self.base), str(result))
            self.assertEqual(action.call_args_list[1].kwargs["explicit"], selection == "explicit")
            if values:
                app.roots.current.assert_called_once_with(0)
            else:
                app.root.set.assert_called_once_with(str(self.root))
                app.clear.assert_called_once_with()

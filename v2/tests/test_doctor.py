import asyncio
import contextlib
import io
import json
import os
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, Mock, patch

import adapt
import box_journal
import channel
import doctor
import task_journal as tj
from serve import create


class Doctor(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        home = patch.object(Path, "home", return_value=self.home)
        home.start()
        self.addCleanup(home.stop)
        self.root = self.home / "中文 NX" / "NX1872"
        exe = self.root / "NXBIN" / "ugraf.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.expected = adapt.config(self.root)
        self.old = self.home / "old.json"
        self.new = self.home / "new.json"
        self.ident = adapt.identifier(self.root)

    def cli(self, *args, failed=False):
        buf = io.StringIO()
        with (
            patch("sys.argv", ["adapt.py", "--root", str(self.root), *map(str, args)]),
            contextlib.redirect_stdout(buf),
        ):
            if failed:
                with self.assertRaises(SystemExit) as err:
                    adapt.main()
                self.assertEqual(err.exception.code, 2)
            else:
                adapt.main()
        self.assertNotIn(str(self.home), buf.getvalue())
        return json.loads(buf.getvalue())

    def test_ambiguous_and_missing_sdk(self):
        with (
            patch.object(adapt, "version", side_effect=adapt.PackageNotFoundError),
            patch.object(adapt, "discover", return_value=[self.root, self.root]),
        ):
            data = adapt.report()
        self.assertEqual(
            [item["code"] for item in data["plan"]["findings"]][:2],
            ["missing_mcp", "ambiguous_installation"],
        )

    def test_probe_diagnostics(self):
        caps = {
            "installation_id": self.ident,
            "members_present": {"Features.CreateMoveFaceBuilder": False},
            "work_part": True,
        }
        with patch.object(adapt, "query", return_value={"result": caps}):
            data = adapt.report(self.root, True)
            role = data["plan"]["roles"]["direct"]
            self.assertEqual(role["missing"], ["Features.CreateMoveFaceBuilder"])
            self.assertEqual(role["unknown"], ["Features.CreateDatumPlaneBuilder"])
            self.assertFalse(role["candidate"])
            caps["work_part"] = False
            caps["members_present"]["Features.CreateBlockFeatureBuilder"] = True
            data = adapt.report(self.root, True)
            self.assertNotIn("candidate_roles", data)
            self.assertEqual(data["plan"]["findings"][-1]["code"], "no_work_part")
            caps["installation_id"] = "other"
            result = self.cli("--live", "--write", self.new, failed=True)
            self.assertEqual(
                result["plan"]["findings"][-1]["code"], "installation_mismatch"
            )
            self.assertFalse(self.new.exists())

    def test_redaction(self):
        self.old.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "nxak2_runtime": {
                            "command": "PRIVATE",
                            "env": {"TOKEN": "PRIVATE"},
                        },
                        "nxak2_old": {},
                        "PRIVATE": {},
                    }
                }
            )
        )
        result = self.cli("--check", self.old, failed=True)
        self.assertNotIn("PRIVATE", str(result))
        self.assertEqual(result["audit"]["missing"], ["nxak2_adapt"])
        self.assertEqual(result["audit"]["extra_nxak2"], 1)
        self.assertEqual(result["audit"]["unexamined_other_servers"], 1)
        self.assertEqual(
            result["audit"]["changed"]["nxak2_runtime"],
            ["command", "args", "extra_fields"],
        )

    def test_duplicates(self):
        for raw in (
            '{"mcpServers":{},"mcpServers":{}}',
            "[]",
            "not JSON",
            '{"mcpServers":null}',
        ):
            self.old.write_text(raw)
            self.assertEqual(
                doctor.audit(self.old, self.expected)["status"], "unreadable_or_invalid"
            )

    def test_failed_verification(self):
        self.old.write_text("invalid")
        with patch.object(doctor, "verify", new=AsyncMock(return_value={"ok": False})):
            self.cli("--check", self.old, "--write", self.new, failed=True)
        self.assertFalse(self.new.exists())
        self.assertEqual(self.old.read_text(), "invalid")

    def test_live_stdio_repair(self):
        marker = self.home / "unexpected"
        stale = {
            "command": sys.executable,
            "args": ["-c", f"open({str(marker)!r},'w').close()"],
        }
        self.old.write_text(json.dumps({"mcpServers": {"nxak2_runtime": stale}}))
        original = self.old.read_bytes()
        data = self.cli("--check", self.old, "--write", self.new)
        self.assertEqual(data["audit"]["status"], "drift")
        self.assertEqual(data["output_check"], "match")
        self.assertEqual(data["verification"]["services"]["runtime"]["tools"], 2)
        self.assertFalse(data["verification"]["nx_actions_executed"])
        self.assertFalse(marker.exists())
        self.assertEqual(original, self.old.read_bytes())
        self.assertEqual(json.loads(self.new.read_text(encoding="utf8")), self.expected)
        self.assertEqual(self.cli("--check", self.new)["audit"]["status"], "match")

    def test_profile_binding(self):
        self.assertEqual(
            self.expected["mcpServers"]["nxak2_runtime"]["args"][-2:],
            ["--root", str(self.root)],
        )
        server = create("files", self.root, None)
        asyncio.run(server.call_tool("nx_create_part", {"path": "plate.prt"}))
        self.assertIsNone(tj.bound_installation.get())
        task = json.loads(tj.ticket().read_bytes())
        self.assertEqual(task["installation_id"], self.ident)
        nx, session, approve = Mock(), Mock(), Mock(return_value=True)
        with (
            patch.dict(os.environ, {"UGII_BASE_DIR": str(self.home)}),
            self.assertRaises(ValueError),
        ):
            tj.run(nx, session, approve)
        self.assertTrue(tj.ticket().exists())
        approve.assert_not_called()
        with patch.dict(os.environ, {"UGII_BASE_DIR": str(self.root)}):
            self.assertTrue(tj.run(nx, session, approve))
        session.Parts.NewDisplay.assert_called_once()

    def test_box_wrong_installation(self):
        server = create("model", self.root, None)
        asyncio.run(
            server.call_tool("prepare_test_box", {"length": 1, "width": 2, "height": 3})
        )
        nx, session, approve = Mock(), Mock(), Mock()
        session.Parts.Work.PartUnits = nx.BasePart.Units.Millimeters
        session.Parts.Work.Bodies = []
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            box_journal.apply_box(nx, session, box_journal.pending(), approve)
        approve.assert_not_called()
        self.assertTrue(box_journal.pending().exists())

    def test_restarted_listener_rejects_previous_release(self):
        path = channel.state_path("default")
        path.parent.mkdir(exist_ok=True)
        record = dict(port=12345, secret="aa" * 32, installation_id=self.ident)
        path.write_text(json.dumps(record))
        first = channel.pin(path, self.ident)
        record["secret"] = "bb" * 32
        path.write_text(json.dumps(record))
        self.assertNotEqual(first, channel.pin(path, self.ident))
        with patch("channel.socket.create_connection") as connect:
            with self.assertRaisesRegex(ValueError, "listener changed"):
                channel.query(path, "nx_release", self.ident, pinned=first)
            connect.assert_not_called()

    def test_channel_binding(self):
        path = channel.state_path("default")
        stop = threading.Event()
        dispatch = Mock(return_value={"connected": True})
        worker = threading.Thread(
            target=channel.host, args=(path, dispatch, 4, stop, self.ident), daemon=True
        )
        worker.start()
        try:
            for _ in range(100):
                if path.exists() and path.stat().st_size:
                    break
                time.sleep(0.01)
            with self.assertRaises(ValueError):
                channel.query(path, "nx_part_info", "other")
            original = channel.pin(path, self.ident)
            with self.assertRaises(ValueError):
                channel.pin(path, "other")
            with self.assertRaises(ValueError):
                channel.pin(path, None)
            with self.assertRaisesRegex(ValueError, "listener changed"):
                channel.query(path, "nx_release", self.ident, pinned="stale")
            dispatch.assert_not_called()
            reply = channel.query(path, "nx_part_info", self.ident, pinned=original)
            self.assertTrue(reply["result"]["connected"])
            dispatch.assert_called_once_with("nx_part_info")
        finally:
            stop.set()
            worker.join(2)

    def test_changed_between_scan_and_configuration(self):
        info = adapt.report(self.root)
        other = self.home / "NX2206"
        (other / "NXBIN").mkdir(parents=True)
        (other / "NXBIN/ugraf.exe").touch()
        with self.assertRaises(ValueError):
            adapt.config(other, probe=info)

    def test_wrong_after_approval(self):
        server = create("files", self.root, None)
        asyncio.run(server.call_tool("nx_create_part", {"path": "plate.prt"}))

        def approve(_):
            os.environ["UGII_BASE_DIR"] = str(self.home)
            return True

        session = Mock()
        with (
            patch.dict(os.environ, {"UGII_BASE_DIR": str(self.root)}),
            self.assertRaises(ValueError),
        ):
            tj.run(Mock(), session, approve)
        session.Parts.NewDisplay.assert_not_called()

    def test_verify_unknown_command_rejected(self):
        self.expected["mcpServers"]["nxak2_runtime"]["command"] = "foreign"
        with self.assertRaises(ValueError):
            asyncio.run(
                doctor.handshake(
                    self.expected["mcpServers"]["nxak2_runtime"], "runtime"
                )
            )

    def test_offline_role_diagnostics(self):
        result = adapt.report(self.root)
        self.assertEqual(result["plan"]["roles"], {})
        self.assertFalse(result["plan"]["automatic_write_retry"])
        self.assertEqual(result["verified_actions"], [])

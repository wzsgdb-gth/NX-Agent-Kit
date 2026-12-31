"""Acceptance B with real stdio roles and a temporary, simulated Journal."""
import asyncio
import os
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import AsyncMock, patch

import acceptance
import channel
import engineering
import probe
from nxak2_journal import inspect_session


class Probe(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.home / "NX"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/ugraf.exe").touch()
        self.enterContext(
            patch.dict(
                os.environ,
                HOME=str(self.home),
                USERPROFILE=str(self.home),
                UGII_BASE_DIR=str(self.root),
            )
        )
        self.path = channel.state_path("default")
        self.assertTrue(self.path.is_relative_to(self.home))
        self.expected = engineering.installation_id(self.root)

    def test_two_real_stdio_roles_and_replay(self):
        captured = []
        part = NS(Tag=123, Bodies=[1], Features=[1, 2])
        session = NS(Parts=NS(Work=part))

        def dispatch(name):
            captured.append(name)
            if name == "nx_live_capabilities":
                return engineering.capabilities(session)
            return inspect_session(session, name)

        for work in (part, None):
            session.Parts.Work = work
            worker = threading.Thread(
                target=channel.host,
                args=(self.path, dispatch, 8),
                kwargs={"installation_id": self.expected},
            )

            def start(*args, **kwargs):
                if kwargs.get("flush"):
                    worker.start()

            with patch.object(probe, "print", start, create=True):
                report = asyncio.run(
                    acceptance.assess(self.root, "ignored", False, live_only=True)
                )
            self.assertNotIn("api", report)
            result = report["runtime"]
            self.assertEqual(result["status"], "review" if work else "no_work_part")
            worker.join(2)
            self.assertFalse(worker.is_alive())
            self.assertFalse(self.path.exists())
            self.assertTrue(result["session_file_removed"])
            self.assertTrue(result["session_matches_selection"])
            self.assertGreater(result["members_checked"], 0)
            if work:
                self.assertEqual((result["body_count"], result["feature_count"]), (1, 2))
        self.assertEqual(captured, ["nx_status", "nx_live_capabilities", "nx_part_info"] * 2)

    def test_stale_file_is_not_deleted(self):
        self.path.parent.mkdir()
        self.path.touch()
        with self.assertRaises(TimeoutError):
            asyncio.run(probe._ended(self.path, timeout=0))
        self.assertTrue(self.path.exists())

    def test_mismatched_capability_or_replaced_journal(self):
        def client(names, callback):
            return NS(
                list_tools=AsyncMock(return_value=NS(tools=[NS(name=n) for n in names])),
                call_tool=AsyncMock(side_effect=callback),
            )

        def reply(**data):
            return NS(isError=False, structuredContent=data)

        def begin(*args, **kwargs):
            self.path.write_bytes(b"first")

        self.path.parent.mkdir()
        for change in ("installation", "work", "missing", "replaced"):
            def capabilities(name, args):
                if change == "replaced":
                    self.path.write_bytes(b"another session")
                return reply(
                    session_matches_selection=True,
                    live=dict(
                        installation_id="other" if change == "installation" else self.expected,
                        work_part=change != "work",
                        members_present={} if change == "missing" else {"a": True},
                        execution_verified=False,
                    ),
                )

            adapter = client(["dev_discover_nx", "nx_live_capabilities"], capabilities)
            runtime = client(
                ["nx_status", "nx_part_info"],
                lambda *_: reply(connected=True, work_part=True),
            )
            with patch.object(probe, "print", begin, create=True), self.assertRaises(RuntimeError):
                asyncio.run(
                    probe.check(
                        runtime, self.path, wait=1,
                        adapt_client=adapter, expected=self.expected,
                    )
                )
            runtime.call_tool.assert_awaited_once_with("nx_status", {})
            self.path.unlink()

import asyncio
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from p9.client import Writer, create, plan

BOX = {"shape": "box", "l": 40, "w": 30, "h": 20}


class WriterTests(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.profile = "res" + "a" * 24
        self.folder = self.home / ".nxak-v2" / ("p9-" + self.profile)
        self.folder.mkdir(parents=True)
        self.w = Writer(self.home, self.profile)
        self.status = dict(connected=True, work_part=True, session_pid=101, seq=0,
                           work_part_tag="99", writer="p9-v2", locked=False,
                           remaining=150, bodies=0, undo=False)
        self.ask = self.enterContext(patch.object(self.w.live, "ask", return_value={"result": self.status}))
        self.key = "d" * 32

    def test_menu(self):
        tools = asyncio.run(create(self.w).list_tools())
        self.assertEqual({t.name for t in tools}, {"p9_status", "p9_submit", "p9_receipt", "p9_release", "p9_stop", "p9_recover"})

    def test_offline_recovery(self):
        (self.folder/"0.reserved").write_text(self.key)
        index = self.folder/(self.key+".index")
        index.write_text("0")
        self.assertEqual(self.w.recover(0)["state"], "unconfirmed")
        self.assertFalse(list(self.folder.glob("*.stop")))
        (self.folder/"0.json").write_text(json.dumps(dict(
            id=self.key, seq=0, outcome=dict(state="rollback_uncertain"))))
        self.assertEqual(self.w.recover(0)["state"], "rollback_uncertain")
        index.write_text("1")
        for seq in (0, True, -1, 256, "../x"):
            with self.assertRaises(ValueError):
                self.w.recover(seq)
        self.ask.assert_not_called()

    def test_bounds(self):
        self.assertEqual(plan("preview", [BOX]), ["box 40.000 30.000 20.000"])
        for value in (True, "1", None, 0, .9, 100.1, 1.0001, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                plan("keep", [dict(BOX, l=value)])
        for steps in ([], [BOX]*13, [{"shape":"script"}], [dict(BOX, path="x")], [{"shape":"shaft","d":3}]):
            with self.assertRaises(ValueError):
                plan("keep", steps)
        self.assertEqual(plan("undo", []), [])
        with self.assertRaises(ValueError):
            plan("undo", [BOX])

    def test_no_wrong_session_or_sequence(self):
        for prop, value in (("seq", 1), ("locked", True), ("remaining", 0), ("bodies", 32),
                            ("work_part", False), ("writer", None), ("writer", "p9-v1")):
            with patch.dict(self.status, {prop:value}), self.assertRaises(ValueError):
                self.w.submit(self.key, 0, "keep", [BOX])
        with self.assertRaises(ValueError):
            self.w.submit(self.key, 0, "undo", [])
        self.assertFalse(list(self.folder.iterdir()))

    def test_receipt_after_disconnect(self):
        (self.folder / (self.key+".index")).write_text("0")
        self.assertEqual(self.w.receipt(self.key, True)["state"], "unconfirmed")
        self.assertTrue((self.folder / (self.key+".stop")).exists())
        f = self.folder / "0.json"
        f.write_text(json.dumps(dict(id=self.key, seq=0, outcome=dict(state="completed"))))
        self.assertEqual(self.w.receipt(self.key)["state"], "completed")
        f.write_text(json.dumps(dict(id="e"*32, seq=0)))
        with self.assertRaises(ValueError):
            self.w.receipt(self.key)
        with self.assertRaises(ValueError):
            self.w.receipt("../file", True)
        self.ask.assert_not_called()

    @skipUnless(sys.platform=="win32","Windows exclusive publication")
    def test_claim_race_and_id_reuse(self):
        self.w.submit(self.key, 0, "keep", [BOX])
        (self.folder/"0.claimed").touch()
        with self.assertRaises(FileExistsError):
            self.w.submit("e"*32, 0, "keep", [BOX])
        with self.assertRaises(ValueError):
            self.w.receipt("e"*32, True)
        self.assertFalse(list(self.folder.glob("*.stop")))
        self.status["seq"]=1
        with self.assertRaises(FileExistsError):
            self.w.submit(self.key, 1, "keep", [BOX])
        self.assertEqual(self.w.recover(0)["id"], self.key)

    @skipUnless(sys.platform=="win32","Windows exclusive publication")
    def test_concurrent_publishers(self):
        gate = Barrier(4)

        def publish(key):
            gate.wait(timeout=10)
            try:
                return self.w.submit(key, 0, "keep", [BOX])["id"]
            except FileExistsError:
                return None

        with ThreadPoolExecutor(4) as pool:
            winners = list(filter(None, pool.map(publish, [c*32 for c in "abcd"])))
        self.assertEqual(winners, [self.w.recover(0)["id"]])
        self.assertTrue((self.folder/(winners[0]+".payload")).read_text().startswith(winners[0]+" "))

    @skipUnless(sys.platform=="win32","Windows exclusive publication")
    def test_client_exits_at_publication(self):
        code = """
import json, os, sys
from pathlib import Path
from unittest.mock import patch
from p9.client import Writer
home,profile,key,state,phase = sys.argv[1:]
rename = Path.rename
def interrupt(src,dst):
    if phase == 'after':
        rename(src,dst)
    os._exit(73)
with patch.object(Path,'home',return_value=Path(home)), patch.object(Path,'rename',interrupt):
    writer = Writer(Path(home),profile)
    writer.status = lambda:json.loads(state)
    writer.submit(key,0,'preview',[dict(shape='shaft')])
"""
        for phase, key in [("before", self.key), ("after", "e"*32)]:
            proc = subprocess.run(
                [sys.executable, "-B", "-c", code, str(self.home), self.profile,
                 key, json.dumps(self.status), phase],
                cwd=Path(__file__).resolve().parents[1], timeout=15,
            )
            self.assertEqual(proc.returncode, 73)
            if phase == "before":
                self.assertFalse((self.folder/"0.reserved").exists())
                with self.assertRaises(FileExistsError):
                    self.w.submit(key, 0, "keep", [BOX])
        self.assertEqual(self.w.recover(0)["id"], "e"*32)
        self.assertEqual(self.w.recover(0)["state"], "unconfirmed")
        with self.assertRaises(FileExistsError):
            self.w.submit("a"*32, 0, "keep", [BOX])
        with self.assertRaises(ValueError):
            self.w.receipt(self.key)


class ExpiryObservationTests(TestCase):
    def observe(self, removed, *, reachable=False):
        from unittest.mock import Mock
        from p9.acceptance import observe_expiry

        elapsed = [0.0]
        endpoint = Mock()
        endpoint.stat.return_value.st_ctime = 0
        endpoint.exists.side_effect = lambda: elapsed[0] < removed
        writer = Mock()
        writer.folder = Mock()
        writer.profile = "test"
        writer.folder.parent.__truediv__ = Mock(return_value=endpoint)
        def status():
            if not endpoint.exists() and not reachable:
                raise FileNotFoundError
            return dict(seq=16, session_pid=1, work_part_tag="123", bodies=0, locked=False)
        writer.status.side_effect = status
        writer.recover.return_value = {"state": "rolled_back_preview"}

        with patch("p9.acceptance.time.time", return_value=0), patch(
            "p9.acceptance.time.monotonic", side_effect=lambda: elapsed[0]
        ), patch("p9.acceptance.time.sleep",
                 side_effect=lambda seconds: elapsed.__setitem__(0, elapsed[0]+seconds)):
            return observe_expiry(writer)

    def test_observation(self):
        self.assertAlmostEqual(self.observe(900)["removed_seconds"], 900, delta=.21)

    def test_abnormal_loss(self):
        for age in (100, 950):
            with self.assertRaises(RuntimeError):
                self.observe(age)
        with self.assertRaisesRegex(RuntimeError, "reachable"):
            self.observe(900, reachable=True)

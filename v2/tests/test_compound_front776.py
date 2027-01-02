# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Real localhost channel with a fake NX question. Never starts NX or models."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import importlib.machinery
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
import time
from unittest import TestCase
from unittest.mock import Mock, patch

import compound_front776 as front


PARAMS = {"steps":[dict(op="box", l=20, w=12, h=5),
                   dict(op="hole", x=8, y=8, d=4, top=5, depth=5, through=True)],
          "expected_mm3":1200-20*3.141592653589793}


def submit(client, reviewed):
    return client.submit(reviewed["digest"], reviewed["task_id"], reviewed["pid"])


class Front(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        fake_home = patch.object(Path, "home", return_value=self.home)
        fake_home.start()
        self.addCleanup(fake_home.stop)
        self.client = front.Client()
        self.endpoint = self.client.channel.state_path(front.PROFILE)
        self.assertEqual(self.endpoint.parent.parent, self.home)

    @contextmanager
    def host(self):
        core = front._load("live_compound776")
        core.execute = Mock(side_effect=AssertionError("no modeling permitted"))
        channel = front._load("channel")
        real_host = channel.host
        self.question, self.release = threading.Event(), threading.Event()
        self.answer = 2
        self.nx, self.session = Mock(), Mock()

        def ask(title, text):
            self.question.set()
            if not self.release.wait(6):
                raise TimeoutError("test did not release simulated UI")
            return self.answer

        def bounded(path, dispatch, seconds, stop, installation_id):
            self.stop = stop
            return real_host(path, dispatch, 6, stop, installation_id)

        channel.host = bounded
        fixed = dict(live_compound776=core, channel=channel)
        with patch.object(front, "_load", side_effect=fixed.__getitem__), ThreadPoolExecutor(1) as pool:
            self.server = pool.submit(front.run, self.nx, self.session, ask)
            try:
                until = time.monotonic()+4
                while time.monotonic() < until:
                    if self.server.done():
                        self.fail(str(self.server.result()))
                    try:
                        if self.client.channel.pin(self.endpoint, self.client.tag):
                            break
                    except (OSError, ValueError):
                        time.sleep(.01)
                else:
                    self.fail("loopback host did not bind")
                yield
            finally:
                self.release.set()
                if hasattr(self, "stop"):
                    self.stop.set()
                self.server.result(timeout=8)
                core.execute.assert_not_called()
                self.assertFalse(self.nx.mock_calls)
                self.assertFalse(self.session.mock_calls)
        self.assertFalse(self.endpoint.exists())

    def test_real_loopback_denial_and_replay(self):
        with self.host():
            result = self.client.review(PARAMS)
            self.assertTrue(result["live_ready"])
            self.assertEqual(result["pid"], os.getpid())
            self.assertFalse(result["submitted"])
            task = result["task_id"]
            self.assertEqual(self.client.status(task)["state"], "unknown")
            accepted = submit(self.client, result)
            self.assertEqual(accepted["state"], "awaiting_nx_confirmation")
            self.assertFalse(accepted["retry_allowed"])
            self.assertTrue(self.question.wait(4))
            self.assertEqual(self.client.status(task)["state"], "awaiting_nx_confirmation")
            with self.assertRaises(ValueError):
                submit(self.client, result)
            self.release.set()
            self.assertEqual(self.server.result(timeout=4)["state"], "cancelled")
            saved = self.client.status(task)
            self.assertEqual(saved["state"], "cancelled")
            self.assertFalse(saved["retry_allowed"])
            self.assertFalse(saved["saved"])
            self.assertNotIn("binding", saved)
            self.assertEqual(saved["digest"], result["digest"])

    def test_reject_wrong_review_and_bad_methods(self):
        with self.host():
            for method in ("not_a_tool", front.PREFIX+"{}", front.PREFIX+'{"source":"text"}'):
                self.assertEqual(self.client.channel.query(
                    self.endpoint, method, self.client.tag)["result"]["state"], "rejected")
            result = self.client.review(PARAMS)
            with self.assertRaises(ValueError):
                submit(self.client, dict(result, pid=True))
            with self.assertRaises(ValueError):
                submit(self.client, result)
            self.assertFalse(self.question.is_set())

    def test_two_clients_same_plan_have_distinct_receipts(self):
        clients = (self.client, front.Client())
        gate = threading.Barrier(2, timeout=4)

        def send(client, review):
            gate.wait()
            return submit(client, review)

        with self.host(), ThreadPoolExecutor(2) as pool:
            reviews = list(pool.map(lambda c: c.review(PARAMS), clients))
            self.assertTrue(all(r["live_ready"] for r in reviews))
            self.assertEqual(reviews[0]["digest"], reviews[1]["digest"])
            self.assertEqual(reviews[0]["pid"], reviews[1]["pid"])
            self.assertNotEqual(reviews[0]["task_id"], reviews[1]["task_id"])
            replies = list(pool.map(send, clients, reviews))
            states = [r["state"] for r in replies]
            self.assertCountEqual(states, ["awaiting_nx_confirmation", "uncertain"])
            for reply, review in zip(replies, reviews):
                self.assertEqual(reply["task_id"], review["task_id"])
                self.assertFalse(reply["retry_allowed"])
            self.assertTrue(self.question.wait(4))
            self.release.set()
            final = self.server.result(timeout=4)
            winner = states.index("awaiting_nx_confirmation")
            loser = 1 - winner
            self.assertEqual(final["task_id"], reviews[winner]["task_id"])
            self.assertEqual(clients[winner].status(final["task_id"])["state"], "cancelled")
            other = clients[loser].status(reviews[loser]["task_id"])
            self.assertEqual(other["state"], "unknown")
            self.assertFalse(other["retry_allowed"])

    def test_wrong_expected_pid_disarms_previous_review(self):
        with self.host():
            ready = self.client.review(PARAMS, expected_pid=os.getpid())
            self.assertTrue(ready["live_ready"])
            result = self.client.review(PARAMS, expected_pid=os.getpid()+1)
            self.assertFalse(result["live_ready"])
            self.assertFalse(result["submitted"])
            with self.assertRaises(ValueError):
                submit(self.client, ready)
            self.assertFalse(self.question.is_set())

    def test_expired_identify_is_not_live(self):
        with self.host():
            with patch.object(self.client.channel, "query",
                              return_value={"result": {"state": "expired"}}) as query:
                result = self.client.review(PARAMS)
            query.assert_called_once()
            self.assertEqual(query.call_args[0][1], "identify:" + result["digest"])
            self.assertFalse(result["live_ready"])
            self.assertFalse(result["submitted"])
            self.assertFalse(self.question.is_set())

    def test_review_task_cannot_accept_different_valid_geometry(self):
        with self.host():
            ready = self.client.review(PARAMS, expected_pid=os.getpid())
            alt = json.loads(front._raw(PARAMS))
            alt["steps"][1]["x"] = 9
            self.assertNotEqual(ready["digest"], front.Client().review(alt)["digest"])
            msg = front.PREFIX + ready["task_id"] + ":" + front._raw(alt)
            reply = self.client.channel.query(self.endpoint, msg, self.client.tag)
            self.assertEqual(reply["result"]["state"], "rejected")
            self.assertFalse(self.question.is_set())

    def test_busy_endpoint_is_preserved(self):
        self.endpoint.parent.mkdir()
        self.endpoint.write_bytes(b"occupied")
        self.assertEqual(front.run(Mock(), Mock(), None)["state"], "endpoint_busy")
        self.assertEqual(self.endpoint.read_bytes(), b"occupied")

    def test_changed_listener_pin_and_no_resend(self):
        with self.host():
            result = self.client.review(PARAMS)
            raw = self.endpoint.read_bytes()
            try:
                self.endpoint.write_bytes(raw+b" ")
                response = submit(self.client, result)
                self.assertEqual(response["state"], "uncertain")
                self.assertFalse(response["retry_allowed"])
            finally:
                self.endpoint.write_bytes(raw)
            with self.assertRaises(ValueError):
                submit(self.client, result)
            self.assertFalse(self.question.is_set())

    def test_change_after_question_invalidates_confirmation(self):
        with self.host():
            result = self.client.review(PARAMS)
            submit(self.client, result)
            self.assertTrue(self.question.wait(4))
            with patch.object(front, "identity", return_value="changed"):
                self.answer = 1
                self.release.set()
                self.assertEqual(self.server.result(timeout=4)["state"], "expired")

    def test_offline_review_and_expiring_identity(self):
        self.assertFalse(self.client.review(PARAMS)["live_ready"])
        with patch.object(self.client.core, "binding", return_value="changed"):
            with self.assertRaises(ValueError):
                self.client.review(PARAMS)
        with self.assertRaises(ValueError):
            self.client.status("../escape")

    def test_source_only_and_no_cache_pollution(self):
        with patch.object(importlib.machinery.SourceFileLoader, "get_code",
                          side_effect=AssertionError("bytecode cache consulted")):
            key = "nxak_front_channel"
            with patch.dict(sys.modules, {key: None}):
                channel = front._load("channel")
                self.assertEqual(channel.HOST, "127.0.0.1")
                self.assertIsNone(sys.modules[key])
        with self.assertRaises(ValueError):
            front._load("compound_front776")
        with self.assertRaises(ValueError):
            front._load("../other")

    def test_component_replaced_during_import(self):
        raw_source = front._source("channel")
        with patch.object(front, "_source", side_effect=[raw_source, (raw_source[0], b"changed")]):
            with self.assertRaisesRegex(ValueError, "changed during import"):
                front._load("channel")

    def test_changed_disk_identity(self):
        source = front._source
        def changed(name):
            path, raw = source(name)
            return path, raw+b"\n" if name=="channel" else raw
        with patch.object(front, "_source", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "loaded component changed"):
                self.client.review(PARAMS)

    def test_reject_oversize_and_hardlinks(self):
        fixture = self.home / "channel.py"
        fixture.write_bytes(b"#"*524289)
        with patch.object(front, "HERE", self.home):
            with self.assertRaises(ValueError):
                front._source("channel")
            fixture.write_bytes(b"#")
            os.link(str(fixture), str(self.home / "alias.py"))
            with self.assertRaises(ValueError):
                front._source("channel")

    def test_interrupted_confirmation_is_not_retriable(self):
        task = "ab"*16
        path = front._receipt(task)
        path.parent.mkdir()
        for state in ("awaiting_nx_confirmation","running"):
            record = dict(task_id=task,binding=self.client.tag,pid=100,operations=2,
                          retry_allowed=False,saved=False,updated=1000,state=state,
                          expected_mm3=10,digest="a"*64)
            path.write_text(json.dumps(record),encoding="ascii")
            with patch.object(front.time,"time",return_value=1100):
                self.assertEqual(self.client.status(task)["state"],state)
            for now in (930,1300):
                with patch.object(front.time,"time",return_value=now):
                    self.assertEqual(self.client.status(task),dict(state="unknown",task_id=task,retry_allowed=False))

    def test_status_fields_and_incomplete_success(self):
        task = "ab"*16
        path = front._receipt(task)
        path.parent.mkdir()
        record = dict(task_id=task, binding=self.client.tag, pid=100, operations=2, step=2,
                      retry_allowed=False, saved=False, updated=time.time(), state="completed",
                      operation="hole", interim_mm3=10, expected_mm3=10, volume_mm3=10,
                      bounds_mm=[0,0,0,2,1,5], solid_count=1, feature_count=2,
                      digest="a"*64, completed_steps=2)
        path.write_text(json.dumps(record), encoding="ascii")
        self.assertEqual(self.client.status(task)["state"], "completed")
        for changes in (dict(binding="changed"), dict(task_id="c"*32), dict(retry_allowed=True),
                        dict(operation="prism"), dict(operation="script"), dict(operation="spring"),
                        dict(operation="grid"), dict(saved=True), dict(private="private"), dict(completed_steps=1),
                        dict(bounds_mm=[]), dict(volume_mm3=11), dict(solid_count=True),
                        dict(feature_count=0), dict(interim_mm3=9), dict(state="anything")):
            path.write_text(json.dumps(dict(record, **changes)), encoding="ascii")
            self.assertEqual(self.client.status(task), {"state":"unknown", "task_id":task, "retry_allowed":False})
        path.write_bytes(b'{"state":"cancelled","state":"completed"}')
        self.assertEqual(self.client.status(task)["state"], "unknown")

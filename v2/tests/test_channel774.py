"""Submission, binding and receipt checks for the NX embedded runtime selector."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import background as bg
from catalog import Catalog
from serve import create


class Channels(TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(bg, "_home", home))
        self.root = home / "NX"
        self.exe = self.root / "NXBIN/run_journal.exe"
        self.exe.parent.mkdir(parents=True)
        self.exe.touch()
        self.dll = self.exe.with_name("python35.dll")
        self.dll.touch()
        refs = self.exe.parent / "managed"
        refs.mkdir()
        for name in ("NXOpen.dll", "NXOpen.Utilities.dll", "NXOpen.UF.dll"):
            (refs / name).touch()
        self.key = "4" * 32
        self.data = dict(l=20, w=12, h=5)
        self.path = bg.folder(self.key)
        self.path.mkdir(parents=True)
        (self.path / "request.json").write_text(json.dumps(self.data))
        self.pin = bg.runner_binding(self.exe)

    def run_job(self, **changes):
        def fake(exe, path, env, digest):
            self.assertEqual(exe, self.exe)
            self.assertEqual(path, self.path)
            self.assertEqual(env["NXAK_REQUEST_DIGEST"], digest)
            (path / ("model.prt" if "shape" in self.data else "block.prt")).write_bytes(b"fixture")
            proof = dict(request=self.data, channel="csharp", reopened=True, volume_mm3=1200)
            proof.update(changes)
            (path / "saved.json").write_text(json.dumps(proof))

        with patch("csharp774.run", side_effect=fake) as cs, patch("subprocess.run") as py:
            bg.worker(self.root, self.key, bg.shapes.digest(self.data), self.pin)
            py.assert_not_called()
            return cs.call_count

    def test_legacy_managed(self):
        runtime = Catalog(self.root, self.root / "index").environment()["box_runtime"]
        for shape in ("extrude", "array_plate", "revolve"):
            self.assertIn(shape, runtime["csharp_shapes"])
            self.assertEqual(bg._channel(self.root, shape), "csharp")
        self.assertEqual(runtime["channel"], "csharp")
        self.assertFalse(runtime["execution_verified"])
        self.assertEqual(self.run_job(), 1)
        result = bg.status(self.key, True)
        self.assertEqual(result["artifact_integrity"], "matched")
        self.assertTrue(result["reopened"])
        self.assertEqual(result["expected_mm3"], 1200)
        proof = self.path / "saved.json"
        proof.write_text(json.dumps(dict(json.loads(proof.read_text()), reopened=False)))
        with self.assertRaises(ValueError):
            bg.status(self.key, True)

    def test_discovery_and_primitive_choices(self):
        import adapt
        selected = adapt.describe(self.root)["box_runtime"]
        for shape in ("box", "sphere", "cylinder", "cone"):
            self.assertIn(shape, selected["csharp_shapes"])
            self.assertEqual(bg._channel(self.root, shape), "csharp")
        self.dll.rename(self.dll.with_name("python312.dll"))
        for shape in ("box", "sphere", "cylinder", "cone"):
            self.assertEqual(bg._channel(self.root, shape), "python")
            self.assertEqual(bg._channel(self.root, shape, "csharp"), "csharp")

    def test_runner_switch_does_not_retry(self):
        self.dll.rename(self.dll.with_name("python37.dll"))
        self.assertEqual(self.run_job(), 0)
        self.assertEqual(bg.status(self.key)["stage"], "runner")

    def test_legacy_cylinder_receipt(self):
        self.data = dict(shape="cylinder", params=dict(d=6, h=8))
        (self.path / "request.json").write_text(json.dumps(self.data))
        volume = bg.shapes.recipe(self.data)[2]
        self.assertEqual(self.run_job(volume_mm3=volume), 1)
        result = bg.status(self.key, True)
        self.assertTrue(result["relative_path"].endswith("/model.prt"))
        self.assertEqual(result["channel"], "csharp")
        self.assertEqual(result["volume_mm3"], volume)

    def test_shape_specific_agent_discovery_and_menu(self):
        (self.exe.parent / "ugraf.exe").touch()
        discovery = create("adapt", self.root, None)._tool_manager.get_tool("dev_discover_nx").fn
        chosen = discovery(shape="flange")["installations"][0]["requested_runtime"]
        self.assertEqual((chosen["shape"], chosen["channel"]), ("flange", "csharp"))
        self.assertFalse(chosen["nx_started"])
        edit = discovery(shape="native_edit")["installations"][0]["requested_runtime"]
        self.assertEqual(edit["channel"], "csharp")
        self.assertTrue(edit["csharp_limits"]["native_edit"]["copy_only"])
        self.assertIn("native_bearing", edit["csharp_limits"]["native_edit"]["kinds"])
        with self.assertRaises(ValueError):
            discovery(shape="../file")
        tool = create("background", self.root, None)._tool_manager.get_tool("nx_background_submit")
        self.assertEqual(tool.parameters["properties"]["shape"]["enum"], chosen["supported_shapes"])

    def test_bad_volume_no_python_retry(self):
        self.assertEqual(self.run_job(volume_mm3=1234), 1)
        self.assertEqual(bg.status(self.key)["stage"], "receipt")

    def test_failure_no_python_retry(self):
        with patch("csharp774.run", side_effect=RuntimeError), patch("subprocess.run") as py:
            bg.worker(self.root, self.key, bg.shapes.digest(self.data), self.pin)
            py.assert_not_called()
        self.assertEqual(bg.status(self.key)["state"], "failed")

    def test_legacy_managed_native_rechecks_proof(self):
        p = dict(od=60, plate=8, hub=30, rise=15, bore=12)
        self.data = dict(shape="native_hub", params=p)
        (self.path / "request.json").write_text(json.dumps(self.data))
        rows = {"nxak_" + k: {"mm": v} for k, v in p.items()}
        rows["nxak_height"] = dict(mm=23, formula="nxak_plate+nxak_rise")
        self.assertEqual(self.run_job(volume_mm3=bg.shapes.recipe(self.data)[2],
                                      expressions=rows, edit_verified=True), 1)
        result = bg.status(self.key, True)
        self.assertTrue(result["edit_verified"])
        self.assertEqual(result["expressions"], rows)
        saved = self.path / "saved.json"
        proof = json.loads(saved.read_text())
        proof["expressions"]["nxak_height"]["formula"] = "23"
        saved.write_text(json.dumps(proof))
        with self.assertRaises(ValueError):
            bg.status(self.key, True)

    def managed_edit(self, fault=None):
        src = bg.folder("5" * 32)
        src.mkdir()
        original = src / "model.prt"
        original.write_bytes(b"original")
        sha = bg.artifact(src, original.name)
        base = dict(length=80, width=50, height=12)
        request = dict(shape="native_sketch", params=base)
        (src / "saved.json").write_text(json.dumps(dict(request=request, volume_mm3=48000)))
        bg.write(src, "completed", shape="native_sketch", dimensions_mm=base, volume_mm3=48000,
                 artifact_sha256=sha)
        params = dict(source_task_id=src.name, source_sha256=sha, kind="native_sketch",
                      base=base, changes=dict(width=56))
        data = dict(shape="native_edit", params=params)
        (self.path / "request.json").write_text(json.dumps(data))
        digest = bg.shapes.digest(data)

        def journal(cmd, **kwargs):
            self.assertEqual(Path(cmd[1]).name, "Sketch774.cs")
            env = kwargs["env"]
            self.assertEqual(env["NXAK_EDIT_SHA"], sha)
            self.assertEqual(env["NXAK_EDIT_KIND"], "native_sketch")
            self.assertEqual(env["NXAK_BASE_MM"], "80,50,12")
            self.assertEqual(env["NXAK_BOX_MM"], "80,56,12")
            copy = self.path / "editing.prt"
            self.assertEqual(copy.read_bytes(), original.read_bytes())
            self.assertFalse(copy.samefile(original))
            if fault != "unchanged":
                copy.write_bytes(b"modified")
            if fault == "source":
                original.write_bytes(b"external modification")
            rows = {"nxak_" + k: {"mm": v} for k, v in dict(base, width=56).items()}
            proof = dict(expressions=rows, volume_mm3=53760, reopened=True, edit_verified=True,
                         digest=digest, source_sha256=sha, edited_sha256=bg.artifact(self.path, copy.name),
                         degrees_of_freedom=0, fully_constrained=True)
            if fault == "sha":
                proof["edited_sha256"] = "7" * 64
            if fault == "dof":
                proof["degrees_of_freedom"] = 1
            (self.path / "csharp.json").write_text(json.dumps(proof))

        with patch("subprocess.run", side_effect=journal) as call:
            bg.worker(self.root, self.key, digest, self.pin)
            call.assert_called_once()
        if fault != "source":
            self.assertEqual(original.read_bytes(), b"original")
        result = bg.status(self.key, True)
        if fault:
            self.assertEqual(result["state"], "failed")
            self.assertFalse((self.path / "model.prt").exists())
        else:
            self.assertEqual(result["artifact_sha256"], result["edited_sha256"])
            self.assertEqual(result["source_sha256"], sha)
            self.assertTrue(result["fully_constrained"])
            self.assertEqual(result["degrees_of_freedom"], 0)
            self.assertEqual(result["artifact_integrity"], "matched")
            self.assertEqual((self.path / "model.prt").read_bytes(), b"modified")

    def test_managed_copy(self):
        self.managed_edit()

    def test_managed_source_replaced(self):
        self.managed_edit("source")

    def test_managed_wrong_sha(self):
        self.managed_edit("sha")

    def test_managed_sketch_lost_constraint(self):
        self.managed_edit("dof")

    def test_managed_no_change(self):
        self.managed_edit("unchanged")

    def test_managed_failure_operation_only(self):
        bg.write(self.path, "failed", stage="runner", channel="csharp", diagnostic="runner_failed")
        note = self.path / "geometry_failure.json"
        for payload in ([], {"step": True}, {"step": 100}, {"step": "1"}):
            note.write_text(json.dumps(payload))
            self.assertNotIn("failed_operation", bg.status(self.key))
        note.write_text(json.dumps({"step": 4, "path": "private_marker"}))
        result = bg.status(self.key)
        self.assertEqual(result["failed_operation"], 4)
        self.assertNotIn("private_marker", json.dumps(result))

    def test_python_failure_limit(self):
        bg.write(self.path, "failed", stage="runner", channel="python", diagnostic="runner_failed")
        note = self.path / "geometry_failure.json"
        note.write_text(json.dumps({"step": 128}))
        self.assertEqual(bg.status(self.key)["failed_operation"], 128)
        note.write_text(json.dumps({"step": 129}))
        self.assertNotIn("failed_operation", bg.status(self.key))

    def test_program_reservation(self):
        from journal_mcp776 import nxak_plan_program
        self.dll.rename(self.dll.with_name("python37.dll"))
        submit = create("background", self.root, None)._tool_manager.get_tool("nx_background_submit").fn
        args = nxak_plan_program("emit('box',l=10,w=10,h=10)\nemit('hole',x=5,y=5,d=2,top=10,depth=10,through=True)\nexpect(1000-10*pi)")["submit_arguments"]
        with patch("subprocess.Popen") as popen:
            with self.assertRaises(ValueError):
                submit(**dict(args, program_digest="b"*64))
            popen.assert_not_called()
            key = submit(**args)["task_id"]
            self.assertEqual(submit(**args)["task_id"], key)
            (bg.folder(key)/"status.json").unlink()
            prior = submit(**args)
            self.assertEqual(prior["state"], "unknown")
            self.assertFalse(prior["retry_allowed"])
            popen.assert_called_once()

    def test_worker_exits_before_ack(self):
        submit = create("background", self.root, None)._tool_manager.get_tool("nx_background_submit").fn
        with patch("subprocess.Popen") as popen:
            popen.return_value.pid = 1234
            popen.return_value.poll.return_value = 1
            result = submit()
            popen.assert_called_once()
        self.assertEqual(result["diagnostic"], "worker_exited_before_start")
        self.assertEqual(result["state"], "failed")
        self.assertFalse(result["retry_allowed"])

    def test_slow_start_is_not_a_retry_signal(self):
        submit = create("background", self.root, None)._tool_manager.get_tool("nx_background_submit").fn
        with patch("subprocess.Popen") as popen, patch.object(bg.time, "monotonic", side_effect=[0, 2]):
            popen.return_value.pid = 1234
            popen.return_value.poll.return_value = None
            result = submit()
            popen.assert_called_once()
        self.assertEqual(result["state"], "queued")
        self.assertFalse(result["retry_allowed"])

    def test_python_selected_once_redacts_runner_output(self):
        def fail(args, **options):
            options["stdout"].write(b"private_marker Cannot connect to license server")
            raise bg.subprocess.CalledProcessError(1, args)
        with patch("subprocess.run", side_effect=fail) as child, patch("csharp774.run") as managed:
            bg.worker(self.root, self.key, bg.shapes.digest(self.data), self.pin, engine="python")
            child.assert_called_once()
            managed.assert_not_called()
        result = bg.status(self.key)
        self.assertEqual(result["diagnostic"], "license_server_unreachable")
        self.assertNotIn("private_marker", json.dumps(result))
        self.assertFalse(result["retry_allowed"])

    def test_unconfirmed_start_never_invites_replay(self):
        with patch.object(bg.time, "time", return_value=100):
            bg.write(self.path, "queued")
        with patch.object(bg.time, "time", return_value=116):
            result = bg.status(self.key)
            self.assertEqual(result["state"], "queued")
            self.assertFalse(result["retry_allowed"])
            self.assertEqual(result["diagnostic"], "worker_start_unconfirmed")
            (self.path / "started").touch()
            self.assertEqual(bg.status(self.key)["diagnostic"], "worker_initializing")
        with patch.object(bg.time, "time", return_value=800):
            self.assertEqual(bg.status(self.key)["state"], "unknown")
            self.assertFalse(bg.status(self.key)["retry_allowed"])

    def test_reject_before_launch(self):
        submit = create("background", self.root, None)._tool_manager.get_tool("nx_background_submit").fn
        bearing = dict(length=120, width=60, foot=12, span=64, web=32, boss=54, bore=32, bolt=10)
        with patch("subprocess.Popen") as spawn:
            # A Python 3.5 installation without a complete managed binding still blocks this shape.
            (self.exe.parent / "managed/NXOpen.dll").unlink()
            with self.assertRaisesRegex(ValueError, "unsupported_embedded_python"):
                submit(shape="native_bearing", params=bearing)
            with self.assertRaises(ValueError):
                submit(shape="native_bearing", params=bearing, engine="csharp")
            self.exe.with_name("python37.dll").touch()
            for engine in ("auto", "csharp"):
                with self.assertRaises(ValueError):
                    submit(engine=engine)
            spawn.assert_not_called()

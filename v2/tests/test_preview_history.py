"""Offline preview evidence from a disposable local claim and outcome store."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import model
import preview_history


def _saved(approval, dispatch):
    record = model.result("rolled_back", approval=approval, engine="foreground", dispatch=dispatch)
    return dict(record=record, sha256=model.digest(model.encode(record)))


def save_preview(root, shape="shaft", build_key="a"*64):
    """Caller redirects Path.home to a temporary directory before creating records."""
    raw = (model.HERE.parent / "tools/preview2" / (shape + ".json")).read_bytes()
    route = model.dispatch.route_plan.resolve(raw, "preview")
    if shape == "shaft":
        measured = dict(bounds_mm=[0, -10, -10, 30, 10, 10], volume_mm3=1720*math.pi,
                        cylinders=[[0, 0, 12, 10, 30, 1], [0, 0, 20, 0, 10, 1]])
    else:
        measured = dict(bounds_mm=[-40, -40, 0, 40, 40, 10], volume_mm3=13110*math.pi,
                        cylinders=[[0, 0, 80, 0, 10, 1], [0, 0, 30, 0, 10, -1],
                                   [30, 0, 8, 0, 10, -1], [0, 30, 8, 0, 10, -1],
                                   [-30, 0, 8, 0, 10, -1], [0, -30, 8, 0, 10, -1]])
    receipt = dict(protocol="nxak.front/1", request_id=route["request_ids"][0], engine="foreground",
                   status="rolled_back", changes=[], measured=measured, error=None, retry_allowed=False,
                   recovery="none", seq=0, operation_id="b"*32)
    dispatch = dict(route, protocol="nxak.dispatch/1", root=str(root), batch=False, retry_allowed=False,
                    error=None, pid=44, sequence=0, preview_key=build_key, receipt=receipt,
                    fingerprint=model.digest(raw + build_key.encode()), status="rolled_back")
    claim = model.binding(raw, dispatch)
    approval = model.digest(model.encode(claim))
    folder = model.location(approval)
    folder.mkdir(parents=True)
    model.persist(folder / "claim.json", claim)
    model.persist(folder / "outcome.json", _saved(approval, dispatch))
    return raw, approval, dispatch


class PreviewHistory(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        for target in ("subprocess.Popen", "socket.create_connection", "model.dispatch.dispatch"):
            self.enterContext(patch(target, side_effect=AssertionError("offline only")))
        self.key = "a"*64
        self.raw, self.approval, self.dispatch = save_preview(self.home)
        self.folder = model.location(self.approval)
        self.outcome = self.folder / "outcome.json"

    def read(self):
        return preview_history.read(self.raw, self.approval, self.key)

    def test_read_both_shapes_without_mutation(self):
        before = self.outcome.read_bytes()
        self.assertEqual(self.read(), self.dispatch)
        self.assertEqual(self.outcome.read_bytes(), before)
        raw, approval, expected = save_preview(self.home, "flange")
        self.assertEqual(preview_history.read(raw, approval, self.key), expected)

    def test_plan_approval_and_build_pins(self):
        for raw, approval, key in ((self.raw+b" ", self.approval, self.key),
                                   (self.raw, "f"*64, self.key), (self.raw, "../", self.key),
                                   (self.raw, self.approval, "d"*64), (self.raw, self.approval, None)):
            with self.subTest(approval=approval, key=key), self.assertRaises(ValueError):
                preview_history.read(raw, approval, key)

    def test_missing_or_damaged_outcome(self):
        saved = model.read(self.outcome)
        saved["sha256"] = "e"*64
        self.outcome.write_bytes(model.encode(saved))
        with self.assertRaises(ValueError):
            self.read()
        self.outcome.unlink()
        with self.assertRaises(ValueError):
            self.read()
        self.assertFalse(self.outcome.exists())

    def test_rehashed_claim_with_different_code(self):
        claim = model.read(self.folder / "claim.json")
        claim["code"]["model.py"] = "d"*64
        key = model.digest(model.encode(claim))
        other = model.location(key)
        other.mkdir()
        model.persist(other / "claim.json", claim)
        model.persist(other / "outcome.json", _saved(key, self.dispatch))
        self.assertEqual(model.status(key)["status"], "recorded")
        with self.assertRaises(ValueError):
            preview_history.read(self.raw, key, self.key)

    def test_rehashed_outcome_still_requires_dispatch_and_geometry(self):
        dispatch = self.dispatch
        receipt = dispatch["receipt"]
        measured = receipt["measured"]
        for target, changes in (
            (dispatch, dict(pid=True, sequence=False, preview_key="f"*64, fingerprint="1"*64,
                            request_ids=["other"], params_mm=[{}], batch=0, intent="create",
                            status="uncertain", error="failure", retry_allowed=True)),
            (receipt, dict(seq=False, request_id="other", changes=["saved"], operation_id="bad",
                           status="uncertain", retry_allowed=0, recovery="retry", engine="background")),
            (measured, dict(volume_mm3=1, cylinders=measured["cylinders"][:1],
                            bounds_mm=[0, -10, -10, 31, 10, 10])),
        ):
            for field, value in changes.items():
                with self.subTest(field=field), patch.dict(target, {field: value}):
                    self.outcome.write_bytes(model.encode(_saved(self.approval, dispatch)))
                    self.assertEqual(model.status(self.approval)["status"], "recorded")
                    with self.assertRaises(ValueError):
                        self.read()

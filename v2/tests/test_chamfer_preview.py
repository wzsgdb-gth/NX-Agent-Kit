import ast
import math
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from p9 import chamfer_journal as journal
from p9.fingerprint import geometry_fingerprint
from p9.inspect_job import inspect_job


def tube():
    caps = [dict(id="f1", kind="plane", bounds_mm=[-20, -20, 0, 20, 20, 0],
                 edge_ids=["e1", "e3"]),
            dict(id="f2", kind="plane", bounds_mm=[-20, -20, 10, 20, 20, 10],
                 edge_ids=["e2", "e4"])]
    edges = []
    for i, r in enumerate((20, 4)):
        ids = []
        for z in (0, 10):
            key = "e" + str(len(edges)+1)
            ids.append(key)
            edges.append(dict(id=key, kind="circle", bounds_mm=[-r, -r, z, r, r, z]))
        caps.append(dict(id="f" + str(i+3), kind="cylinder", internal=bool(i),
                         radius_mm=r, axis=[0, 0, 1], edge_ids=ids,
                         bounds_mm=[-r, -r, 0, r, r, 10]))
    return dict(schema=1, units="mm", faces=caps, edges=edges, bounds_mm=[-20,-20,0,20,20,10])


class Preview(TestCase):
    def setUp(self):
        self.snap = tube()
        self.fp = geometry_fingerprint(self.snap)
        self.request = dict(intent=dict(kind="hole_rims", diameter_mm=8, expected_count=1,
                                        side="top"), setback_mm=1, fingerprint=self.fp)
        self.session = Mock()
        self.part = Mock(Bodies=[Mock()])
        self.edge = object()

        def extract(nx, uf, body, mapping=None):
            if mapping is not None:
                mapping["e4"] = self.edge
            return self.snap

        self.enterContext(patch("p9.topology_journal.extract", side_effect=extract))
        self.enterContext(patch("solid_ops.measure", return_value={"volume_mm3": 100}))
        self.finish = self.enterContext(patch("solid_ops.finish_edges"))

    def perform(self):
        return journal.preview(Mock(), self.session, self.part, self.part.Bodies[0],
                               Mock(), self.request)

    def test_refuse_before_mark(self):
        for field, bad in [("fingerprint", "0"*64), ("setback_mm", 8)]:
            with patch.dict(self.request, {field: bad}), self.assertRaises(journal.Denied):
                self.perform()
        self.session.SetUndoMark.assert_not_called()
        self.finish.assert_not_called()

    def test_undo_after_feature_error(self):
        self.finish.side_effect = RuntimeError("feature failed")
        with self.assertRaisesRegex(RuntimeError, "feature failed"):
            self.perform()
        self.assertEqual(self.finish.call_args.args[2], [self.edge])
        self.session.UndoToMark.assert_called_once_with(self.session.SetUndoMark.return_value, None)

    def test_undo_after_missing_cone(self):
        with self.assertRaisesRegex(ValueError, "cone count"):
            self.perform()
        self.session.UndoToMark.assert_called_once()

    def test_no_success_when_undo_fails(self):
        self.session.UndoToMark.side_effect = RuntimeError("undo failed")
        with self.assertRaisesRegex(RuntimeError, "undo failed"):
            self.perform()

    def test_receipt_checked_by_outer_process(self):
        job = dict(artifact_integrity="matched", artifact_sha256="a"*64,
                   shape="tube", expected_mm3=100)
        receipt = dict(state="rolled_back_preview", side="top", count=1, setback_mm=1,
                       removed_mm3=math.pi*(4+1/3))
        output = dict(snapshot=self.snap, volume_mm3=100, preview=receipt)
        with patch("background.status", return_value=job), patch(
                "p9.inspect_job._read_snapshot", return_value=output):
            def check():
                return inspect_job(Path.cwd(), "a"*32, 8, 1,
                                   expected_fingerprint=self.fp, setback_mm=1)
            self.assertEqual(check()["preview"], receipt)
            for k, v in [("state","unknown"), ("count",2), ("side","bottom"), ("removed_mm3",1)]:
                with patch.dict(receipt, {k:v}), self.assertRaises(ValueError):
                    check()

    def test_embedded_syntax(self):
        ast.parse(Path(journal.__file__).read_text(encoding="utf8"), feature_version=(3, 7))

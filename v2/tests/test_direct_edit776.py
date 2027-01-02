# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline tests of the isolated-copy, plane and rollback contracts."""
import os
from pathlib import Path
import stat
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import direct_edit776 as edit


def spec(**changes):
    return dict(dict(point=[60, 30, 20], normal=[0, 0, 2], distance=3,
                     before_mm3=144000, after_mm3=165600), **changes)


class PlaneOffset(TestCase):
    def test_source_and_reopened_evidence(self):
        import background as bg
        params = dict(source_task_id="1"*32,source_sha256="a"*64,offset=spec())
        request = dict(shape="face_offset",params=params)
        self.assertEqual(bg.shapes.recipe(request)[2], 165600)
        for extra in (dict(source_task_id="../"),dict(source_sha256="0"*63),dict(path="original.prt")):
            with self.assertRaises(ValueError):
                bg.shapes.recipe(dict(request, params=dict(params, **extra)))
        result = dict(verified=True,native_type="OFFSET",point=[60.,30.,23.],normal=[0.,0.,1.],
                      distance_mm=3.,volume_mm3=165600.,after_mm3=165600.)
        receipt = dict(offset=result,edited_sha256="b"*64,volume_mm3=165600.)
        self.assertTrue(bg._direct_proof(params,receipt,"b"*64)["reopened"])
        for changed in (dict(point=[60.,30.,20.]),dict(verified=1),dict(distance_mm=-3),dict(native_type="BLEND")):
            with self.assertRaises(ValueError):
                bg._direct_proof(params,dict(receipt,offset=dict(result,**changed)),"b"*64)

    def test_contract(self):
        for change in [dict(distance=0), dict(distance=-1), dict(point=[0, True, 1]),
                       dict(point=[0, 0, 100000]), dict(normal=[0]*3), dict(normal=[0, 1]),
                       dict(after_mm3=float("nan")), dict(before_mm3=False),
                       dict(before_mm3=165600), dict(after_mm3="1"), dict(path="x")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                edit.validate(spec(**change))
        self.assertEqual(edit._target(edit.validate(spec())), [60, 30, 23])
        self.assertEqual(edit._target(edit.validate(spec(distance=-2, after_mm3=129600))), [60, 30, 18])

    def test_job_path_only(self):
        home = Path.cwd()
        with patch.dict(os.environ, {"NXAK_JOB_HOME": str(home)}):
            allowed = home / ".nxak-v2" / "jobs" / ("a"*32) / "editing.prt"
            for bad in [Path("editing.prt"), home/"editing.prt", allowed.with_name("model.prt"),
                        allowed.parent.parent/"invalid"/"editing.prt"]:
                with self.assertRaisesRegex(ValueError, "isolated"):
                    edit._copy(bad)
            record = NS(st_mode=stat.S_IFREG, st_nlink=2, st_file_attributes=0)
            with patch.object(Path, "lstat", return_value=record), \
                    patch.object(Path, "resolve", return_value=allowed):
                with self.assertRaisesRegex(ValueError, "linked"):
                    edit._copy(allowed)
                record.st_nlink = 1
                record.st_file_attributes = 0x400
                with self.assertRaisesRegex(ValueError, "linked"):
                    edit._copy(allowed)
                record.st_file_attributes = 0
                edit._copy(allowed)

    def test_select_only_material_boundary(self):
        def contains(pt, tag):
            if tag == 1:
                return 1
            return 3 if pt[2] == 20 else 2 if pt[2] > 20 else 1
        m = NS(AskFaceData=lambda _: (22, [0, 0, 20], [0, 0, 1]), AskPointContainment=contains)
        face = NS(Tag=1)
        body = NS(Tag=2, GetFaces=lambda: [face])
        self.assertEqual(edit._select(m, body, [1, 2, 20], [0, 0, 1]), (face, 20))
        with self.assertRaises(ValueError):
            edit._select(m, body, [1, 2, 20], [0, 0, -1])
        body.GetFaces = lambda: [face, face]
        with self.assertRaises(ValueError):
            edit._select(m, body, [1, 2, 20], [0, 0, 1])
        body.GetFaces = lambda: [face]
        m.AskPointContainment = lambda *_: 1
        with self.assertRaisesRegex(ValueError, "material"):
            edit._select(m, body, [1, 2, 20], [0, 0, 1])

    def test_unexpected_result_and_bad_source(self):
        nx = NS(Session=NS(MarkVisibility=NS(Invisible=0)))
        part = NS(Tag=6)
        s = NS(Parts=NS(Work=part), SetUndoMark=Mock(return_value=3),
               UndoToMark=Mock(), DeleteUndoMark=Mock())
        with patch.object(edit, "_context", return_value=(part, NS(), NS(Modeling=NS()))), \
                patch.object(edit, "_select", return_value=(NS(), 20)), \
                patch.object(edit.solid_ops, "measure", return_value={"volume_mm3": 144000}), \
                patch.object(edit, "_create") as create, \
                patch.object(edit, "_verify", return_value={"after_mm3": 160000, "distance_mm": 3}):
            with self.assertRaisesRegex(ValueError, "source"):
                edit.apply(nx, s, spec(before_mm3=143000))
            create.assert_not_called()
            with self.assertRaisesRegex(ValueError, "change mismatch"):
                edit.apply(nx, s, spec())
            create.assert_called_once()
            s.UndoToMark.assert_called_once_with(3, None)
            s.DeleteUndoMark.assert_called_once_with(3, None)

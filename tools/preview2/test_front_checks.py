"""P9 status and rollback receipt tests. No live NX or writer."""
import math
from pathlib import Path
import sys
import unittest

if __package__:
    from . import front_checks as checks
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import front_checks as checks


class Status(unittest.TestCase):
    def setUp(self):
        self.before = dict(connected=True, work_part=True, writer="p9-v2", session_pid=91, preview_only=True, hole_measurement=True,
                           work_part_tag="320", seq=0, remaining=150, locked=False, bodies=0, undo=False)
        self.after = dict(self.before,seq=1,remaining=149)

    def test_final_verifiable_sequence(self):
        checks.validate_before(self.before)
        checks.validate_after(self.before, self.after)
        checks.validate_after(dict(self.before, seq=254, remaining=1),dict(self.after, seq=255, remaining=0))
        for change in (dict(seq=255),dict(remaining=0)):
            with self.assertRaises(ValueError):
                checks.validate_before(dict(self.before,**change))

    def test_all_fields_mandatory(self):
        for key in self.before:
            data = self.before.copy()
            del data[key]
            with self.assertRaises(ValueError):
                checks.validate_before(data)

    def test_unsafe_status(self):
        for change in (dict(connected=False),dict(connected=1),dict(work_part=False),
                       dict(hole_measurement=1),dict(hole_measurement=False),
                       dict(writer="other"),dict(locked=True),dict(locked=0),dict(bodies=False),
                       dict(undo=True),dict(bodies=1),dict(session_pid=True),dict(session_pid=-1),
                       dict(work_part_tag="0"),dict(work_part_tag=23),dict(work_part_tag="１２"),
                       dict(seq=False),dict(seq=-1),dict(remaining=151),dict(remaining=True),
                       dict(remaining=1.5),dict(extra=True)):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    checks.validate_before(dict(self.before, **change))
                with self.assertRaises(ValueError):
                    checks.validate_after(self.before,dict(self.after, **change))

    def test_wrong_session_or_attempt(self):
        for change in (dict(session_pid=92),dict(work_part_tag="321"),dict(seq=0),
                       dict(seq=2),dict(seq=True),dict(remaining=148),dict(remaining=150)):
            with self.assertRaises(ValueError):
                checks.validate_after(self.before,dict(self.after,**change))


class Receipt(unittest.TestCase):
    def setUp(self):
        self.key = "a"*32
        self.expected = dict(bounds_mm=[-40,-40,0,40,40,10],volume_mm3=13110*math.pi)
        self.step = dict(shape="flange", tag="100", bounds_mm=self.expected["bounds_mm"].copy(),
                         cylinders=[[0,0,80,0,10,1], [0,0,30,0,10,-1],
                                    [30,0,8,0,10,-1], [0,30,8,0,10,-1],
                                    [-30,0,8,0,10,-1], [0,-30,8,0,10,-1]],
                         volume_mm3=self.expected["volume_mm3"])
        self.reply = dict(id=self.key,seq=0,state="rolled_back_preview",bodies=0,steps=[self.step])

    def read(self, **changes):
        return checks.measurement(dict(self.reply,**changes), self.key, 0, self.expected)

    def test_drops_transient_data(self):
        result = self.read()
        self.assertEqual(result,dict(self.expected, cylinders=self.step["cylinders"]))
        result["cylinders"][0][2] = 0
        self.assertEqual(self.step["cylinders"][0][2],80)
        result["bounds_mm"][0] = 0
        self.assertEqual(self.step["bounds_mm"][0],-40)
        self.read(steps=[dict(self.step,volume_mm3=self.expected["volume_mm3"]*1.0009)])

    def test_preserve_measured_values_and_face_order(self):
        rows = self.step["cylinders"]
        rows.reverse()
        rows[0][0] = 0.0001
        self.assertEqual(self.read()["cylinders"], rows)

    def test_reject_unmeasured_or_wrong_holes(self):
        rows = self.step.pop("cylinders")
        with self.assertRaises(ValueError):
            self.read()
        for change in (None, rows[:-1], rows[:-1]+[rows[2]], rows[:-1]+[[0,-28,8,0,10,-1]],
                       rows[:-1]+[[0,-30,8,0,10,1]], rows[:-1]+[[0,-30,8,0,9,-1]],
                       rows[:-1]+[[0,-30,9,0,10,-1]], rows[:-1]+[[0,-30,math.nan,0,10,-1]]):
            with self.assertRaises(ValueError):
                self.read(steps=[dict(self.step,cylinders=change)])

    def test_receipt_identity_and_state(self):
        for change in (dict(id="b"*32),dict(seq=1),dict(seq=False),dict(state="completed"),
                       dict(state="rollback_uncertain"),dict(locked=True),dict(bodies=False),
                       dict(bodies=1),dict(steps=[]),dict(steps=[self.step]*2),dict(steps=[None])):
            with self.assertRaises(ValueError):
                self.read(**change)
        for key, seq in [("bad",0),(self.key,False),(self.key,255)]:
            with self.assertRaises(ValueError):
                checks.measurement(dict(self.reply,id=key,seq=seq),key,seq,self.expected)

    def test_step_and_geometry(self):
        for change in (dict(shape="shaft"),dict(tag="0"),dict(tag=None),dict(tag="a"),
                       dict(bounds_mm=[]),dict(bounds_mm=[-40,-40,False,40,40,10]),
                       dict(bounds_mm=[-40,-40,0,40,40,10.002]),
                       dict(bounds_mm=[-40,-40,0,40,40,math.nan]),
                       dict(volume_mm3=math.inf),dict(volume_mm3=True),
                       dict(volume_mm3=10**500),dict(volume_mm3=self.expected["volume_mm3"]*1.002)):
            with self.assertRaises(ValueError):
                self.read(steps=[dict(self.step,**change)])

    def test_expected_is_required(self):
        for data in (None,{},dict(self.expected,volume_mm3=math.inf),dict(self.expected,bounds_mm=[])):
            with self.assertRaises(ValueError):
                checks.measurement(self.reply,self.key,0,data)


if __name__ == "__main__":
    unittest.main()

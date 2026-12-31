import ast
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
from types import SimpleNamespace as NS

import feature_plan
import kart_engine
import kart_live
import kart_mcp


class KartTest(unittest.TestCase):
    def test_plan(self):
        plan = kart_engine.plan()
        feature_plan.validate(plan)
        self.assertEqual(len(plan), 44)
        self.assertEqual(sum(i == 0 or p[0] != plan[i-1][0] for i, p in enumerate(plan)), 11)
        for name in kart_live.SOURCES:
            ast.parse(kart_live.source(name).read_bytes(), feature_version=(3, 7))

    def test_coordinates(self):
        for a, p in zip("XYZ", [[1,2,3], [2,1,3], [2,3,1]]):
            self.assertEqual(feature_plan.point(a, 1, 2, 3), p)

    def test_bad_plan(self):
        op = ("ok", "add", "cyl", "X", 0, 5, 1, 2, 3)
        for bad in ([], [op]*201, [op[:-1]+(float("nan"),)], [("ok","cut")+op[2:]],
                    [op[:2]+("poly","Y",0,5,[(0,0),(1,0,.5,0),(0,1)])]):
            with self.assertRaises(ValueError):
                feature_plan.validate(bad)

    def test_cancel(self):
        session = Mock()
        with patch.object(kart_live, "publish"):
            result = kart_live.execute(None, session, Mock(side_effect=[2, 2]))
        self.assertEqual(result["state"], "cancelled")
        session.Parts.NewDisplay.assert_not_called()

    def test_no_external_input(self):
        with self.assertRaises(ValueError):
            kart_mcp.request("load_file")

    def test_wrong_envelope(self):
        with patch.object(feature_plan, "execute", return_value={"bounds_mm":[0]*6}):
            with self.assertRaises(ValueError):
                kart_engine.run(None, None, None)

    def test_rollback(self):
        session = Mock()
        part = session.Parts.NewDisplay.return_value
        part.Features = []
        part.Bodies = []
        engine = Mock()
        engine.run.side_effect = ValueError("fail")
        nx = NS(Part=NS(Units=NS(Millimeters=1)), Session=NS(MarkVisibility=NS(Visible=1)))
        with patch.object(kart_live,"publish") as log, patch.object(kart_live,"check"), \
                patch.object(kart_live,"load_engine",return_value=engine):
            with self.assertRaises(ValueError):
                kart_live.execute(nx, session, Mock(side_effect=[2,1]))
            self.assertEqual(log.call_args.args[0]["state"],"rolled_back")
            session.UndoToMark.assert_called_once()

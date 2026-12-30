"""Offline checks for the embedded single-body measurement adapter."""
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parent))
from solid_probe import probe


def solid(tag):
    return Obj(Tag=tag, Name=None, IsSolidBody=True, GetFaces=lambda: iter(range(6)),
               GetEdges=lambda: iter(range(12)))


class SolidProbe(unittest.TestCase):
    def setUp(self):
        self.a, self.b = solid(13), solid(2)
        self.a.Name = "样件"
        self.kg = object()
        self.find = Mock(return_value=self.kg)
        self.props = Obj(Area=600.23456, Volume=1000.45678, Mass=0.00345678, Dispose=Mock())
        self.new = Mock(return_value=self.props)
        self.part = Obj(ComponentAssembly=Obj(RootComponent=None), Bodies=[self.a],
                        UnitCollection=Obj(FindObject=self.find),
                        MeasureManager=Obj(NewMassProperties=self.new))
        self.ask = Mock(return_value=([6.0023456, 1.00045678, 999], []))
        self.uf = Obj(Modeling=Obj(AskMassProps3d=self.ask))

    def test_units_and_rounding(self):
        self.assertEqual(probe(self.part, self.uf), {"count": 1, "bodies": [{
            "tag": "13", "name": "样件", "solid": True, "faces": 6, "edges": 12,
            "area_mm2": 600.235, "volume_mm3": 1000.457, "mass_kg": 0.003457}]})
        self.ask.assert_called_once_with([13], 1, 1, 3, 1.0, 1, [0.9999]+[0.0]*10)
        self.find.assert_called_once_with("Kilogram")
        self.props.Dispose.assert_called_once_with()

    def test_individual_material_masses(self):
        self.part.Bodies.append(self.b)
        second = Obj(Area=self.props.Area, Volume=self.props.Volume, Mass=0.012345)
        self.new.side_effect = [self.props, second]
        output = probe(self.part, self.uf)
        self.assertEqual(set(output), {"count", "bodies"})
        self.assertEqual(output["count"], 2)
        self.assertEqual([(r["tag"], r["name"], r["mass_kg"]) for r in output["bodies"]],
                         [("13", "样件", 0.003457), ("2", "", 0.012345)])
        self.assertEqual(self.new.call_args_list, [call([self.kg], 0.99, [self.a]),
                                                  call([self.kg], 0.99, [self.b])])

    def test_empty_and_limit(self):
        self.part.Bodies = []
        self.assertEqual(probe(self.part, self.uf), {"count": 0, "bodies": []})
        self.find.assert_not_called()
        self.part.Bodies = [solid(i+1) for i in range(32)]
        self.assertEqual(probe(self.part, self.uf)["count"], 32)

    def test_reject_before_measuring(self):
        self.b.IsSolidBody = False
        for group in ([self.a, self.b], [self.a, self.a], [solid(i+1) for i in range(33)]):
            self.part.Bodies = group
            with self.assertRaises(ValueError):
                probe(self.part, self.uf)
        self.part.ComponentAssembly.RootComponent = object()
        self.part.Bodies = [self.a]
        with self.assertRaises(ValueError):
            probe(self.part, self.uf)
        self.ask.assert_not_called()
        self.new.assert_not_called()

    def test_invalid_geometry_and_mass(self):
        for values in ([0, 1], [6, -1], [float("inf"), 1], [6.0023456, 2], [7, 1.00045678]):
            self.ask.return_value = (values, [])
            with self.assertRaises(ValueError):
                probe(self.part, self.uf)
        self.ask.return_value = ([6.0023456, 1.00045678], [])
        for mass in (-1, float("nan"), float("inf"), True):
            self.props.Mass = mass
            with self.assertRaises(ValueError):
                probe(self.part, self.uf)
        self.assertEqual(self.props.Dispose.call_count, 9)


if __name__ == "__main__":
    unittest.main()

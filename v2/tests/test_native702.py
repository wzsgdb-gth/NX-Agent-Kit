"""Native hub and shaft formulas, simulated builder references, and isolated metric guards."""
import ast
import math
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import background_shapes as shapes
import native702 as hub


DIMS = dict(od=100, plate=12, hub=48, rise=16, bore=20)
VOLUME = math.pi * (50**2 * 12 + 24**2 * 16 - 10**2 * 28)


SHAFT = dict(d1=64, d2=48, d3=32, l1=12, l2=28, l3=40, bore=16, recess=26, depth=6)
SHAFT_VOLUME = math.pi * (32**2*12 + 24**2*28 + 16**2*40 - 8**2*80 - (13**2 - 8**2)*6)


class Plan(TestCase):
    def test_native_shaft_and_resize(self):
        job, cuts, volume = hub.compile_shaft(SHAFT)
        self.assertEqual(job, {"op": "native_shaft", "params": SHAFT})
        self.assertIsNot(job["params"], SHAFT)
        self.assertEqual(cuts, [])
        self.assertAlmostEqual(volume, SHAFT_VOLUME)
        for key, change in (("l2", 24**2 - 8**2), ("depth", 8**2 - 13**2)):
            resized = dict(SHAFT)
            resized[key] += 1
            self.assertAlmostEqual(hub.compile_shaft(resized)[2] - volume, math.pi * change)

    def test_shaft_guards(self):
        for change in (dict(d1=48), dict(d2=32.1), dict(d3=16), dict(bore=33),
                       dict(recess=16.1), dict(recess=64), dict(depth=11.99),
                       dict(depth=0), dict(l1=False), dict(l3="nxak_l2"),
                       dict(l2=float("inf")), dict(mid=40), dict(l3=99999)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                hub.compile_shaft(dict(SHAFT, **change))
        for invalid in (None, DIMS, [], {}):
            with self.assertRaises(ValueError):
                hub.compile_shaft(invalid)

    def test_embedded_python_and_request(self):
        ast.parse(Path(hub.__file__).read_bytes(), feature_version=(3, 7))
        data = dict(shape="native_hub", params=dict(DIMS))
        job, cuts, volume = shapes.recipe(data)
        self.assertEqual(job, dict(op="native_hub", params=DIMS))
        self.assertIsNot(job["params"], data["params"])
        self.assertEqual(cuts, [])
        self.assertAlmostEqual(volume, VOLUME)
        self.assertAlmostEqual(hub.compile_plan(dict(DIMS, plate=14))[2] - volume,
                               2 * math.pi * (50**2 - 10**2))

    def test_bounds(self):
        for change in (dict(od=48), dict(hub=20), dict(bore=47.99), dict(rise=0),
                       dict(plate=100000), dict(bore=-1), dict(rise=True),
                       dict(height=28), dict(od=float("nan")), dict(od=float("inf")),
                       dict(od="100+nxak_height"), dict(plate=10**300)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                hub.compile_plan(dict(DIMS, **change))
        for invalid in (None, {}, [], DIMS.keys()):
            with self.assertRaises(ValueError):
                hub.compile_plan(invalid)


class NativeBuilders(TestCase):
    def setUp(self):
        self.job, _, self.volume = hub.compile_plan(DIMS)
        self.nx = Mock()
        self.nx.Features.Cylinder.Null = None
        self.nx.BasePart.Units.Millimeters = "mm"
        self.part = Mock(Tag=1, Bodies=[], PartUnits="mm")
        self.session = NS(Parts=NS(Work=self.part, Display=self.part))
        self.ops = hub._operations()
        self.enterContext(patch.object(hub, "_operations", return_value=self.ops))
        self.ops.measure = Mock(return_value={"volume_mm3": VOLUME})
        self.bindings = {}
        values = {}
        self.builders = []
        self.booleans = []

        def create(formula, unit):
            self.assertIs(unit, self.part.UnitCollection.GetBase.return_value)
            name, rhs = formula.split("=")
            self.assertNotIn(name, self.bindings)
            self.bindings[name] = rhs
            values[name] = sum(values[n] for n in rhs.split("+")) if "+" in rhs else float(rhs)
            return NS(Name=name, Value=values[name])

        def cylinder(null):
            self.assertIsNone(null)
            builder = Mock()
            self.builders.append(builder)
            body = NS(Tag=len(self.builders), IsSolidBody=True)
            # Do not rely on NX enumerating the target first.
            builder.CommitFeature.side_effect = lambda: self.part.Bodies.insert(0, body)
            return builder

        def combine(nx, part, old, tool, operation):
            self.booleans.append((old.Tag, tool.Tag, operation))
            part.Bodies.remove(tool)

        self.part.Expressions.CreateWithUnits.side_effect = create
        self.part.Features.CreateCylinderBuilder.side_effect = cylinder
        self.ops.combine = combine

    def execute(self):
        return hub.execute(self.nx, self.session, self.job, self.volume)

    def test_shaft_links(self):
        self.job, _, self.volume = hub.compile_shaft(SHAFT)
        self.ops.measure.return_value["volume_mm3"] = SHAFT_VOLUME
        self.assertAlmostEqual(self.execute(), SHAFT_VOLUME)
        expected = {"nxak_" + k: str(v) for k, v in SHAFT.items()}
        expected.update(nxak_mid="nxak_l1+nxak_l2", nxak_height="nxak_mid+nxak_l3")
        self.assertEqual(self.bindings, expected)
        self.assertEqual([(b.Diameter.RightHandSide, b.Height.RightHandSide)
                          for b in self.builders], [("nxak_d1", "nxak_l1"),
                                                   ("nxak_d2", "nxak_mid"),
                                                   ("nxak_d3", "nxak_height"),
                                                   ("nxak_bore", "nxak_height"),
                                                   ("nxak_recess", "nxak_depth")])
        self.assertEqual(self.booleans, [(1, 2, "unite"), (1, 3, "unite"),
                                        (1, 4, "subtract"), (1, 5, "subtract")])

    def test_feature_links(self):
        self.assertAlmostEqual(self.execute(), VOLUME)
        self.part.UnitCollection.GetBase.assert_called_once_with("Length")
        expected = {"nxak_" + k: str(v) for k, v in DIMS.items()}
        expected["nxak_height"] = "nxak_plate+nxak_rise"
        self.assertEqual(self.bindings, expected)
        self.assertEqual([(b.Diameter.RightHandSide, b.Height.RightHandSide)
                          for b in self.builders], [("nxak_od", "nxak_plate"),
                                                   ("nxak_hub", "nxak_height"),
                                                   ("nxak_bore", "nxak_height")])
        self.assertEqual(self.booleans, [(1, 2, "unite"), (1, 3, "subtract")])
        for b in self.builders:
            b.Destroy.assert_called_once_with()

    def test_guard_before_creating_expressions(self):
        self.part.Bodies.append(NS(IsSolidBody=True))
        with self.assertRaises(RuntimeError):
            self.execute()
        self.part.Bodies.clear()
        self.part.PartUnits = "in"
        with self.assertRaises(RuntimeError):
            self.execute()
        self.part.PartUnits = "mm"
        self.session.Parts.Display = NS(Tag=2)
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertFalse(self.bindings)

    def test_mismatch_rejected(self):
        self.volume += 1
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(self.bindings)
        self.volume -= 1
        self.ops.measure.return_value["volume_mm3"] -= 10
        with self.assertRaises(RuntimeError):
            self.execute()

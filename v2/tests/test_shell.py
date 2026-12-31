from itertools import product
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock

import solid_ops as ops
import workshop as w


def panels(lo, hi):
    result = []
    for axis in range(3):
        for end in (lo[axis], hi[axis]):
            points = []
            for a, b in product((lo, hi), repeat=2):
                coords = [end, end, end]
                coords[(axis + 1) % 3] = a[(axis + 1) % 3]
                coords[(axis + 2) % 3] = b[(axis + 2) % 3]
                points.append(NS(X=coords[0], Y=coords[1], Z=coords[2]))
            edges = []
            for i, j in ((0, 1), (1, 3), (3, 2), (2, 0)):
                edge = Mock(SolidEdgeType="linear")
                edge.GetVertices.return_value = [points[i], points[j]]
                edges.append(edge)
            face = Mock(Tag=10 + len(result), SolidFaceType="plane", Color=1)
            face.GetEdges.return_value = edges
            result.append(face)
    return result


class Shell(TestCase):
    def setUp(self):
        self.nx = Mock()
        self.nx.Face.FaceType.Planar = "plane"
        self.nx.Edge.EdgeType.Linear = "linear"
        self.part = Mock()
        self.session = Mock()
        self.session.Parts.Work = self.part
        self.part.Tag = self.session.Parts.Display.Tag = 12
        self.part.PartUnits = self.nx.BasePart.Units.Millimeters
        self.uf = self.nx.UF.UFSession.GetUFSession.return_value
        self.uf.ModlGeneral.AskBoundingBox.return_value = [0, 0, 0, 20, 12, 5]
        self.mass = {1: [8, 1.2], 2: [8, 1.2]}
        self.uf.Modeling.AskMassProps3d.side_effect = lambda tags, *_: (
            self.mass[tags[0]], []
        )
        self.body = Mock(Tag=1, IsSolidBody=True)
        self.body.GetFaces.return_value = panels([0, 0, 0], [20, 12, 5])
        self.body.GetEdges.return_value = [Mock(Tag=i) for i in range(12)]
        other = Mock(Tag=2, IsSolidBody=True)
        other.GetFaces.return_value = []
        other.GetEdges.return_value = []
        self.part.Bodies = [self.body, other]
        self.before = ops.bodies(self.part)
        self.stamp = ops.snapshot(self.part, self.uf, self.before)
        self.b = self.part.Features.CreateShellBuilder.return_value
        self.b.RemovedFacesCollector = None
        self.b.CommitFeature.side_effect = self.commit
        self.collector = self.part.ScCollectors.CreateCollector.return_value
        self.top = self.body.GetFaces()[-1]
        self.collector.GetObjects.return_value = [self.top]
        self.params = dict(target="1", index=5, thickness=1)

    def commit(self, bottom=False, thickness=1):
        outside = panels([0, 0, 0], [20, 12, 5])
        inside = panels([thickness, 1, 0 if bottom else 1], [19, 11, 4 if bottom else 5])
        idx = 4 if bottom else 5
        outside[idx].GetEdges.return_value.extend(inside.pop(idx).GetEdges())
        self.body.GetFaces.return_value = outside + inside
        self.body.GetEdges.return_value = [Mock(Tag=i) for i in range(24)]
        self.mass[1] = [10.24, 0.48]
        return Mock()

    def apply(self):
        w.surface(ops, self.nx, self.part, "shell", self.params, self.stamp)

    def test_top(self):
        self.apply()
        self.assertIs(self.b.Body, self.body)
        self.assertEqual(self.b.Tolerance, 0.01)
        self.assertIs(self.b.RemovedFacesCollector, self.collector)
        self.assertIs(self.b.TgtPierceOption, False)
        self.assertEqual(self.b.DefaultThickness.RightHandSide, "1")
        self.part.ScRuleFactory.CreateRuleFaceDumb.assert_called_once_with([self.top])
        self.b.Destroy.assert_called_once()

    def test_read_order(self):
        faces = self.body.GetFaces()
        self.body.GetFaces.side_effect = [faces, faces[::-1], faces[::-1]]
        result = w.read(ops, self.nx, self.session, "nx_list_faces:1")
        self.assertEqual(result["faces"][5]["tag"], str(self.top.Tag))
        self.assertEqual(result["snapshot"], self.stamp)

    def test_stale_face(self):
        self.body.GetFaces().reverse()
        with self.assertRaisesRegex(ValueError, "shell face"):
            self.apply()
        self.part.Features.CreateShellBuilder.assert_not_called()

    def test_collector_mismatch(self):
        self.collector.GetObjects.return_value = []
        with self.assertRaisesRegex(RuntimeError, "selection"):
            self.apply()
        self.b.CommitFeature.assert_not_called()
        self.b.Destroy.assert_called_once()

    def test_wrong_opening(self):
        self.b.CommitFeature.side_effect = lambda: self.commit(bottom=True)
        with self.assertRaisesRegex(RuntimeError, "opening"):
            self.apply()

    def test_wall_position(self):
        self.b.CommitFeature.side_effect = lambda: self.commit(thickness=1.1)
        with self.assertRaisesRegex(RuntimeError, "thickness"):
            self.apply()

    def test_changed_other(self):
        def mutate():
            self.mass[2] = [8, 1.1]
            return self.commit()

        self.b.CommitFeature.side_effect = mutate
        with self.assertRaisesRegex(RuntimeError, "other solids"):
            self.apply()

    def test_bad_thickness(self):
        for t in (0.01, 5, 20):
            self.params["thickness"] = t
            with self.assertRaisesRegex(ValueError, "cavity"):
                self.apply()
        self.part.Features.CreateShellBuilder.assert_not_called()

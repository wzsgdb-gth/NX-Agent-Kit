from unittest import TestCase

import motion


class Motion(TestCase):
    def setUp(self):
        motion.register(self)
        self.key = self.nx_motion_setup()["study"]
        self.nx_motion_link(self.key, "ground", ["1"], True)
        self.nx_motion_link(self.key, "arm", ["2"])
        self.nx_motion_link(self.key, "slide", ["3"])

    def tool(self):
        def save(fn):
            setattr(self, fn.__name__, fn)
            return fn

        return save

    def arm(self):
        self.nx_motion_joint(
            self.key, "revolute", "ground", "arm", [1, 0, 0], [0, 0, 2]
        )
        self.nx_motion_driver(self.key, "arm", 90)

    def test_chain(self):
        self.arm()
        self.nx_motion_joint(
            self.key, "prismatic", "arm", "slide", [2, 0, 0], [1, 0, 0]
        )
        self.nx_motion_driver(self.key, "slide", 3)
        result = self.nx_motion_solve(self.key, "slide", [2, 0, 0], 1, 4)
        self.assertFalse(result["nx_executed"])
        self.assertEqual(len(result["samples"]), 5)
        self.assertEqual(result["samples"][0]["xyz_mm"], [2, 0, 0])
        for x, y in zip(result["samples"][-1]["xyz_mm"], [1, 4, 0], strict=True):
            self.assertAlmostEqual(x, y)

    def test_bad_joint(self):
        for a, b, axis in [
            ("arm", "slide", [0, 0, 1]),
            ("ground", "arm", [0, 0, 0]),
            ("arm", "ground", [0, 1, 0]),
        ]:
            with self.assertRaises(ValueError):
                self.nx_motion_joint(self.key, "revolute", a, b, [0, 0, 0], axis)
        self.assertEqual(self.nx_motion_setup()["joints"], 0)
        self.arm()
        with self.assertRaises(ValueError):
            self.nx_motion_joint(
                self.key, "prismatic", "ground", "arm", [0, 0, 0], [1, 0, 0]
            )

    def test_unconnected_and_missing_driver(self):
        self.arm()
        with self.assertRaises(ValueError):
            self.nx_motion_solve(self.key, "arm", [0, 0, 0], 1)
        self.nx_motion_joint(
            self.key, "prismatic", "arm", "slide", [0, 0, 0], [1, 0, 0]
        )
        with self.assertRaises(ValueError):
            self.nx_motion_solve(self.key, "arm", [0, 0, 0], 1)
        with self.assertRaises(ValueError):
            self.nx_motion_driver(self.key, "slide", float("nan"))
        self.nx_motion_driver(self.key, "slide", 0)
        for seconds, steps in [(0, 3), (1, 101), (float("nan"), 2)]:
            with self.assertRaises(ValueError):
                self.nx_motion_solve(self.key, "arm", [0, 0, 0], seconds, steps)

    def test_link_reset(self):
        with self.assertRaises(ValueError):
            self.nx_motion_link(self.key, "duplicate", ["2"])
        result = self.nx_motion_setup(True)
        self.assertEqual(result["links"], 0)
        with self.assertRaises(ValueError):
            self.nx_motion_link(self.key, "old", ["4"], True)

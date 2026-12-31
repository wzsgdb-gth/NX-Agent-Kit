import unittest
from unittest.mock import patch

import bridge_assist68 as assist


class Assist(unittest.TestCase):
    def setUp(self):
        self.row = dict(fingerprint="b"*64)
        self.proc = dict(pid=42, started="101")
        target = dict(status="selected", installation=self.row, process=self.proc)
        self.route = dict(target, binding="a"*64, build_key="c"*64)
        self.inspect = self.enterContext(patch.object(assist.bridge_route68, "inspect",
                                          return_value=dict(target, binding="d"*64)))
        self.resolve = self.enterContext(patch.object(assist.adapt_local, "resolve",
                                         return_value=(self.route, [])))
        self.stage = self.enterContext(patch.object(assist.agent_local, "run",
                                       return_value=dict(self.route, status="prepared")))

    def test_list_no_build(self):
        self.inspect.return_value = dict(status="ambiguous", candidates=[1, 2])
        self.assertEqual(assist.run("readonly", [])["status"], "ambiguous")
        self.resolve.assert_not_called()
        self.stage.assert_not_called()

    def test_scan_then_stage(self):
        result = assist.run("preview", [])
        self.stage.assert_not_called()
        self.assertEqual(assist.run("preview", [], binding=result["binding"])["status"], "prepared")
        self.stage.assert_called_once_with("preview", [], pid=42, started="101",
                                           fingerprint="b"*64, store=None)

    def test_wrong_build_or_channel(self):
        for opts in [dict(binding="e"*64), dict(store="tmp")]:
            with self.assertRaises(assist.agent_local.Stop):
                assist.run("readonly", [], **opts)
        self.stage.assert_not_called()

    def test_restarted_before_stage(self):
        self.resolve.return_value = dict(self.route, process=dict(pid=42, started="102")), []
        with self.assertRaises(assist.agent_local.Stop):
            assist.run("readonly", [], binding="a"*64)
        self.stage.assert_not_called()

    def test_changed_during_stage(self):
        self.stage.return_value = dict(self.route, build_key="f"*64)
        with self.assertRaises(assist.agent_local.Stop):
            assist.run("readonly", [], binding="a"*64)
        self.inspect.side_effect = [self.inspect.return_value, dict(status="stale")]
        with self.assertRaises(assist.agent_local.Stop):
            assist.run("readonly", [])

# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline grammar/recipe tests. No tasks, NX process or user source."""
import json
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import Mock

import compound69
import operation_info776 as info
import program776
import runtime774
import solid_ops


class OperationInfo(TestCase):
    def test_all_dispatches_have_compilable_examples(self):
        names = info.lookup()["operations"]
        expected = (set(compound69.PYTHON_OPS) | set(runtime774.CSHARP_ONLY_STEPS) | set(solid_ops.SHAPES)
                    | {"hole", "grid", "circle", "fillet", "chamfer", "extrude", "revolve"})
        self.assertEqual(set(names), expected)
        self.assertEqual(len(names), 26)
        for name in names:
            with self.subTest(name=name):
                row = info.nxak_operation_info(name)
                self.assertTrue(row["synthetic_example"])
                self.assertFalse(row["execution_verified"] or row["submitted"] or row["model_modified"])
                self.assertEqual(row, json.loads(json.dumps(row)))
                self.assertEqual(set(row["required"]), set(row["example_step"])-{"op"})
                later = row["position"] in ("after_base", "last_after_base")
                # The extra operation and scalar are syntax fixtures only. A compound
                # recipe validator cannot establish actual final geometry or volume.
                base = "emit('box', l=40, w=30, h=10)"
                cut = "emit('cylinder', d=1, h=2, mode='subtract')"
                steps = [base, row["emit_example"]] if later else [row["emit_example"], cut]
                params = program776.compile_plan("\n".join(steps+["expect(1)"]))
                self.assertEqual(params["steps"][int(later)], row["example_step"])
                for key in row["required"]:
                    fields = row["example_step"].copy()
                    del fields[key]
                    params["steps"][int(later)] = fields
                    with self.subTest(name=name, missing=key), self.assertRaises((ValueError, KeyError)):
                        program776.background_shapes.recipe(dict(shape="compound", params=params))

    def test_distinguishes_mode_and_hole_conditions(self):
        box = info.lookup("box")
        self.assertEqual(box["conditions"]["later_step_only"]["choices"], list(solid_ops.MODES))
        self.assertNotIn("mode", box["required"])
        hole = info.lookup("profile_hole")
        self.assertIn("diameter", hole["required"])
        self.assertNotIn("d", hole["required"])
        for form, key, value in (("counterbore", "head_depth", 2), ("countersink", "head_angle", 90)):
            rule = hole["conditions"]["form="+form]
            self.assertEqual(rule["required"], ["head_diameter", key])
            text = hole["emit_example"][:-1]+",form="+repr(form)+",head_diameter=8,"+key+"="+str(value)+")"
            program776.compile_plan(box["emit_example"]+"\n"+text+"\nexpect(1)")

    def test_lookup_cannot_mutate_catalog(self):
        row = info.lookup("face_draft")
        row["example_step"]["faces"][0]["point"][0] = -700
        self.assertEqual(info.lookup("face_draft")["example_step"]["faces"][0]["point"][0], 40)
        for name in ("../box", "Box", "exec", "surface_patch", True, None, {}):
            with self.assertRaises(ValueError):
                info.lookup(name)

    def test_optional_nested_and_empty_values(self):
        self.assertIn("regenerate", info.lookup("constrained_profile")["optional"])
        self.assertIn("holes=[]", info.lookup("extrude")["notes"])
        for name, suffix in (("constrained_profile",
                              ',regenerate={"points":[[0,0],[42,0],[42,30],[0,30]],"height":11})'),
                             ("extrude", ",holes=[])")):
            source = info.lookup(name)["emit_example"][:-1]+suffix
            result = program776.compile_plan(source+"\n"+info.lookup("hole")["emit_example"]+"\nexpect(1)")
            self.assertEqual(result["steps"][0]["op"], name)
        result = program776.compile_plan(
            'emit("path_sweep",points=[[0,0,0],[10,0,0]],od=4,id=0,bend_radii=[])\nexpect(40*pi)')
        self.assertEqual(result["steps"][0]["bend_radii"], [])

    def test_registration_and_limits(self):
        server = Mock()
        info.register(server)
        server.add_tool.assert_called_once_with(info.nxak_operation_info)
        self.assertEqual(info.lookup("prism")["engine"], "csharp")
        self.assertEqual(info.lookup("path_sweep")["engine"], "python")
        self.assertIn("bend_radii=[]", info.lookup("path_sweep")["notes"])
        self.assertIn("regenerate", info.lookup("constrained_profile")["notes"])
        self.assertEqual(info.lookup("detailed_thread")["position"], "last_after_base")


class GuideLookup(IsolatedAsyncioTestCase):
    async def test_formal_guide(self):
        import serve
        import optional_mcp
        app = serve.create("guide", None, None)
        schemas = {t.name: t.inputSchema for t in await app.list_tools()}
        self.assertIsNone(optional_mcp.schema_error("guide", schemas))
        _, listing = await app.call_tool("nxak_operation_info", {})
        self.assertEqual(listing["operations"], info.lookup()["operations"])
        _, detail = await app.call_tool("nxak_operation_info", {"operation": "profile_hole"})
        self.assertEqual(detail, info.lookup("profile_hole"))

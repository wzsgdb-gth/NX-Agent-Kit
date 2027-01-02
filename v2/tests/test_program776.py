# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Host-only plan expansion. These tests neither submit jobs nor start NX."""
import json
import math
from unittest import TestCase
from unittest.mock import patch

import program776 as program

BASE = "emit('box',l=40,w=30,h=10)\n"
HOLE = "emit('hole',x=8,y=8,d=4,top=10,depth=10,through=True)\n"
END = "expect(40*30*10-pi*2**2*10)\n"
GOOD = BASE + HOLE + END


class Program(TestCase):
    def reject(self, source, reason=".*"):
        with self.subTest(source=str(source)[:60]), self.assertRaisesRegex(ValueError, reason):
            program.compile_plan(source)

    def test_holes(self):
        plan = program.compile_plan("""# 环形孔组
n=6
h=10
center=(30,30)
emit("box",l=60,w=60,h=h)
for i in range(n):
    a=360*i/n
    emit("hole",x=center[0]+15*cosd(a),y=center[1]+15*sind(a),d=4,top=h,depth=h,through=True)
expect(60*60*h-n*pi*2**2*h)
""")
        self.assertEqual(len(plan["steps"]), 7)
        self.assertEqual(plan["steps"][1]["x"], 45)
        self.assertAlmostEqual(plan["steps"][4]["y"], 30)
        self.assertAlmostEqual(plan["expected_mm3"], 36000 - 240*math.pi)
        self.assertEqual(plan, json.loads(json.dumps(plan)))

    def test_native_hole(self):
        source = BASE + """p = [8, 8, 10]
emit('profile_hole',origin=p,axis=(0,0,-1),diameter=4,depth=p[2],through=True,form='simple')
""" + END
        result = program.compile_plan(source)
        self.assertEqual(result["steps"][1]["axis"], [0, 0, -1])
        self.assertEqual(result["steps"][1]["origin"], [8, 8, 10])

    def test_profile_vectors(self):
        plan = program.compile_plan("""length=sqrt(1600)
w=30
rect=[[0,0],[length,0],[length,w],[0,w]]
emit('extrude',vertices=rect,distance=10)
""" + HOLE + END)
        self.assertEqual(plan["steps"][0]["vertices"][2], [40, 30])

    def test_range_steps_and_math(self):
        source = BASE + """d=abs(-4)
r=degrees(radians(45))
v=40*30*10
for i in range(3,0,-1):
    x=(i+1)*5*tan(pi/4)
    emit("hole",x=x,y=r/3,d=d,top=10,depth=10,through=True)
    v=v-pi*d**2/4*10
expect(v)
"""
        plan = program.compile_plan(source)
        self.assertAlmostEqual(plan["steps"][1]["x"], 20)
        self.assertAlmostEqual(plan["expected_mm3"], 12000-120*math.pi)

    def test_submitted_only_to_validator(self):
        with patch.object(program.background_shapes, "recipe") as validate:
            plan = program.compile_plan(GOOD)
            validate.assert_called_once_with({"shape":"compound", "params":plan})
        self.reject(GOOD.replace("depth=10", "depth=-1"), "invalid_compound_recipe")
        self.reject(GOOD.replace("through=True", "through=1"), "invalid_compound_recipe")
        self.reject(GOOD.replace("hole", "unsafe"), "invalid_compound_recipe")
        self.reject(GOOD.replace("through=True", "through=True,path='abc'"), "invalid_compound_recipe")

    def test_no_dynamic_code(self):
        for statement in ("import os", "from math import pi", "x=object.attr", "x=pi.real",
                          "x=unknown(1)", "expect(5)", "return", "while True:\n    x=3",
                          "pass", "def x():\n    return 0", "emit(name,x=1)", "x=[1]*3",
                          "x=abs", "x=pi(2)", "x=[i for i in range(3)]", "a=b=3",
                          "x=f'{1}'", "x=1j", "x=[1,2][:]", "pi=5", "emit=5", "x=[1][-1]",
                          "x=1\nx+=1", "emit('box',**p)", "emit('box',op='sphere')",
                          "emit('box',l=3,l=4)", "assert False", "for x in range(0):\n    pass"):
            self.reject(statement + "\n" + GOOD)

    def test_final_expect_and_order(self):
        for source in (BASE+HOLE, END, BASE+END, HOLE+BASE+END, GOOD+END, GOOD+"x=4",
                       BASE+HOLE+"expect(-1)", BASE+HOLE+"expect(True)", BASE+HOLE+"expect(1,2)"):
            self.reject(source)

    def test_no_arithmetic_explosion(self):
        for expr in ("1e309", "1234567891234567891", "10**100000", "0**-1", "1/0",
                     "1/1e-300", "100**8*100", "tand(90)", "sin(1e10)", "sqrt(-1)", "True+1"):
            self.reject("x="+expr+"\n"+GOOD)

    def test_parser_budget(self):
        for source in (None, b"", [], {}, "", "\ud800", "\0", "#"+("值"*6000),
                       "x="+"("*40+"1"+")"*40, "x="+"-"*1200+"1", "x="+"-"*55+"1",
                       "x=1\n"*1300, "x=1\n"*900, "x="+"9"*512, "x=(", "x='unclosed"):
            self.reject(source if type(source) is not str or not source else source+"\n"+GOOD)

    def test_controls_and_line_endings(self):
        self.reject(" =\n3!\x00\n" + GOOD, "control_character")
        self.reject("#hidden\u202e\n" + GOOD, "control_character")
        self.reject("#hidden\rimport os\r" + GOOD)
        self.assertEqual(program.compile_plan(GOOD.replace("\n", "\r\n")), program.compile_plan(GOOD))

    def test_loop_limits(self):
        for head in ("for i in range(129)", "for i in range(0,1,0)", "for i in range(1.0)",
                     "for i in [1,2]", "for i in range(True)", "for i in range(0)"):
            self.reject(head+":\n    x=1\n"+GOOD)
        self.reject("for i in range(17):\n    for j in range(17):\n        a=i*j\n"+GOOD, "loop_limit")
        self.reject("for i in range(2):\n    i=1\n"+GOOD, "target")

    def test_shared_vectors_and_expanded_budget(self):
        init = "a=[" + "1,"*64 + "]\nb=[" + "a,"*64 + "]\n"
        self.reject(init+"emit('box',l=[b,b,b,b,b,b,b,b])\n"+HOLE+END, "instruction_limit")
        self.reject(init+"emit('box',l=[b,b,b])\n"+HOLE+END, "output_limit")
        self.reject("for i in range(128):\n    "+BASE+HOLE+END, "emit_shape")
        self.reject("a=[1]\nfor i in range(10):\n    a=[a]\nemit('box',l=a)\n"+HOLE+END, "vector_depth")

    def test_sketch_regeneration_and_straight_sweep(self):
        src = """v=[[0,0],[20,0],[20,10],[0,10]]
q={"points":[[0,0],[25,0],[25,12],[0,12]],"height":6}
emit("constrained_profile",points=v,height=4,regenerate=q)
expect(1800)"""
        profile = program.compile_plan(src)
        self.assertEqual(profile["steps"][0]["regenerate"]["height"], 6)
        self.reject(src.replace("regenerate=q", "regenerate=[q]"), "record_context")
        self.reject(src.replace("25,12", "26,12"))
        sweep = program.compile_plan("""emit("path_sweep",points=[[0,0,0],[30,0,0]],od=6,id=2,bend_radii=[])
expect(240*pi)""")
        self.assertEqual(sweep["steps"][0]["bend_radii"], [])

    def test_native_loft_record_layouts(self):
        result = program.compile_plan("""a={"at":0,"center":[0,0],"radius":3}
b={"at":6,"center":[0,1],"radius":1+1}
emit("section_loft", axis="Z", sections=[a,b])
expect(38*pi)
""")
        self.assertEqual(result["steps"][0]["sections"][1], dict(at=6, center=[0, 1], radius=2))
        result = program.compile_plan("""v=[[0,0],[10,0],[10,4],[0,4]]
emit("section_loft",axis="X",sections=[{"at":0,"vertices":v},{"at":5,"vertices":v}])
expect(200)
""")
        sections = result["steps"][0]["sections"]
        self.assertEqual(result, json.loads(json.dumps(result)))
        self.assertIsNot(sections[0]["vertices"], sections[1]["vertices"])
        self.assertEqual(sections[0]["vertices"][2], [10, 4])

    def test_native_draft_and_shell_records(self):
        draft = BASE + """x = 20
emit("face_draft",origin=[0,0,0],axis=[0,0,1],angle=2,
     faces=[{"normal":[0,-1,0],"point":[x,0,5]}])
expect(12000-40*50*tand(2))
"""
        self.assertEqual(program.compile_plan(draft)["steps"][1]["faces"][0]["point"], [20, 0, 5])
        shell = BASE + """w={"origin":[0,15,5],"axis":[1,0,0]}
emit("native_shell",thickness=1,openings=[],walls=[w])
expect(12000-38*28*8)
"""
        closed = program.compile_plan(shell)["steps"][1]
        self.assertEqual(closed["openings"], [])
        self.assertEqual(closed["walls"], [{"origin":[0,15,5], "axis":[1,0,0]}])
        opened = shell.replace("openings=[]", "openings=[[10,10,10]]").replace("28*8", "28*9")
        self.assertEqual(program.compile_plan(opened)["steps"][1]["openings"], [[10,10,10]])
        self.reject(opened.replace("[1,0,0]", "[0,0,0]"), "invalid_compound_recipe")

    def test_strict_numeric_record_literals(self):
        prefix = "x={'at':1,'vertices':[[0,0],[1,0],[0,1]]}\n"
        for expr in ("{}", "{'at':0}", "{'at':0,'at':1,'vertices':[]}",
                     "{'at':0,**x}", "{'at':1,'vertices':x}", "{'at':1,'vertices':[x,x,x]}",
                     "{'at':1,'vertices':[[0,0],[1,0],[0,True]]}", "{'at':1,'center':[0,0],'radius':'a'}",
                     "{'point':[0,0,0],'normal': [0,0,1], 'path':1}",
                     "{'a' 't':1,'center':[0,0],'radius':1}", "{k:1 for k in range(3)}",
                     "{1:1,'at':0}", "{'origin':[1,2,3],'axis':f(1)}", "x[0]", "x['at']",
                     "x.get('at')", "dict(x)", "x+1", "x()", "[]"):
            self.reject(prefix+"y="+expr+"\n"+GOOD)
        self.reject(prefix+BASE+"emit('native_shell',thickness=1,openings=[],walls=[x])\n"+END,
                    "record_context")
        self.reject(prefix+"emit('box',l=[x])\n"+HOLE+END, "record_context")
        self.reject(prefix+BASE+"emit('hole',**x)\n"+END)

    def test_record_limits(self):
        self.reject("x="+"{'at':1,'vertices':"*25+"0"+"}"*25+"\n"+GOOD, "nesting")
        self.reject("x={'at':0,'vertices':[[0,0],[1,0],[0,1]]}\n"
                    "for i in range(128):\n    x=[x]\n"
                    "emit('section_loft',axis='Z',sections=x)\nexpect(1)", "vector_depth")
        init = "v=[" + "[1,2],"*32 + "]\nx={'at':0,'vertices':v}\n"
        self.reject(init+"emit('section_loft',axis='Z',sections=["+"x,"*128+"])\nexpect(1)",
                    "output_limit")
        self.reject(init+"for i in range(128):\n    a=[x,x,x,x]\n"
                    "    emit('section_loft',axis='Z',sections=a)\nexpect(1)", "output_limit")

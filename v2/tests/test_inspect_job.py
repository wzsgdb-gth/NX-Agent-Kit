import ast
import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import background as bg
from p9 import inspect_job as inspect
from p9 import topology_journal
from serve import create


class InspectJob(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "nx"
        exe = self.root / "NXBIN/run_journal.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.key = "c" * 32
        self.job = bg.folder(self.key)
        self.job.mkdir(parents=True)
        self.original = self.job / "block.prt"
        self.original.write_bytes(b"original")
        self.digest = bg.artifact(self.job, "block.prt")
        self.dimensions = dict(l=40, w=30, h=20)
        (self.job / "saved.json").write_text(json.dumps({"request": self.dimensions}))
        bg.write(self.job, "completed", shape="box", dimensions_mm=self.dimensions,
                 artifact_sha256=self.digest)
        self.snap = dict(schema=1, units="mm", bounds_mm=[0, 0, 0, 40, 30, 20],
                         faces=[dict(id="f1", kind="other", bounds_mm=[0, 0, 0, 40, 30, 20],
                                     edge_ids=[])], edges=[])
        self.data = dict(snapshot=self.snap, volume_mm3=24000)

    def run_copy(self, cmd, **kwargs):
        directory = kwargs["cwd"]
        self.assertEqual(Path(cmd[1]).name, "topology_journal.py")
        self.assertNotEqual(directory, self.job)
        self.assertEqual(kwargs["env"]["NXAK_INSPECT_DIGEST"], self.digest)
        self.assertEqual((directory / "input.prt").read_bytes(), b"original")
        self.assertFalse(os.path.samefile(directory / "input.prt", self.original))
        (directory / "inspection.json").write_text(json.dumps(self.data))

    def test_projection_boundary_replay_on_three_planes(self):
        from section_probe776 import guarded_refine
        import background_shapes
        import projection776
        frames = [
            dict(origin=[0,0,0],axis=axis,up=up,offsets=[-2.,3.,8.,13.])
            for axis,up in [([0,0,1],[1,0,0]),([0,1,0],[1,0,0]),([1,0,0],[0,1,0])]]
        targets = [dict(image_sha256="1"*64,frame=f,occupied=[False,True,True,False],
                        bands_mm=[[-.1,.1],[9.9,10.1]]) for f in frames]
        bg.write(self.job,"completed",shape="box",dimensions_mm=self.dimensions,
                 artifact_sha256=self.digest,drawing_binding=dict(image_sha256="1"*64,plan_digest="2"*64))
        anomaly = None
        def fake(frame):
            rows = [dict(offset=x,intervals=[[0.,4.]] if 0 < x < 10 else [],
                         uncertain=False,reason="",error_mm=0.) for x in frame["offsets"]]
            for r in rows:
                if anomaly == "cross" and r["offset"] == -.75:
                    r.update(intervals=[],uncertain=True,reason="unresolved_gap",error_mm=None)
                if anomaly in ("hole","unknown") and r["offset"] == 5.5:
                    r["intervals"] = []
                    if anomaly == "unknown":
                        r.update(uncertain=True,reason="unresolved_gap",error_mm=None)
            return dict(method="uf_trace_bidirectional",units="mm",spec=frame,rows=rows,
                        uncertain=any(r["uncertain"] for r in rows),max_error_mm=0.,tolerance_mm=.0001)
        def measure(cmd,**kw):
            actual=json.loads(kw["env"]["NXAK_SECTION776"])["refine_projection"]
            self.assertEqual(actual,frames)
            self.data=guarded_refine(actual,fake)
            if anomaly == "cross":
                for frame,g in zip(actual,self.data):
                    g["cross"]=fake(dict(frame,axis=frame["up"],up=frame["axis"],offsets=[1.,3.]))
                    for r in g["cross"]["rows"]:
                        r["intervals"]=[[0.,10.]]
            self.run_copy(cmd,**kw)
        with patch.object(inspect.subprocess,"run",side_effect=measure) as launch:
            with self.assertRaises(ValueError):
                inspect.projection_job(self.root,self.key,[{k:v for k,v in targets[0].items()
                                                           if k!="bands_mm"}]+targets[1:])
            launch.assert_not_called()
            out=inspect.projection_job(self.root,self.key,targets)
            self.assertEqual(launch.call_count,1)
            self.assertEqual(out["counts"],dict(verified=6,mismatch=0,uncertain=0))
            self.assertEqual(out["scope"],"sampled_projection_edges")
            for report in out["reports"]:
                self.assertEqual(report["diagnostics"], dict(probe_count=22, exceptions=[]))
            self.assertEqual(out["projection_sha256"],background_shapes.digest(
                [projection776.validate_edges(s) for s in targets]))
            self.assertFalse(out["whole_drawing_verified"] or out["submitted"])
            self.assertFalse(out["verified"] or out["reference_bound"])
            self.assertEqual(out["status"],"sampled_match")
            import drawing_review775
            from tests.test_compound_drawing776 import document
            doc=document()
            doc.update(image_sha256="1"*64,projection_sha256=out["projection_sha256"])
            _,digest=drawing_review775.split(doc)
            raw=json.dumps(doc)
            calls=launch.call_count
            with self.assertRaises(ValueError):
                inspect.projection_job(self.root,self.key,targets,raw,digest)
            self.assertEqual(launch.call_count,calls)
            bg.write(self.job,"completed",shape="box",dimensions_mm=self.dimensions,
                     artifact_sha256=self.digest,drawing_binding=dict(image_sha256="1"*64,plan_digest=digest))
            checked=inspect.projection_job(self.root,self.key,targets,raw,digest)
            self.assertTrue(checked["verified"] and checked["reference_bound"])
            self.assertFalse(checked["transitions_unique_verified"])
            self.assertEqual(checked["guard_counts"],dict(verified=9, mismatch=0, uncertain=0))
            for anomaly, status in (("hole","mismatch"),("unknown","uncertain")):
                changed = inspect.projection_job(self.root,self.key,targets,raw,digest)
                self.assertEqual(changed["counts"]["verified"],6)
                self.assertEqual(changed["guard_counts"][status],3)
                self.assertEqual(changed["status"],status)
                self.assertFalse(changed["verified"] or changed["hypotheses"])
                self.assertTrue(all(item["status"]==status for item in changed["reports"]))
            anomaly = "cross"
            result = inspect.projection_job(self.root,self.key,targets,raw,digest)
            self.assertFalse(result["verified"])
            self.assertEqual(result["counts"]["uncertain"],3)
            for report in result["reports"]:
                self.assertEqual([r["boundary_mm"] for r in report["cross_sections"]],[0.,0.])
            launch.side_effect=self.run_copy
            missing = self.data[0].pop("cross")
            with self.assertRaises(ValueError):
                inspect.projection_job(self.root,self.key,targets,raw,digest)
            self.data[0]["cross"]=missing
            missing["spec"]["offsets"][0]=missing["rows"][0]["offset"]=1.25
            with self.assertRaises(ValueError):
                inspect.projection_job(self.root,self.key,targets,raw,digest)
            launch.side_effect=measure
            anomaly = None
            calls += 5
            targets[0]["bands_mm"]=[[1.4,1.6],[11.4,11.6]]
            with self.assertRaisesRegex(ValueError,"projection differs"):
                inspect.projection_job(self.root,self.key,targets,raw,digest)
            self.assertEqual(launch.call_count,calls+1)
            shifted=inspect.projection_job(self.root,self.key,targets)
            self.assertEqual(shifted["counts"]["mismatch"],2)
            self.assertNotEqual(out["projection_sha256"],shifted["projection_sha256"])
            self.data[-1]["guards"].pop()
            launch.side_effect=self.run_copy
            with self.assertRaises(ValueError):
                inspect.projection_job(self.root,self.key,targets)

    def test_diagnostics_distinguish_recovery_and_failed_witness(self):
        from section_probe776 import refine, verify_refinement
        frames = [dict(origin=[0,y,0],axis=[0,0,1],up=[1,0,0],offsets=[-2.,0.,1.,3.])
                  for y in (0,1)]
        def measure(frame):
            rows = []
            for x in frame["offsets"]:
                bad = x in (-1.,2.,1.75)
                rows.append(dict(offset=x, intervals=[[0.,1.]] if -1<x<2 and not bad else [],
                                 uncertain=bad, reason="containment_mismatch" if bad else "",
                                 error_mm=None if bad else 0.))
            return dict(method="uf_trace_bidirectional",units="mm",spec=frame,rows=rows,
                        uncertain=any(r["uncertain"] for r in rows),max_error_mm=0.,tolerance_mm=.0001)
        groups = refine(frames, measure)
        pairs = verify_refinement(frames, groups)
        diag = inspect._edge_diagnostics(frames[0],pairs[0],groups[0])
        recovered, failed = diag["exceptions"]
        self.assertEqual([(d["edge"],d["unresolved"]) for d in (recovered,failed)],[(1,False),(2,True)])
        self.assertEqual([p["offset_mm"] for p in failed["probes"] if p["material"] is None],[2.,1.75])
        self.assertEqual(failed["probes"][-2]["reason"],"containment_mismatch")
        self.assertEqual(diag["probe_count"],sum(len(d["probes"]) for d in diag["exceptions"]))

    def test_projection_bound_copy_and_drift(self):
        frames = [dict(origin=[0,y,0],axis=[0,0,1],up=[1,0,0],offsets=[2,45]) for y in (5,15)]
        targets = [dict(image_sha256="1"*64, frame=f, occupied=[True,False]) for f in frames]
        rows = [dict(offset=x,intervals=i,uncertain=False,reason="",error_mm=0.)
                for x,i in [(2,[[0,20]]),(45,[])]]
        self.data = [dict(method="uf_trace_bidirectional",units="mm",spec=f,rows=rows,
                          uncertain=False,max_error_mm=0.,tolerance_mm=.0001) for f in frames]
        def read(items):
            return inspect.projection_job(self.root,self.key,items)
        with patch.object(inspect.subprocess,"run",side_effect=self.run_copy) as launch:
            with self.assertRaises(ValueError):
                read(targets)
            bg.write(self.job,"completed",shape="box",dimensions_mm=self.dimensions,
                     artifact_sha256=self.digest,drawing_binding=dict(image_sha256="1"*64,plan_digest="2"*64))
            for invalid in (targets[:1], targets*2, [targets[0],dict(targets[1],image_sha256="3"*64)],
                            [targets[0],dict(targets[1],frame=dict(frames[0],axis=[0,0,-1]))]):
                with self.assertRaises(ValueError):
                    read(invalid)
            with self.assertRaises(ValueError):
                read([dict(targets[0],frame=dict(frames[0],offsets=[5e-8,1.])),
                      dict(targets[1],frame=dict(frames[0],origin=[2.00000005,5,0],offsets=[-2,45]))])
            launch.assert_not_called()
            out = read(targets)
            self.assertEqual(out["counts"],dict(verified=4,uncertain=0,mismatch=0))
            self.assertFalse(out["whole_drawing_verified"])
            self.assertEqual(out["artifact_sha256"], self.digest)
            targets[1]["occupied"].reverse()
            self.assertEqual(read(targets)["counts"]["mismatch"],2)
            self.data.reverse()
            with self.assertRaises(ValueError):
                read(targets)
            self.data.reverse()
            def drift(cmd,**kw):
                self.run_copy(cmd,**kw)
                self.original.write_bytes(b"changed")
            launch.side_effect = drift
            with self.assertRaises(ValueError):
                read(targets)

    def test_sections_bind_to_reopened_copy(self):
        spec = dict(origin=[0,1,0],axis=[1,0,0],up=[0,0,1],offsets=[2])
        row = dict(offset=2, intervals=[[0,40]], uncertain=False, reason="", error_mm=0.)
        self.data = dict(method="uf_trace_bidirectional",units="mm",spec=spec,rows=[row],
                         uncertain=False,max_error_mm=0.,tolerance_mm=.0001)
        with patch.object(inspect.subprocess,"run",side_effect=self.run_copy):
            evidence = inspect.section_job(self.root,self.key,spec)
            self.assertEqual(evidence["section"]["rows"],[row])
            self.assertEqual(evidence["artifact_sha256"],self.digest)
            expected = dict(image_sha256="1"*64,spec=spec,tolerance_mm=.01,
                            rows=[dict(offset=2,intervals=[[0,40]],evidence_id="A-A.1",estimated=False)])
            with self.assertRaisesRegex(ValueError, "original bound drawing"):
                inspect.section_job(self.root,self.key,spec,expected)
            bg.write(self.job,"completed",shape="box",dimensions_mm=self.dimensions,
                     artifact_sha256=self.digest,drawing_binding=dict(image_sha256="1"*64,plan_digest="2"*64))
            compared = inspect.section_job(self.root,self.key,spec,expected)
            self.assertTrue(compared["comparison"]["verified"])
            self.assertFalse(compared["whole_drawing_verified"])
            expected["rows"][0]["estimated"] = True
            self.assertFalse(inspect.section_job(self.root,self.key,spec,expected)["comparison"]["verified"])
            row["offset"] = 3
            with self.assertRaises(ValueError):
                inspect.section_job(self.root,self.key,spec)
        self.assertEqual(self.original.read_bytes(),b"original")

    def test_section_matrix_one_snapshot_and_no_partial_success(self):
        frames = [dict(origin=[0,y,0],axis=[1,0,0],up=[0,0,1],offsets=[2]) for y in (1,5)]
        expected = [dict(image_sha256="1"*64,spec=s,tolerance_mm=.01,
                         rows=[dict(offset=2,intervals=[[0,40]],evidence_id="A-A."+str(i),estimated=False)])
                    for i,s in enumerate(frames)]
        row = dict(offset=2, intervals=[[0,40]], uncertain=False, reason="", error_mm=0.)
        self.data = [dict(method="uf_trace_bidirectional",units="mm",spec=s,rows=[row],
                          uncertain=False,max_error_mm=0.,tolerance_mm=.0001) for s in frames]
        with patch.object(inspect.subprocess,"run",side_effect=self.run_copy) as run:
            with self.assertRaisesRegex(ValueError, "original drawing"):
                inspect.section_matrix_job(self.root,self.key,expected)
            run.assert_not_called()
            bg.write(self.job,"completed",shape="box",dimensions_mm=self.dimensions,
                     artifact_sha256=self.digest,drawing_binding=dict(image_sha256="1"*64,plan_digest="2"*64))
            summary = inspect.section_matrix_job(self.root,self.key,expected)
            run.assert_called_once()
            self.assertEqual(json.loads(run.call_args.kwargs["env"]["NXAK_SECTION776"]),frames)
            self.assertTrue(summary["verified"])
            self.assertFalse(summary["whole_drawing_verified"])
            self.data.reverse()
            with self.assertRaises(ValueError):
                inspect.section_matrix_job(self.root,self.key,expected)
            self.data.pop()
            with self.assertRaises(ValueError):
                inspect.section_matrix_job(self.root,self.key,expected)

    def sew_drawing(self):
        import drawing_review775 as review
        import sew776
        from tests.test_sew_plan776 import curved_box

        params = curved_box()
        request = dict(shape="surface_sew", params=params)
        sections, observed = [], []
        # The biquadratic roof has one raised central pole, +3*(1/2)^2 at its centre.
        for i, (axis, offset, end) in enumerate((([1,0,0], 3, 20), ([0,0,1], 10, 5.75))):
            spec = dict(origin=[0,0,2] if not i else [0,6,0], axis=axis,
                        up=[0,1,0] if not i else [1,0,0], offsets=[offset])
            sections.append(dict(spec=spec, image_sha256="1a"*32, tolerance_mm=.01, rows=[
                dict(offset=offset, intervals=[[0,end]], evidence_id="S."+str(i), estimated=False)]))
            observed.append(dict(method="uf_trace_bidirectional", units="mm", spec=spec,
                uncertain=False, max_error_mm=0., tolerance_mm=.0001, rows=[
                    dict(offset=offset, intervals=[[0,end]], uncertain=False, reason="", error_mm=0.)]))
        doc = dict(drawing=dict(title="Sewn roof", units="mm", assumptions=["Interpolated roof"]),
                   surface_sew=params, section_matrix=sections, image_sha256="1a"*32)
        digest = review.split(doc)[1]
        proof = dict(sew776._identity(sew776.validate(params)), expected_mm3=1280., volume_mm3=1280.,
                     tolerance_mm=.001, max_error_mm=0., input_kind="sheet",
                     body_preference="solid", output_multiple_sheets=False, unsewn_count=0)
        (self.job / "model.prt").write_bytes(b"original")
        (self.job / "request.json").write_text(json.dumps(request))
        (self.job / "saved.json").write_text(json.dumps(dict(request=request, volume_mm3=1280., surface=proof)))
        (self.job / "reopened.json").write_text(json.dumps(dict(
            sha256=self.digest, request_digest=bg.shapes.digest(request), surface=proof)))
        bg.write(self.job, "completed", shape="surface_sew", channel="python", dimensions_mm=params,
                 artifact_sha256=self.digest, volume_mm3=1280., reopened=True, surface=proof,
                 drawing_binding=dict(image_sha256="1a"*32, plan_digest=digest))
        return lambda: inspect.inspect_drawing(self.root, self.key, json.dumps(doc), digest), observed

    def test_sew_scope_and_sample_mismatch(self):
        query, samples = self.sew_drawing()
        with patch.object(inspect, "_read_snapshot", return_value=samples) as read:
            report = query()
            self.assertEqual(read.call_args.args[2], self.digest)
            self.assertTrue(report["submission_bound"])
            self.assertFalse(report["whole_drawing_verified"] or report["drawing_verified"])
            check = report["drawing_check"]
            self.assertTrue(check["verified"])
            self.assertEqual(check["assumptions"], ["Interpolated roof"])
            self.assertEqual(check["surface"]["volume_mm3"], 1280.)
            samples[1]["rows"][0]["intervals"] = [[0,5]]
            check = query()["drawing_check"]
            self.assertFalse(check["verified"])
            self.assertTrue(check["issues"])

    def test_sew_requires_bound_unchanged_receipts(self):
        query, samples = self.sew_drawing()
        with patch.object(inspect, "_read_snapshot", return_value=samples) as read:
            for name, field in (("status","drawing_binding"), ("status","reopened"),
                                ("request","shape"), ("reopened","request_digest"),
                                ("reopened","sha256"), ("reopened","surface")):
                path = self.job / (name + ".json")
                original = path.read_bytes()
                forged = json.loads(original)
                if field == "drawing_binding":
                    del forged[field]
                elif field == "surface":
                    forged[field]["unsewn_count"] = 1
                else:
                    forged[field] = False
                path.write_text(json.dumps(forged))
                with self.subTest(name=name, field=field), self.assertRaises(ValueError):
                    query()
                path.write_bytes(original)
            read.assert_not_called()

    def test_sew_rejects_swapped_snapshot(self):
        query, samples = self.sew_drawing()
        with patch.object(inspect, "_read_snapshot", return_value=samples):
            raw = inspect.section_matrix_job
            def swap(*args):
                report = raw(*args)
                return dict(report, artifact_sha256="3"*64)
            with patch.object(inspect, "section_matrix_job", side_effect=swap), self.assertRaises(ValueError):
                query()

    def compound_drawing(self, **declarations):
        import drawing_review775 as review
        frames = [dict(origin=[0,y,0],axis=[1,0,0],up=[0,0,1],offsets=[2]) for y in (1,6)]
        sections, observations = [], []
        for i, frame in enumerate(frames):
            intervals = [[0,8],[12,20]] if i else [[0,20]]
            sections.append(dict(spec=frame,image_sha256="1"*64,tolerance_mm=.01,rows=[
                dict(offset=2,intervals=intervals,evidence_id="A-A."+str(i),estimated=False)]))
            observations.append(dict(method="uf_trace_bidirectional",units="mm",spec=frame,
                uncertain=False,max_error_mm=0.,tolerance_mm=.0001,rows=[
                    dict(offset=2,intervals=intervals,uncertain=False,reason="",error_mm=0.)]))
        params = dict(steps=[dict(op="box",l=20,w=12,h=5),dict(op="cylinder",d=4,h=7,
                      origin=[10,6,-1],dir=[0,0,1],mode="subtract")],expected_mm3=1137.1681469282041)
        doc = dict(drawing=dict(title="Machined plate",units="mm",dimensions=[
            dict(id="width",value=12,estimated=False,refs=[[1,"w"]]),
            dict(id="bore",value=4,estimated=False,refs=[[2,"d"]])]),
            compound=params,section_matrix=sections,image_sha256="1"*64)
        doc["drawing"].update(declarations)
        raw = " "*26000 + json.dumps(doc)
        digest = review.split(doc)[1]
        request = dict(shape="compound",params=params)
        (self.job / "request.json").write_text(json.dumps(request))
        (self.job / "model.prt").write_bytes(b"original")
        volume = params["expected_mm3"]
        (self.job / "saved.json").write_text(json.dumps(dict(request=request,volume_mm3=volume)))
        bg.write(self.job,"completed",shape="compound",channel="python",dimensions_mm=params,
                 artifact_sha256=self.digest,volume_mm3=volume,
                 drawing_binding=dict(image_sha256="1"*64,plan_digest=digest))
        def query():
            return inspect.inspect_drawing(self.root,self.key,raw,digest)
        return query,observations,volume

    def test_declared_levels_mandatory_even_if_volume_and_sections_match(self):
        query, observations, volume = self.compound_drawing(levels=[
            dict(id="floor", z_mm=5, tolerance_mm=.02, estimated=False)])
        status = dict(bg.status(self.key,True),reopened=True,reopened_mm3=volume)
        face = dict(kind="Planar", uf_type=22, axis=[0,0,1], point=[1,1,5], sign=1,
                    bounds=[0,0,5,20,12,5])
        survey = dict(volume_mm3=volume,body_count=1,consistency_faults=0,units="mm",
                      bounds_mm=[0,0,0,20,12,5], faces=[face])
        for z in (5, 4):
            face["bounds"][2] = face["bounds"][5] = face["point"][2] = z
            with patch.object(bg,"status",return_value=status), patch.object(
                    inspect, "_read_snapshot", side_effect=[survey,observations]) as read:
                report = query()["drawing_check"]
                self.assertEqual(read.call_count, 2)
                self.assertTrue(report["section_matrix"]["verified"])
                self.assertEqual(report["levels"]["verified"], z == 5)
                self.assertEqual(report["verified"], z == 5)

    def test_compound_drawing_reopens_and_checks_sampled_sections_only(self):
        query,observations,volume = self.compound_drawing()
        survey = dict(volume_mm3=volume,body_count=1,consistency_faults=0)
        with patch.object(inspect,"_read_snapshot",side_effect=[survey,observations]) as read:
            result = query()
            self.assertEqual(read.call_count,2)
            self.assertEqual(read.call_args.kwargs["section"],[s["spec"] for s in observations])
        self.assertTrue(result["submission_bound"] and result["drawing_check"]["verified"])
        self.assertEqual(result["scope"],"declared_dimensions_and_sections")
        self.assertFalse(result["drawing_verified"] or result["whole_drawing_verified"])
        self.assertFalse(result["drawing_check"]["image_verified"] or result["retry_allowed"])
        self.assertEqual(result["measurements"]["volume_source"],"reopened_survey")
        status = dict(bg.status(self.key,True),reopened=True,reopened_mm3=volume)
        observations[1]["rows"][0]["intervals"] = [[0,20]]
        with patch.object(bg,"status",return_value=status), \
                patch.object(inspect,"_read_snapshot",return_value=observations) as read:
            check = query()["drawing_check"]
            read.assert_called_once()
            self.assertFalse(check["verified"] or check["ok"])
            self.assertEqual(check["section_matrix"]["status"],"mismatch")

    def test_compound_drawing_requires_stable_bound_request_and_volume(self):
        query,observations,volume = self.compound_drawing()
        good = dict(bg.status(self.key,True),reopened=True,reopened_mm3=volume)
        missing = dict(good)
        del missing["drawing_binding"]
        with patch.object(inspect,"_read_snapshot") as read, patch.object(bg,"status") as status:
            for bad in (missing,dict(good,task_id="2"*32),dict(good,reopened_mm3=volume+.1),
                        dict(good,volume_mm3=volume+.1),dict(good,expected_mm3=volume+.1),
                        dict(good,drawing_binding=dict(good["drawing_binding"],image_sha256="2"*64))):
                status.return_value = bad
                with self.assertRaises(ValueError):
                    query()
            read.assert_not_called()
            read.return_value = observations
            status.side_effect = [good,good,good,dict(good,artifact_sha256="2"*64)]
            with self.assertRaisesRegex(ValueError,"identity changed"):
                query()
            status.side_effect = None
            status.return_value = good
            def change_request(*args,**kwargs):
                (self.job / "request.json").write_text("{}")
                return observations
            read.side_effect = change_request
            with self.assertRaisesRegex(ValueError,"identity changed"):
                query()
            read.reset_mock()
            with self.assertRaisesRegex(ValueError,"original bound drawing"):
                query()
            read.assert_not_called()

    def test_reopened_expressions_must_match(self):
        from types import SimpleNamespace
        for kind in ("native_hub", "native_shaft"):
            path = Path(__file__).resolve().parents[1] / "examples" / (kind.replace("_", "-") + ".json")
            sample, = json.loads(path.read_bytes())
            p = sample["params"]
            dims = {"nxak_" + k: v for k, v in p.items()}
            formulas = {"nxak_height": "nxak_plate + nxak_rise"}
            if kind == "native_shaft":
                dims.update(nxak_mid=40, nxak_height=80)
                formulas = {"nxak_mid": "nxak_l1+nxak_l2", "nxak_height": "nxak_mid+nxak_l3"}
            else:
                dims.update(nxak_height=28)
            expressions = [SimpleNamespace(Name=k, NumberValue=v, RightHandSide=formulas.get(k))
                           for k, v in dims.items()]
            expressions.append(SimpleNamespace(Name="p9"))
            rows = topology_journal.expression_snapshot(SimpleNamespace(Expressions=expressions))
            self.assertEqual(set(rows), set(dims))
            vol = bg.shapes.recipe(sample)[2]
            result = dict(state="completed", artifact_integrity="matched", dimensions_mm=p,
                          expected_mm3=vol, shape=kind, artifact_sha256=self.digest)
            data = dict(snapshot=self.snap, volume_mm3=vol, expressions=rows)
            with patch.object(bg, "status", return_value=result), patch.object(
                    inspect, "_read_snapshot", return_value=data) as read:
                self.assertEqual(inspect.inspect_job(self.root, self.key)["expressions"], rows)
                self.assertTrue(read.call_args.kwargs["native"])
                for invalid in (dict(mm=True), dict(mm=1), dict(mm=float("nan")),
                                dict(mm=dims["nxak_height"], formula=str(dims["nxak_height"]))):
                    data["expressions"] = dict(rows, nxak_height=invalid)
                    with self.assertRaises(ValueError):
                        inspect.inspect_job(self.root, self.key)
                data.pop("expressions")
                with self.assertRaises(ValueError):
                    inspect.inspect_job(self.root, self.key)

    def test_tool_inspects_only_a_copy(self):
        server = create("background", self.root, None)
        with patch.object(inspect.subprocess, "run", side_effect=self.run_copy):
            result = asyncio.run(server.call_tool("nx_background_inspect", {"task_id": self.key}))[1]
        self.assertEqual(result["scope"], "reopened_copy")
        self.assertEqual(result["volume_mm3"], 24000)
        self.assertNotIn("rims", result)
        self.assertFalse(list(self.job.parent.parent.glob("inspect-*")))
        self.assertEqual(self.original.read_bytes(), b"original")

    def test_unsupported_input_before_launch(self):
        with patch.object(inspect.subprocess, "run") as launch:
            for args in [(8, None), (None, 4), (True, 1), (8, 0), (8, 33),
                         (float("nan"), 4), (8, 4, "left")]:
                with self.assertRaises(ValueError):
                    inspect.inspect_job(self.root, self.key, *args)
            with self.assertRaises(ValueError):
                inspect.inspect_job(self.root, "../model.prt")
            bg.write(self.job, "completed", shape="box", dimensions_mm=self.dimensions)
            with self.assertRaises(ValueError):
                inspect.inspect_job(self.root, self.key)
            launch.assert_not_called()

    def test_source_changed_during_inspection(self):
        def changed(*args, **kwargs):
            self.run_copy(*args, **kwargs)
            self.original.write_bytes(b"modified")

        with patch.object(inspect.subprocess, "run", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "artifact changed"):
                inspect.inspect_job(self.root, self.key)

    def test_missing_or_invalid_output(self):
        with patch.object(inspect.subprocess, "run"):
            with self.assertRaisesRegex(ValueError, "Missing inspection"):
                inspect.inspect_job(self.root, self.key)
        with patch.object(inspect.subprocess, "run", side_effect=self.run_copy):
            self.data["volume_mm3"] = 1
            with self.assertRaisesRegex(ValueError, "volume"):
                inspect.inspect_job(self.root, self.key)
            self.snap["units"] = "inch"
            with self.assertRaisesRegex(ValueError, "millimeter"):
                inspect.inspect_job(self.root, self.key)
        self.assertFalse(list(self.job.parent.parent.glob("inspect-*")))

    def test_nx_journal_compatible(self):
        ast.parse(Path(topology_journal.__file__).read_text(encoding="utf8"),
                  feature_version=(3, 7))

    def test_comparison_uses_coordinates_instead_of_local_ids(self):
        def report(xs):
            return dict(bounds_mm=[0, 0, 0, 100, 60, 20], fingerprint=str(sorted(xs)),
                        volume_mm3=100, rims=[
                            dict(edge_id="e"+str(i), center_mm=[x, 30, 20])
                            for i, x in enumerate(xs)])

        delta = inspect._changes(report([20, 80]), report([80.0001, 25]))
        self.assertTrue(delta["fingerprint_changed"])
        self.assertFalse(delta["bounds_changed"])
        self.assertEqual(delta["unchanged_centers"], 1)
        self.assertEqual(delta["removed_centers_mm"], [[20, 30, 20]])
        self.assertEqual(delta["added_centers_mm"], [[25, 30, 20]])
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            inspect._changes(report([20, 80]), report([19.9992, 20.0008]))

    def test_both_sources_checked_before_and_after(self):
        with patch.object(inspect, "inspect_job") as launch:
            with self.assertRaises(ValueError):
                inspect.compare_holes(self.root, self.key, self.key, 8, 4)
            with self.assertRaises(ValueError):
                inspect.compare_holes(self.root, self.key, "d" * 32, 8, 4)
            launch.assert_not_called()
            original = {"artifact_integrity": "matched", "artifact_sha256": self.digest}
            changed = dict(original, artifact_sha256="different")
            with patch.object(bg, "status", side_effect=[original, original, changed, original]):
                with self.assertRaisesRegex(ValueError, "Input changed"):
                    inspect.compare_holes(self.root, self.key, "d" * 32, 8, 4)

    def test_edge_length_excludes_trimmed_arc_with_full_bounds(self):
        from types import SimpleNamespace as Obj
        nx = Obj(Edge=Obj(EdgeType=Obj(Linear=1, Circular=2)),
                 Face=Obj(FaceType=Obj(Planar=1, Cylindrical=2)))
        edge = Obj(Tag=1, SolidEdgeType=2, GetLength=lambda: 22.0)
        face = Obj(Tag=2, SolidFaceType=1, GetEdges=lambda: [edge])
        body = Obj(Tag=3, GetFaces=lambda: [face], GetEdges=lambda: [edge])
        uf = Obj(ModlGeneral=Obj(AskBoundingBox=lambda tag: [-4, -4, 0, 4, 4, 0]))
        self.assertEqual(topology_journal.extract(nx, uf, body)["edges"][0]["kind"], "other")
        edge.GetLength = lambda: 8 * 3.141592653589793
        self.assertEqual(topology_journal.extract(nx, uf, body)["edges"][0]["kind"], "circle")

    def test_select_reopens_and_refuses_an_old_fingerprint(self):
        from p9.fingerprint import geometry_fingerprint

        server = create("background", self.root, None)
        expected = geometry_fingerprint(self.snap)
        request = dict(task_id=self.key, expected_fingerprint=expected,
                       intent=dict(kind="end_plane", side="top"))
        self.snap["faces"][0].update(kind="plane", bounds_mm=[0, 0, 20, 40, 30, 20])
        from mcp.server.fastmcp.exceptions import ToolError
        with patch.object(inspect.subprocess, "run", side_effect=self.run_copy):
            with self.assertRaisesRegex(ToolError, "fingerprint mismatch"):
                asyncio.run(server.call_tool("nx_background_select", request))

    def test_mixed_fixture_uses_embedded_python_syntax(self):
        from p9 import bore_fixture

        ast.parse(Path(bore_fixture.__file__).read_text(encoding="utf8"),
                  feature_version=(3, 7))

"""Acceptance counterexamples. All fixtures are local and synthetic."""
import copy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_delivery import contract_example, observation
import delivery_contract as design
import delivery_model as model
import delivery_samples as samples
import source_analysis


class Counterexamples(unittest.TestCase):
    def test_canonical_and_aliased_routes(self):
        for line in ['router.get("/a", handler)', 'routesV2.get("/a", handler)', "routesV2['get'](\n '/a', handler)",
                     "custom . post ( '/b', handler)", "v1.patch(`/c`, handler)"]:
            self.assertEqual(source_analysis.signals(Path("a.ts"), line).get("entry"), [1])
        self.assertNotIn("entry", source_analysis.signals(Path("a.ts"), 'cache.get("x")'))

    def test_success_at_both_bounds(self):
        d, p = contract_example()
        p["interfaces"]["F2"]["request"]["properties"]["value"]["maxLength"] = 4
        p["cases"]["C3"].update(body={"value":"xx"}, data={"size":2})
        for cid, size in [("C5",1), ("C6",4)]:
            with self.assertRaisesRegex(ValueError, "D06"):
                design.contract(d,p)
            d["use-cases"][cid] = dict(d["use-cases"]["C3"])
            p["cases"][cid] = dict(p["cases"]["C3"], body={"value":"x"*size}, data={"size":size})
        result = design.contract(d,p)
        self.assertIn("F2-invalid-value.~long", result["suite"])

    def test_workload_covers_each_safe_success(self):
        d,p = contract_example()
        suite = design.contract(d,p)["suite"]
        suite["C5"] = dict(suite["C3"],body={"value":"xxxx"},data={"size":4})
        self.assertEqual(samples.workload(suite,{"peak_rps":2})["targets"],["C3","C5"])

    def test_custom_recovery_order_and_binding(self):
        data,_ = contract_example()
        data["risk-register"] = {"X2":dict(module="M2",trigger="temporary failure",dependencies=[])}
        data["nonfunctional-requirements"] = {}
        keys = ["C3","C4","C5"]
        suite = {k:dict(feature="F2",method="POST",path="/v1/a",body={},headers={}) for k in keys}
        ctx = SimpleNamespace(data=data,suite=suite)
        item = dict(run="sample",trigger="temporary failure",before=200,during=503,restored=200,verified=True)
        calls = {k:dict(response=dict(status=v,headers={"X-Request-Id":k}),sequence=i,started_ns=10*i+1,ended_ns=10*i+7)
                 for i,(k,v) in enumerate(zip(keys,[200,200,503]))}
        raw = dict(runtime=dict(id="sample",calls=calls),measure={"X2":item})
        with patch.object(model,"special",return_value={"X2":{}}):
            with self.assertRaisesRegex(ValueError,"V08"):
                model.quality(ctx,raw,{})
            item["cases"] = keys
            with self.assertRaisesRegex(ValueError,"V08"):
                model.quality(ctx,raw,{})
            calls["C4"]["response"]["status"] = 503
            calls["C5"]["response"]["status"] = 200
            model.quality(ctx,raw,{})
            for bad in (["C3","C4","C3"],["C5","C4","C3"]):
                item["cases"] = bad
                with self.assertRaisesRegex(ValueError,"V08"):
                    model.quality(ctx,raw,{})
            item["cases"] = keys
            suite["C5"]["path"] = "/different"
            with self.assertRaisesRegex(ValueError,"V08"):
                model.quality(ctx,raw,{})

    def test_query_extrema_and_nullable_array_members(self):
        d,p = contract_example()
        spec = p["interfaces"]["F2"]
        spec["parameters"] = {"query":{"qty":dict(type="integer",minimum=1,maximum=9)}}
        for row in p["cases"].values():
            row["path"] += "?qty=5"
        with self.assertRaisesRegex(ValueError,"D06"):
            design.contract(d,p)
        for cid,qty in [("C5",1),("C6",9)]:
            d["use-cases"][cid] = dict(d["use-cases"]["C3"])
            p["cases"][cid] = dict(p["cases"]["C3"],path=f"/v1/size?qty={qty}")
        schema = dict(type="array",description="items",items=dict(type="integer",description="value",
                      nullable=True,minimum=1,maximum=5))
        spec["request"] = design.obj({"values":schema})
        for cid,row in p["cases"].items():
            row["body"] = {"values":[None,1,5] if cid!="C4" else [0]}
        results = design.contract(d,p)
        op = results["openapi"]["paths"]["/v1/size"]["post"]
        field = op["requestBody"]["content"]["application/json"]["schema"]["properties"]["values"]
        self.assertEqual(field["items"]["type"],["integer","null"])
        self.assertEqual(results["openapi"]["openapi"],"3.1.0")
        from delivery_fields import property_checks
        suite = results["suite"]
        property_checks(results["openapi"],suite,results["mapping"])
        suite.pop("F2-invalid-values.0.~high")
        with self.assertRaisesRegex(ValueError,"D09"):
            property_checks(results["openapi"],suite,results["mapping"])

    def test_no_recovery_from_a_normal_write(self):
        ctx = SimpleNamespace(suite={"C3":{"feature":"F2"}})
        risk = dict(trigger="database unavailable",module="M2",dependencies=["D1"])
        item = dict(trigger=risk["trigger"],dependency="D1",cases=["C3"],before="a",during="b",restored="a")
        with self.assertRaisesRegex(ValueError,"V08"):
            model.check_recovery(ctx,dict(calls={"C3":{}}),risk,item,"X2")

    def test_persistent_restore_real_file_and_cleanup(self):
        from tempfile import TemporaryDirectory
        import os
        import hashlib
        import delivery_recovery as drill
        with TemporaryDirectory() as tmp:
            project = Path(tmp).resolve()
            root = project/"acceptance"
            root.mkdir()
            store = project/"probe.dat"
            store.write_bytes(b"baseline")
            program = """import json,sys,hashlib,os
from pathlib import Path
d=json.load(sys.stdin)
store=Path(os.environ["TEST_STATE"])
op=d["action"]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
if op=="apply":store.write_bytes(b"changed")
if op=="restore":store.write_bytes(Path(d["images"]["D1"]).read_bytes())
print(json.dumps(dict(action=op,run=d["run"],isolated=True,observed={"D1":sha(store)},migrations=[],
    backup=None if op=="legacy" else {k:sha(Path(v)) for k,v in d["images"].items()})))
"""
            (root/"recovery.py").write_text(program,encoding="utf8")
            (root/"legacy.py").write_text(program.replace('if op=="apply":store.write_bytes(b"changed")',
                                               'assert op=="legacy"'),encoding="utf8")
            spec = dict(kind="file",env="TEST_STATE",target="")
            plan = dict(shared_files=["acceptance/recovery.py","acceptance/legacy.py"],interfaces={},
                        witnesses={"D1":spec},operations=dict(backup="copy",restore="restore",
                        readiness="read",migrations={},drill=dict(timeout_s=20,targets=["D1"])))
            suite = {"C3":dict(writes=["D1"])}
            with patch.dict(os.environ,TEST_STATE=str(store)):
                calls = {"C3":dict(independent=dict(cleanup={"D1":samples.snapshot(spec)}))}
                record = drill.capture(plan,project,"job",suite,calls)
                self.assertTrue(drill.verify(plan,record,"job",calls,suite)["applicable"])
                self.assertEqual(record["images"]["D1"]["image"],hashlib.sha256(b"baseline").hexdigest())
                for action in ("backup","apply","restore","legacy"):
                    bad = copy.deepcopy(record)
                    bad["steps"][action]["receipt"]["observed"]["D1"]="invented"
                    with self.assertRaisesRegex(ValueError,"H07"):
                        drill.verify(plan,bad,"job",calls,suite)
                (root/"recovery.py").write_text(program.replace('if op=="apply":','if op=="backup":'),encoding="utf8")
                with self.assertRaisesRegex(ValueError,"H07 backup"):
                    drill.capture(plan,project,"other",suite,calls)
                self.assertEqual(store.read_bytes(),b"baseline")
                with self.assertRaisesRegex(ValueError,"target differs"):
                    drill.capture(plan,project,"wrong",suite,{})
                unsafe = program.replace("isolated=True","isolated=False").replace(
                    'if op=="apply":store.write_bytes(b"changed")',
                    'if op!="backup":Path("unexpected").touch()')
                (root/"recovery.py").write_text(unsafe,encoding="utf8")
                with self.assertRaisesRegex(ValueError,"receipt backup"):
                    drill.capture(plan,project,"unconfirmed",suite,calls)
                self.assertFalse((root/"unexpected").exists())
                (root/"recovery.py").write_text(program,encoding="utf8")
                (root/"legacy.py").write_text(program.replace('if op=="apply":','if op=="legacy":'),encoding="utf8")
                with self.assertRaisesRegex(ValueError,"H10 legacy"):
                    drill.capture(plan,project,"changed",suite,calls)
                self.assertEqual(store.read_bytes(),b"baseline")

    def test_migration_drill_sqlite_and_external_readback(self):
        import os
        import sqlite3
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from tempfile import TemporaryDirectory
        from contextlib import closing
        import delivery_recovery as drill
        with TemporaryDirectory() as tmp:
            project = Path(tmp).resolve()
            root = project/"acceptance"
            root.mkdir()
            db,queue = project/"test.sqlite",project/"queue"
            with closing(sqlite3.connect(db)) as conn:
                conn.execute("CREATE TABLE items (id INTEGER)")
            queue.write_bytes(b"ready")

            class Reader(BaseHTTPRequestHandler):
                def do_GET(self):
                    self.send_response(200 if self.path=="/state" else 404)
                    self.end_headers()
                    self.wfile.write(queue.read_bytes())

                def log_message(self,*args):
                    pass

            service = HTTPServer(("127.0.0.1",0),Reader)
            worker = threading.Thread(target=service.serve_forever,daemon=True)
            worker.start()
            try:
                readback = """import hashlib,json,os,sqlite3,sys
from pathlib import Path
data=json.load(sys.stdin)
db,queue=Path(os.environ["TEST_DB"]),Path(os.environ["TEST_QUEUE"])
def sha(raw):return hashlib.sha256(raw).hexdigest()
def receipt(images):
    conn=sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)
    rows=conn.execute("SELECT * FROM items").fetchall()
    schema=conn.execute("SELECT type,name,sql FROM sqlite_master WHERE tbl_name='items' ORDER BY type,name").fetchall()
    conn.close()
    actual={"D1":sha(repr((schema,sorted(map(repr,rows)))).encode()),"D2":sha(queue.read_bytes())}
    print(json.dumps(dict(action=data["action"],run=data["run"],isolated=True,observed=actual,
          migrations=["migrations/add.sql"],backup=images)))
"""
                (root/"legacy.py").write_text(readback+'assert "images" not in data\nreceipt(None)',encoding="utf8")
                (root/"recovery.py").write_text(readback+"""
images={k:Path(v) for k,v in data["images"].items()}
if data["action"]=="backup":images["D2"].write_bytes(queue.read_bytes())
if data["action"]=="apply":
    conn=sqlite3.connect(db)
    conn.execute("ALTER TABLE items ADD COLUMN label TEXT")
    conn.commit()
    conn.close()
    queue.write_bytes(b"pending")
if data["action"]=="restore":
    db.write_bytes(images["D1"].read_bytes())
    queue.write_bytes(images["D2"].read_bytes())
receipt({k:sha(v.read_bytes()) for k,v in images.items()})
""",encoding="utf8")
                specs = {"D1":dict(kind="sqlite",env="TEST_DB",target="items"),
                         "D2":dict(kind="http",env="TEST_PORT",target="/state")}
                path = "migrations/add.sql"
                plan = dict(shared_files=[path,"acceptance/recovery.py","acceptance/legacy.py"],interfaces={},
                            witnesses=specs,operations=dict(backup="copy",restore="restore",readiness="read",
                            migrations={path:"restore snapshot"},drill=dict(timeout_s=20,targets=sorted(specs))))
                with patch.dict(os.environ,TEST_DB=str(db),TEST_PORT=str(service.server_port),TEST_QUEUE=str(queue)):
                    before = {k:samples.snapshot(v) for k,v in specs.items()}
                    calls = {"C1":dict(independent={}),"C2":dict(independent=dict(cleanup=before))}
                    proof = drill.capture(plan,project,"trial",{},calls)
                    self.assertTrue(drill.verify(plan,proof,"trial",calls,{})["applicable"])
                    self.assertEqual(before,{k:samples.snapshot(v) for k,v in specs.items()})
                    proof["steps"]["apply"]["receipt"]["migrations"]=[]
                    with self.assertRaisesRegex(ValueError,"H07 recovery receipt"):
                        drill.verify(plan,proof,"trial",calls,{})
            finally:
                service.shutdown()
                worker.join()
                service.server_close()

    def test_cross_workflow_evidence(self):
        import acceptance_core as core
        for stage in ("4","G05"):
            proof = core.application(stage,"method","pin",{"section":"x"},"input",{"obs":1})
            for mode in ("personal","enterprise"):
                row = core.record(mode,stage,{"method":proof},["method"],"source","parent",[],{})
                self.assertFalse(row["release_authorized"])
                with self.assertRaisesRegex(ValueError,"unbound"):
                    core.record(mode,stage,{"method":dict(proof,input_sha256="other")},["method"],"s","p",[],{})
            with self.assertRaisesRegex(ValueError,"cumulative"):
                core.cumulative(["a"],["b"],["b"],stage)
            with self.assertRaisesRegex(ValueError,"duplicate"):
                core.cumulative(["a"],["a","a"],["a"],stage)

    def test_source_conflict_and_units(self):
        from requirement_model import conflicts, comparable
        sources = {"S1":"允许导出记录。","S2":"禁止 导出记录"}
        with self.assertRaisesRegex(ValueError,"opposing"):
            conflicts(sources,[])
        conflicts(sources,[dict(conflict="S1 与 S2",resolution="禁止导出")])
        self.assertEqual(comparable(dict(metric="P９５",unit="ms",target=500)),
                         comparable(dict(metric="p95",unit="s",target=.5)))

    def test_budget_and_hot_windows(self):
        suite = {"A":dict(feature="f",status=200),"B":dict(feature="f",status=200)}
        cfg = dict(concurrency=2,peak_rps=100,instance_rps=100,
                   load_profile=dict(sustain_seconds=10,requests_per_client=24))
        with self.assertRaisesRegex(ValueError,"V07"):
            samples.workload(suite,cfg)
        cfg["load_profile"].update(sustain_seconds=0,hot_case="B")
        load = samples.workload(suite,cfg)
        hot,_ = samples.window(load,1)
        self.assertGreater(hot.count("B"),hot.count("A"))
        import quality_runner as quality
        cfg = dict(scope=dict(traffic=dict(a=dict(weight=2),b=dict(weight=1))))
        self.assertEqual(quality.schedule(cfg,dict(name="peak",repeats=2)),list("aaaabb"))

    def test_historical_strata_and_anchors(self):
        import workflow_controls as controls
        import delivery_build
        source = '/* /* ignored */ fn hidden */\nconst NAME:&str=r#"fn hidden"#;\nfn live(){}'
        code = delivery_build.rust_code(source)
        self.assertNotIn("hidden",code)
        self.assertEqual(code.splitlines()[2],"fn live(){}")
        snapshot = {"T":{"a":dict(sample="archive")}}
        group = dict(version="v1",population=2,minimum=1,basis="sample",population_keys=["a","b"],critical_keys=["b"])
        with self.assertRaisesRegex(ValueError,"sample"):
            controls.strata(snapshot,{"T":{"archive":group}})
        group["critical_keys"] = ["a"]
        self.assertEqual(controls.strata(snapshot,{"T":{"archive":group}})["T"]["strata"]["archive"]["fraction"],.5)

    def test_stateless_rejection_requires_actual_recovery_probe(self):
        data,plan = contract_example()
        suite = design.contract(data,plan)["suite"]
        ctx = SimpleNamespace(data=data,plan=plan,suite=suite)
        risk = dict(trigger="length",dependencies=[],module="M2")
        item = dict(kind="validation",cases=["C3","C4","C3"],trigger="length",
                    before=200,during=400,restored=200)
        controls = model.validation_cases(ctx,risk,item)
        self.assertEqual([v["status"] for v in controls.values()],[200,400,200])
        for bad in [dict(trigger="storage"),dict(dependencies=["D1"]),dict(module="M1")]:
            with self.assertRaisesRegex(ValueError,"V08"):
                model.validation_cases(ctx,dict(risk,**bad),item)
        suite["C4"]["body"] = {"value":"valid"}
        with self.assertRaisesRegex(ValueError,"V08"):
            model.validation_cases(ctx,risk,item)

    def test_skill_rejects_different_module_directory(self):
        import delivery_methods
        d,p = contract_example()
        row = dict(module="M2",directory="size",batch=1,files={k:[1] for k in p["interfaces"]["F2"]["anchors"]})
        refs = {"architecture-conformance-review":model.assist("5")["architecture-conformance-review"]}
        with patch.object(model,"assist",return_value=refs):
            changes = dict(changes=dict(implementation={"F2":row}))
            delivery_methods.execute("5",changes,{},d,{},"sample-api")
            row["directory"] = "unknown"
            with self.assertRaisesRegex(ValueError,"I11"):
                delivery_methods.execute("5",changes,{},d,{},"sample-api")

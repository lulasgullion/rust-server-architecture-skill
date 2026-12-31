"""Synthetic end-to-end invariants for new projects. No external application or service required."""
import copy
import os
from pathlib import Path
from types import SimpleNamespace
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from test_delivery import contract_example,observation
import delivery
import delivery_batches as batches
import delivery_build as rust
import delivery_contract as design
import delivery_fields as checks
import delivery_model as model
import delivery_runtime as live
import delivery_samples as samples
import delivery_revision as revision
import new_service
import requirements as rq
from gate_checks import digest, encode
from requirements_fixture import BRIEF,populate


class Seven(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name).resolve()
        self.root = self.path/"record"
        self.app = self.path/"trial-api"

    def prepare(self):
        brief = self.path/"brief"
        brief.write_text(BRIEF,encoding="utf8")
        rq.prepare(self.root,self.app,"trial-api","service",brief)
        data = populate(rq.read(self.root/"analysis.json"))
        (self.root/"analysis.json").write_bytes(rq.dump(data))
        return data,rq.read(self.root/"mandate.json")

    def test_one_entry_resumes_without_overwriting_requirements(self):
        args = SimpleNamespace(directory=self.root,project=self.app,name="trial-api",owner=None,mode=None,
                               policy=None,config_pin=None,revision=None,brief=self.path/"brief",through="1")
        args.brief.write_text(BRIEF,encoding="utf8")
        res = new_service.run(args)
        self.assertEqual(res["action"],"complete-requirements")
        draft = self.root/"analysis.json"
        draft.write_bytes(rq.dump(populate(rq.read(draft))))
        self.assertEqual(new_service.run(args)["accepted"],["1"])
        proof = rq.read(self.root/"baseline/verification-report.json")
        self.assertEqual(len({x["receipt"] for x in proof["checks"].values()}),20)
        for row in proof["checks"].values():
            self.assertTrue(row["sources"] and row["criterion"])
            self.assertEqual(row["observed"],row["expected"])
        proof["checks"]["N18"]["observed"] = ["false"]
        (self.root/"baseline/verification-report.json").write_bytes(rq.dump(proof))
        with self.assertRaisesRegex(ValueError,"N20"):
            new_service.run(args)

    def test_semantic_conflicts_and_unreachable_budget(self):
        base,m = self.prepare()
        for mutate,code in [
            (lambda d:d["functional-requirements"]["F3"].update(batch=4),"N06"),
            (lambda d:d["data-entities"]["E2"].update(module="M1"),"N10"),
            (lambda d:d["project-scope"]["excluded"].append("检查 输入长度"),"N04"),
            (lambda d:d["functional-requirements"]["F2"].update(path="/v1/probe"),"N09"),
            (lambda d:d["capacity-plan"].update(concurrency=65),"N15"),
            (lambda d:d["nonfunctional-requirements"].update(
                Q8=dict(d["nonfunctional-requirements"]["Q1"],op=">=",target=300)),"N14")]:
            sample = copy.deepcopy(base)
            mutate(sample)
            with self.assertRaisesRegex(ValueError,code):
                rq.model.validate(sample,m)

    def test_nested_array_rejections_and_exact_inverses(self):
        d,p = contract_example()
        original = p["interfaces"]["F2"]
        child = dict(design.obj({"size":dict(type="integer",minimum=1,description="长度")}),description="成员")
        original["request"] = design.obj({"items":dict(type="array",items=child,description="条目")})
        p["cases"]["C3"]["body"] = dict(items=[dict(size=1)])
        p["cases"]["C4"]["body"] = dict(items=[dict(size=0)])
        doc = design.contract(d,p)
        key = "F2-invalid-items.0.size"
        self.assertIn(key,doc["suite"])
        self.assertIn(key+".~low",doc["suite"])
        d["modules"]["M2"] = dict(d["modules"]["M1"])
        matrix = rq.report.trace(d,dict(scope="service"))
        model.extend_matrix(matrix,doc["suite"])
        for cid in doc["suite"]:
            for stage in "4567":
                targets = matrix["forward"][cid]["stages"][stage]
                self.assertTrue(targets)
                self.assertTrue(all(cid in matrix["reverse"][t]["cases"] for t in targets))
        self.assertIn(key,matrix["by_subject"]["M2"])
        self.assertEqual(matrix["forward"][key]["origin"],"C3")
        doc["openapi"]["paths"]["/v1/size"]["post"]["responses"].pop("400")
        with self.assertRaisesRegex(ValueError,"D07"):
            checks.verify(doc["openapi"],doc["suite"],doc["mapping"])

    def test_encoded_size_and_reserved_baseline(self):
        d,p = contract_example()
        p["interfaces"]["F2"]["request"] = design.obj({"x":dict(type="string",maxLength=4087,description="输入")})
        p["cases"]["C3"]["body"] = dict(x="x"*4087)
        p["cases"]["C4"]["body"] = dict(x=None)
        row = design.contract(d,p)["suite"]["F2-invalid-x.~long"]
        self.assertEqual(len(encode(row["body"]).encode()),4097)
        self.assertEqual(row["status"],413)
        d["functional-requirements"]["F2"]["path"] = "/v1/probe"
        with self.assertRaisesRegex(ValueError,"D03"):
            design.contract(d,p)

    def test_query_path_and_dynamic_matcher(self):
        d,p = contract_example()
        d["functional-requirements"]["F2"]["path"] = "/v1/size/{part}"
        item = p["interfaces"]["F2"]
        item.update(parameters=dict(path={"part":dict(type="integer",minimum=1)},
                                    query={"n":dict(type="integer",minimum=1)}),dynamic={"size":"positive"})
        for row in p["cases"].values():
            row["path"] = "/v1/size/1?n=1"
        case = design.contract(d,p)["suite"]["C3"]
        self.assertTrue(live.match_data(case,{"size":9}))
        self.assertFalse(live.match_data(case,{"size":False}))
        p["cases"]["C3"]["path"] = "/v1/size/0?n=2"
        with self.assertRaisesRegex(ValueError,"D03"):
            design.contract(d,p)

    def test_independent_sqlite_state_does_not_trust_observer(self):
        db = self.path/"probe.db"
        conn = sqlite3.connect(db)
        self.addCleanup(conn.close)
        conn.execute("create table probe(id integer)")
        conn.commit()
        spec = dict(kind="sqlite",env="TEST_SQLITE",target="probe")
        with patch.dict(os.environ,TEST_SQLITE=str(db)):
            def read():
                return samples.snapshot(spec)
            a = read()
            conn.execute("insert into probe values (1)")
            conn.commit()
            b = read()
            conn.execute("delete from probe")
            conn.commit()
            c = read()
        self.assertNotEqual(a,b)
        record = dict(independent=dict(before={"D1":a},after={"D1":b},cleanup={"D1":c}))
        case = dict(witnesses={"D1":spec},writes=["D1"])
        samples.check_witness(record,case,{})
        record["independent"]["cleanup"]["D1"] = b
        with self.assertRaisesRegex(ValueError,"V06"):
            samples.check_witness(record,case,{})
        for v in record["independent"].values():
            v["D2"] = a
        record["independent"]["cleanup"]["D1"] = a
        case["witnesses"]["D2"] = spec
        case["writes"].append("D2")
        with self.assertRaisesRegex(ValueError,"V06"):
            samples.check_witness(record,case,{})

    def test_load_recomputed_and_never_health_only_for_service(self):
        d,p = contract_example()
        suite = design.contract(d,p)["suite"]
        plan = dict(concurrency=2,instance_rps=1,instances=1,peak_rps=1,reserve_percent=0)
        def call(port,case):
            row = observation({"C3":case})["calls"]["C3"]["response"]
            return row
        windows = samples.collect(0,suite,plan,call)
        checks = samples.analyze(suite,plan,windows,set())
        self.assertEqual(checks["load"]["targets"],["C3"])
        self.assertEqual(checks["by_case"]["C3"]["p95_ns"],123)
        for mutate in (lambda v:v.pop(),lambda v:v[0]["samples"].pop(),
                       lambda v:v[0].update(duration_ns=10**13),lambda v:v[0]["samples"][0].update(at=-10)):
            bad = copy.deepcopy(windows)
            mutate(bad)
            with self.assertRaisesRegex(ValueError,"V07"):
                samples.analyze(suite,plan,bad,set())
        suite["C3"]["observe"] = True
        with self.assertRaisesRegex(ValueError,"V07"):
            samples.workload(suite,plan)

    def test_batch_budget_and_signature_require_a_real_candidate(self):
        d,p = contract_example()
        ctx = SimpleNamespace(root=self.path,original={},initial=b"",parent="a",ids=set(),
                              data=d,plan=p,suite=design.contract(d,p)["suite"])
        with self.assertRaisesRegex(ValueError,"I10"):
            batches.walk(ctx,"status",signing=SimpleNamespace(batch=1))
        p["batches"]={"1":[]}
        with self.assertRaisesRegex(ValueError,"D01"):
            batches.schedule(d,p)

    def test_restore_archive_and_revision_chain(self):
        files = {"src/probe.rs":b"fn probe() {}"}
        self.assertEqual(rust.unpack(rust.archive(files)),files)
        for path in ("../probe","a/../../src","a\\b","/probe",".git/key","target/a"):
            with self.assertRaisesRegex(ValueError,"H03"):
                rust.unpack(rust.archive({path:b"invalid"}))
        row = dict(from_step="5-B2",prior="a",reason="updated module",affected=["5"],previous="r",evidence="z")
        rq.write(self.path/"revision-5-B2.json",row)
        self.assertEqual(revision.bind(self.path,"5-B2","a"),digest(row))
        with self.assertRaisesRegex(ValueError,"N18"):
            revision.bind(self.path,"5-B2","changed")

    def test_shutdown_and_logs_must_be_proven(self):
        def run():
            raw = observation(live.HEALTH)
            raw.update(startup_ns=1000,shutdown_ns=100,port_error=raw["invalid"])
            raw["events"] = ["request_id="+c["response"]["headers"]["X-Request-Id"]+
                             " status="+str(c["response"]["status"]) for c in raw["calls"].values()]
            raw["ready_after"] = observation(live.HEALTH)["calls"]["C1"]["response"]
            raw["events"].append("request_id="+raw["ready_after"]["headers"]["X-Request-Id"]+" status=200")
            raw["events"].append("shutdown=complete")
            return raw
        obs = dict(run(),restart=run())
        live.lifecycle(obs,b"sample",live.HEALTH)
        for mutate in [lambda v:v["restart"].update(id=v["id"]),lambda v:v.update(shutdown_ns=15*10**9),
                       lambda v:v["events"].pop(0),lambda v:v["port_error"].update(status=0)]:
            bad = copy.deepcopy(obs)
            mutate(bad)
            with self.assertRaises(ValueError):
                live.lifecycle(bad,b"sample",live.HEALTH)

    def test_failure_is_kept_and_recovery_does_not_erase_evidence(self):
        self.root.mkdir()
        ctx = SimpleNamespace(root=self.root,mandate={"owner":"Test"},data={"modules":{}},parent="root")
        delivery.failed(ctx,"6",ValueError("V07 invalid samples"),dict(samples=[1]))
        with self.assertRaisesRegex(ValueError,"unresolved"):
            delivery.events(self.root,ctx.mandate,"6")
        journal = delivery.events(self.root,ctx.mandate,"6","recover","rechecked the same project")
        self.assertEqual([v["action"] for v in journal],["failure","recover"])
        record = self.root/"failures-6/000001.json"
        self.assertEqual(rq.read(record)["gate"],"V07")
        record.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError,"altered failure"):
            delivery.events(self.root,ctx.mandate,"6")

    def test_empty_success_has_no_fabricated_body(self):
        d,p = contract_example()
        d["use-cases"]["C3"]["status"] = 204
        p["interfaces"]["F2"]["response"] = None
        p["cases"]["C3"]["data"] = None
        contract = design.contract(d,p)
        self.assertNotIn("content",contract["openapi"]["paths"]["/v1/size"]["post"]["responses"]["204"])
        suite = {"C3":contract["suite"]["C3"]}
        obs = observation(suite)
        with self.assertRaisesRegex(ValueError,"unexpected response body"):
            live.validate(obs,b"sample",suite)
        obs["calls"]["C3"]["response"]["body"] = ""
        self.assertIsNone(live.validate(obs,b"sample",suite)["C3"]["code"])

    def test_multi_dependency_writes_and_load_are_explicit(self):
        d,p = contract_example()
        d["functional-requirements"]["F2"].update(dependencies=["D1","D2"],effects=["save"])
        d["use-cases"]["C3"]["effects"] = ["save"]
        p["witnesses"] = {k:dict(kind="file",env="TEST_"+k,target="") for k in ("D1","D2")}
        p["shared_files"].append("acceptance/observer.py")
        with self.assertRaises(ValueError):
            design.contract(d,p)
        p["interfaces"]["F2"]["writes"] = {"save":["D2"]}
        with self.assertRaises(ValueError):
            design.contract(d,p)
        p["isolated_load"] = {"F2":"C3"}
        with self.assertRaises(ValueError):
            design.contract(d,p)
        p["shared_files"].extend(["acceptance/recovery.py","acceptance/legacy.py"])
        p["operations"] = dict(backup="copy",restore="restore",readiness="read",migrations={},
                               drill=dict(targets=["D2"],timeout_s=10))
        suite = design.contract(d,p)["suite"]
        self.assertEqual(suite["C3"]["writes"],["D2"])
        self.assertEqual(suite["F2-invalid-value"]["writes"],[])
        self.assertTrue(suite["C3"]["isolated_load"])

    def test_measurement_recomputes_statistic(self):
        d,p = contract_example()
        d["nonfunctional-requirements"] = {"Q4":dict(op="<=",target=9,unit="ms")}
        d["risk-register"] = {}
        ctx = SimpleNamespace(data=d)
        item = dict(run="r",method="sample",unit="ms",samples=[1,4,7],statistic="mean",value=1)
        raw = dict(runtime=dict(id="r"),measure={"Q4":item})
        with patch.object(model,"special",return_value={"Q4":{}}):
            with self.assertRaisesRegex(ValueError,"V07"):
                model.quality(ctx,raw,{})
            item["value"] = 4
            self.assertEqual(model.quality(ctx,raw,{})["Q4"]["value"],4)

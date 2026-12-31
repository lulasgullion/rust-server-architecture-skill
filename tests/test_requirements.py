"""Exercise stage-one gates with real generated artifacts, helper methods and detached approvals."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import new_project
import requirements as rq
import requirement_model as model
import requirement_skills as methods
from requirement_trace import history
from requirements_fixture import BRIEF, populate


class Requirements(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root, self.project = self.home/"plan", self.home/"project"
        self.name = "probe-api"

    def prepare(self, mode="personal"):
        brief = self.home/"source.txt"
        brief.write_text(BRIEF, encoding="utf8")
        rq.prepare(self.root,self.project,self.name,"service",brief,mode=mode)
        self.mandate = rq.read(self.root/"mandate.json")
        self.input = self.root/"analysis.json"
        with self.assertRaisesRegex(ValueError, "N03"):
            rq.build(self.root)
        self.data = populate(rq.read(self.input))
        self.input.write_bytes(rq.dump(self.data))

    def build(self, mode="personal"):
        self.prepare(mode)
        return rq.build(self.root)

    def test_all_outputs_and_replay(self):
        self.build()
        mandate, docs = rq.check(self.root)
        self.assertEqual(len(docs),26)
        self.assertEqual(sum(f.endswith(".json") for f in docs),17)
        self.assertEqual(sum(f.endswith(".mmd") for f in docs),8)
        report = docs["requirements-report.md"].decode()
        self.assertEqual(report.count("\n## "),20)
        self.assertIn("65 个 ASCII 字节",report)
        self.assertIn("一对一",docs["diagrams/entity-relationship.mmd"].decode())
        for f,content in docs.items():
            if f.endswith(".mmd"):
                self.assertIn(content.decode(),report)
        self.assertEqual(set(json.loads(docs["verification-report.json"])["checks"]),set(model.GATES))
        standards = json.loads(docs["acceptance-criteria.json"])
        self.assertEqual(set(standards["A-M3"]["required_cases"]), {"C10","C11","C12"})
        self.assertEqual(standards["A-F3"]["allowed_failures"],0)
        runs = json.loads(docs["skill-execution.json"])
        self.assertEqual(len(runs),8)
        self.assertEqual(runs["capacity-planning"]["findings"]["usable_rps"],90)
        self.assertFalse(runs["capacity-planning"]["findings"]["measured"])
        self.assertEqual(runs["project-risk-analysis"]["findings"][0]["score"],20)
        self.assertEqual(runs["architecture-blueprint-generator"]["findings"]["layers"],[["M1","M2"],["M3"]])
        self.assertEqual(runs["requirements-analysis"]["findings"]["sources"]["S2"],["F3"])
        self.assertEqual(runs["domain-modeling"]["findings"]["transitions"]["C11"][2],"一条已提交记录")
        self.assertEqual(len(runs["technology-selection"]["findings"]["K1"]),2)
        self.assertEqual(len(runs["test-design-techniques"]["findings"]["F2"]["success"]),4)
        self.assertEqual(runs["documentation"]["findings"]["index"]["C11"]["criterion"],"A-C11")
        self.assertFalse(self.project.exists())
        with self.assertRaisesRegex(ValueError,"already exists"):
            rq.build(self.root)
        for name in docs:
            path = self.root/"baseline"/name
            with self.subTest(name=name):
                path.write_bytes(docs[name]+b" ")
                with self.assertRaisesRegex(ValueError,"N(17|18|19|20)"):
                    rq.check(self.root)
                path.write_bytes(docs[name])
        broken = self.root/"baseline"/"traceability-matrix.json"
        broken.unlink()
        with self.assertRaisesRegex(ValueError,"N18"):
            new_project.generate(self.project,self.name,record=self.root)
        self.assertFalse(self.project.exists())

    def test_invalid_inputs_fail_at_the_specific_gate(self):
        self.prepare()
        mutations = {
            "01":lambda d:d["project-profile"].update(mode="enterprise"),
            "02":lambda d:d["project-scope"]["goals"]["G1"].update(measure=""),
            "03":lambda d:d["functional-requirements"]["F2"].update(sources=["S2"]),
            "04":lambda d:d["functional-requirements"]["F3"].update(path="/v1/check"),
            "05":lambda d:d["functional-requirements"]["F3"].update(module="M9"),
            "06":lambda d:d["modules"]["M2"].update(depends=["M3"]),
            "07":lambda d:d["roles"]["R2"].update(permissions=["wrong"]),
            "08":lambda d:d["use-cases"].pop("C11"),
            "09":lambda d:d["use-cases"]["C11"].update(status=404),
            "10":lambda d:d["data-entities"]["E1"].update(relations={"E9":"bad"}),
            "11":lambda d:d["use-cases"]["C10"].update(after="已提交"),
            "12":lambda d:d["external-dependencies"]["D1"].update(recovery=""),
            "13":lambda d:d["technology-selection"]["T2"].update(alternatives=[]),
            "14":lambda d:d["nonfunctional-requirements"]["Q3"].update(modules=["M1"]),
            "15":lambda d:d["capacity-plan"].update(reserve_percent=99),
            "16":lambda d:d["risk-register"]["X3"].update(dependencies=[]),
            "20":lambda d:d["unresolved-items"].update(I1=dict(
                issue="无法取得隔离环境",blocking=True,subject="F3",owner="tester",action="准备隔离实例")),
        }
        for code, change in mutations.items():
            with self.subTest(code=code):
                bad = copy.deepcopy(self.data)
                change(bad)
                self.input.write_bytes(rq.dump(bad))
                with self.assertRaisesRegex(ValueError,"N"+code):
                    rq.build(self.root)
                self.assertFalse((self.root/"baseline").exists())

    def test_no_missing_baseline_or_silent_downgrade(self):
        with self.assertRaisesRegex(ValueError,"N20"):
            new_project.generate(self.project,self.name)
        with self.assertRaisesRegex(ValueError,"N01"):
            rq.prepare(self.project/"plan", self.project,self.name,"skeleton")
        self.build()
        with self.assertRaisesRegex(ValueError,"N01"):
            new_project.generate(self.project,"wrong-api",record=self.root)
        with self.assertRaisesRegex(ValueError,"N01"):
            new_project.generate(self.home/"other",self.name,record=self.root)
        with self.assertRaisesRegex(ValueError,"N01"):
            rq.check(self.root,"enterprise")
        with patch.object(methods,"ROOT",self.home):
            with self.assertRaisesRegex(ValueError,"N19"):
                rq.check(self.root)
        (self.root/"brief.txt").write_text("changed",encoding="utf8")
        with self.assertRaisesRegex(ValueError,"N03"):
            rq.check(self.root)

    def test_enterprise_approvals_and_policy_binding(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, PrivateFormat, NoEncryption
        result = self.build("enterprise")
        policy = self.home/"policy.json"
        config = dict(mandate_sha256=result["mandate_sha256"])
        for role in ("collector","reviewer"):
            key = Ed25519PrivateKey.generate()
            public = key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
            config[role] = dict(id=role,public_key=public.hex())
            private = key.private_bytes(Encoding.Raw,PrivateFormat.Raw,NoEncryption())
            (self.home/role).write_text(private.hex(),encoding="ascii")
        rq.write(policy,config)
        pin = rq.digest(config)
        def sign(role, key):
            rq.check(self.root,"enterprise",policy,pin,SimpleNamespace(
                role=role,key=self.home/key,statement=result["baseline_sha256"]))
        with self.assertRaisesRegex(ValueError,"enterprise"):
            new_project.generate(self.project,self.name,record=self.root)
        with self.assertRaisesRegex(ValueError,"mismatch"):
            rq.check(self.root,"personal")
        with self.assertRaises((ValueError,OSError)):
            sign("reviewer","reviewer")
        with self.assertRaisesRegex(ValueError,"invalid detached"):
            sign("collector","reviewer")
        sign("collector","collector")
        with self.assertRaises((ValueError,OSError)):
            rq.check(self.root,None,policy,pin)
        sign("reviewer","reviewer")
        rq.check(self.root,"enterprise",policy,pin)
        with self.assertRaisesRegex(ValueError,"policy pin"):
            rq.check(self.root,None,policy,"bad")
        import engineering as eng
        m,files = rq.check(self.root,None,policy,pin)
        with self.assertRaisesRegex(ValueError,"E25"):
            new_project.generate(self.project,self.name,record=self.root,mode="enterprise",policy=policy,config_pin=pin)
        candidate = eng.prepare(self.root,m,files)
        def approve(role, statement):
            eng.verify(self.root,m,files,policy,pin,SimpleNamespace(
                role=role,key=self.home/role,statement=statement))
        with self.assertRaisesRegex(ValueError,"stale"):
            approve("collector", result["baseline_sha256"])
        approve("collector", candidate["statement"])
        with self.assertRaises(OSError):
            new_project.generate(self.project,self.name,record=self.root,mode="enterprise",policy=policy,config_pin=pin)
        self.assertFalse(self.project.exists())
        approve("reviewer", candidate["statement"])
        new_project.generate(self.project,self.name,record=self.root,mode="enterprise",policy=policy,config_pin=pin)
        self.assertEqual(history(self.root,m,files,None,policy,pin)["stages"]["2"]["status"],"linked")
        (self.root/"engineering-reviewer.signature.json").write_bytes((self.root/"reviewer.signature.json").read_bytes())
        with self.assertRaisesRegex(ValueError,"changed statement"):
            history(self.root,m,files,None,policy,pin)
        self.assertTrue((self.project/rq.DOCS/"requirements-report.md").exists())
        self.assertFalse(list(self.project.rglob("*.signature.json")))
        config["reviewer"] = config["collector"]
        policy.write_bytes(rq.dump(config))
        with self.assertRaisesRegex(ValueError,"independent"):
            rq.check(self.root,None,policy,rq.digest(config))

    def test_bidirectional_trace_requires_verified_stages(self):
        self.build()
        m, files = rq.check(self.root)
        def trace(link=None):
            return history(self.root,m,files,link)
        self.assertTrue(all(v["status"]=="pending" for v in trace()["stages"].values()))
        new_project.generate(self.project,self.name,record=self.root)
        view = trace()
        from test_engineering import assert_packet
        assert_packet(self,self.root,self.project,trace)
        self.assertEqual(view["stages"]["2"]["status"],"linked")
        for rel in ("Cargo.lock","architecture.toml","Cargo.toml","apps/probe-api/Cargo.toml"):
            self.assertEqual(view["by_file"][rel],["P2-WORKSPACE"])
            path = self.project/rel
            original = path.read_bytes()
            for wrong in (b"", b"wrong contents"):
                path.write_bytes(wrong)
                with self.assertRaisesRegex(ValueError,"N18"):
                    trace()
            path.write_bytes(original)
        for ref in ("S2", "K1", "T1", "E2", "D1", "X3", "Q1", "A-F3", "A-M3", "A-C11", "capacity-plan"):
            self.assertIn("C11",view["by_subject"][ref])
        self.assertIn("C11",view["obligations"]["P5-F3"]["cases"])
        self.assertIn("P6-X3",view["cases"]["C11"]["stages"]["6"])
        import delivery
        arbitrary = self.home/"evidence.json"
        arbitrary.write_bytes(rq.dump({"P3-BASELINE":{"file":"any.log","anchor":"OK"}}))
        with self.assertRaisesRegex(ValueError,"N18"):
            trace(SimpleNamespace(stage="3",evidence=arbitrary))
        args = SimpleNamespace(action="run",directory=self.root,mode=None,policy=None,
                               config_pin=None,stage=None,through="3")
        self.assertEqual(delivery.execute(args)["accepted"],["3"])
        checked = trace()
        self.assertEqual(checked["stages"]["3"]["status"],"linked")
        self.assertEqual(len(checked["checks"]),54)
        self.assertEqual(sum(map(len,checked["by_skill"].values())),21)
        self.assertIn("3",checked["observations"]["C1"])
        self.assertEqual(len({v["receipt"] for v in checked["checks"].values()}),54)
        proof = rq.read(self.root/"stage-3/raw.json")["runtime"]
        self.assertNotEqual(proof["id"],proof["restart"]["id"])
        self.assertEqual(proof["events"][-1],"shutdown=complete")
        self.assertEqual(trace()["stages"]["4"]["status"],"pending")
        self.assertEqual(trace()["by_file"]["stage-3/raw.json"],["P3-BASELINE"])
        (self.root/"stage-3/report.md").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"E05"):
            trace()

    def test_failed_installation_receipt_rolls_back(self):
        self.build()
        self.project.mkdir()
        (self.project/".git").mkdir()
        with patch("requirement_trace.initialized", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(OSError, "interrupted"):
                new_project.generate(self.project,self.name,record=self.root)
        import engineering
        with self.assertRaisesRegex(ValueError,"E22"):
            new_project.generate(self.project,self.name,record=self.root)
        self.assertEqual(list(self.project.iterdir()), [self.project/".git"])
        self.assertFalse((self.root/"initialization.json").exists())
        engineering.execute(SimpleNamespace(directory=self.root,action="recover",mode=None,policy=None,config_pin=None))
        new_project.generate(self.project,self.name,record=self.root)
        self.assertTrue((self.project/engineering.DOCS/"engineering-report.md").is_file())

    def test_personal_cli_without_third_party_packages(self):
        script = Path(new_project.__file__).resolve()
        def cli(code, path, *args):
            p = subprocess.run([sys.executable,"-B","-S",path,*args],capture_output=True)
            self.assertEqual(p.returncode,code,p.stderr)
            return p.stdout
        cmd = script.with_name("requirements.py")
        cli(0,cmd,"prepare",self.root,"--project",self.project,"--scope","skeleton","--name",self.name)
        cli(0,cmd,"build",self.root)
        self.assertTrue(json.loads(cli(0,cmd,"check",self.root))["accepted"])
        cli(2,cmd,"trace",self.root,"--through","2")
        cli(0,script,self.project,"--name",self.name,"--requirements",self.root)
        result = json.loads(cli(0,cmd,"trace",self.root,"--through","2"))
        self.assertEqual(result["trace"]["stages"]["4"]["status"],"not-applicable")

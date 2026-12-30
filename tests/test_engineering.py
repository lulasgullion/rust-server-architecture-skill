"""Synthetic stage-two rejection cases. No external projects are used here."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import new_project
import engineering
import engineering_build
import engineering_methods
import engineering_scripts
import requirements as rq


class Engineering(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.plan = self.home/"plan"
        self.project = self.home/"probe-api"

    def test_assist_and_all_twenty_five_dimensions(self):
        spec = engineering_methods.instructions()
        self.assertEqual(len(spec),10)
        self.assertTrue(all(len(s["sections"])==2 for s in spec.values()))
        self.assertEqual(len(engineering.NAMES),25)
        self.assertEqual(len(engineering.report.TITLES),25)
        self.assertEqual(len(engineering.report.CHARTS),8)
        self.assertEqual(list(engineering.report.GATES),[f"E{i:02}" for i in range(1,26)])
        self.assertEqual(len(engineering_scripts.TASKS),10)
        with patch.dict(engineering_methods.METHODS,{"unexpected":None}):
            with self.assertRaises(ValueError):
                engineering_methods.instructions()

    def test_old_toolchain_and_unknown_versions_block_build(self):
        for cargo in ("cargo 1.84.0", "unrecognized"):
            with self.assertRaisesRegex(ValueError, "E03"):
                engineering_build.validate_tools(dict(rustc="rustc 1.90.0",cargo=cargo))

    def test_template_content_and_regeneration(self):
        src,pin = new_project.sources("probe-api",{"modules.json":b"{}", "functional-requirements.json":b"{}"})
        self.assertEqual(len(pin["files"]),34)
        self.assertEqual(src,new_project.sources("probe-api",{"modules.json":b"{}", "functional-requirements.json":b"{}"})[0])
        self.assertIn(b'probe-api',src["Cargo.lock"])
        self.assertNotIn(b'demo-server',src["Cargo.lock"])
        original = new_project.stage_template
        def tamper(folder):
            files = original(folder)
            (folder/"architecture.toml").write_bytes(b"changed")
            return files
        with patch.object(new_project,"stage_template",side_effect=tamper):
            with self.assertRaisesRegex(ValueError,"E04"):
                new_project.sources("probe-api",{"modules.json":b"{}", "functional-requirements.json":b"{}"})

    def test_no_drift_in_additions_or_files(self):
        src,_ = new_project.sources("probe-api",{"modules.json":b"{}", "functional-requirements.json":b"{}"})
        engineering_build.materialize(self.project,src)
        engineering.compare(self.project,src)
        extra = self.project/".env"
        extra.touch()
        with self.assertRaisesRegex(ValueError,"E05"):
            engineering.compare(self.project,src)
        extra.unlink()
        changed = self.project/"apps/probe-api/src/main.rs"
        changed.write_bytes(b"fn main() {}")
        with self.assertRaisesRegex(ValueError,"E05"):
            engineering.compare(self.project,src)
        changed.unlink()
        with self.assertRaisesRegex(ValueError,"E05"):
            engineering.compare(self.project,src)

    def test_failed_build_must_recover_and_preserve_existing_data(self):
        rq.prepare(self.plan,self.project,"probe-api","skeleton")
        rq.build(self.plan)
        args = SimpleNamespace(action="recover",directory=self.plan,mode=None,policy=None,config_pin=None)
        with patch.object(engineering_build,"collect",side_effect=ValueError("E21 failed")):
            with self.assertRaisesRegex(ValueError,"E21"):
                new_project.generate(self.project,"probe-api",record=self.plan)
        self.assertFalse(self.project.exists())
        self.assertFalse((self.plan/"engineering").exists())
        with self.assertRaisesRegex(ValueError,"E22"):
            new_project.generate(self.project,"probe-api",record=self.plan)
        self.project.mkdir()
        existing = self.project/"original"
        existing.write_bytes(b"preserve")
        with self.assertRaisesRegex(ValueError,"already contains"):
            engineering.execute(args)
        self.assertEqual(existing.read_bytes(),b"preserve")
        existing.unlink()
        recovery = engineering.execute(args)
        self.assertTrue(recovery["recovered"])
        self.assertEqual(recovery["retry"],"engineering.py build")
        with self.assertRaisesRegex(ValueError,"E22"):
            engineering.execute(args)
        journal = self.plan/"engineering-events/000001.json"
        journal.write_bytes(rq.dump(dict(rq.read(journal),reason="changed")))
        with self.assertRaisesRegex(ValueError,"E22"):
            engineering.events(self.plan,rq.read(self.plan/"mandate.json"))

    def test_output_has_to_be_fresh_and_in_its_own_target(self):
        item = dict(executable=str(self.home/"target/debug/probe-api"),target=dict(name="probe-api"),fresh=False)
        def check():
            return engineering_build.executable(json.dumps(item)+"\n"+json.dumps(dict(success=True)),
                                                "probe-api",self.home)
        self.assertEqual(check().name,"probe-api")
        item["fresh"] = True
        with self.assertRaisesRegex(ValueError,"E21"):
            check()
        item.update(fresh=False,executable=str(self.home/"wrong/probe-api"))
        with self.assertRaisesRegex(ValueError,"E21"):
            check()


def assert_methods(test, root, project):
    import copy
    mandate,baseline = rq.check(root)
    source,pin = new_project.sources(mandate["name"],baseline)
    proof,meta = engineering_build.replay(root/"engineering/logs",mandate["name"],source)
    ctx = SimpleNamespace(mandate=mandate,app=mandate["name"],pin=pin,src=source,
        data={k[:-5]:json.loads(v) for k,v in baseline.items() if k.endswith(".json")},
        events=rq.read(project/engineering.DOCS/"recovery-plan.json")["events"],
        bound=rq.statement(mandate,baseline),meta=meta,evidence=proof,out={})
    engineering_methods.run(ctx)
    test.assertEqual(ctx.out["skill-execution"],rq.read(project/engineering.DOCS/"skill-execution.json"))
    app = "apps/probe-api/src/"
    def change(path, old):
        def remove(c):
            c.src[path] = c.src[path].replace(old,b"altered")
        return remove
    def swap_registry(c):
        next(p for p in c.meta["packages"] if p["source"])["source"] = "incorrect"
    for gate,method,mutate in [
        ("E01","engineering",lambda c:c.data["verification-report"]["checks"].pop("N01")),
        ("E02","engineering",lambda c:c.data["project-profile"].update(revision="other")),
        ("E06","workspace",lambda c:c.meta["workspace_members"].pop()),
        ("E07","review",lambda c:c.out["crate-inventory"][c.app].update(allow=[])),
        ("E08","dependencies",swap_registry),
        ("E09","dependencies",lambda c:c.meta["resolve"]["nodes"].pop()),
        ("E11","workspace",lambda c:c.src.pop("config/service.env.example")),
        ("E12","foundation",change("crates/server-infra/src/lib.rs",b"PoolLimits")),
        ("E13","foundation",change(app+"bootstrap.rs",b"crate::http::router")),
        ("E14","configuration",change(app+"main.rs",b"SERVICE_BIND_ADDR")),
        ("E15","foundation",change(app+"main.rs",b"with_graceful_shutdown")),
        ("E16","foundation",change(app+"http.rs",b"no-store")),
        ("E17","foundation",change(app+"http.rs",b"ValidatedJson")),
        ("E18","foundation",change(app+"http.rs",b"METHOD_NOT_ALLOWED")),
        ("E19","foundation",lambda c:c.out["architecture-model"]["modules"]["M3"].update(resources=[])),
        ("E20","automation",lambda c:c.src.pop("scripts/preflight.py")),
        ("E21","reproducibility",lambda c:c.evidence["runs"]["b"].update(binary="bad")),
        ("E24","documentation",lambda c:c.data["traceability-matrix"]["forward"]["C11"].update(module="M2")),
    ]:
        with test.subTest(gate=gate):
            broken = copy.deepcopy(ctx)
            mutate(broken)
            with test.assertRaisesRegex(ValueError,gate):
                getattr(engineering_methods,method)(broken)


def assert_packet(test, root, project, trace):
    assert_methods(test,root,project)
    doc = project/engineering.DOCS
    test.assertEqual(sorted(p.stem for p in doc.glob("*.json")), sorted(engineering.NAMES))
    test.assertEqual(len(list((doc/"diagrams").glob("*.mmd"))),8)
    body = (doc/"engineering-report.md").read_text("utf8")
    test.assertEqual(body.count("\n## "),25)
    test.assertEqual(body.count("```mermaid"),8)
    matrix = rq.read(doc/"traceability-matrix.json")
    test.assertIn("C11",matrix["reverse"]["dependency/D1"])
    test.assertNotIn("C11",matrix["reverse"]["file/apps/probe-api/src/http.rs"])
    test.assertNotIn("C1",matrix["reverse"]["file/apps/probe-api/src/modules/mod.rs"])
    test.assertEqual(matrix["reverse"]["file/Cargo.lock"],["P2-WORKSPACE"])
    test.assertIn("C11",matrix["shared"]["P2-WORKSPACE"]["cases"])
    test.assertNotIn("C1",matrix["reverse"]["component/D1"])
    test.assertEqual(len(rq.read(doc/"skill-execution.json")),10)
    test.assertEqual(len(rq.read(doc/"verification-report.json")["checks"]),25)
    test.assertEqual(len(list((project/"scripts").glob("*.py"))),10)
    receipt = root/"initialization.json"
    saved = receipt.read_bytes()
    try:
        broken = json.loads(saved)
        del broken["workspace"]
        receipt.write_bytes(rq.dump(broken))
        with test.assertRaisesRegex(ValueError,"E25"):
            engineering.verify(root,*rq.check(root))
    finally:
        receipt.write_bytes(saved)
    for path,gate in [(doc/"skill-execution.json","E23"),(doc/"traceability-matrix.json","E24"),
                      (doc/"engineering-report.md","E25"),(doc/"diagrams/http.mmd","E25"),
                      (project/"scripts/verify.py","E05"),(project/"apps/probe-api/src/http.rs","E05"),
                      (root/"engineering/logs/a-verify.stdout","E21"),(root/"engineering/logs/b.bin","E21"),
                      (root/"engineering/candidate/architecture.toml","E05")]:
        original = path.read_bytes()
        try:
            path.write_bytes(original+b" ")
            with test.assertRaisesRegex(ValueError,gate):
                trace()
        finally:
            path.write_bytes(original)

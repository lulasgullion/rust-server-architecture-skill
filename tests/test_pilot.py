"""Independent pilot delivery checks with synthetic scope and immutable test assets."""
import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import test_refactor as fx
import pilot
import pilot_model as m
import pilot_report
from assistants import instructions, assistants
from gate_checks import Evidence, read


class Pilot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name) / "record"
        fx.initialize(cls.root, "G08", "scope", "worker", "worker")
        fx.complete(cls.root, fx.route("G08"))
        cls.ctx = fx.Audit(cls.root)
        cls.result = cls.ctx.run()
        cls.record = read(cls.root / "G08/final.json")

    def test_report_and_handoff(self):
        self.assertTrue(self.result["complete"])
        self.assertEqual(self.result["highest"], "G08")
        self.assertFalse(self.result["ready_for_release"])
        report = (self.root / self.result["pilot_report"]).read_text(encoding="utf8")
        self.assertEqual(report.count("\n## "), 25)
        self.assertEqual(report.count(chr(96)*3+"mermaid"), 8)
        self.assertEqual(len(pilot_report.FILES), 20)
        self.assertEqual(self.result["pilot_acceptance"]["remaining"]["operations"], [fx.DISABLED])
        from deliveries import bundle
        self.assertEqual(bundle(self.ctx)["pilot_report"], report)
        trace = read(self.root / "evidence/pilot/pilot-trace.json")
        self.assertEqual(list(trace["inputs"]["seals"]), ["G03", "G04", "G05", "G06", "G07"])
        self.assertIn("C1", trace["reverse"]["tasks"]["dispatch"])
        self.assertIn("C3", trace["cases"])
        self.assertTrue(trace["cases"]["C1"]["call"])
        self.assertIsNone(trace["cases"]["C3"]["call"])
        self.assertEqual(self.ctx.pilot_result["execution"]["cases"].keys(), trace["cases"].keys())

    def test_required_local_methods(self):
        routes = assistants(["G08"], http=False)
        self.assertEqual(len(routes), 5)
        self.assertTrue(all(r["required"] and r["mode"] == "local-reference" for r in routes))
        self.assertEqual(sum(len(x["sections"]) for x in instructions("G08").values()), 11)
        with self.assertRaisesRegex(ValueError, "required"):
            instructions("G08", roots=[])

    def test_model_is_not_a_free_form_declaration(self):
        for mutate in (lambda o: o["modules"].popitem(), lambda o: o["methods"].popitem(),
                       lambda o: o["methods"]["red"].update(finding=o["methods"]["green"]["finding"]),
                       lambda o: o["modules"]["task"].update(depends=[]),
                       lambda o: o["operations"][fx.OP]["scenarios"].popitem(),
                       lambda o: o["capabilities"]["startup"].update(applicable=False),
                       lambda o: o["files"]["src/task/main.py"].update(symbol="other"),
                       lambda o: o["tasks"]["compute"].update(anchor="src/core/main.py#L30"),
                       lambda o: o["inputs"]["seals"].update(G07="unrelated")):
            model = copy.deepcopy(self.ctx.pilot_model)
            mutate(model)
            with self.assertRaises(ValueError):
                m.validate(self.ctx, model)

    def test_compared_execution_and_property_witness(self):
        for mutate in (lambda o: o["cases"].pop("C3"), lambda o: o.update(version="other"),
                       lambda o: o["cases"]["C1"].update(cleanup=False),
                       lambda o: o["cases"]["C1"]["observed"].update(result=99),
                       lambda o: o["properties"][fx.OP].pop()):
            run = copy.deepcopy(self.ctx.pilot_result["execution"])
            mutate(run)
            with self.assertRaises(ValueError):
                pilot.execution(self.ctx, Evidence(self.root), run, self.record)

    def test_tdd_requires_actual_failure_then_success(self):
        for mutate in (lambda rows: rows.reverse(), lambda rows: rows[0].update(observed={}),
                       lambda rows: rows[0].update(observed=rows[1]["observed"]),
                       lambda rows: rows[2].update(source=rows[0]["source"])):
            history = copy.deepcopy(self.ctx.pilot_result["history"])
            mutate(history["dispatch"]["trials"])
            with self.assertRaises(ValueError):
                pilot.check_history(self.ctx, history, self.record)

    def test_rollback_is_observable(self):
        for mutate in (lambda r: r.update(changed=r["before"]), lambda r: r.update(pending=["process"]),
                       lambda r: r.update(restored={"n": -1})):
            checks = copy.deepcopy(self.ctx.pilot_result["checks"])
            mutate(checks["rollback"])
            with self.assertRaises(ValueError):
                pilot.check_actions(self.ctx, Evidence(self.root), checks, self.record)

        checks = self.ctx.pilot_result["checks"]
        path = self.root / checks["actions"]["reject-config"]
        original = path.read_bytes()
        try:
            data = read(path)
            data.update(stdout="", stderr="missing executable")
            fx.save(path, data)
            with self.assertRaisesRegex(ValueError, "configuration rejection"):
                pilot.check_actions(self.ctx, Evidence(self.root), checks, self.record)
        finally:
            path.write_bytes(original)

    def test_clean_source_and_launcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "clean"
            with zipfile.ZipFile(self.root / pilot.KIT) as package:
                package.extractall(tmp)
            config = read(Path(tmp) / m.LAUNCH)
            for name in config["assets"]:
                self.assertTrue((Path(tmp) / "evidence" / name).is_file(), name)
            cmd = [sys.executable, "-B", Path(tmp) / m.RUNNER]
            def invoke(action, *extra):
                return subprocess.run([*cmd, action, "--project", root, *extra], capture_output=True)
            self.assertEqual(invoke("unpack").returncode, 0)
            self.assertNotEqual(invoke("unpack").returncode, 0)
            self.assertEqual(m.package(root, self.ctx.pilot_scope), (self.root / m.SOURCE).read_bytes())
            extra = ["--run-id", "new", "--output", Path(tmp) / "output.json"]
            self.assertEqual(invoke("build", *extra).returncode, 0)
            (root / "unapproved.py").write_text("pass")
            self.assertIn(b"unexpected build inputs", invoke("build", "--run-id", "rerun", "--output",
                                                               Path(tmp) / "build.json").stderr)
            (root / "src/core/main.py").write_text("def other(): pass")
            self.assertIn(b"file mismatch", invoke("check", "--run-id", "new", "--output",
                                                     Path(tmp) / "new.json").stderr)
            (root / "unlisted.py").write_text("pass")
            with self.assertRaisesRegex(ValueError, "unreviewed"):
                m.package(root, self.ctx.pilot_scope)
            for path in ("../a", "/root", "a\\b", "C:/x", ".env", ".git/config"):
                with self.assertRaises(ValueError):
                    m.archive({path: b"bad"})

    def test_tampering_stales_gate(self):
        for rel in (m.SOURCE, m.RUNNER, pilot.KIT, "evidence/restore-restored.json",
                    "evidence/pilot-reject-config.json", "evidence/pilot/pilot-report.md", "evidence/pilot/test-coverage.md",
                    "evidence/pilot/pilot-trace.json", self.ctx.trust/"pilot-witness.json"):
            path = self.root / rel
            original = path.read_bytes()
            try:
                path.write_bytes(original + b"x")
                report = fx.Audit(self.root).run()
                self.assertEqual(report["gates"]["G08"]["status"], "STALE")
                self.assertIsNone(report["pilot_report"])
            finally:
                path.write_bytes(original)

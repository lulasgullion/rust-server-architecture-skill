"""Acceptance checks for the fourth stage. Only isolated synthetic data is used."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZipFile

import test_refactor as fx
from assistants import GENERATOR, PROPERTIES, TECHNIQUES, instructions
from case_workbook import workbook
from deliveries import bundle
from gate_checks import digest, read
import suite_runner as runner
import testing
import testing_model as model
import testing_report as report


class Suite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name) / "record"
        fx.initialize(cls.root, "G07", "scope", "worker", "worker")
        fx.complete(cls.root, fx.route("G07"))
        cls.ctx = fx.Audit(cls.root)
        cls.result = cls.ctx.run()

    def test_actual_skill_sections_and_fail_closed(self):
        self.assertEqual(set(instructions("G06")), {TECHNIQUES, GENERATOR})
        self.assertEqual(set(instructions("G07")), {PROPERTIES, GENERATOR})
        for gate in ("G06", "G07"):
            with self.assertRaises(ValueError):
                instructions(gate, roots=[])
            with patch("assistants.resolve", return_value=[]):
                with self.assertRaises(ValueError):
                    instructions(gate, http=False)
        for edit in (lambda m: m["methods"].pop("partition"),
                     lambda m: m["methods"]["boundary"].update(method_sha256="changed"),
                     lambda m: m["methods"]["runner"].update(case="missing"),
                     lambda m: m["inputs"].pop("G04_seal"),
                     lambda m: m["inputs"].pop("G05_model_sha256"),
                     lambda m: m["inputs"].pop("G03_seal")):
            obj = deepcopy(self.ctx.test_model)
            edit(obj)
            with self.assertRaises(ValueError):
                model.validate(self.ctx, obj)

    def test_report_and_full_cross_stage_trace(self):
        self.assertTrue(self.result["complete"])
        self.assertEqual(self.result["highest"], "G07")
        self.assertFalse(self.result["ready_for_release"])
        self.assertEqual(self.result["test_design"], testing.REPORT)
        doc = bundle(self.ctx)["test_design"]
        self.assertEqual(doc.encode(), (self.root / testing.REPORT).read_bytes())
        self.assertEqual(doc.count("\x60\x60\x60mermaid"), 8)
        self.assertTrue(all(f"## {i}. " in doc for i in range(1, 26)))
        self.assertTrue(all(view in doc for view in report.VIEWS))
        trace = read(self.root / "evidence/test-trace.json")
        self.assertEqual(set(trace["reverse"]["tasks"]), set(self.ctx.design["tasks"]))
        self.assertEqual(set(trace["reverse"]["origins"]), set(self.ctx.analysis_model["modules"]))
        self.assertEqual(set(trace["reverse"]["operations"]), {fx.OP, fx.DISABLED})
        self.assertEqual(trace["cases"]["C2"]["rule"], "removed")
        self.assertEqual(len(trace["reverse"]["scenarios"]), 3)
        self.assertIsNone(self.result["test_coverage"]["slots"]["percent"])
        self.assertEqual(self.result["test_coverage"]["properties"]["covered"], 2)
        self.assertTrue(all(not r["missing"] for r in self.result["test_coverage"].values()))

    def test_missing_scenario_task_data_or_approval_blocks(self):
        for kind in ("scenario", "task", "risk", "matrix"):
            obj = deepcopy(self.ctx.test_model)
            key = next(k for k, v in obj["cases"].items() if v["binding"]["kind"] == kind)
            obj["cases"].pop(key)
            with self.assertRaisesRegex(ValueError, "missing"):
                model.validate(self.ctx, obj)
        for item in (dict(steps=[]), dict(deadline=0), dict(identity="TODO"), dict(input="different"),
                     dict(oracle={}), dict(cleanup=""), dict(acceptance="placeholder")):
            obj = deepcopy(self.ctx.test_model)
            obj["cases"]["C1"].update(item)
            with self.assertRaises(ValueError):
                model.validate(self.ctx, obj)
        for rel, gate in ((testing.SCRIPT, "G06"), ("evidence/test-cases.xlsx", "G06"),
                          (model.ADAPTER, "G06"), ("evidence/test-coverage.json", "G06"),
                          (testing.REPORT, "G07"), (model.REPLAY, "G07"), ("evidence/test-manifest.json", "G07"),
                          (self.ctx.trust / "accept-G07.json", "G07")):
            path = self.root / rel
            saved = path.read_bytes()
            try:
                path.write_bytes(b"{}")
                ctx = fx.Audit(self.root)
                result = ctx.run()
                self.assertEqual(result["gates"][gate]["status"], "STALE")
                self.assertIsNone(bundle(ctx)["test_design"])
                self.assertFalse(result["complete"])
            finally:
                path.write_bytes(saved)

    def test_all_generated_assets_rebuilt(self):
        for gate, run in (("G06", {}), ("G07", read(self.root / "G07/final.json"))):
            files = testing.build(self.ctx) if gate == "G06" else testing.render(self.ctx, run)
            for rel, expected in files.items():
                self.assertEqual((self.root / rel).read_bytes(), expected)
        manifest = read(self.root / "evidence/test-manifest.json")
        for rel, sha in manifest["files"].items():
            self.assertEqual(sha, runner.sha((self.root / rel).read_bytes()))

    def test_runner_and_native_cleanup(self):
        path = self.root / testing.SCRIPT
        def command(*args, rc=0):
            p = subprocess.run([sys.executable, "-B", path, *args], capture_output=True, encoding="utf8")
            self.assertEqual(p.returncode, rc, p.stderr)
            return json.loads(p.stdout) if p.stdout else None
        self.assertEqual(set(command("self-test")["comparator"]), set(self.ctx.test_model["cases"]))
        name = next(k for k, v in self.ctx.test_model["cases"].items() if v["binding"]["kind"] == "task")
        self.assertEqual(command("execute", "--case", name)["cases"][name]["reason"], "accepted")
        command("execute", "--case", "unregistered", rc=2)
        command("execute", "--case", "C1", rc=1)
        command("verify", "--case", name, rc=2)
        with self.assertRaisesRegex(ValueError, "cleanup"):
            runner.execute({"x": {"deadline": 1}}, {"x": {}}, {"x": {}}, lambda *_: {"cleanup": False})

    def test_cli_and_source_rescan(self):
        cli = [sys.executable, "-B", fx.SCRIPTS / "refactor.py"]
        def command(*args, rc=0):
            p = subprocess.run([*cli, *args, "--task", "tests"], capture_output=True, encoding="utf8")
            self.assertEqual(p.returncode, rc, p.stderr)
            return json.loads(p.stdout) if rc == 0 else p.stderr
        for action in ("scope", "prepare", "check", "review"):
            result = command("testing", self.root, action)
            if action == "check":
                self.assertEqual(result["validated"], model.MODEL)
            else:
                self.assertTrue(all((self.root / f).is_file() for f in result["generated"]))
        for action in ("build", "render"):
            self.assertIn("refusing to overwrite", command("testing", self.root, action, rc=2))
        self.assertIn("source changed", command("seal", self.root, "G07", "collect",
                      "--project", self.root.parent, "--workspace-id", self.ctx.project["workspace"], rc=2))

    def test_property_and_mutation_evidence(self):
        suite = read(self.root / testing.SUITE)
        oracle = read(self.root / "evidence/test-oracles.json")
        for edit in (lambda r: r["properties"].pop(fx.OP), lambda r: r["properties"][fx.OP].pop(),
                     lambda r: r["properties"][fx.OP][0].update(input=234),
                     lambda r: r["properties"][fx.OP][0]["observed"].update(decoded=999),
                     lambda r: r["controls"]["C1"]["faults"].clear(), lambda r: r.update(run_id="other")):
            r = deepcopy(self.ctx.test_replay)
            edit(r)
            with self.assertRaises(ValueError):
                runner.verify_evidence(r, self.ctx.test_replay["run_id"], self.ctx.test_replay["version"], suite, oracle)


class IndependentTools(unittest.TestCase):
    def test_formula_safe_and_stable_xlsx(self):
        data = {"用例": (["编号", "断言"], [["=SUM(A1:A2)", "中文 🍃 & < >"], ["@x", "line\n2"]])}
        blob = workbook(data)
        self.assertEqual(blob, workbook(data))
        with ZipFile(BytesIO(blob)) as book:
            self.assertIsNone(book.testzip())
            for name in book.namelist():
                ElementTree.fromstring(book.read(name))
            xml = book.read("xl/worksheets/sheet1.xml")
            self.assertNotIn(b"<f>", xml)
            self.assertIn(b"inlineStr", xml)
            self.assertIn(b"=SUM(A1:A2)", xml)

    def test_non_vacuous_deterministic_properties(self):
        plan = dict(domain="integer", min=-8, max=50, seed=2, count=8, regressions=[11],
                    deadline=5, subject="codec", kind="roundtrip")
        self.assertEqual(runner.samples(plan), runner.samples(plan))
        self.assertEqual(runner.samples(plan)[:3], [11, -8, 50])
        self.assertEqual(runner.shrink(32, plan, lambda n: n > 3), 4)
        self.assertRaises(ValueError, runner.samples, dict(plan, count=0))
        self.assertFalse(runner.property_ok(dict(plan, kind="oracle"), 1, {"reference": 1, "candidate": True}))
        self.assertFalse(runner.property_ok(dict(plan, kind="idempotence"), 1, {"once": "a", "twice": "b"}))
        with self.assertRaisesRegex(ValueError, "reduced"):
            runner.test_properties({"op": plan}, lambda *_: dict(encoded="bad", decoded=None))

    def test_comparator_rejects_extra_side_effect(self):
        oracle = dict(operator="eq", values=dict(after="idle", effects=[]))
        self.assertEqual(runner.compare(dict(after="idle", effects=["write"]), oracle), "effects")
        self.assertEqual(runner.compare(dict(after="idle"), oracle), "shape")
        self.assertEqual(runner.compare(dict(after="other", effects=[]), oracle), "after")
        self.assertEqual(runner.compare(dict(after="idle", effects=[]), oracle), "accepted")

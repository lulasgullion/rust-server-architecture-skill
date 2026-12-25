"""G13 runtime quality, independent evidence and handoff checks."""
from copy import copy, deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import test_refactor as fx
import quality
import quality_model as model
import quality_runner as engine
import quality_report as report
from gate_checks import Evidence, read
from implementation_model import prefix


class Quality(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name)/"run"
        fx.initialize(cls.root, "G13", "local", "source", "target")
        fx.complete(cls.root, fx.route("G13"))
        cls.ctx = fx.Audit(cls.root)
        cls.result = cls.ctx.run()
        cls.cfg = cls.ctx.quality_config
        cls.run_id = cls.ctx.quality_run

    def test_delivered(self):
        self.assertTrue(self.result["complete"], self.result["gates"]["G13"])
        self.assertEqual(self.result["highest"], "G13")
        text = (self.root/quality.REPORT).read_text("utf8")
        self.assertEqual(text.count("\n## "), 36)
        self.assertEqual(text.count("\x60"*3+"mermaid"), 8)
        for name in (*report.TITLES, *report.VIEWS, *report.FILES[1:], *report.DIMENSIONS):
            self.assertIn(name, text)
        self.assertEqual(len(self.result["quality_acceptance"]["coverage"]), 40)
        self.assertEqual(len(self.ctx.quality_methods), 12)
        self.assertEqual(len(self.ctx.quality_model["methods"]), 24)
        self.assertEqual(len(report.FILES), 50)
        self.assertEqual(len(model.REGRESSION), 63)
        self.assertEqual(len(engine.ACTIONS), 29)

    def test_sample_recalculation(self):
        def edit(fn):
            val = deepcopy(self.ctx.quality_results["run_load_test"])
            fn(val["windows"])
            with self.assertRaises(ValueError):
                engine.measure(self.cfg, self.run_id, val, "candidate")
        for fn in (lambda w: w.pop(), lambda w: w[1]["samples"].clear(),
                   lambda w: w[0]["samples"][0].update(elapsed_us=11000),
                   lambda w: w[1]["samples"][0].update(id=w[0]["samples"][0]["id"]),
                   lambda w: w[2]["resources"].pop(),
                   lambda w: w[1]["resources"][0].update(cpu_pct=101),
                   lambda w: w[2]["samples"][0].update(response=None),
                   lambda w: w[3]["samples"][1].update(start_us=1),
                   lambda w: [v.update(start_us=i*20000) for i, v in enumerate(w[4]["samples"])]):
            edit(fn)
        self.assertEqual(engine.latency([1000]*98+[2000, 9000])["p99_ms"], 2)

    def test_plan_mandatory_bounds_and_experiments(self):
        for fn in (lambda s: s["bands"].pop(0), lambda s: s["scenarios"].popitem(),
                   lambda s: s["ceilings"].pop("cpu_pct"), lambda s: s.update(interval=0),
                   lambda s: s.update(metric="wrong"), lambda s: s.update(timeout=1),
                   lambda s: s.update(per_api={}), lambda s: s.update(authorization=""),
                   lambda s: s.update(metric="p50_ms"),
                   lambda s: [j.update(snapshot={"values_table": {}}) for j in s["scenarios"].values()],
                   lambda s: [j["input"].update(owner="unknown") for j in s["scenarios"].values()]):
            scope = deepcopy(self.ctx.quality_scope)
            fn(scope)
            with self.assertRaises(ValueError):
                model.scope_check(self.ctx, scope, self.cfg["limits"])

    def test_skill_proofs_and_trace(self):
        for k in model.ACTIONS:
            obj = deepcopy(self.ctx.quality_model)
            obj["methods"][k]["observation"] = "different"
            with self.assertRaises(ValueError):
                model.review(self.ctx, obj, None)
        for attr in ("operations", "consumer_steps", "tasks", "modules", "journeys", "quality_scenarios"):
            ctx = copy(self.ctx)
            ctx.quality_trace = deepcopy(ctx.quality_trace)
            ctx.quality_trace["reverse"][attr].popitem()
            with self.assertRaises(ValueError):
                report.evaluate(ctx)

    def test_nested_history_and_readback(self):
        for act, field, invalid in [("run_concurrency", "overlap_us", 999999999),
                                    ("verify_idempotency", "intervals", [[0, 2], [1, 3]])]:
            raw = deepcopy(self.ctx.quality_results[act])
            next(iter(raw.values()))[field] = invalid
            with self.assertRaises(ValueError):
                engine.validate(self.cfg, self.run_id, act, raw, {})
        for name in ("verify_recovery", "reconcile_data", "run_security_acceptance", "verify_transactions",
                     "inject_faults", "run_concurrency", "verify_idempotency", "compare_performance", "cleanup",
                     "regression/run_journeys", "regression/regression/run_paired_tests",
                     "regression/regression/candidate/run_regression"):
            file = self.root/model.RUNS/(name+".json")
            original = file.read_bytes()
            try:
                data = read(file)
                data["results"].clear()
                fx.save(file, data)
                with self.assertRaises((KeyError, ValueError), msg=name):
                    quality.evidence(copy(self.ctx), Evidence(self.root), read(self.root/"G13/final.json"),
                                     "independent monitor")
            finally:
                file.write_bytes(original)

    def test_delivery_bytes(self):
        for name in (quality.KIT, quality.REPORT, model.BASE+"quality-trace.json", model.BASE+"quality-raw-samples.jsonl"):
            p = self.root/name
            raw = p.read_bytes()
            try:
                p.write_bytes(raw+b" ")
                with self.assertRaisesRegex(ValueError, "delivery differs"):
                    quality.verify(copy(self.ctx), Evidence(self.root))
            finally:
                p.write_bytes(raw)

    def test_portable_run(self):
        with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(self.root/quality.KIT) as z:
            self.assertIsNone(z.testzip())
            z.extractall(folder)
            base = Path(folder)
            self.assertEqual(len(list((base/model.SCRIPTS).glob("*.py"))), 30)
            launcher = base/prefix("worker")/"run_batch.py"
            project = base/"candidate"
            subprocess.run([sys.executable, "-B", launcher, "unpack", "--project", project], check=True)
            subprocess.run([sys.executable, "-B", launcher, "build", "--project", project,
                            "--run-id", "build", "--output", base/"build.json"], check=True)
            args = [sys.executable, "-B", base/model.SCRIPTS/"run_all.py", "--project", project, "--run-id", "new"]
            out = base/"fresh"
            self.assertNotEqual(subprocess.run([*args, "--output", out], capture_output=True).returncode, 0)
            self.assertFalse(out.exists())
            args.append("--authorize-isolated")
            subprocess.run([*args, "--output", out], check=True)
            self.assertEqual(read(out/"recalculate_metrics.json")["results"]["measurements"]["samples"], 10)
            self.assertTrue((out/"regression/regression/candidate/run_regression.json").exists())
            (base/engine.READER).write_text("print(0)")
            failed = base/"failure"
            self.assertNotEqual(subprocess.run([*args, "--output", failed], capture_output=True).returncode, 0)
            self.assertIn("error", read(failed/"prepare_environment.json"))
            self.assertNotIn("error", read(failed/"cleanup.json"))


if __name__ == "__main__":
    unittest.main()

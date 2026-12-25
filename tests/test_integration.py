"""G10 regression, offline evidence replay and fail-closed integration obligations."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import test_refactor as fx
from assistants import instructions
from gate_checks import Evidence, read
import integration
import integration_model as m
import integration_report as report


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name) / "run"
        fx.initialize(cls.root, "G10", "local", "source", "target")
        fx.complete(cls.root, fx.route("G10"))
        cls.ctx = fx.Audit(cls.root)
        cls.result = cls.ctx.run()

    def test_complete_campaign(self):
        self.assertTrue(self.result["complete"], self.result["gates"]["G10"].get("error"))
        self.assertEqual(self.result["highest"], "G10")
        text = (self.root / integration.REPORT).read_text("utf8")
        self.assertEqual(text.count("\x60"*3 + "mermaid"), 8)
        self.assertEqual(text.count("\n## "), 30)
        for name in (*report.VIEWS, *report.DIMENSIONS, *report.TITLES):
            self.assertIn(name, text)
        stats = self.result["integration_acceptance"]["coverage"]
        self.assertEqual(len(stats), 25)
        self.assertEqual(stats[report.DIMENSIONS[7]]["verified"], 1)
        self.assertIsNone(stats[report.DIMENSIONS[11]]["percent"])
        self.assertEqual(len(report.FILES), 35)
        self.assertEqual(len(m.ACTIONS), 18)
        trace = read(self.root / m.BASE / "integration-trace.json")
        self.assertEqual(set(trace["upstream"]["cases"]), set(self.ctx.test_model["cases"]))
        for k, row in trace["probes"].items():
            self.assertIn(k, trace["upstream"]["cases"][row["case"]]["probes"])
            for kind, val in row["links"].items():
                self.assertIn(k, trace["reverse"][kind][val])

    def test_kit_failure_still_attempts_cleanup(self):
        with zipfile.ZipFile(self.root / integration.KIT) as z, tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(z.testzip())
            z.extractall(folder)
            base = Path(folder)
            for name in (*m.ACTIONS, "run_all"):
                self.assertTrue((base / m.SCRIPTS / (name + ".py")).is_file())
            output = base / "logs"
            command = [sys.executable, "-B", base / m.SCRIPTS / "run_all.py", "--project", base,
                       "--run-id", "fresh-trial", "--output", output]
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            self.assertFalse(output.exists())
            self.assertNotEqual(subprocess.run([*command, "--authorize-isolated"], capture_output=True).returncode, 0)
            self.assertIn("error", read(output / "prepare_environment.json"))
            for step in ("rollback", "restore_snapshot", "cleanup"):
                self.assertEqual(read(output / (step + ".json"))["action"], step)
            self.assertFalse((output / "run_regression.json").exists())

            project = base / "clean"
            launcher = base / m.batches.prefix("worker") / "run_batch.py"
            subprocess.run([sys.executable, "-B", launcher, "unpack", "--project", project], check=True)
            subprocess.run([sys.executable, "-B", launcher, "build", "--project", project, "--run-id", "build",
                            "--output", base / "build.json"], check=True)
            fresh = base / "replay"
            subprocess.run([sys.executable, "-B", base / m.SCRIPTS / "run_all.py", "--project", project,
                            "--run-id", "replay", "--output", fresh, "--authorize-isolated"], check=True)
            for name in m.ACTIONS:
                self.assertEqual(read(fresh / (name + ".json"))["results"], self.ctx.integration_logs[name]["results"])

    def test_nine_helpers_and_bindings(self):
        helpers = instructions("G10", http=False)
        self.assertEqual(len(helpers), 9)
        model = deepcopy(self.ctx.integration_model)
        self.assertEqual(len(model["methods"]), 18)
        for k, bad in [("anchor", "src/task/main.py#L10000"), ("case", "C2"),
                       ("method_sha256", "0"*64), ("probe", "unknown")]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                invalid = deepcopy(model)
                next(iter(invalid["methods"].values()))[k] = bad
                m.validate_model(self.ctx, invalid, self.ctx.integration_observed)
        model["methods"].popitem()
        with self.assertRaises(ValueError):
            m.validate_model(self.ctx, model, self.ctx.integration_observed)

    def test_tamper_before_witness(self):
        def corrupt(action, mutate):
            path = self.root / m.RUNS / (action + ".json")
            old = path.read_bytes()
            try:
                data = read(path)
                mutate(data)
                fx.save(path, data)
                with self.assertRaises(ValueError):
                    integration.evidence(self.ctx, Evidence(self.root), self.ctx.integration_final, "independent monitor")
            finally:
                path.write_bytes(old)
        for name in ("verify_compatibility", "verify_database", "inject_faults", "verify_recovery", "rollback"):
            corrupt(name, lambda d: d["results"].popitem())
        corrupt("verify_environment", lambda d: d.update(version="wrong"))
        corrupt("cleanup", lambda d: next(iter(d["results"].values()))["remaining"].append("worker"))
        corrupt("restore_snapshot", lambda d: next(iter(d["results"].values()))["values_table"]["row-1"].update(owner="other"))
        corrupt("run_regression", lambda d: d["results"]["cases"].pop("C1"))
        corrupt("run_regression", lambda d: d["results"]["properties"].clear())
        corrupt("prepare_snapshot", lambda d: d.update(started=fx.iso(1)))
        corrupt("reconcile_data", lambda d: d.update(plan="unbound"))
        integration.evidence(self.ctx, Evidence(self.root), self.ctx.integration_final, "independent monitor")

    def test_required_components_and_empty_inventory(self):
        scope = deepcopy(self.ctx.integration_scope)
        scope.update(tables={}, after={}, dependencies={}, supplemental={}, routes={})
        rows = m.probes(scope, {})
        self.assertEqual(len(rows), 7)
        for kind, (action, checks) in m.KINDS.items():
            scope["dependencies"][kind] = dict(kind=kind, modules=["core"], id=kind, mode="isolated",
                                               version="v3", config={"test": "fixture"})
            probes = m.probes(scope, {})
            self.assertEqual(set(checks), {r["check"] for r in probes.values() if r["action"] == action})
            self.assertEqual(set(m.FAULTS), {r["check"] for r in probes.values() if r["action"] == "inject_faults"
                                             and r["dependency"] == kind})

    def test_untrusted_extra_and_missing_record(self):
        before = self.ctx.snapshot
        after = deepcopy(before)
        records = after["values_table"]
        records["other"] = records.pop("row-1")
        self.assertEqual(len(report.reconcile(before, after)), 2)
        after = deepcopy(before)
        after["values_table"]["row-1"]["values"]["value"] = False
        self.assertEqual(report.reconcile(before, after)[0]["different"], ["value"])

    def test_sealed_documents_and_witness(self):
        for path in (self.root / integration.REPORT, self.root / m.SCRIPTS / "verify_database.py",
                     fx.authority(self.root) / "integration-witness.json"):
            with self.subTest(path=path):
                data = path.read_bytes()
                try:
                    path.write_bytes(b"{}")
                    result = fx.Audit(self.root).run()
                    self.assertEqual(result["gates"]["G10"]["status"], "STALE")
                    self.assertEqual(result["integration_acceptance"]["status"], "UNKNOWN")
                finally:
                    path.write_bytes(data)

    def test_scope_oracle_reductions(self):
        from copy import copy
        from unittest.mock import patch
        for mode, calls in (("stub", 1), ("isolated", 0)):
            cases = deepcopy(self.ctx.integration_cases)
            row = next(r for r in cases.values() if r["check"] == "route")
            row["expected"].update(mode=mode, calls=calls)
            with patch.object(m, "outside", return_value=cases), self.assertRaises(ValueError):
                m.cases(copy(self.ctx))
        for attr in ("dependencies", "routes", "mapping", "tables"):
            s = deepcopy(self.ctx.integration_scope)
            s[attr].popitem()
            with patch.object(m, "outside", return_value=s), self.assertRaises(ValueError):
                m.scope(copy(self.ctx), Evidence(self.root))

    def test_failed_regression_blocks_faults(self):
        from unittest.mock import patch
        import integration_runner as runner
        def result(root, project, cfg, action, run_id):
            if action == "run_regression":
                return dict(cases=dict(C1=dict(reason="result", cleanup=True)))
            return {k: r["expected"] for k, r in cfg["cases"].items() if r["action"] == action}
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "run"
            args = ["run_all.py", "--project", str(self.root), "--run-id", "bad-case", "--output",
                    str(output), "--authorize-isolated"]
            prior = dict(runner.os.environ)
            with patch.dict(runner.os.environ), patch.object(runner, "run", result), \
                    patch.object(sys, "argv", args), \
                    patch.object(runner, "checked", return_value=self.root / m.CONFIG), \
                    patch.object(sys, "stderr"):
                self.assertEqual(runner.main(), 1)
            self.assertEqual(dict(runner.os.environ), prior)
            self.assertFalse((output / "inject_faults.json").exists())
            self.assertIn("error", read(output / "run_regression.json"))
            self.assertTrue((output / "cleanup.json").exists())

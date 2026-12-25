"""G12 portable consumer acceptance, independent readback and negative controls."""
from copy import copy, deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import test_refactor as fx
import consumer
import consumer_model as model
import consumer_report as report
import consumer_runner as engine
from gate_checks import Evidence, read
from implementation_model import prefix


class Consumer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name) / "run"
        fx.initialize(cls.root, "G12", "local", "source", "target")
        fx.complete(cls.root, fx.route("G12"))
        cls.ctx = fx.Audit(cls.root)
        cls.result = cls.ctx.run()
        cls.record = read(cls.root / "G12/final.json")
        cls.key = next(iter(cls.ctx.consumer_jobs))

    def test_complete_delivery(self):
        self.assertTrue(self.result["complete"], self.result["gates"]["G12"].get("error"))
        self.assertEqual(self.result["highest"], "G12")
        text = (self.root / consumer.REPORT).read_text("utf8")
        self.assertEqual(text.count("\x60"*3+"mermaid"), 8)
        self.assertEqual(text.count("\n## "), 34)
        for title in (*report.TITLES, *report.VIEWS, *report.DIMENSIONS, *report.FILES[1:]):
            self.assertIn(title, text)
        self.assertEqual(len(report.FILES), 45)
        self.assertEqual(len(engine.ACTIONS), 24)
        self.assertEqual(len(self.ctx.consumer_methods), 11)
        self.assertEqual(len(self.ctx.consumer_model["methods"]), 22)
        self.assertEqual(len(self.result["consumer_acceptance"]["coverage"]), 35)
        trace = self.ctx.consumer_trace
        for key, row in trace["jobs"].items():
            for attr, names in row["links"].items():
                for name in names:
                    self.assertIn(key, trace["reverse"][attr][name])
        self.assertEqual(len(self.ctx.consumer_regression["run_paired_tests"]), len(self.ctx.comparison_jobs))

    def test_profile_version_and_source_are_pinned(self):
        scope = deepcopy(self.ctx.consumer_scope)
        row = scope["profiles"]["client-v2"]
        with self.assertRaises(ValueError):
            model.profiles(self.ctx, dict(scope, profiles={}), Evidence(self.root))
        row["source"] = "0"*64
        with self.assertRaises(ValueError):
            model.profiles(self.ctx, scope, Evidence(self.root))
        scope = deepcopy(self.ctx.consumer_scope)
        scope["profiles"]["client-v2"]["operations"]["delete.v1"]["line"] = 500
        with self.assertRaises(ValueError):
            model.profiles(self.ctx, scope, Evidence(self.root))

    def test_scope_expands_over_profiles_and_ordered_flows(self):
        scope = deepcopy(self.ctx.consumer_scope)
        scope["profiles"]["next"] = dict(scope["profiles"]["client-v2"], version="v3")
        jobs, flows = model.work(self.ctx, scope)
        self.assertEqual(len(jobs), len(self.ctx.consumer_jobs)*2-2)
        self.assertEqual(len(flows), len(self.ctx.consumer_flows)*2-1)
        self.assertEqual({j["profile"] for j in jobs.values()}, {"next", "client-v2"})

    def test_consumer_raw_log_rejection(self):
        k = self.key
        tests = [
            ("run_consumers", lambda r: r.update(proxies=["temporary"])),
            ("run_consumers", lambda r: r["profiles"]["client-v2"].update(version="other")),
            ("run_journeys", lambda r: r[k].update(sequence=-1)),
            ("run_journeys", lambda r: r[k].update(permission="pending")),
            ("run_journeys", lambda r: r[k].update(previous="unknown")),
            ("verify_terminal_states", lambda r: r["rows"][k].update(before={})),
            ("run_journeys", lambda r: r[k].update(identity="other")),
            ("run_journeys", lambda r: r[k].update(config="other")),
            ("run_journeys", lambda r: r[k].update(elapsed_ms=5001)),
            ("run_journeys", lambda r: r[k].update(workarounds=["temporary"])),
            ("run_journeys", lambda r: r[k].update(correlation="wrong")),
            ("run_journeys", lambda r: r[k].update(events=[])),
            ("verify_terminal_states", lambda r: r.update(reader="independent monitor")),
            ("verify_terminal_states", lambda r: r["rows"][k].update(state="accepted")),
            ("verify_terminal_states", lambda r: r["rows"][k].update(forbidden_effects=["extra"])),
            ("verify_terminal_states", lambda r: r["rows"][k].update(snapshot={})),
            ("verify_terminal_states", lambda r: r["rows"].pop(k)),
            ("verify_requests", lambda r: r.pop(k)),
            ("verify_responses", lambda r: r.pop(k)),
            ("verify_messages", lambda r: r.update(extra=[])),
            ("reconcile_data", lambda r: r[k]["values_table"]["row-1"].update(owner="other")),
            ("regression/normalize_results", lambda r: r.update(extra="unapproved")),
            ("regression/candidate/run_regression", lambda r: r["cases"].pop("C1")),
            ("cleanup", lambda r: r.update(remaining=["residue"])),
        ]
        for action, mutate in tests:
            with self.subTest(action=action):
                path = self.root / model.RUNS / (action + ".json")
                raw = path.read_bytes()
                try:
                    data = read(path)
                    mutate(data["results"])
                    fx.save(path, data)
                    with self.assertRaises(ValueError):
                        consumer.evidence(copy(self.ctx), Evidence(self.root), self.record, "independent monitor")
                finally:
                    path.write_bytes(raw)

    def test_method_application_and_reverse_links(self):
        for field, wrong in (("job", "fake"), ("anchor", "unrelated.rs#L1"), ("consumer_line", 1000),
                             ("method_sha256", "other")):
            data = deepcopy(self.ctx.consumer_model)
            data["methods"]["usage"][field] = wrong
            with self.assertRaises(ValueError):
                model.review(self.ctx, data, None)
        view = copy(self.ctx)
        view.consumer_trace = deepcopy(view.consumer_trace)
        view.consumer_trace["reverse"]["records"].popitem()
        with self.assertRaises(ValueError):
            report.evaluate(view)

    def test_async_ack_and_early_stop(self):
        data = deepcopy(self.ctx.consumer_oracles)
        row = data[self.key]
        row["async"] = True
        done = row["events"][-1]
        row["events"] = [dict(kind=k, value=k) for k in ("accepted", "submitted", "message", "callback", "ack")]
        def check():
            model.validate_oracles(self.ctx, self.ctx.consumer_jobs, data, self.ctx.consumer_scope)
        with self.assertRaises(ValueError):
            check()
        row["events"].append(done)
        check()
        row["events"].pop(-2)
        with self.assertRaises(ValueError):
            check()

    def test_equivalent_replay_cannot_reuse_current_run(self):
        cfg = model.config(self.ctx)
        archive = dict(run_id="earlier", inputs=cfg["archive_inputs"],
                       results={k: self.ctx.consumer_results[k] for k in engine.LIVE})
        self.assertEqual(engine.history(cfg, archive, "fresh"), "earlier")
        with self.assertRaises(ValueError):
            engine.history(cfg, archive, "earlier")
        with self.assertRaises(ValueError):
            engine.history(cfg, dict(archive, inputs="unknown"), "new")

    def test_package_rebuild_and_cleanup(self):
        with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(self.root / consumer.KIT) as kit:
            self.assertIsNone(kit.testzip())
            kit.extractall(folder)
            base = Path(folder)
            self.assertEqual(len(list((base / model.SCRIPTS).glob("*.py"))), 25)
            launcher = base / prefix("worker") / "run_batch.py"
            project = base / "candidate"
            subprocess.run([sys.executable, "-B", launcher, "unpack", "--project", project], check=True)
            subprocess.run([sys.executable, "-B", launcher, "build", "--project", project,
                            "--run-id", "build", "--output", base / "build.json"], check=True)
            command = [sys.executable, "-B", base / model.SCRIPTS / "run_all.py", "--project", project,
                       "--run-id", "new"]
            out = base / "fresh"
            self.assertNotEqual(subprocess.run([*command, "--output", out], capture_output=True).returncode, 0)
            self.assertFalse(out.exists())
            command.append("--authorize-isolated")
            subprocess.run([*command, "--output", out], check=True)
            self.assertEqual(read(out / "verify_responses.json")["results"], self.ctx.consumer_results["verify_responses"])
            self.assertEqual(len(list((out / "regression/candidate").glob("*.json"))), 18)
            (base / engine.READER).write_text("raise RuntimeError()", encoding="utf8")
            failed = base / "failed"
            self.assertNotEqual(subprocess.run([*command, "--output", failed], capture_output=True).returncode, 0)
            self.assertIn("error", read(failed / "prepare_environment.json"))
            self.assertNotIn("error", read(failed / "cleanup.json"))


if __name__ == "__main__":
    unittest.main()

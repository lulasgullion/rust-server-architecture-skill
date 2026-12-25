"""G11 acceptance, negative evidence and a fresh replay from the portable kit."""
from copy import copy, deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import test_refactor as fx
import comparison as comp
import comparison_model as m
import comparison_report as report
import comparison_runner as engine
from gate_checks import Evidence, read
from implementation_model import prefix


class Difference(unittest.TestCase):
    def test_structure_types_multiplicity_and_escaping(self):
        old = {"a/b": {"~": None}, "items": [1, 1, 2], "n": 1, "f": True}
        new = {"a/b": {}, "items": [1, 2, 2], "n": 1.0, "f": 1}
        diff = engine.differences("sample", old, new, {"/items": dict(kind="unordered")}, {})
        self.assertEqual({r["path"] for r in diff.values()}, {"/a~1b/~0", "/items", "/n", "/f"})
        self.assertEqual({r["status"] for r in diff.values()}, {"unapproved"})
        with self.assertRaises(ValueError):
            engine.decode('{"key":1,"key":2}')
        with self.assertRaises(ValueError):
            engine.compare(["a"], {"a": 2}, {"b": 2}, {}, {})

    def test_rules_are_bounded_and_approval_is_exact(self):
        self.assertTrue(engine.equivalent([1, 2], [2, 1], dict(kind="unordered")))
        self.assertTrue(engine.equivalent("old", "new", dict(kind="identity", mapping={"old": "new"})))
        self.assertFalse(engine.equivalent(0.1, 0.21, dict(kind="numeric", limit=0.1)))
        self.assertTrue(engine.equivalent("2025-01-01T00:00:00Z", "2025-01-01T01:00:01+01:00",
                                          dict(kind="seconds", limit=1)))
        with self.assertRaises(ValueError):
            engine.differences("sample", {}, {}, {"/missing": dict(kind="numeric", limit=1)}, {})
        approval = dict(legacy=dict(present=True, value=1), candidate=dict(present=True, value=2))
        for n, status in ((2, "approved"), (3, "unapproved")):
            diff = engine.differences("j", {"a": 1}, {"a": n}, {}, {"/a": approval})
            self.assertEqual(next(iter(diff.values()))["status"], status)

    def test_response_approval_bound_to_changed_slot(self):
        from types import SimpleNamespace
        field = dict(direction="response", at=["header", "X-Time"], outcome="200", types=["integer"],
                     normalization="dynamic:numeric rounding", security="public")
        item = dict(fields=dict(timestamp=field))
        op = dict(target=item, baseline=item)
        decision = dict(operation="endpoint", task="build", path=["fields", "timestamp", "precision"])
        ctx = SimpleNamespace(contract_scope=dict(operations=dict(endpoint=op), approvals=dict(change=decision)),
              integration_logs=dict(run_regression=dict(results=dict(cases=dict(test=dict(observed=dict(outcome="200")))))))
        job = dict(operation="endpoint", input=dict(binding=dict(tasks=["build"])), source="case", id="test")
        path = "/emission/header/X-Time"
        scope = dict(rules={"sample": {path: dict(kind="numeric", limit=1, reason="time rounding")}}, approvals={})
        m.policies(ctx, scope, {"sample": job}, "owner")
        with self.assertRaises(ValueError):
            engine.differences("sample", {}, {}, scope["rules"]["sample"], {})
        field["normalization"] = "exact"
        with self.assertRaises(ValueError):
            m.policies(ctx, scope, {"sample": job}, "owner")
        approval = dict(legacy=dict(present=True, value=10), candidate=dict(present=True, value=11),
                        change="change", reviewer="peer", reason="contract precision")
        scope = dict(rules={}, approvals={"sample": {path: approval}})
        m.policies(ctx, scope, {"sample": job}, "owner")
        decision["path"][1] = "other"
        with self.assertRaises(ValueError):
            m.policies(ctx, scope, {"sample": job}, "owner")

    def test_mixed_archive_never_substitutes_for_live(self):
        jobs = {k: dict(level=k, input=[i]) for i, k in enumerate(("paired", "replay", "static"))}
        cfg = dict(jobs=jobs, legacy_version="old", baseline="source", context=dict(window_ms=100))
        archive = dict(reader="third", version="old", baseline="source", run_id="prior", context=cfg["context"],
                       rows={k: dict(value=7, input_sha256=engine.pin(j["input"]), level=k)
                             for k, j in engine.selection(cfg, False).items()})
        self.assertEqual(engine.legacy_rows(cfg, "new", archive, False), {"replay": 7, "static": 7})
        for change in (dict(run_id="new"), dict(context=dict(window_ms=99)), dict(rows={}), dict(version="new")):
            with self.assertRaises(ValueError):
                engine.legacy_rows(cfg, "new", dict(archive, **change), False)
        with self.assertRaises(ValueError):
            engine.legacy_rows(cfg, "new", archive, True)
        del jobs["paired"]
        self.assertEqual(engine.legacy_rows(cfg, "new", {}, True), {})


class Comparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name) / "run"
        fx.initialize(cls.root, "G11", "local", "source", "target")
        fx.complete(cls.root, fx.route("G11"))
        cls.ctx = fx.Audit(cls.root)
        cls.result = cls.ctx.run()

    def test_complete_delivery(self):
        self.assertTrue(self.result["complete"], self.result["gates"]["G11"].get("error"))
        self.assertEqual(self.result["highest"], "G11")
        text = (self.root / comp.REPORT).read_text("utf8")
        self.assertEqual(text.count("\x60"*3 + "mermaid"), 8)
        self.assertEqual(text.count("\n## "), 32)
        for key in (*report.VIEWS, *report.TITLES, *report.DIMENSIONS, *report.FILES[1:]):
            self.assertIn(key, text)
        self.assertEqual(len(report.FILES), 40)
        self.assertEqual(len(engine.ACTIONS), 21)
        self.assertEqual(len(self.ctx.comparison_methods), 10)
        self.assertEqual(len(self.ctx.comparison_model["methods"]), 20)
        self.assertEqual(len(self.ctx.comparison_metrics), 30)
        trace = self.ctx.comparison_trace
        for k, row in trace["jobs"].items():
            for kind, names in row["links"].items():
                for name in names:
                    self.assertIn(k, trace["reverse"][kind][name])

    def test_sealed_evidence_rejects_drift(self):
        record = read(self.root / "G11/final.json")
        changes = [
            ("run_legacy", lambda x: x["results"]["rows"]["case/C1"].update(input_sha256="bad")),
            ("run_legacy", lambda x: x["results"]["rows"]["case/C1"].update(value=dict(result=4))),
            ("run_candidate", lambda x: x["results"]["context"].update(window_ms=1)),
            ("run_paired_tests", lambda x: x["results"].pop("case/C1")),
            ("normalize_results", lambda x: x.update(run_id="wrong")),
            ("compare_fields", lambda x: x["results"]["checked"].append("extra")),
            ("compare_database", lambda x: x["results"].update(checked=[])),
            ("run_regression", lambda x: x["results"]["cases"].pop("C1")),
            ("candidate/run_regression", lambda x: x["results"]["cases"]["C1"].update(reason="skip")),
            ("candidate/restore_snapshot", lambda x: x.update(results={})),
            ("cleanup", lambda x: x["results"]["remaining"].append("x")),
            ("model", lambda x: x["methods"].pop("pair")),
            ("model", lambda x: x["methods"]["impact"].update(anchor="absent.py#L1")),
        ]
        for action, change in changes:
            path = self.root / (m.MODEL if action == "model" else m.RUNS + action + ".json")
            saved = path.read_bytes()
            try:
                data = read(path)
                change(data)
                fx.save(path, data)
                with self.subTest(action=action), self.assertRaises(ValueError):
                    comp.evidence(self.ctx, Evidence(self.root), record, "independent monitor")
            finally:
                path.write_bytes(saved)
        comp.evidence(self.ctx, Evidence(self.root), record, "independent monitor")

    def test_evidence_indexes_and_coverage_fail_closed(self):
        for field in ("probe", "case", "modules", "operations", "methods", "records", "record_columns"):
            with self.subTest(index=field):
                view = copy(self.ctx)
                view.comparison_trace = deepcopy(view.comparison_trace)
                view.comparison_trace["reverse"][field].popitem()
                with self.assertRaises(ValueError):
                    report.evaluate(view)
        for action in ("compare_api", "compare_database", "compare_states", "compare_side_effects", "compare_faults"):
            with self.subTest(group=action):
                view = copy(self.ctx)
                view.comparison_results = deepcopy(view.comparison_results)
                view.comparison_results[action]["checked"] = []
                with self.assertRaises(ValueError):
                    report.evaluate(view)

    def test_raw_reference_cannot_be_replaced(self):
        record = read(self.root / "G11/final.json")
        raw = self.root / record["runs"][0]["evidence"]
        saved = raw.read_bytes()
        try:
            data = read(raw)
            data["C1"].update(reference=1)
            fx.save(raw, data)
            with self.assertRaisesRegex(ValueError, "native legacy reference"):
                comp.evidence(self.ctx, Evidence(self.root), record, "independent monitor")
        finally:
            raw.write_bytes(saved)

    def test_policy_blocks_unrelated_changes(self):
        s = deepcopy(self.ctx.comparison_scope)
        for path in ("/effects", "/emission/result/owner", "/emission/result/effects", "/emission/unknown"):
            s["rules"] = {"case/C1": {path: dict(kind="numeric", limit=100, reason="bounded tolerance")}}
            with self.assertRaises(ValueError):
                m.policies(self.ctx, s, self.ctx.comparison_jobs, "approver")

    def test_kit_replay_and_failure_cleanup(self):
        with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(self.root / comp.KIT) as z:
            self.assertIsNone(z.testzip())
            z.extractall(folder)
            base = Path(folder)
            self.assertEqual(len(list((base / m.SCRIPTS).glob("*.py"))), 22)
            project = base / "candidate"
            launcher = base / prefix("worker") / "run_batch.py"
            subprocess.run([sys.executable, "-B", launcher, "unpack", "--project", project], check=True)
            subprocess.run([sys.executable, "-B", launcher, "build", "--project", project, "--run-id", "build",
                            "--output", base / "build.json"], check=True)
            command = [sys.executable, "-B", base / m.SCRIPTS / "run_all.py", "--project", project,
                       "--run-id", "fresh"]
            output = base / "fresh"
            self.assertNotEqual(subprocess.run([*command, "--output", output], capture_output=True).returncode, 0)
            self.assertFalse(output.exists())
            command.append("--authorize-isolated")
            subprocess.run([*command, "--output", output], check=True)
            self.assertEqual(read(output / "run_paired_tests.json")["results"],
                             self.ctx.comparison_results["run_paired_tests"])
            self.assertEqual(read(output / "normalize_results.json")["results"], {})
            (base / engine.CONTEXT).write_text("raise RuntimeError()", encoding="utf8")
            failed = base / "failed"
            self.assertNotEqual(subprocess.run([*command, "--output", failed], capture_output=True).returncode, 0)
            self.assertIn("error", read(failed / "run_candidate.json"))
            self.assertFalse((failed / "run_regression.json").exists())
            for name in ("restore_snapshot", "cleanup"):
                self.assertNotIn("error", read(failed / (name + ".json")))


if __name__ == "__main__":
    unittest.main()

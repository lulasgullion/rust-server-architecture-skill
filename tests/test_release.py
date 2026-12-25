"""G14 rehearsal, evidence tampering, derivative populations and handoff."""
from copy import copy, deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import test_refactor as fx
from gate_checks import Evidence, read
from assistants import instructions
import release
import release_model as model
import release_report as report
import release_runner as runner


class Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name)/"run"
        fx.initialize(cls.root, "G14", "local", "source", "target")
        fx.complete(cls.root, fx.route("G14"))
        cls.ctx = fx.Audit(cls.root)
        cls.result = cls.ctx.run()
        cls.cfg = cls.ctx.release_config
        cls.run_id = cls.ctx.release_run

    def test_independent_receiver(self):
        import kit_receiver
        parties = read(self.ctx.trust/"automation.json")["identities"]
        path = self.root/kit_receiver.RECEIPT
        original = path.read_bytes()
        for change, error in ((dict(run_id=self.run_id), "reused"), (dict(kit="other"), "scope"),
                              (dict(receiver=parties["collector"]["id"]), "scope")):
            try:
                fx.save(path, dict(read(path), **change))
                with self.assertRaisesRegex(ValueError, error):
                    kit_receiver.verify(self.ctx, Evidence(self.root), parties)
            finally:
                path.write_bytes(original)
        self.assertEqual(self.result["execution"]["G14"]["helpers"], 13)
        self.assertIn("receiver", self.result["execution"]["G14"]["facts"])

    def test_report_and_self_contained_handoff(self):
        self.assertTrue(self.result["complete"], self.result["gates"]["G14"])
        self.assertFalse(self.result["release_acceptance"]["release_authorized"])
        self.assertEqual(len(self.ctx.release_metrics), 45)
        text = (self.root/release.REPORT).read_text("utf8")
        self.assertEqual(text.count("\n## "), 38)
        self.assertEqual(text.count("\x60"*3+"mermaid"), 8)
        self.assertIn("旧端可用 2.0 秒", text)
        self.assertIn("resume 完成 1 秒", text)
        for name in (*report.TITLES, *report.VIEWS, *report.FILES[1:], *report.DIMENSIONS):
            self.assertIn(name, text)
        with ZipFile(self.root/release.KIT) as z:
            self.assertEqual(len(report.FILES), 55)
            for name in report.FILES:
                rel = model.BASE+name
                self.assertEqual(z.read(rel), (self.root/rel).read_bytes())
            scripts = [k for k in z.namelist() if k.startswith(model.SCRIPTS)]
            self.assertEqual(len(scripts), 35)
            for name in scripts:
                compile(z.read(name), name, "exec")
        for script in ("run_all", "rehearse_rollback"):
            result = subprocess.run([sys.executable, "-I", "-B", self.root/model.SCRIPTS/(script+".py"), "--help"],
                                    capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_method_register(self):
        self.assertEqual(instructions("G14"), instructions("G14", http=False))
        self.assertEqual(len(self.ctx.release_methods), 13)
        self.assertEqual(len(self.ctx.release_model["methods"]), 26)
        with self.assertRaises(ValueError):
            instructions("G14", roots=[])
        for k in ("observation", "method_sha256", "anchor", "finding"):
            item = deepcopy(self.ctx.release_model)
            item["methods"]["schema"][k] = ""
            with self.assertRaises(ValueError):
                model.review(self.ctx, item)

    def test_frozen_scope_and_exclusions(self):
        for mutate in (lambda s:s["cutover"].reverse(), lambda s:s["rollback"].pop(),
                       lambda s:s["faults"].pop("ack_lost"), lambda s:s["inflight"].clear(),
                       lambda s:s["exclusions"].clear(), lambda s:s["messages"]["stream"].update(after=0),
                       lambda s:s["cutover"][2].update(writer="candidate"),
                       lambda s:s["risks"].update(issue=dict(owner="operator", mitigation="rehearse",status="open"))):
            s = deepcopy(self.cfg["scope"])
            mutate(s)
            with self.assertRaises(ValueError):
                model.scope_check(self.ctx, s, "owner")

    def test_measured_readback_and_transition(self):
        mutations = dict(build_candidate=lambda v:v[1].update(run_id=v[0]["run_id"]),
            verify_configuration=lambda v:v.update(flags="changed"),
            verify_resources=lambda v:v["worker"].update(cpu_pct=999),
            verify_observability=lambda v:v["data"]["worker"].update(after=0),
            verify_traffic=lambda v:next(iter(v["data"]["split"].values())).update(candidate=0),
            rehearse_cutover=lambda v:v[2].update(writer="legacy"),
            rehearse_rollback=lambda v:v[1].update(started=v[0]["started"]),
            verify_task_handover=lambda v:v["data"]["task"].update(executions=2),
            verify_message_handover=lambda v:v["data"]["stream"].update(after=4),
            reconcile_inflight=lambda v:next(iter(v["data"].values())).update(commits=2),
            inject_cutover_faults=lambda v:v["faults"]["ack_lost"].update(pending=["missing"]),
            verify_restoration=lambda v:v["data"].update(writer="candidate"),
            reconcile_data=lambda v:v["data"].update(unexpected=["event"]),
            cleanup=lambda v:v.update(remaining=["candidate"]))
        for name, change in mutations.items():
            log = read(self.root/model.RUNS/(name+".json"))
            val = log["results"]
            change(val)
            with self.subTest(name=name), self.assertRaises(ValueError):
                runner.validate(self.cfg,self.run_id,name,val,self.ctx.release_results,log["started"],log["ended"])

    def test_recovery_cannot_use_self_reported_totals(self):
        for key in ("rpo_seconds","recovery_seconds"):
            cfg = deepcopy(self.cfg)
            cfg["limits"][key]["target"] = 0
            with self.assertRaises(ValueError):
                runner.recovery(cfg, self.ctx.release_results)
        data = deepcopy(self.ctx.release_results)
        data["reconcile_data"]["data"]["committed"].clear()
        with self.assertRaises(ValueError):
            runner.recovery(self.cfg, data)

    def test_writer_and_checkpoint(self):
        entry = read(self.root/model.RUNS/"reconcile_inflight.json")
        for side in ("candidate", "legacy"):
            wrong = deepcopy(entry["results"])
            item = next(iter(wrong["data"].values()))
            item.update(owner=side, committed=self.ctx.release_results["rehearse_cutover"][2]["started"])
            cfg = deepcopy(self.cfg)
            next(iter(cfg["scope"]["inflight"].values()))["owner"] = side
            with self.assertRaisesRegex(ValueError, "ownership window"):
                runner.validate(cfg, self.run_id, "reconcile_inflight", wrong, self.ctx.release_results,
                                entry["started"], entry["ended"])
        wrong = deepcopy(self.ctx.release_results)
        wrong["verify_restoration"]["data"]["checkpoint"] = wrong["inject_cutover_faults"]["triggered"]
        with self.assertRaisesRegex(ValueError, "recovery point changed"):
            runner.recovery(self.cfg, wrong)

    def test_loss_allowance_does_not_require_loss(self):
        cfg = deepcopy(self.cfg)
        cfg["scope"]["permitted_losses"] = list(cfg["scope"]["inflight"])
        result = runner.recovery(cfg, self.ctx.release_results)
        self.assertEqual(result["lost"], [])

    def test_both_campaigns_required_and_new(self):
        self.assertEqual(len(model.REGRESSION),92)
        for phase in ("before","after"):
            for name in ("run_load_test.json", "regression/run_journeys.json",
                         "regression/regression/candidate/run_regression.json"):
                row = read(self.root/model.RUNS/phase/name)
                self.assertEqual(row["run_id"], self.run_id+"-"+phase)
        path = self.root/model.RUNS/"after"/"run_load_test.json"
        saved = path.read_bytes()
        try:
            path.write_bytes((self.root/model.RUNS/"before"/path.name).read_bytes())
            with self.assertRaisesRegex(ValueError,"run_id"):
                release.evidence(copy(self.ctx), Evidence(self.root), self.ctx.release_record, "independent monitor")
        finally:
            path.write_bytes(saved)

    def test_trace_population(self):
        obj = copy(self.ctx)
        obj.release_trace = deepcopy(obj.release_trace)
        obj.release_trace["reverse"]["rollback"]["resume"].pop()
        with self.assertRaises(ValueError):
            report.evaluate(obj)

    def test_delivery_mutation(self):
        path = self.root/model.BASE/"rollback-events.jsonl"
        saved = path.read_bytes()
        try:
            path.write_bytes(saved.splitlines()[0])
            with self.assertRaisesRegex(ValueError, "delivery differs"):
                release.verify(self.ctx, Evidence(self.root))
        finally:
            path.write_bytes(saved)

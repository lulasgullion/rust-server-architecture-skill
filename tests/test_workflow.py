"""Exercise actual isolated adapter invocation and refusal paths without network access."""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import tempfile
import unittest

import test_refactor as fx
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
import automation
from gate_checks import digest, read
import quality_runner
import source_analysis
import workflow_adapter
import workflow_controls as controls
import workflow_evidence as evidence
import workflow_fixture as wf


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root, self.project = self.home/"record", self.home/"source"
        self.project.mkdir()
        fx.initialize(self.root, "G03", "test", "source", "target", workspace=digest(str(self.project)))
        self.ctx = fx.Audit(self.root)
        self.policy = self.ctx.trust
        self.adapter = Path(workflow_adapter.__file__).resolve()
        self.pin = ""
        self.keys = {}
        for role, key in wf.KEYS.items():
            self.keys[role] = self.home/role
            self.keys[role].write_text(key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()).hex(),
                                       encoding="ascii")

    def call(self, expected, action, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = automation.main(list(map(str, [self.root, action, "--task", "analysis", "--project",
                                     self.project, "--config-pin", self.pin, *args])))
        self.assertEqual(result, expected, err.getvalue() or out.getvalue()[:400])
        return json.loads(out.getvalue()) if out.getvalue() else err.getvalue()

    def configure(self):
        wf.configure(self.ctx)
        self.pin = self.call(0, "preflight")["policy_sha256"]

    def step(self, code=0):
        return self.call(code, "run", "--authorize-isolated", "--adapter", self.adapter, "--step")

    def test_adapter_signatures_and_recovery(self):
        self.assertIn("workspace", self.call(1, "preflight")["gaps"])
        self.configure()
        self.assertIn("--authorize-isolated", self.call(2, "run"))
        self.assertIn("authorized adapter", self.call(2, "run", "--authorize-isolated", "--adapter", __file__))
        self.assertEqual(evidence.load_events(self.ctx, "G00"), [])
        self.step(2)  # incomplete plan from an actual adapter process
        self.assertIn("review status", self.step(2))
        failed = self.call(0, "status")
        note = self.home/"recovery.json"
        proof = self.policy/"resources/workspace.json"
        fx.save(note, dict(cause="unavailable plan", repair="supply input", restored="checked isolated directory",
                           evidence="resources/workspace.json", sha256=evidence.sha(proof),
                           at=datetime.now(timezone.utc).isoformat()))
        resume = ("resume", "--statement", failed["recovery_required"], "--recovery", note, "--key")
        self.assertIn("invalid detached", self.call(2, *resume, self.keys["collector"]))
        self.call(0, *resume, self.keys["reviewer"])
        for phase in fx.PHASES[:-1]:
            fx.fill(self.root, "G00", phase)
            self.step()
        path = self.root/"G00/collect.json"
        obj = read(path)
        fx.receipt(self.root, "G00", obj)
        fx.save(path, obj)
        self.step()
        info = self.call(0, "status")
        self.assertEqual(info["awaiting_signature"], "collector")
        self.assertFalse(info["accepted"])
        self.assertEqual(info["journal"]["recovered"], 1)
        self.assertEqual(info["journal"]["failures"], 1)
        self.assertEqual(info["proposal"]["measurements"]["helpers"], 1)
        self.assertIn("signature-G00-collector", self.call(2, "sign", "--role", "reviewer",
                      "--key", self.keys["reviewer"], "--statement", info["statement"]))
        for role in ("collector", "reviewer"):
            self.call(0, "sign", "--role", role, "--key", self.keys[role], "--statement", info["statement"])
        self.step()
        self.assertEqual(fx.Audit(self.root).run()["highest"], "G00")
        for p in [self.policy/"signature-G00-collector.json", self.root/evidence.base("G00")/"methods.data",
                  self.root/evidence.event_path("G00", 0), self.policy/"resources/workspace.json"]:
            original = p.read_bytes()
            try:
                fx.save(p, {})
                result = fx.Audit(self.root).run()
                self.assertEqual(result["gates"]["G00"]["status"], "STALE")
                self.assertFalse(result["execution"])
            finally:
                p.write_bytes(original)

    def test_timeout_closes_nested_runner(self):
        import subprocess
        import sys
        import workflow_process
        script = self.home/"runtime.py"
        script.write_text("import sys, subprocess\n"
                          "subprocess.run([sys.executable, '-I', '-c', 'import time,sys; "
                          "print(123, flush=True); time.sleep(12); print(124, flush=True)'])\n", encoding="utf8")
        with self.assertRaises(subprocess.TimeoutExpired) as stopped:
            workflow_process.run([sys.executable, "-I", script], self.home, 5)
        self.assertIn(b"123", stopped.exception.output)
        self.assertNotIn(b"124", stopped.exception.output)

    def test_dynamic_sources_and_preflight(self):
        (self.project/"Cargo.toml").write_text("[workspace]")
        (self.project/"app.rs").write_text('#[get("/health")]\ninclude!("generated.rs");')
        result = self.call(0, "discover")
        self.assertEqual(set(result["control"]["dynamic"]), {"app.rs#L1", "app.rs#L2"})
        self.assertIn("Rust", result["native_argv"])
        registered = source_analysis.signals(Path("worker.py"), 'router.register(task_name, globals()["ping"])')
        self.assertEqual(registered["entry"], [1])
        self.assertEqual(registered["dynamic"], [1])
        self.assertIn("dynamic", source_analysis.signals(Path("app.js"), "app[verb](handler)"))
        self.configure()
        cfg = read(self.policy/"automation.json")
        cfg["identities"]["collector"] = cfg["identities"]["reviewer"]
        fx.save(self.policy/"automation.json", cfg)
        self.assertIn("public_key", self.call(1, "preflight")["gaps"])
        self.assertIn("config-pin", self.step(2))

    def test_automatic_analysis_to_approved_endpoint(self):
        # External exporter uses the same interface as CI. Only this synthetic test imports fixtures.
        self.project = self.home/"source-record"
        self.project.mkdir()
        self.adapter = self.home/"driver.py"
        self.adapter.write_text("import sys\nsys.path[:0]="+repr([str(Path(fx.__file__).parent.resolve()),
                                str(Path(automation.__file__).parent.resolve())])+"\n"+"""
import json
from pathlib import Path
import test_refactor as fx
from workflow_adapter import capture
from gate_checks import digest, read
r = json.load(sys.stdin)
root, gate, phase = Path(r['root']), r['gate'], r['phase']
if phase == 'collect':
    path = root / gate / 'collect.json'
    record = read(path)
    fx.receipt(root, gate, record)
    fx.save(path, record)
    if gate == 'G02':
        policy = Path(r['policy'])
        ops = read(policy/'G02.json')['operations']
        group = {op:dict(ids=['client'], basis='synthetic export') for rows in ops.values() for op in rows}
        native = [dict(operation=k,id='client') for k in group]
        fx.save(policy/'resources/native-inventory.json',
                dict(project=digest(read(root/'project.json')), source='runtime', registrations=native, callers=native))
        fx.save(policy/'control-G02.json',dict(registrations=group,callers=group,skipped={},dynamic={},unmatched=[]))
else:
    fx.fill(root, gate, phase)
print(json.dumps(capture(root,gate,phase,r['challenge'],r['instructions'])))
""", encoding="utf8")
        wf.configure(self.ctx, self.adapter)
        self.pin = self.call(0, "preflight")["policy_sha256"]
        workspace = ["--workspace-id",self.ctx.project["workspace"]]
        command = ["run", "--adapter", self.adapter, "--authorize-isolated", *workspace]
        for gate in self.ctx.route:
            ready = self.call(1, *command)
            self.assertEqual(ready["gate"], gate)
            self.assertEqual(ready["journal"]["completed"], list(fx.PHASES))
            for role in ("collector","reviewer"):
                self.call(0, "sign", "--role", role, "--key", self.keys[role],
                          "--statement", ready["statement"], *workspace)
        accepted = self.call(0, *command)
        self.assertEqual(accepted["highest"], "G03")
        self.assertTrue(accepted["complete"])
        self.assertFalse(accepted["release_authorized"])
        self.assertEqual(accepted["execution"]["G03"]["helpers"], 2)
        p = self.policy/"resources/native-inventory.json"
        records = read(p)
        records["callers"].pop()
        fx.save(p, records)
        report = fx.Audit(self.root).run()
        self.assertEqual(report["highest"], "G01")
        self.assertIn("native callers", report["gates"]["G02"]["error"])

    def test_interrupted_attempt_needs_review_and_preserves_checkpoint(self):
        self.configure()
        cfg = read(self.policy/"automation.json")
        cfg["max_attempts"] = 1
        fx.save(self.policy/"automation.json", cfg)
        self.pin = digest(cfg)
        events = []
        start = evidence.challenge_body(self.ctx, "G00", "plan", events, cfg, "a"*32)
        automation.append(self.ctx, "G00", events, dict(start, started=datetime.now(timezone.utc).isoformat()))
        info = self.call(0, "status")
        self.assertEqual(info["recovery_required"], digest(events[0]))
        self.assertIn("interrupted", self.step(2))
        self.assertIn("retry limit", self.call(2, "resume", "--recovery", self.home/"note"))
        fx.save(self.policy/evidence.checkpoint("G00",0), dict(event=digest("tampered")))
        self.assertIn("altered attempt", self.call(2, "status"))

    def test_storage_budget_and_missing_method(self):
        wf.configure(self.ctx)
        path = self.policy/"automation.json"
        fx.save(path, dict(read(path), max_evidence_bytes=1))
        self.pin = digest(read(path))
        for phase in fx.PHASES[:-1]:
            fx.fill(self.root, "G00", phase)
            self.step()
        path = self.root/"G00/collect.json"
        record = read(path)
        fx.receipt(self.root, "G00", record)
        fx.save(path, record)
        self.assertFalse(self.step()["accepted"])
        info = self.call(0, "status")
        self.assertIn("budget exceeded", info["error"])
        self.assertNotIn("statement", info)
        self.assertIsNone(fx.Audit(self.root).run()["highest"])
        result = self.root/evidence.base("G00")/"methods.data"
        runs = read(result)
        next(iter(runs.values()))["sections"].popitem()
        fx.save(result, runs)
        self.assertIn("helper execution", self.call(0, "status")["error"])

    def test_receiver_checkpoint_and_replay_protection(self):
        from kit_receiver import RECEIPT
        from unittest.mock import patch
        cfg = controls.template(dict(through="G14"))
        cfg.update(max_attempts=2)
        rows = []
        def start(phase):
            item = evidence.challenge_body(self.ctx,"G14",phase,rows,cfg,f"{len(rows):032x}")
            rows.append(dict(item,started=fx.iso(len(rows))))
        for phase in fx.PHASES[:-1]:
            start(phase)
            rows.append(dict(challenge=digest(rows[-1]), ended=fx.iso(len(rows)), exit_code=0,
                             stderr_sha256=digest(""), reply={}, error=None))
        start("collect")
        path = self.root/RECEIPT
        path.parent.mkdir()
        fx.save(path, dict(started=fx.iso(7), ended=fx.iso(15)))
        rows.append(dict(challenge=digest(rows[-1]), ended=fx.iso(16), received=evidence.sha(path)))
        with patch("workflow_evidence.command_result"):
            state = evidence.journal(self.ctx, "G14", cfg, rows)
            self.assertEqual(state["completed"], list(fx.PHASES[:-1]))
            self.assertEqual(state["elapsed_ms"],13000)
            fx.save(path, dict(started=fx.iso(2),ended=fx.iso(15)))
            with self.assertRaisesRegex(ValueError, "changed receiver"):
                evidence.journal(self.ctx,"G14",cfg,rows)

    def test_constraints(self):
        design = dict(tasks={"a":{"wave":"first"}, "b":{"wave":"next"}}, modules={"m":dict(depends=[])},
                      waves=[dict(id="first", depends=[]), dict(id="next", depends=["first"])])
        risk = dict(impact=5, likelihood=5, features=["state"], basis="dependency fanout")
        scope = dict(minutes=dict(a=5,b=7), capacity=2, deadline=12, risk=dict(x=risk), pilot=["x"],
                     observed_edges=dict(m=[]))
        self.assertEqual(controls.capacity(design, scope, {"x"})["critical_path"], ["a","b"])
        for bad in (dict(deadline=11),dict(pilot=[]),dict(observed_edges=dict(m=["unknown"]))):
            with self.assertRaises(ValueError):
                controls.capacity(design, dict(scope, **bad), {"x"})
        with self.assertRaisesRegex(ValueError, "sample"):
            controls.strata({"t":{"id":dict(sample="old")}},
                            {"t":{"old":dict(version="1", population=10, minimum=2, basis="audit")}})

    def test_load_mix_and_sustained_growth(self):
        cfg = dict(scope=dict(traffic=dict(a=dict(weight=2),b=dict(weight=1)), retained=dict(memory=1)),
                   targets=dict(a={}, b={}), variants=dict(a=[1,2], b=[3]))
        self.assertEqual(list(quality_runner.workload(cfg, {"repeats":1})), [("a",1),("b",3),("a",2)])
        series = [[dict(memory=i) for i in values] for values in [[1],[1,3,5],[1,1]]]
        prior = dict(run_load_test={}, collect_resources=series)
        with self.assertRaisesRegex(ValueError, "growth"):
            quality_runner.derive(cfg,"run","analyze_resource_leaks",prior,{})

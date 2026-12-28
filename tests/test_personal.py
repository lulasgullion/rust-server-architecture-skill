"""Personal automation uses the real journal, native verifiers and helper subprocesses."""
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import io
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_refactor as fx
import automation
from gate_checks import digest, read
import kit_receiver
import workflow_evidence as evidence


class Personal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root, self.project = self.home/"record", self.home/"source-record"
        self.project.mkdir()

    def start(self, **options):
        fx.create_record(self.root, "G14", "scope-v1", "Python MQ", "Go worker",
                         workspace=digest(str(self.project)), **options)
        self.policy = fx.authority(self.root)

    def call(self, expected, action, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = automation.main(list(map(str, [self.root, action, "--project", self.project, *args])))
        self.assertEqual(result, expected, err.getvalue() or out.getvalue()[:500])
        return json.loads(out.getvalue()) if out.getvalue() else err.getvalue()

    def test_all_gates_without_signers(self):
        self.start()
        for gate in fx.GATES:
            for phase in fx.PHASES:
                ok = False
                with self.subTest(gate=gate, phase=phase):
                    fx.fill(self.root, gate, phase)
                    if (gate, phase) == ("G14", "collect"):
                        result = self.receive_and_collect()
                    elif gate == "G14":
                        start = 1500 + 2 * fx.PHASES.index(phase)
                        with patch.object(automation, "now", side_effect=[fx.iso(start), fx.iso(start+1)]):
                            result = self.call(0, "run", "--step")
                    else:
                        result = self.call(0, "run", "--step")
                    self.assertEqual(result["sealed"], phase)
                    self.assertEqual(result["accepted"], phase == "collect")
                    self.assertFalse(result["release_authorized"])
                    ok = True
                if not ok:
                    return
        info = self.call(0, "run")
        self.assertTrue(info["complete"])
        self.assertEqual(info["highest"], "G14")
        self.assertFalse(info["release_authorized"])
        for row in info["execution"].values():
            self.assertEqual(row["verification"], "local-replay")
            self.assertEqual(row["completed"], list(fx.PHASES))
            self.assertGreater(row["methods"], 0)
            self.assertTrue(row["roles"])
        self.assertEqual(list(info["execution"]), list(fx.GATES))
        self.assertFalse(list(self.policy.glob("signature-*")))
        self.assertFalse(list(self.policy.glob("accept-*")))
        path = self.root/kit_receiver.RECEIPT
        fx.save(path, dict(read(path), receiver="unverified"))
        self.assertEqual(fx.Audit(self.root).run()["gates"]["G14"]["status"], "STALE")

    def receive_and_collect(self):
        # Only the external project driver is simulated. Replay all recorded actions and both nested suites.
        def synthetic_receiver(ctx, pin, parties):
            path = self.root/kit_receiver.RECEIPT
            self.assertEqual(pin, evidence.sha(self.root/"evidence/release-kit.zip"))
            fx.save(path, dict(read(path), kit=pin, receiver=parties["receiver"]["id"]))
            return dict(kit=pin)
        self.assertIn("--authorize-isolated", self.call(2, "run", "--step"))
        times = [fx.iso(t) for t in (1604, 1671, 1672, 1673)]
        with patch.object(automation, "now", side_effect=times), \
             patch.object(kit_receiver, "receive", side_effect=synthetic_receiver) as receiver:
            result = self.call(0, "run", "--step", "--authorize-isolated")
            receiver.assert_called_once()
            return result

    def test_defaults_without_site_packages(self):
        def cli(code, *args):
            p = subprocess.run([sys.executable, "-S", "-B", fx.SCRIPTS/"refactor.py", *args,
                                "--project", self.project], capture_output=True)
            self.assertEqual(p.returncode, code, p.stderr)
            return json.loads(p.stdout)
        self.assertEqual(cli(0, "start", self.root)["mode"], "personal")
        status = cli(0, "workflow", self.root, "preflight")
        self.assertEqual(status["verification"], "local-replay")
        self.assertEqual(status["gaps"], {})
        self.assertIn("live-consumers", status["required"])
        self.assertNotIn("identities", read(fx.authority(self.root)/"automation.json"))
        waiting = cli(1, "workflow", self.root, "run")
        self.assertEqual(waiting["next_action"], "prepare-evidence")
        self.assertEqual(waiting["journal"]["attempts"], 0)
        self.assertEqual(waiting["record"], "G00/plan.json")
        self.assertEqual(waiting["resources"], ["workspace"])
        for phase in fx.PHASES:
            fx.fill(self.root, "G00", phase)
            result = cli(0, "workflow", self.root, "run", "--step")
            self.assertEqual(result["accepted"], phase == "collect")
        self.assertEqual(cli(0, "workflow", self.root, "status")["highest"], "G00")
        self.assertIn("only supported", self.call(2, "sign"))
        self.assertIn("mode mismatch", self.call(2, "status", "--mode", "enterprise"))
        self.assertIn("config-pin", self.call(2, "run", "--config-pin", "wrong"))
        strict = self.home/"enterprise"
        self.assertEqual(cli(0, "start", strict, "--mode", "enterprise")["mode"], "enterprise")
        blocked = cli(1, "workflow", strict, "preflight")
        self.assertTrue({"reviewer", "collector", "receiver", "cryptography", "workspace"} <= blocked["gaps"].keys())

    def test_custom_exporter_is_pinned_and_requires_isolation(self):
        exporter = self.home/"custom.py"
        exporter.write_text("raise SystemExit(8)", encoding="utf8")
        self.start(adapter=exporter)
        self.assertIn("adapter", self.call(1, "preflight")["gaps"])
        self.assertTrue(self.call(0, "preflight", "--adapter", exporter)["ready"])
        self.assertIn("authorize-isolated", self.call(2, "run", "--adapter", exporter))
        exporter.write_text("raise SystemExit(9)", encoding="utf8")
        self.assertIn("authorized adapter", self.call(2, "run", "--adapter", exporter, "--authorize-isolated"))
        self.assertFalse(evidence.load_events(fx.Audit(self.root), "G00"))

    def test_no_automatic_acceptance_for_inconsistent_sources(self):
        self.start()
        for phase in fx.PHASES[:-1]:
            fx.fill(self.root, "G00", phase)
            self.call(0, "run", "--step")
        fx.fill(self.root, "G00", "collect")
        item = read(self.root/"G00/collect.json")["deliveries"]["scope"]
        source = self.root/read(self.root/item["file"])["scope"]["source"]
        body = read(source)
        body["scope"]["observations"]["target"] = "different target"
        fx.save(source, body)
        self.assertIn("independent facts", self.call(2, "run"))
        self.assertFalse((self.root/"G00/collect.lock.json").exists())
        self.assertEqual(self.call(0, "status")["next_action"], "resume")

    def test_enterprise_and_legacy_never_fall_back(self):
        self.start(mode="enterprise")
        self.assertIn("config-pin", self.call(2, "run"))
        path = self.root/"project.json"
        obj = read(path)
        fx.save(path, dict(obj, mode="personal"))
        with self.assertRaisesRegex(ValueError, "external mandate"):
            fx.Audit(self.root)
        obj.pop("mode")
        obj["version"] = "15"
        fx.save(path, obj)
        fx.save(self.policy/"mandate.json", obj)
        self.assertEqual(fx.Audit(self.root).mode, "enterprise")
        self.assertIn("mode mismatch", self.call(2, "run", "--mode", "personal"))
        self.assertIn("reviewer", self.call(1, "preflight")["gaps"])

    def test_repair_and_replay(self):
        self.start()
        path = self.root/"G00/plan.json"
        fx.fill(self.root, "G00", "plan")
        original = read(path)
        fx.save(path, dict(original, inputs="evidence/missing.txt"))
        self.assertIn("failed", self.call(2, "run"))
        self.assertIn("review status", self.call(2, "run"))
        fx.save(path, original)
        note = self.home/"recovery.json"
        proof = "resources/repair.json"
        fx.save(note, dict(cause="wrong file", repair="restore input", restored="validated input", evidence=proof))
        self.call(2, "resume", "--recovery", note)
        fx.save(self.policy/proof, dict(input=evidence.sha(self.root/original["inputs"])))
        self.assertIn("recovery attempt", self.call(2, "resume", "--recovery", note, "--statement", "bad"))
        self.call(0, "resume", "--recovery", note)
        waiting = self.call(1, "run")
        self.assertEqual(waiting["journal"]["recovered"], 1)
        self.assertEqual(waiting["journal"]["failures"], 1)
        for phase in fx.PHASES[1:]:
            fx.fill(self.root, "G00", phase)
        self.assertEqual(self.call(1, "run")["gate"], "G01")
        for p in [self.policy/proof, self.root/evidence.base("G00")/"methods.data",
                  self.root/"evidence/G00-input.txt", self.root/evidence.event_path("G00", 0)]:
            data = p.read_bytes()
            try:
                fx.save(p, {})
                self.assertEqual(fx.Audit(self.root).run()["gates"]["G00"]["status"], "STALE")
            finally:
                p.write_bytes(data)

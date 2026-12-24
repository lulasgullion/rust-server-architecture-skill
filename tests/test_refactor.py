"""Synthetic gate records. Never use these as project acceptance evidence."""

import datetime as dt
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from gate_checks import Evidence, read, validate_receipt
from gate_policy import CARDS, COVERAGE, ENGINEERING, GATES, LIMITS, PHASES, ZERO
from refactor import Audit, initialize, route


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def fill(root, gate, phase):
    path = root / gate / (phase + ".json")
    obj = read(path)
    op = "reserve.event.v2"
    if phase == "plan":
        for k, v in obj.items():
            if v == "":
                obj[k] = "fixture-" + k
        obj["inputs"] = f"evidence/{gate}-input.txt"
        (root / obj["inputs"]).write_text(f"{gate} event-22")
        obj["cases"][0].update(id="C1", subject=op, input="event-22", rule="stock after hold", expected=7)
        if gate == "G02":
            obj["operations"].update(enable=[op], disable=["delete.v1"])
        if gate == "G06":
            obj["matrix"] = [dict(obj["cases"][0], gate="G09", environment=obj["environment"])]
        if gate in ENGINEERING:
            obj["commands"]["tests"] = "go test ./..."
        if gate in LIMITS:
            for k, limit in obj["limits"].items():
                limit.update(op=limit["op"] or "<=", unit=k, target=10)
        if gate == "G15":
            obj["checkpoint"] = dict.fromkeys(obj["checkpoint"], 5)
            obj["authorization"] = "evidence/auth.json"
            save(root / obj["authorization"], dict(approved=True, authority="fixture-owner", reference="ticket",
                 scope="scope-v1", version=obj["version"], environment=obj["environment"], traffic_percent=10))
    elif phase == "collect":
        obj.update(receiver="operator", reproduce="compare clean copy", next_action="read resume")
        if gate == "G16":
            obj["open_items"] = [dict(id=g, owner="fixture", impact="blocked", resume="check inputs")
                                 for g, row in read(root / gate / "final.json")["recovered"].items()
                                 if row["status"] not in ("PASS", "OUT_OF_SCOPE")]
        report = f"evidence/{gate}.txt"
        (root / report).write_text("".join(f"[{r}] reviewed for {op}\n" for r in CARDS[gate]["roles"]))
        for role in obj["deliveries"]:
            obj["deliveries"][role] = {"file": report, "anchor": f"[{role}]"}
    else:
        evidence = f"evidence/{gate}-{phase}.txt"
        (root / evidence).write_text(f"{op} {gate} {phase} stock=7\n")
        obj.update(run_id=f"{gate}-{phase}", collector="fixture-runner", evidence=evidence,
                   at=dt.datetime.now(dt.timezone.utc).isoformat())
        obj["counts"] = dict.fromkeys(obj["counts"], 0)
        obj["runs"][0].update(status="PASS", actual=7, evidence=evidence)
        if phase == "interim":
            if gate == "G15":
                obj["checkpoint"] = dict.fromkeys(obj["checkpoint"], 5)
            obj["counterexample"] = "wrong stock"
            obj["runs"] = obj["runs"][:1]
        else:
            obj["independent_method"] = "read ledger"
            if gate in LIMITS:
                obj["measurements"] = dict.fromkeys(obj["measurements"], 10)
            if gate in ENGINEERING:
                obj["commands"]["tests"].update(exit_code=0, executed=1, failed=0, ignored=0, log=evidence)
            if gate in COVERAGE:
                obj["reachable"] = [op]
            if "G02" <= gate <= "G06":
                obj["mapped_operations"] = [op, "delete.v1"]
            if gate == "G07":
                obj["rejected"] = ["missing", "duplicate", "wrong-version", "empty-observation",
                                   "wrong-value", "extra-effect", "out-of-order", "early-stop"]
        obj["evidence"] = f"evidence/{gate}-{phase}.json"
        measured = {key: obj[key] for key in ("run_id", "environment", "version", "counts", "mode",
                    "measurements", "checkpoint", "mapped_operations", "reachable", "rejected") if key in obj}
        measured["values"] = {"C1": 7}
        if gate in ENGINEERING and phase == "final":
            measured["commands"] = {"tests": dict(command="go test ./...", exit_code=0,
                                                   executed=1, failed=0, ignored=0)}
        save(root / obj["evidence"], measured)
    save(path, obj)


def complete(root, gates):
    for gate in gates:
        for phase in PHASES:
            fill(root, gate, phase)
            Audit(root).run((gate, phase))


class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.root = Path(cls.work.name) / "record"
        initialize(cls.root, "G15", "scope-v1", "Python MQ", "Go worker")
        complete(cls.root, GATES)

    def mutate(self, gate, phase, change, error=None):
        path = self.root / gate / (phase + ".json")
        saved = path.read_bytes()
        try:
            obj = read(path)
            change(obj)
            save(path, obj)
            with self.assertRaisesRegex(ValueError, error or "."):
                Audit(self.root).run((gate, phase))
        finally:
            path.write_bytes(saved)

    def test_full_workflow_and_inventory(self):
        report = Audit(self.root).run()
        self.assertTrue(report["complete"], report)
        self.assertEqual(len(report["gates"]), 17)
        self.assertEqual(sum(len(c["roles"]) for c in CARDS.values()), 75)
        self.assertEqual(report["highest"], "G15")
        self.assertEqual(report["gates"]["G12"]["final"]["passed"], 1)
        self.assertEqual(report["gates"]["G16"]["status"], "PASS")

    def test_every_gate_rejects_defects_and_missing_receipt(self):
        for gate in GATES:
            for i, phase in enumerate(("interim", "final")):
                with self.subTest(gate=gate, phase=phase):
                    key = ZERO[gate][i].split()[0]
                    self.mutate(gate, phase, lambda o: o["counts"].update({key: 1}), key)
            with self.subTest(gate=gate, phase="collect"):
                self.mutate(gate, "collect", lambda o: o["deliveries"].popitem(), "fields")

    def test_all_75_deliverables_are_required(self):
        for gate in GATES:
            for role in CARDS[gate]["roles"]:
                with self.subTest(gate=gate, role=role):
                    receipt = read(self.root / gate / "collect.json")
                    del receipt["deliveries"][role]
                    with self.assertRaisesRegex(ValueError, role):
                        validate_receipt(gate, receipt, Evidence(self.root))

    def test_wrong_values_are_not_passes(self):
        for v in (None, 8, True, "7"):
            self.mutate("G00", "final", lambda o: o["runs"][0].update(actual=v), "FAIL")
        for status in ("FAIL", "PARTIAL", "BLOCKED", "NOT_RUN", "STALE", "SKIPPED", "N/A"):
            self.mutate("G00", "final", lambda o: o["runs"][0].update(status=status), "status|cases")

    def test_duplicate_and_extra_run(self):
        self.mutate("G00", "final", lambda o: o["runs"].append(o["runs"][0]), "duplicate")
        self.mutate("G00", "final", lambda o: o["runs"][0].update(id="unknown"), "unplanned")
        self.mutate("G00", "plan", lambda o: o.update(cases=[]), "empty required")
        self.mutate("G00", "plan", lambda o: o["exclusions"].update(C1="fake"), "conflicting")

    def test_independent_review_and_order(self):
        self.mutate("G01", "final", lambda o: o.update(independent_method="fixture-method"), "independent")
        self.mutate("G02", "final", lambda o: o.update(at="2000-01-01T10:00:00Z"), "order")
        self.mutate("G05", "final", lambda o: o.update(run_id="G04-final"), "duplicate run")

    def test_identity_and_frozen_matrix(self):
        self.mutate("G02", "plan", lambda o: o["operations"].update(retain=["delete.v1"]), "duplicate")
        self.mutate("G05", "final", lambda o: o.update(mapped_operations=["other"]), "missing")
        self.mutate("G06", "plan", lambda o: o.update(matrix=[]), "matrix")
        self.mutate("G07", "final", lambda o: o.update(rejected=["missing"]), "controls")
        self.mutate("G09", "plan", lambda o: o["cases"][0].update(expected=8), "frozen")
        self.mutate("G12", "final", lambda o: o.update(reachable=["delete.v1"]), "P-A.*A-P.*A&D")

    def test_engineering_mode_and_thresholds(self):
        for k, v in (("exit_code", 1), ("executed", 0), ("ignored", 2), ("failed", 1)):
            self.mutate("G08", "final", lambda o: o["commands"]["tests"].update({k: v}), k)
        self.mutate("G08", "final", lambda o: o["commands"]["tests"].update(executed=99), "export")
        self.mutate("G10", "final", lambda o: o.update(mode="mock"), "mode")
        self.mutate("G10", "plan", lambda o: o.update(mode="no-dependency"), "basis")
        self.mutate("G13", "final", lambda o: o["measurements"].update(duration_seconds=9), "threshold")
        self.mutate("G14", "final", lambda o: o["measurements"].update(lost_units=11), "threshold")
        self.mutate("G14", "plan", lambda o: o.update(version="replacement"), "STALE")
        self.mutate("G15", "interim", lambda o: o["checkpoint"].update(samples=1), "shortfall")
        self.mutate("G15", "final", lambda o: o["measurements"].update(traffic_percent=20), "traffic")
        self.mutate("G15", "plan", lambda o: o.update(environment="other"), "authorization")
        self.mutate("G16", "final", lambda o: o.update(recovered={}), "recovery")

    def test_receipts_and_paths(self):
        self.mutate("G00", "collect", lambda o: o.update(blockers=["open"]), "blockers")
        self.mutate("G00", "collect", lambda o: o["deliveries"]["scope"].update(anchor="absent"), "anchor")
        for path in ("../secret", "evidence/../project.json", "evidence/C:temp", "/tmp/fixture"):
            self.mutate("G00", "final", lambda o: o.update(evidence=path), "path|relative")

    def test_frozen_files_and_plan_cannot_drift(self):
        self.mutate("G00", "plan", lambda o: o.update(owner="changed"), "STALE")
        path = self.root / "evidence/G01-final.txt"
        before = path.read_bytes()
        try:
            for content in (b"", b"replaced"):
                path.write_bytes(content)
                report = Audit(self.root).run()
                self.assertFalse(report["complete"])
                self.assertEqual(report["gates"]["G01"]["status"], "STALE")
                self.assertEqual(report["gates"]["G02"]["status"], "BLOCKED")
        finally:
            path.write_bytes(before)

    def test_export_and_raw_log_must_match(self):
        self.mutate("G00", "final", lambda o: o.update(run_id="other"), "export mismatch")
        self.mutate("G00", "final", lambda o: o["runs"][0].update(evidence="evidence/absent"), "STALE")

    def test_movable_and_pinned(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "copy"
            shutil.copytree(self.root, dest)
            pin = Audit(self.root).run()["digest"]
            for expected, code in ((pin, 0), ("tampered", 1)):
                result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "refactor.py"),
                                         "report", str(dest), "--pin", expected], capture_output=True)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(json.loads(result.stdout)["complete"], code == 0)


class ShortRun(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        initialize(self.root, "G03", "scope-v1", "Node HTTP", "C# RPC")

    def test_early_stop(self):
        complete(self.root, route("G03"))
        result = Audit(self.root).run()
        self.assertTrue(result["complete"])
        self.assertEqual(result["highest"], "G03")
        self.assertEqual(result["gates"]["G15"]["status"], "OUT_OF_SCOPE")

    def test_blocked_recovery(self):
        with self.assertRaisesRegex(ValueError, "upstream"):
            Audit(self.root).run(("G01", "plan"))
        complete(self.root, ["G16"])
        result = Audit(self.root).run()
        self.assertEqual(result["gates"]["G16"]["status"], "PASS")
        self.assertFalse(result["complete"])

    def test_missing_case_stays_in_denominator(self):
        for phase in PHASES[:3]:
            fill(self.root, "G00", phase)
            if phase == "plan":
                path = self.root / "G00/plan.json"
                plan = read(path)
                plan["cases"].append(dict(plan["cases"][0], id="C2"))
                save(path, plan)
            if phase != "final":
                Audit(self.root).run(("G00", phase))
        stats = Audit(self.root).run()["gates"]["G00"]["final"]
        self.assertEqual(stats["required"], 2)
        self.assertEqual(stats["passed"], 1)
        self.assertEqual(stats["results"]["C2"], "NOT_RUN")

    def test_rust_profile_requires_workspace_verify(self):
        from gate_checks import validate_plan
        from gate_policy import plan_template
        obj = plan_template("G08")
        for key, value in obj.items():
            if value == "":
                obj[key] = "fixture"
        obj["inputs"] = "evidence/input.txt"
        (self.root / obj["inputs"]).write_text("cargo metadata")
        obj["cases"][0].update(id="sku", subject="POST", rule="reject", input="abc", expected=400)
        ctx = Audit(self.root)
        ctx.project["rust_workspace"] = True
        ctx.plans["G06"] = dict(matrix=[])
        obj["commands"]["tests"] = "cargo test"
        with self.assertRaisesRegex(ValueError, "xtask"):
            validate_plan(ctx, "G08", obj, Evidence(self.root))
        obj["commands"]["tests"] = "cargo xtask verify"
        validate_plan(ctx, "G08", obj, Evidence(self.root))

    def test_invalid_input(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            initialize(self.root, "G00", "scope", "Ruby", "PHP")
        for raw in ('{"v": 1, "v": 2}', '{"bad": NaN}', '[]', '{'):
            (self.root / "project.json").write_text(raw)
            with self.assertRaises(ValueError):
                Audit(self.root)


if __name__ == "__main__":
    unittest.main()

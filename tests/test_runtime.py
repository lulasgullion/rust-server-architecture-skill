"""Protocol-neutral execution evidence and regression tests."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import test_refactor as fx
from gate_checks import Evidence, digest, read
from refactor import Audit, authority, route
from test_refactor import initialize
import runtime_evidence as rt


class Runtime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name) / "worker"
        initialize(cls.root, "G14", "synthetic job", "queue", "worker")
        fx.complete(cls.root, route("G14"))
        cls.policy = authority(cls.root)

    def edit(self, name, update, match, gate="G14", phase="final"):
        path = self.root / name
        bak = path.read_bytes()
        try:
            obj = read(path)
            update(obj)
            fx.save(path, obj)
            with self.assertRaisesRegex(ValueError, match):
                Audit(self.root).run((gate, phase))
        finally:
            path.write_bytes(bak)

    def witness(self, change, match):
        path = self.policy / "witness-G14-final.json"
        old = path.read_bytes()
        pointer = read(path)
        evidence = self.root / pointer["file"]
        data = evidence.read_bytes()
        try:
            raw = read(evidence)
            change(raw)
            pointer.update(fx.export(self.root, pointer["file"], raw))
            fx.save(path, pointer)
            with self.assertRaisesRegex(ValueError, match):
                Audit(self.root).run(("G14", "final"))
        finally:
            evidence.write_bytes(data)
            path.write_bytes(old)

    def test_cross_workspace_and_wrong_image(self):
        for key, error in [("workspace", "process workspace"), ("image", "loaded artifact"),
                           ("entrypoint", "launched entrypoint")]:
            with self.subTest(key=key):
                self.witness(lambda w: w["processes"]["42"].update({key: "unrelated"}), error)

    def test_no_document_only_or_unhandled_success(self):
        self.witness(lambda w: w["calls"]["C1"].update(dispatch="unmatched"), "not dispatched")
        self.witness(lambda w: w["calls"]["C1"].update(code=404), "success code")
        self.witness(lambda w: w["calls"]["C1"]["route"].update(handler="fallback"), "runtime route")
        self.edit(self.policy / "execution.json", lambda d: d["positives"].pop("C3"),
                  "missing positive operation", "G06", "plan")

    def test_readback_and_reference_are_mandatory(self):
        self.edit("evidence/G14-final-C1-terminal.json", lambda d: d.update(terminal="queued"),
                  "not completed")
        self.edit("evidence/G14-final-C1-terminal.json", lambda d: d.update(effects={}),
                  "side effects")
        self.edit("evidence/G11-final-C1-original.json", lambda d: d.update(effects={}),
                  "equivalence", "G11")
        self.edit("evidence/G14-final-C3-terminal.json", lambda d: d.update(invocation="other"),
                  "terminal invocation")

    def test_ambiguous_codes_and_peer_changes(self):
        for code in ("400|503", ["400", "503"], "4xx", "*", "default", True, "400,404"):
            with self.subTest(code=code), self.assertRaises(ValueError):
                rt.exact_code(code)
        ctx = SimpleNamespace(cases={"x": dict(rule="r", variant="wrong",
            expected=dict(accepted=False, code="E", state={}))},
            rules={"r": {"slot": "s"}}, examples={"x": {"input": {"context": {}}}})
        raw = dict(trace_id="t", chain_sha256=digest(1), control=dict(peers=digest({})))
        hit = dict(rule="r", slot="s", accepted=False, trace_id="t", chain=digest(1),
                   code="E", changed=["s"], peers=digest({}))
        rt.check_field(ctx, "x", hit, raw)
        for key, value in (("rule", "other"), ("changed", ["s", "other"]), ("peers", digest(2)),
                           ("chain", digest(2)), ("accepted", True), ("code", "E|F")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                rt.check_field(ctx, "x", {**hit, key: value}, raw)

    def test_wrong_fingerprint_and_missing_suite(self):
        for key in ("contracts", "tests", "runner", "revision"):
            with self.subTest(key=key):
                self.witness(lambda w: w["after"].update({key: digest("stale")}), "fingerprint")
        self.witness(lambda w: w["native"]["tests"].update(initial={}), "fields")
        self.witness(lambda w: w["native"]["tests"]["initial"].update(integration="IGNORED"), "fields")
        self.witness(lambda w: w["native"]["tests"]["initial"].update(integration="FAIL"), "incident")
        self.witness(lambda w: w["native"]["tests"].update(workspace="foreign"), "native workspace")

    def test_ignored_recovery_needs_unique_child(self):
        ctx = Audit(self.root)
        ctx.run()
        rec = read(self.root / "G14/final.json")
        data = read(self.root / "evidence/witness-G14-final.json")["native"]
        suite = data["tests"]
        suite["initial"]["integration"] = "IGNORED"
        rel = "evidence/rerun.json"
        child = dict(id="supplement-1", test="integration", parent=rec["run_id"], suite="tests",
                     runner=suite["runner"], workspace=suite["workspace"], version=rec["version"],
                     status="PASS", command="go test -run ^integration$ ./...")
        from runtime_fixture import engine
        # An isolated child trial must not edit the shared sealed run.
        original = self.root / suite["engine"]["file"]
        self.addCleanup(original.write_bytes, original.read_bytes())
        suite["engine"] = engine(self.root, rec["run_id"], rec["version"], suite, "IGNORED")
        child["engine"] = engine(self.root, child["id"], rec["version"], suite, command=child["command"])
        suite["supplements"] = {"integration": fx.export(self.root, rel, child)}
        proof = Evidence(self.root)
        report = rt.native_inventory(ctx, "G14", rec, data, proof)
        self.assertEqual(report["tests"]["rerun_passed"], ["integration"])
        with self.assertRaisesRegex(ValueError, "reused"):
            rt.native_inventory(ctx, "G14", rec, data, proof)
        suite["supplements"]["integration"] = fx.export(self.root, rel, dict(child, id="other", test="sibling"))
        with self.assertRaisesRegex(ValueError, "ignored test rerun"):
            rt.native_inventory(ctx, "G14", rec, data, Evidence(self.root))

    def test_ledger_gap_and_repeated_green(self):
        self.edit(self.policy / "witness-G14-final.json",
                  lambda d: d.update(attempts=["failed", "G14-final"]), "omitted attempt")
        ctx = Audit(self.root)
        ctx.run()
        ctx.archive = {"old": dict(cases={"C1": "FAIL"})}
        record = read(self.root / "G14/final.json")
        cases = {c["id"]: c for c in ctx.plans["G14"]["cases"]}
        witness = dict(incidents=[])
        def check():
            return rt.reconcile_history(ctx, "G14", "final", record, witness,
                                        Evidence(self.root), "monitor", cases)
        with self.assertRaisesRegex(ValueError, "unresolved"):
            check()
        before = dict(prior="old", case="C1", status="FAIL", conditions=digest(cases["C1"]),
                      observed=fx.iso(3))
        rel = "evidence/incident.json"
        fx.save(self.root / rel, dict(before, actual=6, diagnostic="stale result"))
        item = dict(before, evidence=rel, cause="read timing", fix="await completion", reviewer="peer",
                    rerun=record["run_id"])
        witness["incidents"] = [item]
        self.assertEqual(check()[0]["prior"], "old")
        for key, value in (("cause", ""), ("fix", ""), ("reviewer", "monitor"),
                           ("conditions", digest("shortened")), ("rerun", "other")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                witness["incidents"] = [{**item, key: value}]
                check()

    def test_independent_dimensions_and_stale_recheck(self):
        result = Audit(self.root).run()
        self.assertTrue(result["ready_for_release"])
        for dim in ("documented", "implemented", "reachable", "successful", "equivalent"):
            self.assertEqual(result["operation_coverage"][dim]["ids"], [fx.OP])
        file = self.root / "evidence/G09-source.bin"
        data = file.read_bytes()
        try:
            file.write_bytes(b"new candidate")
            result = Audit(self.root).run()
            self.assertFalse(result["ready_for_release"])
            self.assertEqual(result["operation_coverage"]["documented"]["verified"], 1)
            self.assertEqual(result["operation_coverage"]["equivalent"]["verified"], 0)
            self.assertEqual(result["gates"]["G09"]["status"], "STALE")
        finally:
            file.write_bytes(data)

    def test_failed_first_seal_is_retained(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "record"
            (root / "evidence").mkdir(parents=True)
            ctx = SimpleNamespace(root=root, plans={"G09": {"cases": [{"id": "A"}]}},
                                  execution={"tests": {"G09": {}}})
            bad = dict(run_id="old", at=fx.iso(3), version="first",
                       runs=[dict(id="A", actual=0, status="FAIL")])
            rt.retain_failure(ctx, "G09", "final", bad, {})
            rt.retain_failure(ctx, "G09", "final", bad, {})
            self.assertEqual(len(list((root / "evidence").iterdir())), 1)
            with self.assertRaisesRegex(ValueError, "missing failure"):
                rt.reconcile_failures(ctx, "G09", "final", dict(run_id="new"),
                                      dict(incidents=[]), Evidence(root))

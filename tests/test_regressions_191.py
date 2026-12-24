"""Adversarial acceptance controls for 1.9.1. Synthetic data only, no external services."""

import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import test_refactor as fx
import runtime_evidence as rt
from gate_checks import Evidence, digest, read
from refactor import Audit, authority
from runtime_fixture import engine


class Protocol(unittest.TestCase):
    def test_success_on_versioned_http(self):
        for protocol in ("http", "HtTpS", "HTTP/1.1", "HTTP/2", "HTTP/3", "h2", "H2C", "h3"):
            r = dict(protocol=protocol, entry="GET /probe")
            with self.subTest(protocol=protocol):
                rt.http_success(r, 201, "created", {"metadata": {"status": 201}})
                for status in (404, 503, "302", "2xx", True):
                    with self.assertRaisesRegex(ValueError, "concrete 2xx"):
                        rt.http_success(r, status, str(status), {"metadata": {}})
                with self.assertRaisesRegex(ValueError, "conflicting"):
                    rt.http_success(r, 200, "404", {"metadata": {"status": 200}})
                with self.assertRaisesRegex(ValueError, "oracle"):
                    rt.http_success(r, 200, "ok", {"metadata": {"status": 404}})
        for proto in ("HTTP/99", "HTTP+JSON", "unknown"):
            with self.assertRaisesRegex(ValueError, "protocol"):
                rt.http_entry(dict(protocol=proto, entry="GET /probe"))
        rt.http_success(dict(protocol="queue", entry="topic"), "delivered", "done", {})

    def test_field_ranges_are_not_codes(self):
        for code in ("400-499", "400..499", "400或422", "400，422", "400|422", "4xx", "400/422"):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "ambiguous"):
                rt.exact_code(code)
        for code in ("BAD_REQUEST", "scope.invalid", "E-42", "400", 400, -32600):
            rt.exact_code(code)


class Recovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.source = Path(tmp.name) / "base"
        fx.initialize(cls.source, "G14", "unsealed report", "queue", "worker")
        for gate in fx.route("G14"):
            for phase in fx.PHASES:
                fx.fill(cls.source, gate, phase)
                if (gate, phase) == ("G14", "final"):
                    return
                Audit(cls.source).run((gate, phase))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "new"
        shutil.copytree(self.source, self.root)
        shutil.copytree(authority(self.source), authority(self.root))
        self.path = self.root / "G14/final.json"
        self.rec = read(self.path)
        self.pointer = authority(self.root) / "witness-G14-final.json"
        self.pin = read(self.pointer)
        self.w = read(self.root / self.pin["file"])
        self.suite = self.w["native"]["tests"]

    def seal(self):
        self.pin.update(fx.export(self.root, self.pin["file"], self.w))
        fx.save(self.pointer, self.pin)
        Audit(self.root).run(("G14", "final"))

    def child(self, token="new-rerun", command="go test -run ^integration$ ./...", **change):
        suite = self.suite
        version = self.rec["version"]
        suite["initial"]["integration"] = "IGNORED"
        suite["engine"] = engine(self.root, self.rec["run_id"], version, suite, "IGNORED")
        data = dict(id=token, parent=self.rec["run_id"], test="integration", suite="tests",
                    version=version, workspace=suite["workspace"], runner=suite["runner"],
                    command=command, status="PASS")
        if token != self.rec["run_id"]:
            data["engine"] = engine(self.root, token, version, suite, command=command)
        else:
            data["engine"] = suite["engine"]
        if change:
            raw = read(self.root / data["engine"]["file"])
            raw.update(change)
            data["engine"] = fx.export(self.root, data["engine"]["file"], raw)
        suite["supplements"]["integration"] = fx.export(self.root, "evidence/child.json", data)

    def test_child_and_parent_must_differ(self):
        self.child(token=self.rec["run_id"])
        with self.assertRaisesRegex(ValueError, "reused parent"):
            self.seal()

    def test_wrong_command_even_with_green_result(self):
        self.child(command="go test -run ^Unrelated$ ./...")
        with self.assertRaisesRegex(ValueError, "ignored test rerun"):
            self.seal()

    def test_wrong_engine_selector(self):
        self.child(selected=["other"])
        with self.assertRaisesRegex(ValueError, "selection"):
            self.seal()

    def test_early_success_without_required_peer(self):
        pin = self.suite["engine"]
        raw = read(self.root / pin["file"])
        raw["events"]["integration"]["checks"] = {}
        self.suite["engine"] = fx.export(self.root, pin["file"], raw)
        with self.assertRaisesRegex(ValueError, "peer"):
            self.seal()

    def test_matching_child_can_seal(self):
        self.child()
        self.seal()
        self.assertTrue((self.root / "G14/final.lock.json").is_file())

    def test_omitted_rows_survive_complete_retry(self):
        fx.save(self.path, dict(self.rec, run_id="prior", runs=self.rec["runs"][:1]))
        with self.assertRaisesRegex(ValueError, "NOT_RUN"):
            self.seal()
        failures = list((self.root / "evidence").glob("failed-G14-final-*.json"))
        self.assertEqual(len(failures), 1)
        self.assertEqual(read(failures[0])["failures"],
                         {k: dict(status="NOT_RUN", actual=None) for k in ("C2", "C3")})
        fx.save(self.path, self.rec)
        with self.assertRaisesRegex(ValueError, "missing failure resolution"):
            self.seal()
        self.assertFalse(Audit(self.root).run()["ready_for_release"])

    def test_empty_observation_and_missing_native_result(self):
        ctx = SimpleNamespace(root=self.root, plans={"G14": read(self.root / "G14/plan.json")},
                              execution=read(authority(self.root) / "execution.json"))
        rt.retain_failure(ctx, "G14", "final", dict(self.rec, runs=[], commands={}), {})
        entry = read(next((self.root / "evidence").glob("failed-G14-final-*.json")))
        expected = {"C1", "C2", "C3", digest(["tests", "integration"])}
        self.assertEqual(entry["failures"], {k: dict(status="NOT_RUN", actual=None) for k in expected})

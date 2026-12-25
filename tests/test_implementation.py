"""Exercise G09 separately from the full release workflow."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

import test_refactor as fx
from assistants import instructions
from gate_checks import Evidence, read
import implementation as impl
import implementation_model as m
import implementation_report as report
import pilot_model


class Development(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name)/"campaign"
        fx.initialize(cls.root, "G09", "local", "source", "target")
        fx.complete(cls.root, fx.route("G09"))
        cls.ctx = fx.Audit(cls.root)
        cls.result = cls.ctx.run()

    def test_report_and_recovery(self):
        self.assertTrue(self.result["complete"], self.result["gates"]["G09"].get("error"))
        text = (self.root/impl.REPORT).read_text("utf8")
        self.assertEqual(text.count("\n## "), 30)
        self.assertEqual(text.count("\x60"*3+"mermaid"), 8)
        for title in (*report.VIEWS, *report.TITLES, *report.DIMENSIONS):
            self.assertIn(title, text)
        self.assertEqual(len(report.FILES), 30)
        self.assertEqual(len(m.OUT), 9)
        self.assertFalse(set(m.OUT) & set(m.EXTRA))
        stats = self.result["implementation_acceptance"]["coverage"]
        self.assertEqual(len(stats), 20)
        self.assertGreater(stats["历史批次回归覆盖率"]["verified"], 0)
        index = read(self.root/m.BASE/"implementation-trace.json")
        for case, row in index["cases"].items():
            for kind, ids in row["links"].items():
                for name in ids:
                    self.assertIn(case, index["reverse"][kind][name])
        with zipfile.ZipFile(self.root/impl.KIT) as z, tempfile.TemporaryDirectory() as work:
            self.assertIsNone(z.testzip())
            z.extractall(work)
            for n in ("library", "worker"):
                d = Path(work)/m.prefix(n)
                subprocess.run([sys.executable, "-B", d/m.RUNNER, "unpack", "--project", Path(work)/n], check=True)
                for action in ("build", "reject-config", "start", "check", "test", "stop", "rollback"):
                    output = Path(work) / (n + "-" + action + ".json")
                    subprocess.run([sys.executable, "-B", d/m.RUNNER, action, "--project", Path(work)/n,
                                    "--run-id", n, "--output", output], check=True)
                    if action == "test":
                        self.assertEqual(read(output)["cases"], read(d/"execution.json")["cases"])
                        self.assertIn("C1", read(output)["cases"])
                self.assertIn("def handle", (Path(work)/n/"src/core/main.py").read_text())
                self.assertTrue(all((d/f).is_file() for f in (*m.EXTRA, *m.OUT)))

    def test_assistants(self):
        methods = instructions("G09", http=False)
        self.assertEqual(len(methods), 8)
        self.assertEqual(sum(len(x["sections"]) for x in methods.values()), 16)
        with self.assertRaisesRegex(ValueError, "missing"):
            instructions("G09", roots=[])

    def test_predecessor_and_immutability(self):
        path = self.root/m.prefix("library")/"acceptance.json"
        data = path.read_bytes()
        try:
            path.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "delivery differs"):
                impl.replay(self.ctx, Evidence(self.root), "worker")
        finally:
            path.write_bytes(data)
        self.assertNotIn("/", m.key("../x"))
        self.assertNotEqual(m.key("CON"), "CON")

    def test_scope_and_trace_corruption(self):
        ctx = self.ctx
        for name, mutate, error in [
                ("model", lambda d: d["methods"].pop("red"), "missing"),
                ("model", lambda d: d["tasks"]["dispatch"].update(anchor="src/task/main.py#L9999"), "line"),
                ("model", lambda d: d["modules"].pop("task"), "missing"),
                ("model", lambda d: d["operations"].pop(fx.OP), "missing"),
                ("history", lambda d: d["dispatch"]["trials"][0].update(observed={"result": 3}), "red"),
                ("observation", lambda d: d.update(run_id="batch-library"), "duplicate"),
                ("observation", lambda d: d.update(observer="team"), "independent"),
                ("observation", lambda d: d.update(deviations=["reverse import"]), "deviation"),
                ("observation", lambda d: d["calls"][fx.OP].pop(), "call chain"),
                ("observation", lambda d: d["flows"][fx.OP].clear(), "data flow"),
                ("observation", lambda d: d["permissions"][fx.OP].update(rule="bypass"), "permission"),
                ("checks", lambda d: d["dependencies"].pop("core"), "architecture"),
                ("checks", lambda d: d["rollback"].update(restored={"n": 9}), "readback"),
                ("execution", lambda d: d["cases"].pop("C2"), "missing"),
                ("execution", lambda d: d["cases"]["C1"].update(cleanup=False), "assertion"),
                ("execution", lambda d: d["properties"][fx.OP].pop(), "property"),
                ("action-build", lambda d: d.update(exit_code=1), "failed"),
                ("origin", lambda d: d.update(revision="bogus"), "origin"),
                ("changes", lambda d: d.clear(), "delivery differs")]:
            with self.subTest(name=name, error=error):
                p = self.root/m.prefix("worker")/(name+".json")
                raw = p.read_bytes()
                try:
                    obj = read(p)
                    mutate(obj)
                    fx.save(p, obj)
                    with self.assertRaisesRegex(ValueError, error):
                        impl.replay(ctx, Evidence(self.root))
                finally:
                    p.write_bytes(raw)
        impl.replay(ctx, Evidence(self.root))

    def test_pilot_coverage_and_archived_runs(self):
        ctx = self.ctx
        impl.replay(ctx, Evidence(self.root))
        first = ctx.batches[0]
        self.assertTrue(ctx.pilot["cases"].keys() <= first.run["cases"].keys())
        self.assertIn(fx.OP, first.impact["operations"])
        self.assertIn(fx.OP, first.run["properties"])
        original = ctx.archive
        try:
            ctx.archive = {"batch-library": {}}
            with self.assertRaisesRegex(ValueError, "duplicate batch run"):
                impl.replay(ctx, Evidence(self.root))
        finally:
            ctx.archive = original
        path = self.root/m.prefix("library")/"dependencies.bin"
        data = path.read_bytes()
        try:
            path.write_bytes(b"other dependencies")
            with self.assertRaisesRegex(ValueError, "batch build bytes"):
                impl.replay(ctx, Evidence(self.root))
        finally:
            path.write_bytes(data)

    def test_diff(self):
        before = {"a": b"1", "b": b"2", "c": b"3"}
        after = {"a": b"2", "d": b"4", "e": b"3"}
        allowed = {"a": "M", "b": "D", "d": "A", "e": "R:c"}
        self.assertEqual(len(m.delta(before, after, allowed)), 4)
        for name in allowed:
            with self.assertRaises(ValueError):
                m.delta(before, after, {k: v for k, v in allowed.items() if k != name})
        with self.assertRaisesRegex(ValueError, "move"):
            m.delta(before, dict(after, e=b"5"), allowed)

    @unittest.skipUnless(shutil.which("git"), "requires git")
    def test_commit_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            def git(*args):
                return subprocess.check_output(["git", "-C", d, *args]).decode().strip()
            git("init", "-q")
            (d/"source.py").write_bytes(b"print(1)")
            git("add", "source.py")
            git("-c", "user.name=Fixture", "-c", "user.email=local@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-qm", "initial")
            scope = dict(revision=git("rev-parse", "HEAD"), files={"source.py": ["task"]})
            (d/"source.py").write_bytes(b"print(2)")
            data, info = m.export(d, scope)
            files = pilot_model.sources(data, scope["files"])
            self.assertEqual(files["source.py"], b"print(1)")
            m.check_origin(scope, files, info)
            with self.assertRaisesRegex(ValueError, "origin"):
                m.check_origin(scope, {"source.py": b""}, info)

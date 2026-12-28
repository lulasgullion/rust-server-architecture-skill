"""The analysis stage uses pinned instructions, source evidence and independent acceptance."""
import copy
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_refactor as fx
from assistants import BLUEPRINT, WRITING, instructions
from deliveries import bundle
from gate_checks import Evidence, read
from gate_policy import GUIDE
from project_analysis import INDEX, MODEL, REPORT, ROLE, diagrams, validate, verify
from refactor import Audit, route
from test_refactor import initialize
from source_analysis import entries, scan, validate_index


class Methods(unittest.TestCase):
    def test_required_methods_and_pin(self):
        self.assertEqual(set(instructions("G00")), {BLUEPRINT})
        self.assertEqual(set(instructions("G03")), {BLUEPRINT, WRITING})
        with self.assertRaisesRegex(ValueError, "required analysis skill"):
            instructions("G01", roots=[])
        with tempfile.TemporaryDirectory() as work:
            home = Path(work) / "skills"
            shutil.copytree(GUIDE.parent / "skills", home)
            self.assertEqual(instructions("G03", [home]), instructions("G03"))
            (home / WRITING / "SKILL.md").write_text("different")
            with self.assertRaisesRegex(ValueError, WRITING):
                instructions("G03", [home])
        with patch.dict("assistants.TOPICS", {BLUEPRINT: {"calls": "nonexistent"}}):
            with self.assertRaisesRegex(ValueError, "missing analysis instruction"):
                instructions("G00")

    def test_inventory_without_source_text(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work).resolve()
            root = folder / "evidence-record"
            initialize(root, "G03", "review", "multi-language", "same stack")
            ctx = Audit(root)
            (root / "generated.rs").write_text("fn main() {}")
            (folder / "other.ts").write_text("router.post('/private-value', handler)")
            (folder / "main.rs").write_text("fn main() {}\n// fn main() {}")
            (folder / "worker.py").write_text("if __name__ == '__main__': run()")
            (folder / "bad.py").write_bytes(b"\xff")
            (folder / ".env").write_text("secret")
            (folder / "target").mkdir()
            (folder / "target" / "demo.rs").write_text("fn main() {}")
            data = scan(ctx, folder)
            validate_index(ctx, data)
            self.assertEqual(entries(data), ["main.rs#L1", "other.ts#L1", "worker.py#L1"])
            self.assertEqual(data["skipped"], {"bad.py": "non-UTF-8"})
            self.assertNotIn("private-value", json.dumps(data))
            self.assertNotIn("secret", json.dumps(data))
            with self.assertRaisesRegex(ValueError, "workspace"):
                scan(ctx, folder, "another checkout")
            data["files"]["main.rs"]["signals"]["entry"].append(3)
            with self.assertRaisesRegex(ValueError, "signals"):
                validate_index(ctx, data)


class Analysis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name) / "record"
        initialize(cls.root, "G03", "review", "Python", "Python")
        fx.complete(cls.root, route("G03"))
        cls.ctx = Audit(cls.root)
        cls.result = cls.ctx.run()
        cls.run_id = read(cls.root / "G03/final.json")["run_id"]
        cls.model = read(cls.root / MODEL)

    def test_skill_required_during_audit(self):
        with patch("assistants.resolve", return_value=[]):
            result = Audit(self.root).run()
        self.assertIn("required analysis skill", result["gates"]["G00"]["error"])
        self.assertEqual(result["gates"]["G03"]["status"], "BLOCKED")
        self.assertFalse(result["complete"])

    def test_recovered_report(self):
        self.assertTrue(self.result["complete"])
        self.assertFalse(self.result["ready_for_release"])
        self.assertEqual(self.result["project_analysis"], REPORT)
        doc = bundle(self.ctx)["analysis_report"]
        self.assertEqual(doc.encode("utf8"), (self.root / REPORT).read_bytes())
        self.assertEqual(len(self.model["methods"]), 11)
        self.assertEqual(len(re.findall(r"^### G0\d ·", doc, re.M)), 15)
        self.assertEqual(doc.count("\x60\x60\x60mermaid"), 4)
        for name in ("架构图", "模块依赖图", "调用链图", "数据流图", BLUEPRINT, WRITING, fx.DISABLED):
            self.assertIn(name, doc)
        for rel in (INDEX, MODEL, REPORT):
            self.assertIn(rel, self.result["gates"]["G03"]["files"])

    def test_only_relevant_participants_and_escaped_labels(self):
        model = copy.deepcopy(self.model)
        model["modules"]['Unused "module"'] = dict(model["modules"]["core"])
        for op in model["operations"].values():
            op["steps"][0]["action"] = "dispatch; click X"
        graphs = diagrams(model)
        self.assertIn("subgraph U", "\n".join(graphs["架构图"]))
        self.assertIn("Unused #34;module#34;", "\n".join(graphs["模块依赖图"]))
        self.assertIn("dispatch#59; click X", "\n".join(graphs["调用链图"]))
        for title in ("调用链图", "数据流图"):
            self.assertNotIn("Unused", "\n".join(graphs[title]))

    def test_each_diagram_is_required_even_before_sealing(self):
        path = self.root / REPORT
        original = path.read_bytes()
        self.addCleanup(path.write_bytes, original)
        for title, lines in diagrams(self.model).items():
            with self.subTest(title=title):
                path.write_bytes(original.replace("\n".join(lines).encode("utf8"), b"flowchart LR"))
                with self.assertRaisesRegex(ValueError, "report or diagrams"):
                    verify(self.ctx, self.ctx.delivered["G03"], Evidence(self.root), self.run_id)
                audit = Audit(self.root)
                result = audit.run()
                self.assertEqual(result["gates"]["G03"]["status"], "STALE")
                self.assertFalse(result["complete"])
                self.assertIsNone(bundle(audit)["analysis_report"])
        path.unlink()
        result = Audit(self.root).run()
        self.assertEqual(result["gates"]["G03"]["status"], "STALE")
        self.assertIn(REPORT, result["gates"]["G03"]["snapshot"])

    def test_missing_source_or_independent_review(self):
        for rel, gate in ((INDEX, "G01"), (MODEL, "G03"), (self.ctx.trust / "accept-G03.json", "G03")):
            path = self.root / rel
            original = path.read_bytes()
            try:
                if path.name == "accept-G03.json":
                    approvals = read(path)
                    approvals.pop(ROLE)
                    fx.save(path, approvals)
                else:
                    path.unlink()
                result = Audit(self.root).run()
                self.assertEqual(result["gates"][gate]["status"], "STALE")
                self.assertIsNone(result["project_analysis"])
            finally:
                path.write_bytes(original)

    def test_coverage_anchors_and_binding(self):
        for mutate in (
            lambda x: x["methods"].pop("summary"),
            lambda x: x["methods"]["risks"].update(method_sha256="0" * 64),
            lambda x: x["methods"]["calls"].update(finding="placeholder"),
            lambda x: x["methods"]["stack"].update(anchor="core.py#L999"),
            lambda x: x["methods"]["summary"].update(skill=BLUEPRINT),
            lambda x: x["entry_review"].clear(),
            lambda x: x["entry_review"]["handler.py#L2"].update(operations=["unknown"]),
            lambda x: x["operations"].pop(fx.DISABLED),
            lambda x: x["modules"]["adapter"].update(depends=["unknown"]),
            lambda x: x["operations"][fx.OP].update(steps=[]),
            lambda x: x["operations"][fx.OP].update(data=[]),
            lambda x: x["operations"][fx.OP]["steps"][0].update(module="absent"),
            lambda x: x["operations"][fx.OP]["data"][0].update(origin="absent"),
            lambda x: x["operations"][fx.OP].update(rejection=""),
            lambda x: x.update(final_run="old"),
            lambda x: x.update(sources="old"),
        ):
            obj = copy.deepcopy(self.model)
            mutate(obj)
            with self.assertRaises(ValueError):
                validate(self.ctx, obj, self.run_id)

    def test_cli_round_trip_and_source_drift(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "test"
            src = self.root.parent / "source-record"
            shutil.copytree(self.root, root)
            shutil.copytree(self.ctx.trust, fx.authority(root))
            opts = ["--task", "analysis", "--project", str(src), "--workspace-id", self.ctx.project["workspace"]]

            def invoke(cmd, action, *args, code=0):
                proc = subprocess.run([sys.executable, "-B", str(fx.SCRIPTS / "refactor.py"), cmd, str(root),
                                       action, *args, *opts], capture_output=True, encoding="utf8")
                self.assertEqual(proc.returncode, code, proc.stderr)
                return proc.stderr if code else json.loads(proc.stdout)

            (root / INDEX).unlink()
            invoke("analysis", "scan")
            self.assertIn("refusing to overwrite", invoke("analysis", "scan", code=2))
            self.assertEqual(read(root / INDEX), self.ctx.source_index)
            # Resealing protects bytes as well as the normalized inventory.
            shutil.copyfile(self.root / INDEX, root / INDEX)
            result = invoke("analysis", "prepare")
            self.assertEqual(result["instructions"], instructions("G03"))
            (root / REPORT).unlink()
            invoke("analysis", "render")
            self.assertEqual((root / REPORT).read_bytes(), (self.root / REPORT).read_bytes())
            invoke("seal", "G03", "collect")
            path = src / "core.py"
            original = path.read_bytes()
            self.addCleanup(path.write_bytes, original)
            path.write_text("def handle(): return 42")
            for cmd, action, args in (("analysis", "render", []), ("seal", "G03", ["collect"]),
                                      ("seal", "G01", ["plan"])):
                self.assertIn("source changed", invoke(cmd, action, *args, code=2))

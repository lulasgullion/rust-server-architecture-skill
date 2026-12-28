"""G04 acceptance is tied to the approved analysis, strategy and implementation work."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_refactor as fx
from assistants import BLUEPRINT, WRITING, instructions
from deliveries import bundle
from design_model import MODEL, REPORT, ROLE, TRACE, validate
from gate_checks import Evidence, read
from refactor import Audit, route
from test_refactor import initialize
from refactoring_plan import diagrams, trace, verify


class Design(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name) / "record"
        initialize(cls.root, "G04", "service", "Python", "Go")
        fx.complete(cls.root, route("G04"))
        cls.ctx = Audit(cls.root)
        cls.result = cls.ctx.run()
        cls.model = read(cls.root / MODEL)
        cls.run_id = read(cls.root / "G04/final.json")["run_id"]

    def test_plan_and_end_to_end_trace(self):
        self.assertTrue(self.result["complete"])
        self.assertEqual(self.result["highest"], "G04")
        self.assertFalse(self.result["ready_for_release"])
        self.assertEqual(self.result["refactoring_plan"], REPORT)
        doc = bundle(self.ctx)["refactoring_plan"]
        self.assertEqual(doc.encode("utf8"), (self.root / REPORT).read_bytes())
        self.assertIn("# 项目重构设计与实施方案", doc)
        self.assertEqual(doc.count("\x60\x60\x60mermaid"), 8)
        for title in ("重构前后架构对比图", "目标系统架构图", "目标模块依赖图", "目标调用链图",
                      "目标数据流图", "新旧系统迁移关系图", "分批实施依赖图", "回退流程图"):
            self.assertIn("### " + title, doc)
        for rel in (MODEL, TRACE, REPORT):
            self.assertIn(rel, self.result["gates"]["G04"]["files"])
        matrix = read(self.root / TRACE)
        self.assertEqual(matrix, trace(self.ctx, self.model))
        self.assertEqual(matrix["inputs"]["analysis_seal"], self.result["gates"]["G03"]["seal"])
        self.assertEqual(set(matrix["operations"]), {fx.OP, fx.DISABLED})
        self.assertEqual(matrix["operations"][fx.DISABLED]["disposition"], "disable")
        self.assertEqual(matrix["operations"][fx.OP]["delivery"], "worker")
        task = matrix["operations"][fx.OP]["rules"]["result"]
        self.assertIn(task, matrix["operations"][fx.OP]["origins"]["adapter"])
        self.assertEqual(matrix["tasks"][task]["file"], "src/task/main.py")
        self.assertIn(matrix["tasks"][task]["rollback"], doc)

    def test_preserve_chinese_labels_and_field_provenance(self):
        ctx, model = copy.deepcopy(self.ctx), copy.deepcopy(self.model)
        model["waves"][0]["restored"] = "地址、路径与旧版相同"
        charts = diagrams(ctx.analysis_model, model)
        self.assertIn("地址、路径与旧版相同", "\n".join(charts["回退流程图"]))
        self.assertIn("2 个模块", "\n".join(charts["重构前后架构对比图"]))
        ctx.rules["field-1"] = dict(subject=fx.OP, slot="slot-1", path="$/value",
            constraint="type", direction="response", source={"file": "evidence/schema.json", "sha256": "a" * 64})
        with self.assertRaisesRegex(ValueError, "missing or unexpected"):
            validate(ctx, model)
        model["operations"][fx.OP]["rules"]["field-1"] = "compute"
        validate(ctx, model)
        matrix = trace(ctx, model)
        field = matrix["operations"][fx.OP]["fields"]["field-1"]
        self.assertEqual((field["file"], field["path"]), ("evidence/schema.json", "$/value"))

    def test_mandatory_skill_sections_and_no_fallback(self):
        self.assertEqual(set(instructions("G04")), {BLUEPRINT, WRITING})
        self.assertEqual(len(self.model["methods"]), 15)
        with self.assertRaisesRegex(ValueError, "required analysis skill"):
            instructions("G04", roots=[])
        with patch.dict("assistants.DESIGN_TOPICS", {WRITING: {"runbook": "Missing"}}):
            result = Audit(self.root).run()
        self.assertEqual(result["gates"]["G03"]["status"], "PASS")
        self.assertEqual(result["gates"]["G04"]["status"], "STALE")
        self.assertIn("missing analysis instruction", result["gates"]["G04"]["error"])
        self.assertIsNone(result["refactoring_plan"])

    def reject(self, mutations):
        for change in mutations:
            with self.subTest(line=change.__code__.co_firstlineno):
                data = copy.deepcopy(self.model)
                change(data)
                with self.assertRaises(ValueError):
                    validate(self.ctx, data)

    def test_untraceable_design(self):
        self.reject([
            lambda d: d["inputs"].update(analysis_seal="old"),
            lambda d: d["inputs"].update(strategy="different"),
            lambda d: d["methods"].pop("runbook"),
            lambda d: d["methods"]["implementation"].update(skill=WRITING),
            lambda d: d["methods"]["tests"].update(method_sha256="old"),
            lambda d: d["methods"]["summary"].update(task="absent"),
            lambda d: d["methods"]["calls"].update(anchor="unknown.py#L1"),
            lambda d: d["methods"]["architecture"].update(finding=self.ctx.analysis_model["methods"]["data"]["finding"]),
            lambda d: d["migration"].pop("adapter"),
            lambda d: d["migration"]["core"].update(tasks=[]),
            lambda d: d["operations"].pop(fx.DISABLED),
            lambda d: d["operations"][fx.DISABLED].update(disposition="enable"),
            lambda d: d["operations"][fx.OP]["rules"].clear(),
            lambda d: d["operations"][fx.DISABLED]["rules"].update(removed="dispatch"),
            lambda d: d["operations"][fx.OP]["origins"].update(core=["dispatch"]),
            lambda d: d["operations"][fx.OP].update(steps=[]),
            lambda d: d["operations"][fx.OP]["steps"][0].update(module="absent"),
            lambda d: d["operations"][fx.OP].update(data=[]),
            lambda d: d["operations"][fx.DISABLED]["data"][0].update(target="task"),
        ])

    def test_invalid_schedule_and_tasks(self):
        self.reject([
            lambda d: d["waves"].reverse(),
            lambda d: d["waves"][0].update(depends=["worker"]),
            lambda d: d["waves"][1].update(depends=[]),
            lambda d: d["waves"][1].update(id="library"),
            lambda d: d["waves"][1].update(operations=[]),
            lambda d: d["waves"][1]["operations"].append(fx.DISABLED),
            lambda d: d["waves"][1].update(restored=""),
            lambda d: d["waves"][1].update(acceptance="placeholder"),
            lambda d: d["modules"]["task"].update(depends=[]),
            lambda d: d["modules"]["task"].pop("interface"),
            lambda d: d["modules"]["task"].update(rollback=""),
            lambda d: d["modules"]["core"].update(wave="worker"),
            lambda d: d["tasks"].pop("compute"),
            lambda d: d["tasks"]["dispatch"].update(wave="library"),
            lambda d: d["tasks"]["dispatch"].update(operations=[fx.DISABLED]),
            lambda d: d["tasks"]["dispatch"].update(file="src/task/../core.py"),
            lambda d: d["tasks"]["dispatch"].update(file="src/taskholder/core.py"),
            lambda d: d["tasks"]["dispatch"].update(file="C:/outside.py"),
            lambda d: d["tasks"]["dispatch"].update(verify=""),
            lambda d: d["tasks"]["dispatch"].update(rollback=""),
            lambda d: d["tasks"]["dispatch"].update(restored="restore original code"),
            lambda d: d["tasks"].update(unbound=dict(d["tasks"]["dispatch"], operations=[])),
        ])

    def test_atomic_cycle_only_within_wave(self):
        ctx, model = copy.deepcopy(self.ctx), copy.deepcopy(self.model)
        ctx.strategy["graph"]["components"]["core"] = ["task"]
        model["modules"]["core"]["depends"] = ["task"]
        model["inputs"]["strategy"] = fx.digest(ctx.strategy)
        with self.assertRaisesRegex(ValueError, "dependency unavailable"):
            validate(ctx, model)
        model["waves"] = [dict(model["waves"][0], operations=[fx.OP, fx.DISABLED])]
        model["modules"]["task"]["wave"] = "library"
        model["tasks"]["dispatch"]["wave"] = "library"
        validate(ctx, model)

    def test_recompute_all_eight_diagrams_and_trace(self):
        path = self.root / REPORT
        original = path.read_bytes()
        self.addCleanup(path.write_bytes, original)
        for title, lines in diagrams(self.ctx.analysis_model, self.model).items():
            with self.subTest(title=title):
                path.write_bytes(original.replace("\n".join(lines).encode("utf8"), b"flowchart LR"))
                with self.assertRaisesRegex(ValueError, "plan or diagrams"):
                    verify(self.ctx, self.ctx.delivered["G04"], Evidence(self.root), self.run_id)
        path.write_bytes(original)
        path = self.root / TRACE
        self.addCleanup(path.write_bytes, path.read_bytes())
        matrix = read(path)
        matrix["operations"][fx.OP]["tasks"].clear()
        fx.save(path, matrix)
        with self.assertRaisesRegex(ValueError, "traceability"):
            verify(self.ctx, self.ctx.delivered["G04"], Evidence(self.root), self.run_id)

    def test_missing_evidence_or_approval_blocks_handoff(self):
        for rel in (MODEL, TRACE, REPORT, self.ctx.trust / "accept-G04.json", "evidence/project-analysis.md"):
            path = self.root / rel
            original = path.read_bytes()
            try:
                if path.name == "accept-G04.json":
                    obj = read(path)
                    obj.pop(ROLE)
                    fx.save(path, obj)
                else:
                    path.unlink()
                audit = Audit(self.root)
                result = audit.run()
                self.assertFalse(result["complete"])
                self.assertIsNone(result["refactoring_plan"])
                self.assertIsNone(bundle(audit)["refactoring_plan"])
                if rel != "evidence/project-analysis.md":
                    self.assertEqual(result["gates"]["G04"]["status"], "STALE")
                    self.assertIn(REPORT, result["gates"]["G04"]["snapshot"])
            finally:
                path.write_bytes(original)

    def test_cli_prepare_check_render_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "record"
            shutil.copytree(self.root, root)
            shutil.copytree(self.ctx.trust, fx.authority(root))

            def command(*args, code=0):
                res = subprocess.run([sys.executable, "-B", str(fx.SCRIPTS / "refactor.py"), *args],
                                     capture_output=True, encoding="utf8")
                self.assertEqual(res.returncode, code, res.stderr)
                return res.stderr if code else json.loads(res.stdout)

            routes = command("assist", "G04")
            self.assertEqual(len(routes), 2)
            self.assertTrue(all(x["required"] and x["sections"] for x in routes))
            opts = ["--task", "plan"]
            cmd = ("design", root)
            self.assertEqual(command(*cmd, "prepare", *opts)["instructions"], instructions("G04"))
            self.assertEqual(command(*cmd, "check", *opts)["validated"], MODEL)
            for rel in (TRACE, REPORT):
                (root / rel).unlink()
            command(*cmd, "render", *opts)
            self.assertEqual((self.root / REPORT).read_bytes(), (root / REPORT).read_bytes())
            self.assertEqual(read(self.root / TRACE), read(root / TRACE))
            self.assertIn("refusing to overwrite", command(*cmd, "render", *opts, code=2))
            self.assertIn("source changed", command("seal", root, "G04", "collect", *opts,
                          "--project", self.root.parent, "--workspace-id", self.ctx.project["workspace"], code=2))

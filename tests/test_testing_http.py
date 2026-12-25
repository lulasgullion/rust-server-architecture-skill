"""HTTP projection into the executable suite, using synthetic G05 inputs."""
from pathlib import Path
import tempfile
import unittest

import test_contract as http
import test_refactor as fx
import api_contract
from gate_checks import digest, Evidence, read
import testing
import testing_model as model
import testing_report as report
import suite_runner


def probe(root, adapter):
    ctx = http.sample(root)
    target = ctx.contract_model["operations"][http.OP]["target"]
    ctx.design["waves"][0].update(goal="校验探针输入与回送结果", entry="基线与样本已核对",
        acceptance="合法输入回送，超长拒绝且计数不变", trigger="响应或计数不符合预期",
        rollback="恢复原有处理器", restored="重新执行合法与超长样本")
    ctx.delivered["G04"]["refactoring-plan"]["content"]["model_sha256"] = digest(ctx.design)
    ctx.contract_model["inputs"] = http.contract.template(ctx)["inputs"]
    ctx.contract_spec = http.contract.validate(ctx, ctx.contract_model)
    files = api_contract.outputs(ctx, "合成数据，未封存")
    for path, content in files.items():
        (root / path).write_bytes(testing.content(content))
    ctx.delivered["G05"] = {"api-contract": dict(content=api_contract.facts(root))}
    ctx.report["G05"] = dict(seal="示例未封存")
    ctx.matrix = model.matrix_template(ctx)
    ctx.case_oracles = {}
    for row in ctx.matrix:
        ok = row["rule"] == "echo"
        scenario = "success" if ok else "failure"
        entry = ctx.contract_model["operations"][http.OP]["examples"][scenario]
        row.update(input="ok" if ok else "abcde", expected=ok)
        ctx.case_oracles[row["id"]] = dict(outcome="200" if ok else "422", emission=entry["response"])
    ctx.execution = dict(positives={})
    (root / "evidence/tests").mkdir()
    (root / model.ADAPTER).write_bytes(adapter)
    scope = model.scope_template(ctx)
    scope["adapter_sha256"] = suite_runner.sha(adapter)
    scope["tasks"]["T1"].update(input="汉字", expected=2, basis="探针按 Unicode 码点计数")
    scope["properties"][http.OP].update(kind="roundtrip", subject="探针 JSON 编解码", domain="text",
        min=0, max=4, count=12, seed=72, regressions=["汉字", "a b"], deadline=15,
        anchor=http.ANCHOR, basis="往返保留空白、Unicode 和边界长度")
    for risk, r in scope["risks"][http.OP].items():
        r.update(anchor=http.ANCHOR, basis="隔离示例未定义该类交互，参见探针契约 " + risk)
    for risk, finding in (("authorization", "调用方通过凭证校验后才能回送"),
                          ("dependency", "成功提交后单独核对计数器")):
        scope["risks"][http.OP][risk].update(basis=finding, scenarios=["success"],
            trigger="使用隔离身份" if risk == "authorization" else "读取独立计数器",
            observed={"authorized": True} if risk == "authorization" else {"count": 1})
    for item in scope["targets"].values():
        s = target["fields"][item["slot"]]
        cap = item["constraint"]
        variant = item["variant"]
        valid = {"string": "ok", "integer": 1, "array": ["ok"], "object": {"items": ["ok"]}, "null": None}
        v = valid[next(t for t in s["types"] if t != "null")]
        if variant.startswith("is-"):
            v = valid[variant[3:]]
        elif variant == "null-value" or not item["sample"]["present"]:
            v = None
        elif variant == "wrong-type":
            v = False
        elif cap in ("maxLength", "minItems"):
            size = s["constraints"][cap] + {"at": 0, "below": -1, "above": 1}[variant]
            v = ("a" if cap == "maxLength" else ["a"]) * size
        elif cap == "identity":
            v = variant
        elif variant == "unknown":
            v = dict(extra=1)
        item["sample"].update(value=v, context=dict(at=s["at"], types=s["types"]))
        item["basis"] = "探针字段 " + s["description"]
    fx.save(ctx.trust / "test-scope.json", scope)
    model.plan_evidence(ctx, "G06", Evidence(root), {})
    return ctx


class HTTP(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ctx = probe(Path(tmp.name), b"import json, sys\n")
        self.ctx.test_model = model.template(self.ctx)

    def test_target_and_openapi_population(self):
        ctx = self.ctx
        cases = ctx.test_model["cases"]
        trace, cov = report.index(ctx, cases)
        for k in ("operations", "scenarios", "slots", "constraints", "effects", "tasks", "risks"):
            self.assertEqual(cov[k]["status"], "COMPLETE")
        self.assertEqual(cov["outcomes"]["total"], 2)
        self.assertTrue({"below", "at", "above", "missing", "anonymous", "wrong-type"} <=
                        {c["binding"]["variant"] for c in cases.values()})
        self.assertEqual(len(trace["reverse"]["scenarios"]), 2)
        path = ctx.root / api_contract.FILES["openapi"]
        obj = read(path)
        obj["paths"].clear()
        fx.save(path, obj)
        with self.assertRaisesRegex(ValueError, "OpenAPI"):
            model.template(ctx)

    def test_unapproved_boundary_and_risk_omissions(self):
        ctx = self.ctx
        row = next(r for r in ctx.test_scope["targets"].values() if r["variant"] == "above")
        orig = row["sample"]["value"]
        row["sample"]["value"] = orig[:-1]
        with self.assertRaisesRegex(ValueError, "boundary"):
            model.check_scope(ctx, ctx.test_scope, Evidence(ctx.root))
        row["sample"]["value"] = orig
        ctx.test_scope["risks"][http.OP]["authorization"]["scenarios"].clear()
        with self.assertRaisesRegex(ValueError, "risk"):
            model.check_scope(ctx, ctx.test_scope, Evidence(ctx.root))

"""Synthetic HTTP round trip. These examples do not supply real project approvals."""
from copy import deepcopy
import json
import subprocess
import sys
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import test_refactor as fx
from test_refactor import export, save
import api_contract as report
from api_contracts import FIELD_TEXT, draft, group_fields
from assistants import OPENAPI, WRITING, instructions
import contract_model as contract
from contract_wire import build, parse_yaml, roundtrip, yaml_text
from field_sources import inventory
from gate_checks import Evidence, digest, read

OP = "probe.echo"
URL = "/probe/{channel}"
ANCHOR = "probe.py#L1"
MEDIA = "application/json"


def sample(root):
    (root / "evidence").mkdir()
    trust = root / "policy"
    trust.mkdir()
    schema = {"type": "object", "additionalProperties": False, "required": ["items"],
              "properties": {"items": {"type": "array", "minItems": 1,
                                       "items": {"type": ["string", "null"], "maxLength": 4}}}}
    request = {"required": True, "content": {MEDIA: {"schema": schema}}}
    replies = {"200": {"description": "原样回送", "content": request["content"],
                       "headers": {"X-Count": {"required": True, "schema": {"type": "integer"}}}},
               "422": {"description": "元素超长", "content": {MEDIA: {"schema": {"type": "string"}}}}}
    spec = {"operationId": OP, "parameters": [{"in": "path", "name": "channel", "required": True,
                                              "schema": {"type": "string"}}],
            "requestBody": request, "responses": replies, "security": [{"session": []}]}
    raw = dict(openapi="3.1.0", info=dict(title="Echo", version="1.0.0"), paths={URL: {"post": spec}},
               components=dict(securitySchemes={"session": dict(type="http", scheme="bearer")}))
    ref = export(root, "evidence/probe.json", raw)
    policy = {OP: [dict(ref, kind="openapi", semantics="codepoints", location="HTTP", environments=["isolated"])]}
    groups = dict(enable=[OP], disable=[])
    rules = inventory(policy, groups, Evidence(root))
    contracts = draft(policy, rules)
    api = contracts[OP]
    api.update(protocol="HTTP/2", entry="POST " + URL, summary="校验并回送探针数据",
               authentication="Bearer 凭证，示例省略实际值", permissions="探针调用方",
               idempotency="重复请求返回同一内容，每次成功调用都更新计数", effects="成功计数加一",
               outcomes={k: v["description"] for k, v in replies.items()})
    for f in api["fields"].values():
        name = f["path"].split("/")[-1]
        f.update(dict.fromkeys(FIELD_TEXT.split(), "无额外限制"))
        f.update(label=name, description={"*": "可为空值的探针元素", "channel": "回送通道", "X-Count": "元素数量",
                                         "items": "探针元素集合", "security": "认证方案"}.get(name, "响应消息" if
                                         f["outcome"] == "422" else "探针数据对象"),
                 presence="必填" if "required" in f["order"] else "随所属报文出现",
                 unit="Unicode 码点", basis=f["path"], error_policy="输入超长时返回 422")
        if not f["types"]:
            f["types"] = ["object"]
    source = dict(caller="探针客户端", normal="回送已验证数据", rejection="拒绝过长输入", failure="停止计数",
                  effects="成功后写计数器", steps=[dict(module="probe", action="校验输入", anchor=ANCHOR)],
                  data=[dict(origin="@caller", target="probe", value="探针数组", anchor=ANCHOR)])
    decisions = dict.fromkeys([*rules, "echo", "oversize"], "T1")
    task = dict(module="adapter", file="src/probe.rs", wave="W1", operations=[OP],
                expected="回送内容与输入相等，超长时计数不变", rollback="恢复原分发器并重放两条样例")
    design_op = dict(caller=source["caller"], compatibility="保留错误与计数语义", disposition="enable",
                     origins={"probe": ["T1"]}, rules=decisions, steps=[dict(module="adapter", action="验证并回送")],
                     data=[dict(origin="@caller", target="adapter", value="输入数组"),
                           dict(origin="adapter", target="@caller", value="响应报文")])
    design = dict(inputs={}, methods={}, tasks={"T1": task}, modules={"adapter": dict(unit="probe")},
                  waves=[dict(id="W1", operations=[OP])], migration={"probe": dict(tasks=["T1"])},
                  operations={OP: design_op})
    analysis = dict(modules={"probe": dict(anchor=ANCHOR)}, operations={OP: source}, methods={})
    save(trust / "G02.json", dict(sources={"router": [OP]}, operations=groups))
    requirements = [dict(subject=OP, rule=k, environment="isolated", variant=k) for k in ("echo", "oversize")]
    ctx = SimpleNamespace(root=root, trust=trust, rules=rules, contracts=contracts, by_slot=group_fields(rules),
                          examples={}, cases={}, judgments={}, design=design, analysis_model=analysis,
                          project=dict(scope="合成协议示例，未经项目验收", baseline="1.0.0",
                                       revision="1.0.1", environment="隔离示例"),
                          strategy=dict(dependencies=["counter"], comparison={OP: "paired"}, requirements=requirements),
                          source_index=dict(files={"probe.py": dict(lines=1)}),
                          delivered={"G03": {"project-analysis": dict(content=dict(model_sha256=digest(analysis)))},
                                     "G04": {"refactoring-plan": dict(content=dict(model_sha256=digest(design)))}},
                          report={g: dict(seal="示例未封存") for g in ("G03", "G04")})
    scope = contract.scope_template(ctx)
    row = scope["operations"][OP]
    row.update(anchor=ANCHOR, basis="合成探针的校验和回送规则")
    slot = next(k for k, v in api["fields"].items() if v["path"].endswith("items/*") and not v["outcome"])
    for t in (row["baseline"], row["target"]):
        t.update(preconditions="已授权的隔离调用", encoding="UTF-8 JSON", ordering="保持数组元素顺序",
                 transaction="成功时原子递增计数", retry="仅在尚未提交前允许重试", timeout="连接超时停止本次调用",
                 recovery="修正输入后重新发送", dependencies={"counter": dict(exchange="递增成功计数", failure="中止本次调用")})
        t["scenarios"]["success"].update(status="200", condition="元素长度不超过四个码点", code="OK",
                                          priority="验证通过", before="已接收", after="已回送",
                                          effects=["成功计数加一"], rules=["echo"])
        t["scenarios"]["failure"].update(status="422", condition="第一个元素包含五个码点", code="TOO_LONG",
                                          priority="先验证类型再校验长度", before="已接收", after="已拒绝",
                                          violations=[slot + "/maxLength/0"], rules=["oversize"])
    save(trust / "contract-scope.json", scope)
    contract.plan_evidence(ctx, {})
    model = contract.template(ctx)
    notes = dict(summary="演示通道参数、嵌套数组和按场景核对副作用的方法。样例来自合成数据，未通过实际项目签收。",
                 docs="分列请求体、状态和响应头，按状态提供可复现样例。", flows="先校验元素，再更新成功计数。",
                 recovery="只在修正超长元素后重发，避免重复计数。", standard="按通道路径和 POST 方法绑定操作。",
                 approach="使用冻结的字段清单生成双格式说明。", security="采用 Bearer 方案，文档不提供真实凭证。",
                 examples="同一通道下对照合法值与长度超界值。", template="复用结构化响应模型，单独核对失败状态。")
    for k, v in model["methods"].items():
        v.update(operation=OP, anchor=ANCHOR, finding=notes[k])
    for name, example in model["operations"][OP]["examples"].items():
        ok = name == "success"
        body = {MEDIA: {"items": ["ok", None] if ok else ["abcde"]}}
        example.update(anchor=ANCHOR, task="T1", evidence="合成探针 " + name,
                       request=dict(path={"channel": "alpha"}, body=body),
                       response=dict(header={"X-Count": 2}, body=deepcopy(body)) if ok else
                       dict(body={MEDIA: "TOO_LONG"}))
    save(root / contract.MODEL, model)
    contract.final_evidence(ctx, Evidence(root))
    return ctx


class Contract(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ctx = sample(Path(temp.name))
        self.model = self.ctx.contract_model
        self.row = self.model["operations"][OP]

    def test_exchange_and_full_receipt(self):
        files = report.outputs(self.ctx, "demo")
        self.assertEqual(files[report.REPORT].count("\x60\x60\x60mermaid"), 8)
        for title in report.VIEWS:
            self.assertIn(title, files[report.REPORT])
        self.assertIn("alt ", files[report.REPORT])
        self.assertIn("else ", files[report.REPORT])
        self.assertNotIn("#123;channel#125;", files[report.REPORT])
        self.assertNotIn("#64;caller", files[report.REPORT])
        self.assertEqual(len(files[report.FILES["coverage"]]), 10)
        self.assertEqual(parse_yaml(files[report.FILES["yaml"]]), self.ctx.contract_spec)
        for name, obj in files.items():
            path = self.ctx.root / name
            if type(obj) is str:
                path.write_bytes(obj.encode())
            else:
                save(path, obj)
        records = {"compatibility-diff": {"content": {"difference": []}}}
        report.verify(self.ctx, records, Evidence(self.ctx.root), "demo")
        for name in files:
            path = self.ctx.root / name
            before = path.read_bytes()
            path.write_bytes(b"{}")
            with self.subTest(name=name), self.assertRaises(ValueError):
                report.verify(self.ctx, records, Evidence(self.ctx.root), "demo")
            path.write_bytes(before)

    def test_scope_and_pinned_methods(self):
        self.assertEqual(set(self.ctx.contract_methods), {OPENAPI, WRITING})
        self.assertEqual(set(instructions("G05", http=False)), {WRITING})
        with self.assertRaises(ValueError):
            instructions("G05", roots=[])
        for change in (lambda m: m["methods"].pop("template"),
                       lambda m: m["methods"]["security"].update(method_sha256="wrong"),
                       lambda m: m["inputs"].pop("G03_seal"), lambda m: m["inputs"].pop("G04_seal"),
                       lambda m: m["operations"][OP]["target"]["fields"].clear(),
                       lambda m: m["operations"][OP]["examples"].pop("failure"),
                       lambda m: m["operations"][OP]["examples"]["failure"].update(task="T2"),
                       lambda m: m["operations"][OP]["examples"]["success"].update(anchor="probe.py#L2")):
            m = deepcopy(self.model)
            change(m)
            with self.assertRaises((ValueError, KeyError)):
                contract.validate(self.ctx, m)

    def test_reject_wrong_nested_examples(self):
        for name, side, body in (("success", "request", {"items": ["abcde"]}),
                                 ("failure", "request", {"items": ["ok"]}),
                                 ("success", "response", {"items": [True]}),
                                 ("success", "response", {"items": [], "extra": 1}),
                                 ("failure", "response", 7)):
            m = deepcopy(self.model)
            m["operations"][OP]["examples"][name][side]["body"] = {MEDIA: body}
            with self.assertRaises(ValueError):
                contract.validate(self.ctx, m)

    def test_scope_is_independent_and_changes_bind_both_sides(self):
        scope = self.ctx.contract_scope
        scope["operations"][OP]["target"]["retry"] = "禁止自动重试"
        def check():
            save(self.ctx.trust / "contract-scope.json", scope)
            contract.plan_evidence(self.ctx, {})
        with self.assertRaises(ValueError):
            check()
        scope["approvals"] = contract.changes(scope)
        self.assertEqual(len(scope["approvals"]), 1)
        change = next(iter(scope["approvals"].values()))
        change.update(reason="避免重复更新计数", consumers=["probe"], expiry="下次版本前复核", approval="demo#1", task="T1")
        check()
        change.update(binding="old")
        with self.assertRaises(ValueError):
            check()
        change.update(binding=next(iter(contract.changes(scope).values()))["binding"])
        scope["operations"][OP]["baseline"]["entry"] = "GET /bad"
        with self.assertRaisesRegex(ValueError, "baseline"):
            check()

    def test_missing_coverage_is_visible(self):
        diff = contract.comparison(self.ctx.contract_scope)
        matrix = report.trace(self.ctx, self.model, diff)
        self.row["examples"].pop("success")
        totals = report.coverage(self.ctx, self.model, {}, dict(matrix, tasks={}))
        for name in ("success", "effects", "comparison", "tasks"):
            self.assertTrue(totals[name]["missing"])
            self.assertEqual(totals[name]["percent"], 0)

    def test_status_disable_and_method_enforcement(self):
        t = self.row["target"]
        old = deepcopy(t)
        t["scenarios"]["failure"].update(status="200", outcome="200")
        t["scenarios"]["rejection"] = old["scenarios"]["failure"]
        with self.assertRaisesRegex(ValueError, "application error"):
            contract.validate_item(self.ctx, OP, t, True)
        t["scenarios"]["failure"]["application_error"] = True
        contract.validate_item(self.ctx, OP, t, True)
        for status in ("later", "pending", "retain", "disable"):
            self.assertIsNone(build({OP: dict(self.row, disposition=status)}, "1"))
        self.row["disposition"] = "disable"
        with self.assertRaisesRegex(ValueError, "disposition"):
            contract.validate(self.ctx, self.model)

    def test_schema_replay_and_collisions(self):
        with self.assertRaises(ValueError):
            parse_yaml('"k": 1\n"k": 2\n')
        self.assertEqual(parse_yaml(yaml_text({"v": [True, None, "汉字🌲"]})), {"v": [True, None, "汉字🌲"]})
        doc = deepcopy(self.ctx.contract_spec)
        doc["paths"][URL]["post"]["responses"].pop("422")
        with self.assertRaises(ValueError):
            roundtrip(doc, self.model["operations"])
        with self.assertRaisesRegex(ValueError, "conflicting"):
            build({OP: self.row, "second": self.row}, "1")
        self.row["target"]["entry"] = "POST /probe/{other}"
        with self.assertRaisesRegex(ValueError, "parameter binding"):
            build(self.model["operations"], "1")


class ContractWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name) / "record"
        fx.initialize(cls.root, "G05", "contract-only", "worker", "worker")
        fx.complete(cls.root, fx.route("G05"))

    def command(self, *args, rc=0):
        result = subprocess.run([sys.executable, "-B", fx.SCRIPTS / "refactor.py", *args],
                                encoding="utf8", capture_output=True)
        self.assertEqual(result.returncode, rc, result.stderr)
        return result.stderr if rc == 2 else json.loads(result.stdout)

    def test_native_handoff_and_replay(self):
        from deliveries import bundle
        ctx = fx.Audit(self.root)
        result = ctx.run()
        self.assertTrue(result["complete"])
        self.assertEqual(result["highest"], "G05")
        self.assertEqual(bundle(ctx)["api_contract"].encode(), (self.root / report.REPORT).read_bytes())
        self.assertIsNone(result["contract_coverage"]["transitions"]["percent"])
        self.assertEqual(result["contract_coverage"]["operations"]["total"], 2)
        self.assertFalse((self.root / report.FILES["openapi"]).exists())
        self.assertEqual(set(ctx.contract_methods), {WRITING})
        self.assertEqual(self.command("assist", "G05", "--non-http")[0]["id"], WRITING)
        args = ("--task", "contract")
        self.assertEqual(self.command("contract", self.root, "check", *args)["validated"], contract.MODEL)
        items = self.command("preview", self.root, "G05", *args)
        self.assertEqual(len(items["compatibility-diff"]["difference"]), 2)
        self.assertIn("refusing to overwrite", self.command("contract", self.root, "render", *args, rc=2))

    def test_drift_blocks_acceptance_and_bundle(self):
        from deliveries import bundle
        paths = [self.root / report.REPORT, self.root / report.FILES["coverage"],
                 fx.authority(self.root) / "accept-G05.json", self.root / contract.MODEL]
        for path in paths:
            original = path.read_bytes()
            try:
                path.write_bytes(b"{}")
                ctx = fx.Audit(self.root)
                result = ctx.run()
                self.assertEqual(result["gates"]["G05"]["status"], "STALE")
                self.assertIsNone(result["api_contract"])
                self.assertIsNone(bundle(ctx)["api_contract"])
                self.assertFalse(result["complete"])
            finally:
                path.write_bytes(original)

    def test_prepare_scope_changes_and_diagnostics(self):
        args = ("--task", "contract")
        for command in ("scope", "diff", "prepare"):
            result = self.command("contract", self.root, command, *args)
            self.assertTrue((self.root / result["generated"][0]).is_file())
        self.assertEqual(set(result["instructions"]), {WRITING})
        path = self.root / contract.MODEL
        original = path.read_bytes()
        try:
            model = read(path)
            model["operations"][fx.OP]["examples"].pop("failure")
            save(path, model)
            self.assertIn("failure", self.command("contract", self.root, "check", *args, rc=2))
        finally:
            path.write_bytes(original)
        self.assertIn("source changed", self.command("seal", self.root, "G05", "collect", *args,
                      "--project", self.root.parent, "--workspace-id", read(self.root / "project.json")["workspace"],
                      rc=2))

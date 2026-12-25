"""Render G05 from sealed inputs and independently replay the entire delivery."""
import hashlib
import re
from collections import defaultdict

from contract_model import MODEL, changes, comparison, scope_template, template, validate
from contract_wire import parse_yaml, roundtrip, yaml_text
from gate_checks import digest, encode, read, require, safe_path
from gate_contracts import execution_key, outside, same
from project_analysis import cell, label, table
from refactoring_plan import trace as design_trace

REPORT = "evidence/api-contract.md"
FILES = dict(model=MODEL, report=REPORT, trace="evidence/api-trace.json",
             comparison="evidence/api-compatibility.json", compatibility="evidence/api-compatibility.md",
             coverage="evidence/contract-coverage.json", coverage_report="evidence/contract-coverage.md",
             openapi="evidence/openapi.json", yaml="evidence/openapi.yaml")
VIEWS = ("接口分类与分布图", "接口调用关系图", "接口请求处理流程图", "接口交互时序图",
         "数据读写流程图", "状态转换图", "异常处理流程图", "外部依赖交互图")
METRICS = dict(operations="接口规范", request="请求字段", response="响应字段", constraints="校验规则",
               success="成功示例", failure="失败示例", transitions="状态变化", effects="副作用",
               comparison="新旧对照", tasks="任务追溯")


def trace(ctx, model, diff):
    matrix = design_trace(ctx, ctx.design)
    matrix["inputs"] = model["inputs"]
    sources = outside(ctx, "G02")["sources"]
    frozen = {execution_key(r): k for k, r in ctx.cases.items()}
    for op, row in matrix["operations"].items():
        entry = model["operations"][op]
        scope = ctx.contract_scope["operations"][op]
        row.update(registrations=sorted(k for k, v in sources.items() if op in v),
                   anchor=scope["anchor"], basis=scope["basis"],
                   comparisons=sorted(k for k, v in diff.items() if v["operation"] == op),
                   scenarios={}, slots={}, cases={})
        for rule, field in row["fields"].items():
            row["slots"].setdefault(field["slot"], []).append(rule)
        for key in row["slots"]:
            row["slots"][key].sort()
        for r in row["requirements"]:
            key = frozen.get(execution_key(r))
            name = key or "branch-" + digest(list(execution_key(r)))[:24]
            row["cases"][name] = dict(r, task=row["rules"][r["rule"]], frozen=bool(key))
            if key:
                row["cases"][key].update(example=digest(ctx.examples[key]), judgment=digest(ctx.judgments[key]))
        for k, example in entry["examples"].items():
            scenario = entry["target"]["scenarios"][k]
            row["scenarios"][k] = dict(scenario, anchor=example["anchor"], task=example["task"],
                                        example=digest(example), cases=sorted(
                                            key for key, case in row["cases"].items()
                                            if case["rule"] in scenario["rules"]))
    return matrix


def populations(operations, diff, tasks, observed=False):
    values = {k: set() for k in METRICS}
    for op, entry in operations.items():
        values["operations"].add(op)
        item = entry["target"]
        for slot, spec in item["fields"].items():
            if "noBody" not in spec["constraints"] and "identity" not in spec["constraints"]:
                values[spec["direction"]].add(encode([op, slot]))
            for rule in spec["constraints"]:
                values["constraints"].add(encode([op, slot, rule]))
        for name, s in item["scenarios"].items():
            key = encode([op, name])
            if observed and name not in entry["examples"]:
                continue
            values[s["kind"]].add(key)
            if s["before"] != s["after"]:
                values["transitions"].add(key)
            values["effects"].update(encode([op, name, e]) for e in s["effects"])
    values["comparison"].update(diff)
    values["tasks"].update(tasks)
    return values


def coverage(ctx, model, diff, matrix):
    expected = populations(ctx.contract_scope["operations"], comparison(ctx.contract_scope), ctx.design["tasks"])
    linked = {k for r in matrix["operations"].values() for k in r["tasks"]}
    linked.update(k for m in matrix["modules"].values() for k in m["tasks"])
    actual = populations(model["operations"], diff, linked & matrix["tasks"].keys(), True)
    for key, rule in ctx.rules.items():
        token = encode([rule["subject"], rule["slot"], key])
        expected["constraints"].add(token)
        if key in matrix["operations"][rule["subject"]]["fields"]:
            actual["constraints"].add(token)
    result = {}
    for k in METRICS:
        wanted, found = expected[k], actual[k]
        count = len(wanted & found)
        result[k] = dict(total=len(wanted), covered=count, missing=sorted(wanted-found), extra=sorted(found-wanted),
                         percent=round(100*count/len(wanted), 2) if wanted else None,
                         status=("GAP" if wanted != found else "COMPLETE" if wanted else "NOT_APPLICABLE"))
    return result


def diagrams(model, matrix):
    charts = [["flowchart LR"] for _ in VIEWS]
    charts[3] = ["sequenceDiagram"]
    names = {op: "O" + str(i) for i, op in enumerate(sorted(model["operations"]))}
    nodes = defaultdict(dict)

    def caption(value):
        # Single path variables are safe in diagram captions. Keep other syntax escaped.
        return re.sub(r"#123;([\w.-]+)#125;", r"{\1}", label(value))

    def node(i, value):
        if value not in nodes[i]:
            key = "N" + str(len(nodes[i]))
            nodes[i][value] = key
            charts[i].append(f'    {key}["{caption(value)}"]')
        return nodes[i][value]

    def edge(i, a, b, text):
        charts[i].append(f'    {node(i, a)} -->|"{caption(text)}"| {node(i, b)}')

    for op, prefix in names.items():
        item = model["operations"][op]["target"]
        row = matrix["operations"][op]
        caller = row["caller"]
        edge(0, item["protocol"] + " / " + row["disposition"], op, item["entry"])
        edge(1, "调用方 " + caller, op, item["summary"])
        for callee in item["calls"]:
            edge(1, op, callee, "调用")
        previous = op
        charts[3] += [f"    participant {prefix}C as {label(caller)}",
                      f"    participant {prefix}A as {label(op)}",
                      f"    {prefix}C->>{prefix}A: {caption(item['entry'])}"]
        last = prefix + "A"
        for n, step in enumerate(row["target_calls"]):
            current = f"{op} / {n+1} / {step['module']}"
            edge(2, previous, current, step["action"])
            previous = current
            actor = prefix + "S" + str(n)
            charts[3] += [f"    participant {actor} as {label(step['module'])}",
                          f"    {last}->>{actor}: {label(step['action'])}"]
            last = actor
        for flow in row["target_data"]:
            source, target = (caller if name == "@caller" else name for name in (flow["origin"], flow["target"]))
            edge(4, op + " / " + source, op + " / " + target, flow["value"])
        alternatives = sorted(item["scenarios"].items())
        for index, (name, s) in enumerate(alternatives):
            result = (s["status"] or s["outcome"]) + " / " + s["code"]
            edge(2, previous, op + " / " + result, s["condition"])
            if len(alternatives) > 1:
                charts[3].append("    " + ("alt " if index == 0 else "else ") + label(s["condition"]))
            charts[3].append(f"    {last}-->>{prefix}C: {label(name + ' / ' + result)}")
            edge(5, op + " / " + s["before"], op + " / " + s["after"], name)
            if s["kind"] == "failure":
                edge(6, op, op + " / " + result, s["condition"])
                edge(6, op + " / " + result, item["recovery"], s["priority"])
        if len(alternatives) > 1:
            charts[3].append("    end")
        for dep, info in sorted(item["dependencies"].items()):
            edge(7, op, dep, info["exchange"])
            edge(7, dep, op, info["failure"])
        if not item["dependencies"]:
            node(7, op + " / 独立清单未列外部依赖")
    return dict(zip(VIEWS, charts))


def compatibility(diff):
    lines = ["# 新旧接口对照表", "", "以 G03 和受控行为清单为旧版基线，目标列为 G04 任务对应的契约，运行结果另行验收。"]
    table(lines, ("操作", "对照项", "旧版", "目标", "判定", "差异 ID"),
          ((r["operation"], " / ".join(r["path"]), encode(r["old"]), encode(r["target"]),
            "需按审批实施" if r["changed"] else "一致", k) for k, r in diff.items()))
    lines += ["", "## 变更依据"]
    table(lines, ("差异 ID", "原因", "调用方", "有效期", "审批依据", "任务"),
          ((k, a["reason"], "、".join(a["consumers"]), a["expiry"], a["approval"], a["task"])
           for k, r in diff.items() if (a := r.get("approval"))))
    if not any(r["changed"] for r in diff.values()):
        lines += ["", "本次无契约差异。"]
    return "\n".join(lines) + "\n"


def coverage_report(cov):
    lines = ["# 契约覆盖率报告", "", "分母来自 G02 操作、G03 源规则、G04 任务和独立冻结的目标范围。"
             "规则分别计来源规则与目标约束，状态只统计改变，副作用逐场景逐项计数。零分母不计百分比。"]
    table(lines, ("维度", "已覆盖", "应覆盖", "覆盖率", "缺失 ID", "额外 ID"),
          ((METRICS[k], r["covered"], r["total"], str(r["percent"]) + "%" if r["total"] else "不适用",
            "、".join(r["missing"]) or "无", "、".join(r["extra"]) or "无") for k, r in cov.items()))
    return "\n".join(lines) + "\n"


def render(ctx, model, matrix, diff, cov, run_id):
    lines = ["# 项目 API 接口与行为契约规范", "", cell(model["methods"]["summary"]["finding"])]
    table(lines, ("项目", "基线", "修订", "环境", "终验批次", "操作数"),
          [[ctx.project[k] for k in ("scope", "baseline", "revision", "environment")] +
           [run_id, len(model["operations"])]])
    lines += ["", "## 范围与证据", "", "本规范描述目标行为。旧版对照、运行实测和独立验收分别留证。"
              "停用项只验拒绝及无副作用。", "",
              "[新旧接口对照表](api-compatibility.md) · [覆盖率](contract-coverage.md) · "
              "[追溯矩阵](api-trace.json) · [字段判据与变体](field-api.md)", "",
              "[OpenAPI JSON](openapi.json) · [OpenAPI YAML](openapi.yaml)" if ctx.contract_spec else
              "目标范围没有可发布的 HTTP 操作。以下保留原生协议与停用记录。"]
    table(lines, ("操作 ID", "处置", "协议", "入口", "用途", "批次"),
          ((k, matrix["operations"][k]["disposition"], r["target"]["protocol"], r["target"]["entry"],
            r["target"]["summary"], matrix["operations"][k]["delivery"])
           for k, r in sorted(model["operations"].items())))
    lines += ["", "## 方法与应用记录"]
    table(lines, ("辅助 Skill", "应用章节", "操作", "源码定位", "应用结论"),
          ((m["skill"], m["heading"], m["operation"], m["anchor"], m["finding"])
           for _, m in sorted(model["methods"].items())))
    lines += ["", "## 接口视图", "", "时序中的返回行表示互斥场景。状态自环表示状态不变。"]
    for title, code in diagrams(model, matrix).items():
        lines += ["", "### " + title, "", "\x60\x60\x60mermaid", *code, "\x60\x60\x60"]
    for op, entry in sorted(model["operations"].items()):
        t = entry["target"]
        row = matrix["operations"][op]
        lines += ["", "## " + cell(op) + " · " + cell(t["summary"])]
        table(lines, ("调用方", "认证", "授权", "前置条件", "幂等性", "副作用"),
              [[row["caller"]] + [t[k] for k in ("authentication", "permissions", "preconditions", "idempotency", "effects")]])
        table(lines, ("编码", "顺序", "事务边界", "重试", "超时", "恢复"),
              [[t[k] for k in ("encoding", "ordering", "transaction", "retry", "timeout", "recovery")]])
        table(lines, ("终态", "对外语义"), sorted(t["outcomes"].items()))
        for side, title in (("request", "请求"), ("response", "响应")):
            lines += ["", "### " + title + "字段与校验"]
            if side in t["absent"]:
                lines += ["", "该方向无字段，依据为 " + cell(t["absent"][side])]
                continue
            specs = sorted((k, f) for k, f in t["fields"].items() if f["direction"] == side)
            table(lines, ("字段 ID", "终态", "位置", "名称与含义", "类型", "出现条件", "默认值", "约束", "校验顺序"),
                  ((k, f["outcome"], " / ".join(f["at"]), f["label"] + " · " + f["description"],
                    "、".join(f["types"]), f["presence"], f["default"], encode(f["constraints"]),
                    " → ".join(f["order"])) for k, f in specs))
            table(lines, ("字段 ID", "归一化", "单位", "字符", "精度", "关联", "前置", "敏感性", "错误策略", "冲突", "依据"),
                  ([k] + [f[p] for p in "normalization unit characters precision relations preconditions security error_policy".split()]
                   + [encode(f["conflicts"]), f["basis"]] for k, f in specs))
        lines += ["", "### 成功与失败示例", "", "示例按位置封装，空对象表示该方向未发送字段。"]
        for key, s in sorted(t["scenarios"].items()):
            e = entry["examples"][key]
            lines += ["", "#### " + ("成功" if s["kind"] == "success" else "失败") + " · " + cell(key)]
            table(lines, ("触发条件", "状态或终态", "应用码", "优先级", "前态", "后态", "副作用", "违反约束"),
                  [[s["condition"], s["status"] or s["outcome"], s["code"], s["priority"], s["before"],
                    s["after"], "、".join(s["effects"]) or "无", "、".join(s["violations"]) or "无"]])
            table(lines, ("请求", "响应", "依据", "源码", "任务", "关联规则"),
                  [[encode(e["request"]), encode(e["response"]), e["evidence"], e["anchor"], e["task"], "、".join(s["rules"])]])
        lines += ["", "### 分析、设计与验收追溯"]
        table(lines, ("注册来源", "定位", "行为依据", "兼容要求", "旧版成功", "旧版拒绝", "故障", "副作用"),
              [["、".join(row["registrations"]), row["anchor"], row["basis"], row["compatibility"]] +
               [row["source"][k] for k in ("normal", "rejection", "failure", "effects")]])
        table(lines, ("原模块", "源码", "目标模块", "文件", "批次", "任务", "验收", "回退"),
              (("、".join(m for m, ids in row["origins"].items() if key in ids),
                "、".join(matrix["modules"][m]["anchor"] for m, ids in row["origins"].items() if key in ids),
                task["module"], task["file"], task["wave"], key, task["expected"], task["rollback"])
               for key in row["tasks"] for task in [matrix["tasks"][key]]))
        if row["cases"]:
            table(lines, ("字段用例或待绑定分支", "规则", "字段 ID", "环境", "变体", "任务"),
                  ((k, v["rule"], row["fields"].get(v["rule"], {}).get("slot", "操作级"),
                    v["environment"], v["variant"], v["task"]) for k, v in sorted(row["cases"].items())))
    lines += ["", "## 覆盖率与输入摘要", "", coverage_report(cov).split("\n", 1)[1]]
    table(lines, ("输入", "摘要"), sorted(model["inputs"].items()))
    table(lines, ("辅助 Skill", "固定来源", "文件摘要"),
          ((name, s["source"], encode(s["files"])) for name, s in ctx.contract_methods.items()))
    return "\n".join(lines) + "\n"


def outputs(ctx, run_id):
    model = ctx.contract_model
    diff = comparison(ctx.contract_scope)
    matrix = trace(ctx, model, diff)
    cov = coverage(ctx, model, diff, matrix)
    require(all(v["status"] != "GAP" for v in cov.values()), "contract coverage gaps")
    result = dict(trace=matrix, comparison=diff, coverage=cov, compatibility=compatibility(diff),
                  coverage_report=coverage_report(cov), report=render(ctx, model, matrix, diff, cov, run_id))
    if ctx.contract_spec:
        result.update(openapi=ctx.contract_spec, yaml=yaml_text(ctx.contract_spec))
    return {FILES[k]: v for k, v in result.items()}


def facts(root):
    return {k + "_sha256": hashlib.sha256(safe_path(root, rel).read_bytes()).hexdigest()
            if (root / rel).exists() else None for k, rel in FILES.items()}


def verify(ctx, records, proof, run_id):
    same(read(proof.add(MODEL)), ctx.contract_model, "sealed G05 model")
    expected = outputs(ctx, run_id)
    for rel, obj in expected.items():
        file = proof.add(rel)
        if type(obj) is str:
            require(file.read_bytes() == obj.encode("utf8"), "contract report or diagrams differ " + rel)
        else:
            same(read(file), obj, "G05 " + rel)
    if ctx.contract_spec:
        doc = read(proof.add(FILES["openapi"]))
        parsed = parse_yaml(proof.add(FILES["yaml"]).read_bytes().decode("utf8"))
        same(parsed, doc, "OpenAPI JSON/YAML")
        roundtrip(parsed, ctx.contract_model["operations"])
    else:
        require(not any((ctx.root / FILES[k]).exists() for k in ("openapi", "yaml")), "unexpected HTTP files")
    approved = ctx.contract_scope["approvals"]
    rows = records["compatibility-diff"]["content"]["difference"]
    same(sorted(r["id"] for r in rows), sorted(approved), "independent compatibility review")
    ctx.api_contract = expected[REPORT]
    ctx.contract_coverage = expected[FILES["coverage"]]


def artifacts(ctx, action):
    ctx.run()
    require("G04" in ctx.delivered, "seal G04 collect first")
    if action == "scope":
        return {"contract-scope.template.json": scope_template(ctx)}
    if action == "diff":
        return {"contract-changes.json": changes(outside(ctx, "contract-scope"))}
    state = ctx.report["G05"].get("sealed")
    require(state, "seal G05 plan first")
    if action == "prepare":
        return {"contract.template.json": template(ctx)}
    if action == "check":
        model = read(safe_path(ctx.root, MODEL))
        expected = populations(ctx.contract_scope["operations"], {}, [])
        observed = populations(model["operations"], {}, [], True)
        gaps = {name: dict(missing=sorted(ids-observed[name]), extra=sorted(observed[name]-ids))
                for name, ids in expected.items() if ids != observed[name]}
        require(not gaps, "contract coverage " + encode(gaps))
        validate(ctx, model)
        return {}
    require(state in ("final", "collect"), "seal G05 final first")
    return outputs(ctx, read(safe_path(ctx.root, "G05/final.json"))["run_id"])

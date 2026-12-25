"""G00–G03 analysis model, four canonical views and the signed-off project report."""
import hashlib
import html
import re

from assistants import instructions
from gate_checks import Evidence, digest, fields, ids, read, require, safe_path, string
from gate_contracts import same
from source_analysis import INDEX, check_anchor, entries, scan, validate_index

MODEL = "evidence/analysis-model.json"
REPORT = "evidence/project-analysis.md"
ROLE = "project-analysis"
TOPICS = {
    "summary": "执行摘要与重构边界", "stack": "技术栈与构建方式", "architecture": "架构与责任边界",
    "deployment": "部署单元与运行环境", "dependencies": "依赖方向与耦合", "calls": "入口和调用方式",
    "data": "数据存储与一致性", "tests": "测试范围与盲区", "decisions": "关键决策与取舍",
    "risks": "风险、限制与建议", "diagrams": "图示范围及校验方法",
}
TITLES = {"scope": "范围和停止点", "decisions": "决定与影响", "authority-map": "权限边界",
          "baseline": "版本基线", "protected-manifest": "保护对象", "reproduce": "复现方法",
          "sample-index": "样本索引", "operations": "操作归属", "callers": "调用方",
          "discovery-diff": "来源与发现差异", "rules": "规则与判据", "state-transitions": "状态转换",
          "effects": "副作用与恢复", "data-dictionary": "数据字典", "dependencies": "外部依赖"}


def plan_evidence(ctx, gate, proof, external):
    if gate > "G03":
        return external
    methods = instructions(gate)
    if gate == "G01":
        ctx.source_index = read(proof.add(INDEX))
        validate_index(ctx, ctx.source_index)
    return dict(policy=external, analysis_methods=methods)


def template(ctx, run_id):
    methods = {}
    for name, spec in instructions("G03").items():
        for key, section in spec["sections"].items():
            methods[key] = dict(skill=name, heading=section["heading"], method_sha256=digest([spec["sha256"], section]),
                                finding="", anchor="")
    fields(methods, TOPICS)
    return dict(project=digest(ctx.project), sources=digest(ctx.source_index), final_run=run_id,
                methods=methods, modules={},
                entry_review={p: dict(operations=[], basis="") for p in entries(ctx.source_index)},
                operations={op: dict(caller="", normal="", rejection="", failure="", effects="",
                                     steps=[dict(module="", action="", anchor="")],
                                     data=[dict(origin="@caller", target="", value="", anchor="")])
                            for group in ctx.groups.values() for op in group})


def validate(ctx, model, run_id):
    from deliveries import meaningful

    def text(value):
        string(value)
        require(value.strip() == value and value.lower() not in ("x", "unknown", "placeholder", "待确认", "待补充")
                and all(c.isprintable() for c in value), "invalid analysis label")
        return value

    def anchor(row):
        check_anchor(ctx.source_index, row["anchor"])

    expected = template(ctx, run_id)
    fields(model, expected)
    for key in ("project", "sources", "final_run"):
        same(model[key], expected[key], "analysis " + key)
    fields(model["methods"], expected["methods"])
    for topic, method in model["methods"].items():
        ref = expected["methods"][topic]
        fields(method, ref)
        for key in ("skill", "heading", "method_sha256"):
            same(method[key], ref[key], "wrong analysis skill or method")
        meaningful(method["finding"])
        anchor(method)
    ids([m["finding"].strip() for m in model["methods"].values()], "analysis findings")

    modules = model["modules"]
    require(type(modules) is dict and modules and "@caller" not in modules, "missing or reserved module")
    for name, module in modules.items():
        text(name)
        fields(module, ["unit", "responsibility", "anchor", "depends"])
        text(module["unit"])
        meaningful(module["responsibility"])
        anchor(module)
        require(ids(module["depends"], "module dependencies") <= modules.keys() - {name},
                "unknown or self dependency")
    ops = model["operations"]
    fields(ops, expected["operations"])
    require(ops, "no operation for analysis")
    fields(model["entry_review"], expected["entry_review"])
    for location, review in model["entry_review"].items():
        fields(review, ["operations", "basis"])
        require(ids(review["operations"], "entry operations") <= ops.keys(), "unknown entry operation")
        meaningful(review["basis"])
    for op, row in ops.items():
        fields(row, expected["operations"][op])
        text(op)
        text(row["caller"])
        for key in ("normal", "rejection", "failure", "effects"):
            meaningful(row[key])
        require(type(row["steps"]) is list and row["steps"], "missing call chain " + op)
        path = set()
        for step in row["steps"]:
            fields(step, ("module", "action", "anchor"))
            require(string(step["module"]) in modules, "unknown call module")
            path.add(step["module"])
            text(step["action"])
            anchor(step)
        require(type(row["data"]) is list and row["data"], "missing data flow " + op)
        for flow in row["data"]:
            fields(flow, ("origin", "target", "value", "anchor"))
            ends = {string(flow["origin"]), string(flow["target"])}
            require(len(ends) == 2 and ends <= modules.keys() | {"@caller"} and path.intersection(ends),
                    "unbound data edge")
            text(flow["value"])
            anchor(flow)


def cell(value):
    return html.escape(str(value), quote=False).replace("|", "&#124;").replace("\x60", "&#96;").replace(
        "\n", " ").replace("\r", " ").replace("[", "&#91;").replace("]", "&#93;")


def label(value):
    # Never interpolate project IDs as Mermaid identifiers or executable syntax.
    return re.sub(r"[^\w .\-/\u4e00-\u9fff，。、：；！？（）《》…]", lambda m: f"#{ord(m[0])};", value)


def diagrams(model):
    modules, ops = model["modules"], model["operations"]
    units = {mod: info["unit"] for mod, info in modules.items()}
    names = {key: f"M{i}" for i, key in enumerate(sorted(modules))}
    callers = {k: f"C{i}" for i, k in enumerate(sorted({v["caller"] for v in ops.values()}))}
    groups = {k: f"U{i}" for i, k in enumerate(sorted(set(units.values())))}

    def nodes(index):
        return [f'    {v}["{label(k)}"]' for k, v in index.items()]

    overview = ["flowchart TB", *nodes(callers)]
    members = {unit: {} for unit in groups}
    for mod, node in names.items():
        members[units[mod]][mod] = node
    for unit, group in groups.items():
        overview.append(f'    subgraph {group}["{label(unit)}"]')
        overview.extend("    " + line for line in nodes(members[unit]))
        overview.append("    end")
    dependencies = [f"    {names[mod]} --> {names[target]}" for mod in names
                    for target in sorted(modules[mod]["depends"])]
    deps = ["flowchart LR", *nodes(names), *dependencies]
    overview.extend(dependencies)
    links = set()
    actors = {step["module"] for row in ops.values() for step in row["steps"]}
    stores = {edge[end] for row in ops.values() for edge in row["data"] for end in ("origin", "target")}
    calls = ["sequenceDiagram", "    autonumber"]
    for index in (callers, {k: v for k, v in names.items() if k in actors}):
        calls.extend(f"    participant {v} as {label(k)}" for k, v in index.items())
    peers = {row["caller"] for row in ops.values() for e in row["data"]
             if "@caller" in (e["origin"], e["target"])}
    flows = ["flowchart LR", *nodes({k: v for k, v in callers.items() if k in peers}),
             *nodes({k: v for k, v in names.items() if k in stores})]
    for op, row in sorted(ops.items()):
        caller = callers[row["caller"]]
        previous = caller
        links.add((caller, names[row["steps"][0]["module"]]))
        for step in row["steps"]:
            target = names[step["module"]]
            calls.append(f'    {previous}->>{target}: {label(op)} / {label(step["action"])}')
            previous = target
        endpoints = {**names, "@caller": caller}
        for edge in row["data"]:
            flows.append(f'    {endpoints[edge["origin"]]} -->|"{label(op)} / {label(edge["value"])}"| '
                         f'{endpoints[edge["target"]]}')
    overview.extend(f"    {a} --> {b}" for a, b in sorted(links))
    return {"架构图": overview, "模块依赖图": deps, "调用链图": calls, "数据流图": flows}


def table(lines, header, rows):
    lines += ["", "| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines.extend("| " + " | ".join(map(cell, row)) + " |" for row in rows)


def flatten(value, path=""):
    if isinstance(value, dict) and value:
        for key in sorted(value):
            yield from flatten(value[key], (path + "." + key).lstrip("."))
    elif isinstance(value, list) and value:
        for index, item in enumerate(value):
            yield from flatten(item, f"{path}[{index}]")
    else:
        yield path, value if value not in ([], {}) else "无"


def render(ctx, model, records, run_id):
    validate(ctx, model, run_id)
    project, index = ctx.project, ctx.source_index
    lines = ["# 项目分析报告", "", cell(model["methods"]["summary"]["finding"]), ""]
    table(lines, ("范围", "源栈", "目标栈", "基线", "修订", "环境", "分析批次"),
          [[project[k] for k in ("scope", "source", "target", "baseline", "revision", "environment")] + [run_id]])
    lines += ["", "## 架构、风险与依据"]
    table(lines, ("主题", "结论", "源码定位", "采用的方法"),
          ((title, model["methods"][k]["finding"], model["methods"][k]["anchor"],
            model["methods"][k]["heading"]) for k, title in TOPICS.items()))
    lines += ["", "## 系统视图", "", "架构图按部署单元汇总。模块依赖箭头从使用方指向提供方。"
              "调用链按操作分别从调用方开始，数据流箭头表示数据的传递方向。"]
    for title, code in diagrams(model).items():
        lines.extend(["", "### " + title, "", "\x60\x60\x60mermaid", *code, "\x60\x60\x60"])
    lines += ["", "## 模块职责"]
    table(lines, ("模块", "部署单元", "职责", "依赖", "定位"),
          ((k, v["unit"], v["responsibility"], ", ".join(v["depends"]) or "无", v["anchor"])
           for k, v in sorted(model["modules"].items())))
    dispositions = {op: kind for kind, group in ctx.groups.items() for op in group}
    lines += ["", "## 操作、结果与数据路径"]
    for op, row in sorted(model["operations"].items()):
        lines += ["", "### " + cell(op) + " · " + dispositions[op]]
        contract = ctx.contracts.get(op)
        if contract:
            table(lines, ("协议", "入口", "说明", "认证", "权限", "幂等", "副作用"),
                  [[contract[k] for k in "protocol entry summary authentication permissions idempotency effects".split()]])
            table(lines, ("终态", "含义"), sorted(contract["outcomes"].items()))
        table(lines, ("调用方", "正常", "拒绝", "故障与恢复", "副作用"),
              [[row[k] for k in ("caller", "normal", "rejection", "failure", "effects")]])
        table(lines, ("顺序", "模块", "动作", "定位"),
              ((i, step["module"], step["action"], step["anchor"]) for i, step in enumerate(row["steps"], 1)))
        table(lines, ("来源", "去向", "数据", "定位"),
              ((e["origin"], e["target"], e["value"], e["anchor"]) for e in row["data"]))
    lines += ["", "## 静态发现与核对", "", "静态线索仅覆盖采集范围，实际可达性和运行结果须结合独立观测。"]
    signals = [file["signals"] for file in index["files"].values()]
    table(lines, ("文件", "依赖行", "符号行", "候选入口", "调用行", "数据操作行", "解析异常"),
          [[len(signals)] + [sum(len(hits.get(key, [])) for hits in signals)
                            for key in ("dependency", "symbol", "entry", "call", "data", "parse-error")]])
    if model["entry_review"]:
        reviews = model["entry_review"]
        table(lines, ("候选入口", "操作", "判定依据"),
              ((k, ", ".join(reviews[k]["operations"]) or "排除", reviews[k]["basis"]) for k in entries(index)))
    if index["skipped"]:
        table(lines, ("未读取的路径", "原因"), sorted(index["skipped"].items()))
    lines += ["", "## 证据明细"]
    for gate in ("G00", "G01", "G02", "G03"):
        for role, item in sorted(records[gate].items()):
            if role != ROLE:
                lines += ["", f"### {gate} · {TITLES[role]}", "", "来源 " + cell(item["source"])]
                table(lines, ("字段", "观测或依据"), flatten(item["content"]))
    lines += ["", "## 来源索引", "", f"源码清单摘要 {digest(index)}"]
    table(lines, ("源文件", "行数", "解析异常行", "SHA-256"),
          ((k, v["lines"], ", ".join(map(str, v["signals"].get("parse-error", []))) or "无", v["sha256"])
           for k, v in sorted(index["files"].items())))
    table(lines, ("辅助 Skill", "固定版本", "SHA-256"),
          ((k, v["source"], v["sha256"]) for k, v in instructions("G03").items()))
    return "\n".join(lines) + "\n"


def hashes(root, groups):
    """Preview may run before the report exists. Verification requires all three files."""
    values = {}
    for key, name in (("sources", INDEX), ("model", MODEL), ("report", REPORT)):
        values[key + "_sha256"] = (hashlib.sha256(safe_path(root, name).read_bytes()).hexdigest()
                                   if (root / name).exists() else None)
    values["methods"] = {name: spec["sha256"] for name, spec in instructions("G03").items()}
    values["operations"] = sorted(sum(groups.values(), []))
    return values


def verify(ctx, records, proof, run_id):
    model = read(proof.add(MODEL))
    same(read(proof.add(INDEX)), ctx.source_index, "analysis source inventory")
    expected = render(ctx, model, {**ctx.delivered, "G03": records}, run_id)
    require(proof.add(REPORT).read_bytes() == expected.encode("utf8"),
            "project analysis report or diagrams differ from reviewed model")
    ctx.analysis_model = model
    ctx.analysis_report = expected


def check_workspace(ctx, project, workspace_id):
    index = read(safe_path(ctx.root, INDEX))
    same(scan(ctx, project, workspace_id), index, "source changed since scan")


def artifacts(ctx, action, project=None, workspace_id=None):
    from gate_policy import CARDS
    if action == "scan":
        return {INDEX: scan(ctx, project, workspace_id)}
    ctx.run()
    require(ctx.report["G03"].get("sealed") in ("final", "collect"), "seal G03 final first")
    run_id = read(safe_path(ctx.root, "G03/final.json"))["run_id"]
    if action == "prepare":
        return {"analysis.template.json": template(ctx, run_id)}
    check_workspace(ctx, project, workspace_id)
    model = read(safe_path(ctx.root, MODEL))
    receipt = read(safe_path(ctx.root, "G03/collect.json"))
    records = {}
    proof = Evidence(ctx.root)
    for role in CARDS["G03"]["roles"]:
        if role != ROLE:
            rel = receipt["deliveries"][role]["file"]
            records[role] = read(proof.add(rel))[role]
    document = render(ctx, model, {**ctx.delivered, "G03": records}, run_id)
    return {REPORT: document}

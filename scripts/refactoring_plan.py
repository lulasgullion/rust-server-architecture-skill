"""Render and replay the G04 design, implementation schedule and traceability matrix."""
import hashlib

from assistants import instructions
from design_model import MODEL, REPORT, ROLE, TRACE, TITLES, TOPICS, template, validate
from gate_checks import Evidence, read, require, safe_path
from gate_contracts import same
from project_analysis import REPORT as ANALYSIS, cell, diagrams as views, flatten, label, table


def diagrams(source, model):
    comparison = ["flowchart LR"]
    migration = ["flowchart LR"]
    before, after = {}, {}
    old_units, new_units = {}, {}
    for prefix, title, mods, names, units in (
            ("A", "现有系统", source["modules"], before, old_units),
            ("B", "目标系统", model["modules"], after, new_units)):
        comparison.append(f'    subgraph {prefix}["{title}"]')
        members = {}
        for name, row in sorted(mods.items()):
            unit = row["unit"]
            units.setdefault(unit, f"{prefix}U{len(units)}")
            members.setdefault(unit, []).append(name)
            names[name] = f"{prefix}M{len(names)}"
            migration.append(f'    {names[name]}["{title} / {label(name)}"]')
        for unit, node in units.items():
            group = members[unit]
            caption = f"{unit} / {len(group)} 个模块 / " + "、".join(group)
            comparison.append(f'        {node}["{label(caption)}"]')
        deps = {(units[r["unit"]], units[mods[d]["unit"]]) for r in mods.values() for d in r["depends"]}
        comparison.extend(f"        {a} --> {b}" for a, b in sorted(deps) if a != b)
        comparison.append("    end")
    changes = set()
    for old, route in sorted(model["migration"].items()):
        for key in sorted(route["tasks"]):
            task = model["tasks"][key]
            new = task["module"]
            changes.add((old_units[source["modules"][old]["unit"]], new_units[model["modules"][new]["unit"]]))
            migration.append(f'    {before[old]} -->|"{label(key)} / {label(task["wave"])}"| {after[new]}')
    comparison.extend(f"    {a} -.-> {b}" for a, b in sorted(changes))
    waves = ["flowchart LR"]
    rollback = ["flowchart TB"]
    names = {w["id"]: f"W{i}" for i, w in enumerate(model["waves"])}
    for wave in model["waves"]:
        node = names[wave["id"]]
        title = label(wave["id"])
        waves.append(f'    {node}["{title} / {label(wave["goal"])}"]')
        for dep in sorted(wave["depends"]):
            waves.append(f"    {names[dep]} --> {node}")
        rollback.extend([
            f'    {node}["{title} / {label(wave["trigger"])}"] --> {node}S["停止切换"]',
            f'    {node}S --> {node}R["{label(wave["rollback"])}"]',
            f'    {node}R --> {node}V{{"{label(wave["restored"])}"}}',
            f'    {node}V -->|通过| {node}D["保留恢复证据"]',
            f'    {node}V -->|失败| {node}E["保持阻断，通知 {label(wave["owner"])}"]',
        ])
    target = views(model)
    return {"重构前后架构对比图": comparison, "目标系统架构图": target["架构图"],
            "目标模块依赖图": target["模块依赖图"], "目标调用链图": target["调用链图"],
            "目标数据流图": target["数据流图"],
            "新旧系统迁移关系图": migration, "分批实施依赖图": waves, "回退流程图": rollback}


def trace(ctx, model):
    source = ctx.analysis_model
    tasks = model["tasks"]
    result = dict(inputs=model["inputs"], modules={}, operations={}, tasks=tasks,
                  targets=model["modules"], waves=model["waves"])
    for old, route in model["migration"].items():
        result["modules"][old] = dict(anchor=source["modules"][old]["anchor"], **route)
    linked = {op: [] for op in model["operations"]}
    requirements = {op: [] for op in linked}
    for key, task in sorted(tasks.items()):
        for op in task["operations"]:
            linked[op].append(key)
    for r in ctx.strategy["requirements"]:
        requirements[r["subject"]].append(r)
    for wave in model["waves"]:
        for op in wave["operations"]:
            row = model["operations"][op]
            result["operations"][op] = dict(
                source=source["operations"][op], disposition=row["disposition"], delivery=wave["id"],
                origins=row["origins"], rules=row["rules"], compatibility=row["compatibility"],
                target_calls=row["steps"], target_data=row["data"], caller=row["caller"],
                fields={r: dict(slot=ctx.rules[r]["slot"], path=ctx.rules[r]["path"],
                                constraint=ctx.rules[r]["constraint"], direction=ctx.rules[r]["direction"],
                                file=ctx.rules[r]["source"]["file"], sha256=ctx.rules[r]["source"]["sha256"])
                        for r in row["rules"] if r in ctx.rules},
                tasks=linked[op],
                comparison=ctx.strategy["comparison"].get(op),
                requirements=requirements[op])
    return result


def render(ctx, model, matrix, records, run_id):
    tasks = model["tasks"]
    lines = ["# 项目重构设计与实施方案", "", cell(model["methods"]["summary"]["finding"])]
    table(lines, ("项目范围", "源栈", "目标栈", "修订", "G04 终验", "模块", "批次", "任务", "操作"),
          [[ctx.project[k] for k in ("scope", "source", "target", "revision")] +
           [run_id, len(model["modules"]), len(model["waves"]), len(tasks), len(model["operations"])]])
    lines.extend(["", "## 设计依据与取舍"])
    table(lines, ("设计主题", "决定与依据", "现有源码", "任务", "辅助方法"),
          ((TOPICS[k], v["finding"], v["anchor"], v["task"], v["heading"])
           for k, v in sorted(model["methods"].items())))
    lines += ["", "## 架构与切换路径", "", "对比图的虚线连接现有与目标部署单元。模块依赖箭头指向提供方。"
              "迁移边标明任务及批次，批次箭头由前置批指向后续批。按需撤销时先恢复依赖方，再恢复其前置批。"]
    for title, code in diagrams(ctx.analysis_model, model).items():
        lines += ["", "### " + title, "", "\x60\x60\x60mermaid", *code, "\x60\x60\x60"]

    lines += ["", "## 模块设计与工程布局"]
    table(lines, ("模块", "部署单元", "路径", "首批", "依赖", "职责", "任务"),
          ((name, m["unit"], m["path"], m["wave"], ", ".join(m["depends"]) or "无", m["responsibility"],
            ", ".join(sorted(k for k, t in tasks.items() if t["module"] == name)))
           for name, m in sorted(model["modules"].items())))
    table(lines, ("模块", "公开接口", "核心类型", "数据访问", "错误处理", "配置", "验收", "回退"),
          ([name] + [m[k] for k in "interface types storage errors config acceptance rollback".split()]
           for name, m in sorted(model["modules"].items())))

    lines += ["", "## 分批实施与验收"]
    for w in model["waves"]:
        lines += ["", "### " + cell(w["id"]) + " · " + cell(w["goal"])]
        table(lines, ("负责人", "前置批", "准入", "资源", "风险", "交付操作"),
              [[w["owner"], ", ".join(w["depends"]) or "无", w["entry"], w["resources"], w["risk"],
                ", ".join(w["operations"]) or "基础准备"]])
        table(lines, ("准出标准", "停止条件", "回退动作", "恢复验证"),
              [[w[k] for k in ("acceptance", "trigger", "rollback", "restored")]])
        todo = sorted((k, t) for k, t in tasks.items() if t["wave"] == w["id"])
        table(lines, ("任务", "模块", "负责人", "目标文件", "开发工作", "关联操作"),
              ((k, t["module"], t["owner"], t["file"], t["work"], ", ".join(t["operations"]) or "基础准备")
               for k, t in todo))
        table(lines, ("任务", "验证方法", "通过标准", "触发条件", "回退步骤", "恢复验证"),
              ([k] + [t[f] for f in "verify expected trigger rollback restored".split()] for k, t in todo))

    lines += ["", "## 第一阶段追溯表", "", "按照 G03 原始行为复核兼容要求。停用项须验证拒绝和无副作用。"]
    table(lines, ("原模块", "定位", "迁移依据", "目标模块", "文件", "批次", "任务"),
          ((old, route["anchor"], route["rationale"], tasks[t]["module"], tasks[t]["file"], tasks[t]["wave"], t)
           for old, route in sorted(matrix["modules"].items()) for t in sorted(route["tasks"])))
    for op, row in sorted(matrix["operations"].items()):
        old = row["source"]
        lines += ["", "### " + cell(op) + " · " + cell(row["disposition"])]
        table(lines, ("原调用方", "正常", "拒绝", "故障", "副作用"),
              [[old[k] for k in ("caller", "normal", "rejection", "failure", "effects")]])
        table(lines, ("目标调用方", "兼容要求", "交付批次", "最低对照", "任务"),
              [[model["operations"][op]["caller"], row["compatibility"], row["delivery"],
                row["comparison"] or "未列入本轮对照", ", ".join(row["tasks"])]])
        table(lines, ("原模块", "任务", "目标模块", "实现文件", "实施批次", "验收", "回退"),
              ((m, t, tasks[t]["module"], tasks[t]["file"], tasks[t]["wave"], tasks[t]["expected"], tasks[t]["rollback"])
               for m, links in sorted(row["origins"].items()) for t in sorted(links)))
        if row["rules"]:
            table(lines, ("规则", "任务", "验收标准", "回退措施"),
                  ((r, t, tasks[t]["expected"], tasks[t]["rollback"]) for r, t in sorted(row["rules"].items())))
        if row["fields"]:
            table(lines, ("原规则", "字段位置 ID", "方向", "字段", "约束", "来源"),
                  ((r, f["slot"], f["direction"], f["path"], f["constraint"], f["file"])
                   for r, f in sorted(row["fields"].items())))
        if row["requirements"]:
            table(lines, ("必测规则", "环境", "变体", "任务"),
                  ((r["rule"], r["environment"], r["variant"], row["rules"][r["rule"]])
                   for r in row["requirements"]))
    lines += ["", "## 验收策略与独立复核"]
    for k, title in (("changed", "变更根组件"), ("dependencies", "外部依赖"),
                     ("commands", "工程检查"), ("limits", "质量门槛")):
        values = ctx.strategy["graph"][k] if k == "changed" else ctx.strategy[k]
        if values:
            table(lines, (title, "受控要求"), flatten(values, title))
    for role, title in TITLES.items():
        item = records[role]
        lines += ["", "### " + title, "", "来源 " + cell(item["source"])]
        table(lines, ("字段", "复核内容"), flatten(item["content"]))
    lines += ["", "## 证据索引"]
    table(lines, ("输入", "摘要"), sorted(model["inputs"].items()))
    table(lines, ("辅助 Skill", "固定版本", "摘要"),
          ((k, v["source"], v["sha256"]) for k, v in instructions("G04").items()))
    return "\n".join(lines) + "\n"


def facts(root):
    model = read(safe_path(root, MODEL))
    result = dict(modules=sorted(model["modules"]), waves=[w["id"] for w in model["waves"]],
                  methods={k: v["sha256"] for k, v in instructions("G04").items()})
    for key, rel in (("model", MODEL), ("analysis", ANALYSIS), ("trace", TRACE), ("report", REPORT)):
        result[key + "_sha256"] = (hashlib.sha256(safe_path(root, rel).read_bytes()).hexdigest()
                                   if (root / rel).exists() else None)
    return result


def verify(ctx, records, proof, run_id):
    same(read(proof.add(MODEL)), ctx.design, "sealed G04 model")
    matrix = trace(ctx, ctx.design)
    same(read(proof.add(TRACE)), matrix, "G04 traceability")
    expected = render(ctx, ctx.design, matrix, records, run_id)
    require(proof.add(REPORT).read_bytes() == expected.encode("utf8"),
            "refactoring plan or diagrams differ from approved design")
    ctx.refactoring_plan = expected


def artifacts(ctx, action):
    ctx.run()
    state = ctx.report["G04"].get("sealed")
    require(state and "G03" in ctx.delivered, "seal G03 collect and G04 plan first")
    if action == "prepare":
        return {"refactoring.template.json": template(ctx)}
    if action == "check":
        validate(ctx, read(safe_path(ctx.root, MODEL)))
        return {}
    require(state in ("final", "collect"), "seal G04 final first")
    receipt = read(safe_path(ctx.root, "G04/collect.json"))
    proof, records = Evidence(ctx.root), {}
    for role in TITLES:
        rel = receipt["deliveries"][role]["file"]
        records[role] = read(proof.add(rel))[role]
    run_id = read(safe_path(ctx.root, "G04/final.json"))["run_id"]
    matrix = trace(ctx, ctx.design)
    return {TRACE: matrix, REPORT: render(ctx, ctx.design, matrix, records, run_id)}

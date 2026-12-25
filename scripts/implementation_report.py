"""Canonical G09 coverage, bidirectional indices, implementation report and replay instructions."""
from gate_checks import digest, encode, read, require, safe_path
from project_analysis import table, label, cell
from testing import content
import implementation_model as m

FILES = """implementation-report.md implementation-scope.json implementation-baseline.json batch-plan.json
batch-progress.json task-manifest.json module-implementation.json api-implementation.json field-implementation.json
behavior-implementation.json source-manifest.json git-change-map.json dependency-graph.json impact-analysis.json
architecture-conformance.json code-review.md code-quality-report.md tdd-history.json test-execution.json
regression-report.md defect-register.json contract-verification.json build-manifest.json runtime-manifest.json
rollback-report.md implementation-trace.json implementation-coverage.json implementation-coverage.md
remaining-tasks.json implementation-acceptance.json""".split()
DIMENSIONS = """开发批次完成率 开发任务完成率 目标模块实现覆盖率 目标接口实现覆盖率 请求字段实现覆盖率 响应字段实现覆盖率
字段约束实现覆盖率 行为场景实现覆盖率 状态转换实现覆盖率 副作用实现覆盖率 权限规则实现覆盖率 计划源码文件覆盖率
冻结必测用例执行率 必测用例通过率 受影响操作回归覆盖率 历史批次回归覆盖率 开发任务追溯覆盖率 架构违规项
未解决阻断缺陷 未授权变更及遗漏项""".split()
TITLES = """项目重构开发概述 前五阶段输入与实施基线 重构总体范围与完成情况 开发批次及依赖关系 开发任务拆解及执行情况
目标工程实际目录结构 目标架构实际落地情况 公共基础设施复用及扩展 模块级详细开发记录 接口级详细开发记录 字段级详细实现记录
原有逻辑迁移与行为实现 数据模型及数据访问实现 事务与数据一致性实现 身份认证及权限控制实现 异步任务与外部依赖实现
异常处理、日志与可观测性 实际源码文件及变更清单 测试驱动开发记录 自动化测试执行结果 接口契约与字段一致性验证
变更影响分析与累计回归 缺陷、根因、修复与复测 代码审查与工程质量报告 架构一致性及设计偏差报告 构建、启动与运行验证
批次回退与恢复验证 前五阶段完整追溯矩阵 开发覆盖率与剩余任务 最终验收结论与后续阶段准入""".split()
VIEWS = """重构后实际工程架构图 实际模块依赖图 开发批次依赖与进度图 源码目录与模块实现映射图 接口实际调用链图
实际数据流与状态变化图 代码变更影响与回归覆盖图 前五阶段至实际代码的完整追溯图""".split()


def coverage(ctx, v):
    result = {}
    def check(required, found):
        name = DIMENSIONS[len(result)]
        needed, actual = set(required), set(found)
        require(needed == actual, name + " " + str(sorted(needed ^ actual)[:5]))
        result[name] = dict(required=len(needed), verified=len(actual), percent=100 if needed else None,
                            ids=sorted(actual), missing=[])
    model, tests = v.model, v.run["cases"]
    prior = [b.wave["id"] for b in ctx.batches]
    check([w["id"] for w in ctx.design["waves"][:len(prior)+1]], prior + [v.wave["id"]])
    check([t for t, r in ctx.design["tasks"].items() if r["wave"] in prior + [v.wave["id"]]], model["tasks"])
    check(v.pilot["modules"], model["modules"])
    check(v.pilot["operations"], model["operations"])
    targets = {op: ctx.contract_model["operations"][op]["target"] for op in v.pilot["operations"]}
    bindings = [v.pilot["cases"][k] for k in tests]
    for direction in ("request", "response"):
        check(((op, f) for op, r in targets.items() for f, spec in r["fields"].items() if spec["direction"] == direction),
              ((op, f) for op, r in model["operations"].items() for f in r["fields"]
               if targets[op]["fields"][f]["direction"] == direction))
    rules = {(op, f, k) for op, r in targets.items() for f, spec in r["fields"].items() for k in spec["constraints"]}
    check(rules, rules & {(b["operation"], b["slot"], b["constraint"]) for b in bindings})
    scenes = {(op, n): s for op, r in targets.items() for n, s in r["scenarios"].items()}
    observed = {(b["operation"], b["scenario"]): tests[k]["observed"]
                for k, b in v.pilot["cases"].items() if b["kind"] == "scenario" and b["operation"] in targets}
    check(scenes, observed)
    check(((op, n, s["before"], s["after"]) for (op, n), s in scenes.items()),
          ((op, n, scenes[op, n]["before"], s["after"]) for (op, n), s in observed.items()))
    def effects(rows):
        return [(op, n, encode(e)) for (op, n), s in rows.items() for e in s["effects"]]
    check(effects(scenes), effects(observed))
    permissions = {(op, n) for op in targets for n in ctx.test_scope["risks"][op]["authorization"]["scenarios"]}
    permissions.update((op, "") for op in targets)
    verified = {(b["operation"], b["scenario"]) for b in bindings
                if b["risk"] == "authorization" and b["operation"] in targets}
    verified.update((op, "") for op, row in v.record["permissions"].items() if row["case"] in tests)
    check(permissions, verified)
    check(v.pilot_scope["files"], model["files"])
    check(v.pilot["cases"], tests)
    check(v.pilot["cases"], [k for k, r in tests.items() if r["reason"] == "accepted" and r["cleanup"]])
    affected = v.impact["operations"]
    check(affected, set(affected) & {b["operation"] for b in bindings if b["kind"] == "scenario"})
    historical = {(b.wave["id"], k) for b in ctx.batches for k in b.run["cases"]}
    historical.update(("G08", k) for k in ctx.pilot["cases"])
    check(historical, (pair for pair in historical if pair[1] in tests))
    check(v.pilot["tasks"], (t for t, r in model["tasks"].items() if r["case"] in tests and
                             t in v.pilot["cases"][r["case"]]["tasks"] and r["anchor"].rpartition("#L")[0] in model["files"]))
    violations = [*v.record["deviations"], *v.checks["findings"]]
    defects = [k for k, row in v.record["defects"].items() if row["status"] != "closed"]
    drift = v.changes.keys() ^ v.scope["changes"].keys()
    for name, issues in zip(DIMENSIONS[17:], (violations, defects, drift)):
        require(not issues, name)
        result[name] = dict(maximum=0, actual=len(issues))
    return result


def md(lines):
    return "\n".join(lines) + "\n"


def scoreboard(metrics):
    lines = ["# 开发覆盖率", "", "空分母记为不适用。各项全集和命中标识见 implementation-coverage.json。"]
    rows = [(name, r["required"], r["verified"], "100%" if r["required"] else "不适用") if "percent" in r
            else (name, "上限 0", r["actual"], "通过") for name, r in metrics.items()]
    table(lines, ["维度", "应有", "实测", "结论"], rows)
    return lines


def batch_files(v):
    wave, run = v.wave, v.record
    lines = ["# 开发批次 " + cell(wave["id"]), "", cell(wave["goal"]), "",
             "验收要求为 " + cell(wave["acceptance"]), "本批运行编号为 " + cell(run["run_id"]),
             "父记录摘要为 " + v.pilot_inputs["parent"], "复核意见为 " + cell(run["review"])]
    tasks = {t: dict(plan=v.design["tasks"][t], actual=v.model["tasks"][t]) for t in v.current}
    table(lines, ["任务", "源码", "实现", "验收", "用例"], [(t, *[r["actual"][k] for k in
          ("anchor", "implementation", "acceptance", "case")]) for t, r in tasks.items()])
    lines.extend(["", "恢复步骤为 " + cell(" → ".join(v.checks["rollback"]["steps"])), "",
                  "累计执行 " + str(len(v.run["cases"])) + " 项。每项清理和判据均已核对。", *scoreboard(v.coverage)[1:]])
    data = (md(lines), dict(plan=wave, inputs=v.pilot_inputs, composition=v.composition, witness=v.receipt),
            tasks, dict(origin=v.origin, changes=v.changes), v.run, dict(impact=v.impact, cases=sorted(v.run["cases"]),
            history=v.coverage[DIMENSIONS[15]]), run["defects"], v.checks["rollback"],
            dict(batch=wave["id"], seal=v.seal, parent=v.receipt["parent"], coverage=v.coverage, approved=True))
    return {f: content(r) for f, r in zip(m.OUT, data, strict=True)}


def trace(ctx, final):
    bindings = final.pilot["cases"]
    forward, reverse = {}, {}
    for case, b in bindings.items():
        tasks = b["tasks"]
        paths = sorted(p for p, owners in final.scope["files"].items() if set(tasks).intersection(owners))
        waves = [v.wave["id"] for v in ctx.batches if case in v.run["cases"]]
        op = b["operation"]
        links = dict(origins=b["origins"], waves=b["waves"], tasks=tasks, modules=b["modules"],
                     operations=[op] if op else [], files=paths, executions=waves,
                     pilot=[case] if case in ctx.pilot["cases"] else [])
        links["constraints"] = [encode([op, b["slot"], b["constraint"]])] if b["constraint"] else []
        for attr in ("slot", "scenario", "rule", "risk"):
            links[attr] = [encode([op, b[attr]])] if b[attr] else []
        for kind, values in links.items():
            index = reverse.setdefault(kind, {})
            for value in values:
                index.setdefault(value, []).append(case)
        forward[case] = dict(links=links, binding=b, test=digest(ctx.test_model["cases"][case]),
                             evidence={v.wave["id"]: digest(v.run["cases"][case]) for v in ctx.batches
                                       if case in v.run["cases"]},
                             anchors={t: final.model["tasks"][t]["anchor"] for t in tasks})
    for kind, values in (("tasks", ctx.design["tasks"]), ("modules", ctx.design["modules"]),
                         ("operations", ctx.contract_model["operations"]), ("files", final.archive)):
        require(set(reverse[kind]) == set(values), "incomplete reverse trace " + kind)
    return dict(inputs=ctx.batch_inputs, upstream=read(safe_path(ctx.root, "evidence/test-trace.json"))["upstream"],
                migration=ctx.design["migration"], pilot=ctx.pilot_acceptance, cases=forward, reverse=reverse,
                methods={v.wave["id"]: v.model["methods"] for v in ctx.batches})


def diagrams(ctx, final):
    graphs = [["flowchart LR"] for _ in VIEWS]
    keys = [{} for _ in VIEWS]
    def node(i, text):
        if text not in keys[i]:
            k = "N" + str(len(keys[i]))
            keys[i][text] = k
            graphs[i].append(f'    {k}["{label(text)}"]')
        return keys[i][text]
    def edge(i, a, b, text):
        line = f'    {node(i,a)} -->|"{label(text)}"| {node(i,b)}'
        if line not in graphs[i]:
            graphs[i].append(line)
    for name, mod in sorted(final.model["modules"].items()):
        edge(0, ctx.design["modules"][name]["unit"], "模块 " + name, mod["anchor"])
        node(1, name)
        for dep in mod["depends"]:
            edge(1, name, dep, "依赖")
    for v in ctx.batches:
        n = v.wave["id"]
        edge(2, n, n + " 已复核", str(len(v.current)) + " 项任务")
        for dep in v.wave["depends"]:
            edge(2, dep + " 已复核", n, "前置")
        for p, r in v.changes.items():
            edge(6, p, n, r["action"])
        for op in v.impact["operations"]:
            edge(6, n, op, "影响")
        edge(6, n, v.record["run_id"], str(len(v.run["cases"])) + " 项累计回归")
    for path, tasks in sorted(final.scope["files"].items()):
        for t in tasks:
            edge(3, ctx.design["tasks"][t]["module"], path, t)
            edge(7, "设计 " + t, "实现 " + path, ctx.design["tasks"][t]["wave"])
    for op, entry in sorted(final.model["operations"].items()):
        target = ctx.contract_model["operations"][op]["target"]
        handler = ctx.build["registry"].get(op, {}).get("handler", "拒绝路径")
        edge(0, op, handler, target["protocol"])
        edge(4, op, handler, target["entry"])
        for s in final.record["calls"][op]:
            dest = s["module"] + " " + s["anchor"]
            edge(4, handler, dest, s["action"])
            edge(0, handler, "模块 " + s["module"], "调用")
            handler = dest
        for flow in final.record["flows"][op]:
            edge(5, op + " " + flow["origin"], op + " " + flow["target"], flow["value"])
        for s, scene in sorted(target["scenarios"].items()):
            end = op + " " + scene["after"]
            edge(5, op + " " + scene["before"], end, s + " " + scene["outcome"])
            for effect in scene["effects"]:
                edge(5, end, str(effect), "副作用")
            test = entry["scenarios"][s]["case"]
            edge(7, "契约 " + op, "测试 " + test, s)
            if test in ctx.pilot["cases"]:
                edge(7, "测试 " + test, "试点 G08", "已验证")
            edge(7, "测试 " + test, "实现 " + entry["scenarios"][s]["anchor"].rpartition("#L")[0], "复验")
    for origin, row in sorted(ctx.design["migration"].items()):
        for t in row["tasks"]:
            edge(7, "分析 " + origin, "设计 " + t, "迁移")
            for op in ctx.design["tasks"][t]["operations"]:
                edge(7, "设计 " + t, "契约 " + op, "落实")
    for p in sorted(ctx.pilot_files.keys() & final.archive.keys()):
        edge(7, "试点 G08", "实现 " + p, "核对复用")
    return [["", "### " + title, "", chr(96)*3 + "mermaid", *g, chr(96)*3, ""]
            for title, g in zip(VIEWS, graphs)]


def outputs(ctx):
    batches = ctx.batches
    last = batches[-1]
    model, record = last.model, ctx.implementation_final
    def by_wave(get):
        return {v.wave["id"]: get(v) for v in batches}
    impl = model["operations"]
    targets = {op: ctx.contract_model["operations"][op]["target"] for op in impl}
    progress = by_wave(lambda v: dict(tasks=v.current, version=v.record["version"], at=v.record["at"],
                                      run_id=v.record["run_id"], seal=v.seal, parent=v.receipt["parent"]))
    coverage_final = last.coverage
    counts = dict(batches=len(batches), tasks=len(model["tasks"]), modules=len(model["modules"]),
                  operations=len(impl), fields=sum(len(o["fields"]) for o in impl.values()),
                  files=len(last.archive), cases=len(last.run["cases"]),
                  executions=sum(len(v.run["cases"]) for v in batches),
                  trials=sum(len(rows) for v in batches for rows in v.run["properties"].values()))
    links = trace(ctx, last)
    mode = ctx.plans["G09"]["mode"]
    acceptance = dict(version=record["version"], run_id=record["run_id"], mode=mode, inputs=ctx.batch_inputs,
                      batches=progress, counts=counts, coverage=coverage_final, release=False,
                      result=("模拟结果仅供后续实测" if mode == "simulation" else "G09 收件通过后进入后续实测"),
                      limitations=by_wave(lambda v: v.checks["limitations"]))
    lines = ["# 项目分批重构开发与实施验证报告"]
    charts = diagrams(ctx, last)
    def section(n):
        lines.extend(["", f"## {n}. " + TITLES[n-1], ""])
    def grid(head, rows):
        table(lines, head.split(), rows)
    def details(rows):
        grid("对象 代码位置 实现 验收标准 用例", ((k, r["anchor"], r["implementation"], r["acceptance"], r["case"])
                                              for k, r in rows))
    def caps(*names):
        grid("能力 适用 依据 验证 位置 用例", ((k, "是" if r["applicable"] else "否", r["basis"], r["verification"],
             r["anchor"], r["case"]) for k in names for r in [model["capabilities"][k]]))
    section(1)
    lines.append(f"候选 {cell(record['version'])}，验证模式为 {cell(mode)}。共 {len(batches)} 批，"
                 f"累计执行 {counts['executions']} 项用例和 {counts['trials']} 次属性试验。")
    grid("批次 复核边界", ((v.wave["id"], v.checks["limitations"]) for v in batches))
    section(2)
    grid("输入门 封存标识", sorted(ctx.batch_inputs["seals"].items()))
    lines.append("\n试点源码基线为 " + cell(ctx.pilot_inputs["source"]))
    section(3)
    grid("范围 数量", counts.items())
    section(4)
    grid("批次 前置 责任人 目标 验收要求 运行编号", ((w["id"], "、".join(w["depends"]) or "试点", w["owner"],
          w["goal"], w["acceptance"], v.record["run_id"]) for v in batches for w in [v.wave]))
    lines.extend(charts[2])
    section(5)
    grid("批次 任务 模块 开发内容 计划验收 回退", ((r["wave"], t, r["module"], r["work"], r["expected"], r["rollback"])
                                     for t, r in sorted(ctx.design["tasks"].items())))
    details(sorted(model["tasks"].items()))
    section(6)
    lines.extend(charts[3])
    grid("路径 任务 符号", ((p, "、".join(last.scope["files"][p]), r["symbol"]) for p, r in sorted(model["files"].items())))
    section(7)
    lines.extend(charts[0])
    lines.extend(charts[1])
    section(8)
    grid("批次 试点复用", ((v.wave["id"], v.record["reuse"]) for v in batches))
    caps("configuration", "startup", "shutdown", "isolation")
    section(9)
    details(sorted(model["modules"].items()))
    grid("模块 复用方式 限制", ((k, r["reuse"], r["limits"]) for k, r in sorted(model["modules"].items())))
    section(10)
    details((op, row["detail"]) for op, row in sorted(impl.items()))
    lines.extend(charts[4])
    section(11)
    details((op + " / " + f, r) for op, row in sorted(impl.items()) for f, r in sorted(row["fields"].items()))
    grid("操作 字段 方向 位置 约束", ((op, f, row["direction"], encode(row["at"]), encode(row["constraints"]))
          for op, t in sorted(targets.items()) for f, row in sorted(t["fields"].items())))
    if not counts["fields"]:
        lines.append("\n冻结契约无结构化字段。各方向缺省依据见契约核验清单。")
    section(12)
    grid("原模块 迁移任务", ((k, "、".join(r["tasks"])) for k, r in sorted(ctx.design["migration"].items())))
    details((op + " / " + s, r) for op, row in sorted(impl.items()) for s, r in sorted(row["scenarios"].items()))
    lines.extend(charts[5])
    section(13)
    caps("storage", "validation")
    grid("操作 来源 去向 数据 位置 用例", ((op, r["origin"], r["target"], r["value"], r["anchor"], r["case"])
         for op, rows in sorted(last.record["flows"].items()) for r in rows))
    section(14)
    caps("transaction")
    grid("操作 事务 幂等", ((op, t["transaction"], t["idempotency"]) for op, t in sorted(targets.items())))
    section(15)
    caps("identity")
    grid("操作 认证 权限 位置 验证 用例", ((op, targets[op]["authentication"], r["rule"], r["anchor"],
         r["verification"], r["case"]) for op, r in sorted(last.record["permissions"].items())))
    section(16)
    caps("timeout", "budget")
    grid("操作 顺序 重试 依赖", ((op, t["ordering"], t["retry"], encode(t["dependencies"])) for op, t in sorted(targets.items())))
    section(17)
    caps("errors", "diagnostics")
    section(18)
    details(sorted(model["files"].items()))
    grid("批次 变更 文件", ((v.wave["id"], r["action"], p) for v in batches for p, r in v.changes.items()))
    section(19)
    grid("批次 任务 用例 环节 运行 实测", ((v.wave["id"], t, r["case"], item["stage"], item["run_id"], encode(item["observed"]))
          for v in batches for t, r in sorted(v.history.items()) for item in r["trials"]))
    section(20)
    grid("批次 运行 通过用例 属性试验", ((v.wave["id"], v.record["run_id"], len(v.run["cases"]),
         sum(map(len, v.run["properties"].values()))) for v in batches))
    grid("终验命令 执行 失败 忽略 记录", ((k, r["executed"], r["failed"], r["ignored"], r["log"])
         for k, r in sorted(record["commands"].items())))
    section(21)
    grid("操作 场景 验收用例 状态变化 结果 副作用", ((op, s, impl[op]["scenarios"][s]["case"],
         r["before"]+" → "+r["after"], r["outcome"], encode(r["effects"])) for op, t in sorted(targets.items())
         for s, r in sorted(t["scenarios"].items())))
    section(22)
    start = len(lines)
    lines.extend(charts[6])
    grid("批次 影响模块 应回归操作 待交付操作 历史批次用例对", ((v.wave["id"], "、".join(v.impact["consumers"]),
         "、".join(v.impact["operations"]), "、".join(v.impact["future"]), v.coverage[DIMENSIONS[15]]["verified"]) for v in batches))
    regression = md(["# 累计回归", *lines[start:]])
    section(23)
    defects = by_wave(lambda v: v.record["defects"])
    if any(defects.values()):
        grid("批次 缺陷 根因 修复 复测", ((n, k, r["cause"], r["fix"], r["case"]) for n, d in defects.items() for k, r in sorted(d.items())))
    else:
        lines.append("本轮未登记额外缺陷。开发前的断言失败见第 19 章，历次验收失败保留在门禁原始记录。")
    section(24)
    start = len(lines)
    grid("批次 复核人 结论", ((v.wave["id"], v.record["observer"], v.record["review"]) for v in batches))
    grid("批次 方法 任务 位置 用例 发现", ((v.wave["id"], r["skill"] + " / " + k, r["task"], r["anchor"], r["case"], r["finding"])
         for v in batches for k, r in sorted(v.model["methods"].items())))
    review = md(["# 代码审查", *lines[start:]])
    section(25)
    start = len(lines)
    grid("模块 核验依赖 设计偏差", ((k, "、".join(r["depends"]) or "独立模块", "无未解决偏差")
                                  for k, r in sorted(model["modules"].items())))
    grid("批次 质量复核 适用边界", ((v.wave["id"], v.record["review"], v.checks["limitations"]) for v in batches))
    quality = md(["# 工程质量", *lines[start:]])
    section(26)
    grid("批次 制品 动作 原始记录", ((v.wave["id"], v.composition["artifact"][:16], k, path)
          for v in batches for k, path in sorted(v.checks["actions"].items())))
    section(27)
    start = len(lines)
    grid("批次 触发条件 恢复点 步骤 初始 变更 恢复", ((v.wave["id"], r["trigger"], r["point"], " → ".join(r["steps"]),
         encode(r["before"]), encode(r["changed"]), encode(r["restored"])) for v in batches for r in [v.checks["rollback"]]))
    rollback = md(["# 回退与恢复", *lines[start:]])
    section(28)
    lines.extend(charts[7])
    grid("用例 来源 任务 接口 字段或场景 文件 执行批次", ((k, "、".join(r["links"]["origins"]), "、".join(r["links"]["tasks"]),
         r["binding"]["operation"], r["binding"]["slot"] or r["binding"]["scenario"], "、".join(r["links"]["files"]),
         "、".join(r["links"]["executions"])) for k, r in sorted(links["cases"].items())))
    section(29)
    lines.extend(scoreboard(coverage_final)[1:])
    lines.append("\n全部冻结任务均已对账，无遗漏项。")
    section(30)
    lines.append(acceptance["result"] + "。以 G09 collect 独立签收为准，本报告不授予上线权限。")
    values = (md(lines), ctx.batch_scope, ctx.batch_inputs, dict(waves=ctx.design["waves"]), progress,
              {t: dict(plan=ctx.design["tasks"][t], actual=r) for t, r in model["tasks"].items()},
              model["modules"], {op: r["detail"] for op, r in impl.items()},
              {op: r["fields"] for op, r in impl.items()}, {op: r["scenarios"] for op, r in impl.items()},
              model["files"], by_wave(lambda v: dict(origin=v.origin, changes=v.changes)),
              dict(modules=last.checks["dependencies"], calls=last.record["calls"], flows=last.record["flows"]),
              by_wave(lambda v: v.impact), by_wave(lambda v: dict(dependencies=v.checks["dependencies"],
              deviations=v.record["deviations"], findings=v.checks["findings"])), review, quality,
              by_wave(lambda v: v.history), by_wave(lambda v: v.run), regression, defects,
              dict(targets=targets, implementations=impl, permissions=last.record["permissions"]), by_wave(lambda v: v.composition),
              dict(runtime=ctx.implementation_runtime, commands=record["commands"], batches=by_wave(lambda v: v.checks)),
              rollback, links, coverage_final, md(scoreboard(coverage_final)), dict(tasks=[], batches=[]), acceptance)
    return dict(zip(FILES, values, strict=True))


def readme(ctx):
    lines = ["# 分批重构复验", "", "先读 [开发与实施验证报告](evidence/implementation/implementation-report.md)。",
             "审核命令、源码和适配器，仅在获授权的隔离环境执行。使用 Python 3.10+ 和目标工具链。"
             "每次采用全新目录、运行编号和输出路径。失败时也要停止服务并核对恢复状态。"
             "各批均含完整源码和构建实物，最后一批是最终候选。", ""]
    for i, v in enumerate(ctx.batches, 1):
        lines.extend(["## " + cell(v.wave["id"]), ""])
        for action in ("unpack", "build", "reject-config", "start", "check", "test", "stop", "rollback"):
            lines.append(f"    python -B {m.prefix(v.wave['id'])}{m.RUNNER} {action} --project clean-{i}" +
                         ("" if action == "unpack" else f" --run-id replay-{i} --output replay-{i}-{action}.json"))
        lines.append("")
    return md(lines)

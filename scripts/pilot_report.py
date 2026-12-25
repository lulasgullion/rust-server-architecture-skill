"""Portable pilot evidence, plain Markdown and eight Mermaid views built from the same model."""
from gate_checks import digest, encode, read
from project_analysis import cell, label, table
import pilot_model as m

FILES = ("pilot-report.md", "pilot-scope.json", "pilot-selection.json", "engineering-baseline.json",
         "implementation-manifest.json", "module-implementation.json", "api-implementation.json",
         "field-implementation.json", "infrastructure-checks.json", "architecture-conformance.json",
         "code-quality-report.md", "build-manifest.json", "runtime-manifest.json", "test-execution.json",
         "test-coverage.md", "contract-verification.json", "pilot-trace.json", "rollback-report.md",
         "reuse-guide.md", "pilot-acceptance.json")
VIEWS = ("实际工程架构图", "实际模块依赖图", "工程目录与代码结构图", "试点操作调用链图", "试点数据流图",
         "接口执行时序图", "构建、部署与运行拓扑图", "回退与恢复流程图")
TITLES = ("项目重构实施概述", "前四阶段输入与基线", "试点范围及选择依据", "技术选型与可行性验证",
          "目标工程初始化", "实际工程目录与模块结构", "目标架构落地情况", "公共基础设施建设",
          "配置与环境管理", "数据访问与持久化实现", "身份认证与权限控制", "日志、异常与可观测性",
          "试点模块详细实现", "接口与字段实现情况", "行为契约实现情况", "测试驱动开发记录",
          "自动化测试执行结果", "API 契约与行为一致性验证", "数据一致性及副作用验证", "工程质量与架构一致性检查",
          "构建、启动与停止验证", "故障注入及回退恢复验证", "前四阶段完整追溯矩阵", "可复用工程模式与后续开发规范",
          "风险、遗留问题与试点验收结论")


def charts(ctx, runtime):
    pilot, model = ctx.pilot, ctx.pilot_model
    graphs = [["flowchart LR"] for _ in VIEWS]
    ids = [{} for _ in VIEWS]

    def node(i, text):
        if text not in ids[i]:
            key = "N" + str(len(ids[i]))
            ids[i][text] = key
            graphs[i].append(f'    {key}["{label(text)}"]')
        return ids[i][text]

    def edge(i, a, b, verb):
        graphs[i].append(f'    {node(i,a)} -->|"{label(verb)}"| {node(i,b)}')

    for name, row in sorted(model["modules"].items()):
        unit = ctx.design["modules"][name]["unit"]
        edge(0, "部署单元 " + unit, "模块 " + name, "装配")
        node(1, name)
        for dep in row["depends"]:
            edge(1, name, dep if dep in model["modules"] else dep + "（范围外）", "依赖")
    for path, tasks in sorted(ctx.pilot_scope["files"].items()):
        for task in tasks:
            edge(2, ctx.design["tasks"][task]["module"], path, task)
    for op in pilot["operations"]:
        target = ctx.contract_model["operations"][op]["target"]
        route = ctx.build["registry"].get(op)
        handler = route["handler"] if route else "拒绝路径"
        edge(0, op, handler, target["protocol"])
        edge(3, op, handler, target["entry"])
        for step in ctx.design["operations"][op]["steps"]:
            edge(3, handler, step["module"], step["action"])
            handler = step["module"]
        edge(4, op + " 输入", op, "校验")
        for name, scene in sorted(target["scenarios"].items()):
            edge(4, op, op + " / " + scene["after"], name + " / " + scene["outcome"])
            for effect in scene["effects"]:
                edge(4, op + " / " + scene["after"], effect, "副作用")
    graphs[5] = ["sequenceDiagram", "    participant A as 试点执行器", "    participant B as 实际入口",
                 "    participant C as 处理器", "    participant D as 独立观察者"]
    for key, call in sorted(runtime["calls"].items()):
        text = label(ctx.pilot["cases"][key]["operation"] + " / " + key)
        graphs[5] += ["    A->>B: " + text, "    B->>C: " + label(call.get("dispatch", "验证")),
                      "    C-->>A: " + label(str(call.get("code", "判定结果")))]
        if "readback" in call:
            graphs[5] += ["    D->>C: 读取终态及副作用", "    C-->>D: 完成读回"]
    edge(6, "源码 " + ctx.pilot_inputs["source"][:12], "构建制品", "干净构建")
    for pid, proc in sorted(runtime["processes"].items()):
        edge(6, "构建制品", proc["entrypoint"], proc["image"][:12])
        edge(6, proc["entrypoint"], "实例 " + pid, "加载")
    rollback = ctx.pilot_result["checks"]["rollback"]
    chain = [rollback["point"], rollback["trigger"], *rollback["steps"], "独立读回一致且无未清项"]
    for i, (a, b) in enumerate(zip(chain, chain[1:])):
        edge(7, f"{i+1} {a}", f"{i+2} {b}", "执行")
    return [["", "### " + name, "", chr(96)*3 + "mermaid", *lines, chr(96)*3]
            for name, lines in zip(VIEWS, graphs)]


def outputs(ctx):
    pilot, model, result = ctx.pilot, ctx.pilot_model, ctx.pilot_result
    scope, inputs = ctx.pilot_scope, ctx.pilot_inputs
    plan, checks = ctx.plans["G08"], result["checks"]
    runtime, execution = result["runtime"], result["execution"]
    cases, ops = pilot["cases"], model["operations"]
    tasks = {k: ctx.design["tasks"][k] for k in pilot["tasks"]}
    baseline, rollback = scope["baseline"], checks["rollback"]
    specs = {k: ctx.contract_model["operations"][k]["target"] for k in ops}
    modules = model["modules"]
    facts = {}
    for name, b in cases.items():
        files = sorted(n for n, owners in scope["files"].items() if set(owners).intersection(b["tasks"]))
        facts[name] = dict(binding=b, files=files, test=digest(ctx.test_model["cases"][name]),
                           observed=digest(execution["cases"][name]), call=runtime["calls"].get(name))
    trace = dict(inputs=inputs, cases=facts, tasks=tasks, owners=scope["files"], methods=model["methods"],
                 upstream=read(ctx.root / "evidence/test-trace.json")["upstream"],
                 reverse={key: {n: sorted(k for k, r in facts.items() if n in r["binding"][key])
                                for n in sorted({n for b in cases.values() for n in b[key]})}
                          for key in ("origins", "modules", "tasks", "waves")})
    for k, row in ops.items():
        trace.setdefault("operations", {})[k] = {
            dim: {name: sorted(i for i, b in cases.items() if b["operation"] == k and b[attr] == name)
                  for name in row[dim]} for dim, attr in (("fields", "slot"), ("scenarios", "scenario"))}
    counts = dict(modules=len(modules), tasks=len(tasks), operations=len(ops), files=len(model["files"]),
                  fields=sum(len(v["fields"]) for v in ops.values()),
                  scenarios=sum(len(v["scenarios"]) for v in ops.values()), cases=len(cases),
                  properties=sum(len(v) for v in execution["properties"].values()), live=len(runtime["calls"]))
    acceptance = dict(version=plan["version"], run_id=runtime["run_id"], seals=inputs["seals"], counts=counts,
                      remaining=pilot["remaining"], evidence=result["witness"], limitations=checks["limitations"],
                      result="仅在已核验的试点边界内复用，正式收件以 G08 collect 为准", release=False)
    lines = ["# 项目工程建设与试点开发验证报告"]
    diagrams = charts(ctx, runtime)

    def chapter(n):
        lines.extend(["", f"## {n}. " + TITLES[n-1], ""])

    def grid(head, rows):
        table(lines, head.split(), rows)

    def details(mapping):
        grid("对象 源码 实现 验收标准 用例", ((k, v["anchor"], v["implementation"], v["acceptance"], v["case"])
                                            for k, v in sorted(mapping.items())))

    chapter(1)
    lines.extend([cell(ctx.project["scope"]) + " · " + cell(runtime["run_id"]), ""])
    grid("项目 试点数量", sorted(counts.items()))
    chapter(2)
    grid("节点 封存值", sorted(inputs["seals"].items()))
    grid("旧版 命令 结果 日志", [[baseline[k] for k in ("revision", "command", "result", "log")]])
    chapter(3)
    grid("操作 代表性 覆盖 风险 隔离 撤销", ((k, v["representative"], v["coverage"], v["risk"], v["isolation"],
                                      v["reversal"]) for k, v in scope["operations"].items()))
    chapter(4)
    grid("操作 技术假设 复用条件", ((k, v["assumption"], v["reuse"]) for k, v in scope["operations"].items()))
    lines.extend(diagrams[0])
    chapter(5)
    lines.append("按[启动配置](../pilot-launch.json)复现。先解包源码，再构建、检查配置、启动、运行测试、停止并验证恢复。")
    grid("动作 参数数组", ((k, encode(scope["commands"][k])) for k in m.ACTIONS))
    chapter(6)
    lines.extend(diagrams[2])
    details(model["files"])
    chapter(7)
    lines.extend(diagrams[1])
    grid("模块 允许并实测的依赖", ((k, encode(v)) for k, v in sorted(checks["dependencies"].items())))
    for n, keys in [(8, ("startup", "shutdown", "budget", "isolation")), (9, ("configuration", "timeout")),
                    (10, ("storage", "transaction")), (11, ("identity", "validation")), (12, ("diagnostics", "errors"))]:
        chapter(n)
        grid("能力 适用 依据 源码 用例 验证方法", ((key, "是" if r["applicable"] else "否", r["basis"], r["anchor"],
                                           r["case"], r["verification"]) for key in keys for r in [model["capabilities"][key]]))
    chapter(13)
    details(modules)
    details(model["tasks"])
    chapter(14)
    lines.extend(diagrams[3])
    for op, row in sorted(ops.items()):
        details({op + " · " + specs[op]["entry"]: row["detail"]})
        details({key + " " + f["direction"] + " " + " / ".join(f["at"]): row["fields"][key]
                 for key, f in specs[op]["fields"].items()})
    chapter(15)
    lines.extend(diagrams[4])
    for op, row in sorted(ops.items()):
        details({op + " / " + k: v for k, v in row["scenarios"].items()})
    chapter(16)
    grid("任务 用例 步骤 运行号 源码 观察值",
         ((t, r["case"], x["stage"], x["run_id"], x["source"], encode(x["observed"]))
          for t, r in sorted(result["history"].items()) for x in r["trials"]))
    chapter(17)
    grid("用例 类型 操作 场景 字段 结果", ((k, v["kind"], v["operation"], v["scenario"], v["slot"],
                                   execution["cases"][k]["reason"]) for k, v in sorted(cases.items())))
    chapter(18)
    lines.extend(diagrams[5])
    grid("操作 场景 终态 错误或应用码 预期副作用",
         ((op, name, s["after"], s["code"], encode(s["effects"]))
          for op, target in sorted(specs.items()) for name, s in sorted(target["scenarios"].items())))
    chapter(19)
    grid("运行用例 调用号 实例 读回或验证事件", ((k, v["id"], v["process"], v.get("readback", v.get("hit", {}).get(
         "trace_id", "按原始实测行核对"))) for k, v in sorted(runtime["calls"].items())))
    chapter(20)
    quality = ["# 工程质量复核", ""]
    table(quality, ["命令", "实际执行", "失败", "忽略", "原始日志"], ((k, v["executed"], v["failed"], v["ignored"],
           v["log"]) for k, v in sorted(read(ctx.root / "G08/final.json")["commands"].items())))
    table(quality, ["方法", "任务", "源码", "用例", "发现"], ((r["skill"] + " / " + k, r["task"], r["anchor"],
          r["case"], r["finding"]) for k, r in sorted(model["methods"].items())))
    lines.extend(quality[1:])
    chapter(21)
    lines.extend(diagrams[6])
    grid("组成 摘要", sorted(plan["composition"].items()))
    grid("运行检查 日志", sorted(checks["actions"].items()))
    chapter(22)
    lines.extend(diagrams[7])
    restore = ["# 回退复核", ""]
    table(restore, ["检查点", "实际记录"], ((k, encode(v)) for k, v in sorted(rollback.items())))
    lines.extend(restore[1:])
    chapter(23)
    lines.append("[完整追溯索引](pilot-trace.json)包含源模块、批次、任务、用例、契约及实测摘要。")
    grid("任务 原模块 目标模块 批次 文件 关联用例", ((t, ", ".join(k for k, v in sorted(ctx.design["migration"].items())
         if t in v["tasks"]), r["module"], r["wave"], r["file"], len(trace["reverse"]["tasks"][t]))
         for t, r in sorted(tasks.items())))
    chapter(24)
    reuse = ["# 后续开发复用指南", ""]
    table(reuse, ["模块", "可复用实现", "限制"], ((k, r["reuse"], r["limits"]) for k, r in sorted(modules.items())))
    lines.extend(reuse[1:])
    chapter(25)
    lines.extend([cell(checks["limitations"]), "", acceptance["result"] + "。"])
    coverage = ["# 试点测试覆盖", "", "试点套件执行与实际入口观测分列。未选部分保留在后续任务中。"]
    table(coverage, ["对象", "试点", "全集", "剩余"], ((k, counts[k], counts[k] + len(v), len(v))
          for k, v in sorted(pilot["remaining"].items())))
    coverage.append(f'\n已核验 {counts["cases"]} 个套件用例、{counts["properties"]} 次属性试验和 {counts["live"]} 条入口观测。')
    lines.extend(coverage[1:])
    lines += ["", " · ".join(f"[{f}]({f})" for f in FILES[1:])]
    md = lambda rows: "\n".join(rows) + "\n"
    values = [md(lines), dict(inputs=inputs, **pilot), scope["operations"], baseline,
              dict(files=model["files"], tasks=model["tasks"], owners=scope["files"], history=result["history"]),
              modules, {k: v["detail"] for k, v in ops.items()}, {k: v["fields"] for k, v in ops.items()},
              model["capabilities"], dict(dependencies=checks["dependencies"], modules=modules, findings=checks["findings"]),
              md(quality), dict(build=ctx.build, composition=plan["composition"], commands=plan["commands"]),
              dict(runtime=runtime, checks=checks["actions"]), execution, md(coverage),
              {k: dict(scenarios=v["scenarios"], results=trace["operations"][k], target=specs[k]) for k, v in ops.items()},
              trace, md(restore), md(reuse), acceptance]
    return dict(zip(FILES, values, strict=True))

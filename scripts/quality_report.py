"""Structured G13 deliverables, measured diagrams, coverage and handoff."""
from gate_checks import digest, encode, fields, require
from gate_contracts import same
from implementation_model import prefix
from project_analysis import label, table
import quality_model as m
import quality_runner as engine

FILES = """quality-acceptance-report.md quality-scope.json quality-plan.json quality-baseline.json quality-targets.json
quality-environment.json quality-deployment.json quality-tools.json quality-test-data.json quality-traffic-model.json
performance-baseline.json performance-comparison.json module-performance.json api-performance.json field-boundary-results.json
load-test-results.json stress-test-results.json capacity-assessment.json latency-distribution.json throughput-analysis.json
security-acceptance.json permission-matrix.json data-isolation-results.json concurrency-results.json idempotency-results.json
transaction-consistency.json data-reconciliation.json record-reconciliation.json field-consistency.json operation-ledger.json
endurance-results.json resource-series.json cpu-analysis.json memory-analysis.json connection-pool-analysis.json
resource-leak-analysis.json fault-injection-matrix.json fault-injection-results.json recovery-results.json recovery-reconciliation.json
quality-raw-samples.jsonl quality-windows.json quality-metric-recalculation.json quality-defects.json root-cause-analysis.md
quality-retest.json quality-regression.md quality-trace.json quality-coverage.json quality-acceptance.json""".split()
TITLES = """项目专项质量验收概述 前九阶段输入及验收基线 专项测试范围与目标 候选版本及制品信息 测试环境与部署架构
测试工具及辅助 Skill 使用记录 测试数据与流量模型 质量指标及验收标准 新旧系统性能基准 模块级性能测试 接口级性能测试
字段级专项测试 身份认证及权限专项测试 数据隔离与输入安全测试 并发竞争专项测试 幂等及重复提交测试 事务一致性测试
数据表、记录及字段对账 分档负载测试 峰值压力测试 容量评估 长时间耐久性测试 CPU与内存分析 数据库及连接池分析
缓存、中间件及队列分析 资源泄漏分析 故障注入专项测试 故障恢复与数据恢复验证 原始样本及时间窗口复算 性能瓶颈及优化建议
缺陷与根因分析 修复及同条件复测 累计回归验证 前九阶段双向追溯 专项验收覆盖率及风险清单 最终验收结论及后续阶段准入""".replace(" Skill ", "Skill").split()
VIEWS = """专项测试环境部署架构图 测试流量及负载模型图 新旧系统性能对比图 性能与容量变化图 资源使用与耐久性趋势图
并发操作与事务一致性时序图 故障注入及恢复流程图 前九阶段至专项验收双向追溯图""".split()
DIMENSIONS = """专项测试计划完整率 质量目标定义覆盖率 测试环境一致性 候选制品一致性 辅助Skill实际应用覆盖率
模块专项测试覆盖率 接口专项测试覆盖率 字段专项测试覆盖率 关键操作链专项覆盖率 新旧系统性能对比覆盖率
身份与权限场景覆盖率 数据隔离验证覆盖率 输入边界验证覆盖率 并发场景覆盖率 幂等场景覆盖率
事务一致性验证覆盖率 数据表及记录对账覆盖率 数据字段一致性覆盖率 负载档位执行覆盖率 性能指标达标率
吞吐量目标达标率 响应时间目标达标率 错误率及超时率达标率 容量目标验证覆盖率 耐久测试时长达标率
资源采样完整率 资源预算达标率 故障注入场景覆盖率 故障恢复验证覆盖率 原始样本及窗口复算一致率
缺陷根因及修复复测覆盖率 累计回归执行及通过率 前九阶段双向追溯覆盖率 未授权成功数量 非预期重复操作数量
未解释数据丢失及差异数量 未解决资源泄漏数量 缺失窗口及未完成测试数量 未解决阻断缺陷数量 未恢复资源及非预期副作用数量""".split()


def trace(ctx):
    upstream = ctx.quality_regression.consumer_trace
    rows, index = {}, {}
    scenarios = ctx.quality_scope["scenarios"]
    for key, step in ctx.consumer_jobs.items():
        source = upstream["jobs"][key]
        links = dict(source["links"])
        for attr, names in links.items():
            for name in names:
                require(key in upstream["reverse"][attr][name], "missing G12 reverse link")
        b = step["input"]["binding"]
        links.update(consumer_steps=[key], quality_scenarios=[k for k, v in scenarios.items()
                     if v["operation"] == step["operation"]], quality_fields=[encode([step["operation"], b["slot"]])]
                     if b["slot"] else [], quality_methods=[k for k, v in ctx.quality_model["methods"].items()
                     if v["job"] == key], windows=[str(i) for i, _ in enumerate(ctx.quality_scope["bands"])]
                     if step["operation"] in ctx.enabled else [])
        for group, ids in links.items():
            for name in ids:
                index.setdefault(group, {}).setdefault(name, []).append(key)
        rows[key] = dict(links=links, anchors=source["anchors"], correlation=source["correlation"],
                         evidence=ctx.quality_results["run_retest"][key], criterion=step["criterion"])
    return dict(inputs=ctx.quality_inputs, consumer=upstream, jobs=rows, reverse=index,
                methods=ctx.quality_model["methods"], regression=ctx.quality_results["run_regression"])


def evaluate(ctx):
    cfg, s, r = ctx.quality_config, ctx.quality_scope, ctx.quality_results
    trace, checks = ctx.quality_trace, {}
    replay = ctx.quality_regression
    def cover(need, found):
        label = DIMENSIONS[len(checks)]
        required, observed = set(need), set(found)
        require(observed == required, label + " " + str(sorted(required ^ observed)[:2]))
        checks[label] = dict(required=len(required), verified=len(observed), ids=sorted(observed),
                             percent=100 if required else None, missing=[])
    def zero(n):
        key = DIMENSIONS[len(checks)]
        require(n == 0, key)
        checks[key] = dict(actual=n, maximum=0)

    cover(m.LABELS, (k for k in m.LABELS if s[k].strip()))
    cover(cfg["limits"], r["verify_quality_targets"]["limits"])
    cover(cfg["environment"], (k for k, v in r["verify_environment"].items() if cfg["environment"][k] == v))
    cover(cfg["files"], (k for k, v in r["verify_candidate"]["files"].items() if cfg["files"][k] == v))
    cover(m.ACTIONS, trace["reverse"]["quality_methods"])
    ops = ctx.contract_scope["operations"]
    slots = {encode([op, k]) for op, x in ops.items() for k in x["target"]["fields"]}
    verified = r["run_retest"].keys() & replay.consumer_results["verify_terminal_states"]["rows"].keys()
    cover(ctx.design["modules"], r["run_module_performance"])
    cover(ops, r["run_api_performance"])
    cover(slots, r["run_field_boundaries"])
    cover(ctx.consumer_flows, (k for k, v in cfg["groups"]["journeys"].items() if set(v) <= verified))
    bands = r["recalculate_metrics"]["bands"]
    indices = set(range(len(s["bands"])))
    cover((encode([i, op]) for i in indices for op in ctx.enabled), (encode([i, row["operation"]])
          for i, w in enumerate(r["run_baseline"]["windows"]) for row in w["samples"]
          if i < len(r["compare_performance"]["changes"]) and row["status"] == "ok"))
    security = engine.experiments(cfg, "security")
    ledger = r["reconcile_data"]["rows"]
    cover(security, r["verify_permissions"])
    cover(security, (k for k in security if ledger[k]["before"] == ledger[k]["snapshot"]))
    boundary = {k for k, j in ctx.consumer_jobs.items() if j["input"]["binding"]["slot"]}
    cover(boundary, (k for group in r["run_field_boundaries"].values() for k in group["jobs"] if k in verified))
    for name in ("run_concurrency", "verify_idempotency", "verify_transactions"):
        cover(engine.experiments(cfg, engine.SCENARIOS[name]), r[name])
    def coordinates(rows, column):
        return {encode([job, t, k, col]) for job, values in rows.items() for t, table in values["snapshot"].items()
                for k, row in table.items() for col in (row["values"] if column else [None])}
    for column in (False, True):
        cover(coordinates(s["scenarios"], column), coordinates(ledger, column))
    cover(indices, range(len(bands)))
    cover(cfg["limits"], r["recalculate_metrics"]["measurements"])
    cover(indices, (i for i, row in enumerate(bands) if row["throughput"] >= s["bands"][i]["min_rps"]))
    cover(indices, (i for i, row in enumerate(bands) if row["p99_ms"] <= s["ceilings"]["p99_ms"]["target"]))
    cover(indices, (i for i, row in enumerate(bands) if all(row[k] <= s["ceilings"][k]["target"]
                                                             for k in ("error_pct", "timeout_pct"))))
    cover(indices, (i for i, v in enumerate(r["assess_capacity"]["margin"]) if v >= 0))
    cover(["endurance", "recovery"], (row["name"] for row in r["run_endurance_test"]))
    required = {encode([i, j]) for i, b in enumerate(s["bands"]) for j in range(0, b["seconds"]+1, s["interval"])}
    cover(required, (encode([i, point["offset"]]) for i, group in enumerate(r["collect_resources"]) for point in group))
    cover(engine.RESOURCES, (k for k in engine.RESOURCES if max(b[k] for b in bands) <= s["ceilings"][k]["target"]))
    for values in (r["inject_faults"], r["verify_recovery"]["rows"]):
        cover(engine.experiments(cfg, "fault"), values)
    cover((row["id"] for b in r["run_load_test"]["windows"] for row in b["samples"]),
          (digest([ctx.quality_run, "candidate", i, j]) for i, b in enumerate(s["bands"])
           for j in range(len(engine.schedule(cfg, b)))))
    defects = ctx.quality_model["defects"]
    cover(defects, (k for k, v in defects.items() if v["retest"] == r["run_retest"][v["job"]]))
    cover(m.REGRESSION, r["run_regression"])
    fields(trace["inputs"]["seals"], [f"G{i:02}" for i in range(3, 13)])
    cover((encode([g, n, k]) for k, row in trace["jobs"].items() for g, ids in row["links"].items() for n in ids),
          (encode([g, n, k]) for g, group in trace["reverse"].items() for n, ids in group.items() for k in ids))
    zero(sum(r["verify_permissions"][k]["results"] != ["denied"] for k in security))
    zero(sum(ledger[k]["commits"] > 1 for k in r["verify_idempotency"]))
    zero(sum(digest(v["snapshot"]) != digest(s["scenarios"][k]["snapshot"]) for k, v in ledger.items()))
    zero(sum(v > s["retained"][k] for k, v in r["analyze_resource_leaks"].items()))
    zero(len(set(engine.ACTIONS)-r.keys())+len(set(ctx.consumer_jobs)-verified))
    zero(sum(v["status"] != "closed" for v in defects.values()))
    zero(sum(len(r["cleanup"][k]) for k in ("remaining", "writes", "outbound"))+
         sum(len(v["unexpected"]) for v in ledger.values()))
    fields(checks, DIMENSIONS)
    return checks


def diagrams(ctx):
    s, r = ctx.quality_scope, ctx.quality_results
    stats = r["compare_performance"]
    bands = stats["candidate"]["bands"]
    axis = ', '.join('"' + str(i+1)+' '+b["name"]+'"' for i, b in enumerate(bands))
    def graph(title, unit, *series):
        return ["xychart-beta", f'    title "{title}"', f'    x-axis [{axis}]', f'    y-axis "{unit}"',
                *["    line ["+", ".join(str(round(v, 4)) for v in values)+"]" for values in series]]
    architecture = ["flowchart LR", '    P["隔离发压端"] --> L["原系统"]', '    P --> C["候选制品"]',
                    '    C --> R["独立读回"]', '    L --> M["资源与延迟采样"]', '    C --> M']
    for i, name in enumerate(sorted(ctx.integration_scope["dependencies"])):
        architecture.append(f'    C --> D{i}["{label(name)}"]')
    traffic = graph("各档请求数", "次", [b["samples"] for b in bands])
    latency = graph("P99 第一条为原系统，第二条为候选", "ms",
                    *[[b["p99_ms"] for b in stats[side]["bands"]] for side in ("legacy", "candidate")])
    capacity = graph("成功吞吐与目标下限", "次每秒", [b["throughput"] for b in bands],
                     [b["min_rps"] for b in s["bands"]])
    resources = graph("峰值内存", "字节", [b["memory_bytes"] for b in bands])
    timing = ["sequenceDiagram", "    participant A as 并发调用", "    participant B as 候选",
              "    participant C as 权威读者"]
    for k, row in r["run_concurrency"].items():
        timing += [f'    A->>B: {label(k)} 重叠 {row["overlap_us"]} 微秒',
                   f'    B-->>A: {len(row["results"])} 次返回',
                   f'    C->>B: 复核 {r["reconcile_data"]["rows"][k]["commits"]} 次提交']
    fault = ["flowchart LR"]
    for i, (k, v) in enumerate(r["inject_faults"].items()):
        fault.append(f'    F{i}["{label(k)}"] -->|"{label(v["injected"])}"| R{i}["恢复 {v["recovery_ms"]} ms"] --> T["独立对账"]')
    trace = ["flowchart LR", "    G03 <--> G04 <--> G05 <--> G06 <--> G07 <--> G08 <--> G09",
             "    G09 <--> G10 <--> G11 <--> G12 <--> G13",
             f'    G13 <--> S["{len(s["scenarios"])} 个专项场景"]',
             f'    G12 <--> J["{len(ctx.consumer_jobs)} 个操作步骤"] <--> S']
    return [architecture, traffic, latency, capacity, resources, timing, fault, trace]


def markdown(ctx, docs):
    r, s, model = ctx.quality_results, ctx.quality_scope, ctx.quality_model
    graphs = diagrams(ctx)
    lines = ["# 项目性能、安全性、稳定性与专项质量验收报告"]
    def chapter(i, text, graph=None):
        lines.extend(["", f"## {i}. {TITLES[i-1]}", "", text])
        if graph is not None:
            lines.extend(["", "### "+VIEWS[graph], "", "\x60\x60\x60mermaid", *graphs[graph], "\x60\x60\x60"])
    def rows(names, data):
        table(lines, names.split(), data)
    def pairs(values):
        rows("项目 记录", ((k, encode(v)) for k, v in values.items()))
    def scenarios(i, text, kind, graph=None):
        chapter(i, text, graph)
        rows("场景 操作 输入与预期 判据依据 实测 独立读回", (
            (k, v["operation"], encode(dict(input=v["input"], results=v["results"], commits=v["commits"],
             deadline_ms=v["deadline_ms"])), v["basis"], encode(docs["observations"][k]),
             encode(r["reconcile_data"]["rows"][k])) for k, v in s["scenarios"].items() if v["kind"] == kind))
    result = r["recalculate_metrics"]
    bands = result["bands"]
    chapter(1, f'运行 {ctx.quality_run}。候选负载 {result["measurements"]["samples"]} 次，'
            f'{len(ctx.consumer_jobs)} 个操作步骤，{len(s["scenarios"])} 个专项场景。'+model["limitations"])
    chapter(2, "按每次收件的封存摘要定位前九阶段输入。")
    pairs(ctx.quality_inputs["seals"])
    chapter(3, s["authorization"]+"。"+s["isolation"]+"。目标来源为"+s["target_source"])
    chapter(4, "执行前后重新读取工程文件和已构建制品，原系统使用授权的旧制品。")
    pairs(r["verify_candidate"])
    chapter(5, s["deployment"], 0)
    pairs(r["verify_environment"])
    chapter(6, "逐项关联已核验的方法、动作、候选源码和实测发现。完整原文摘要见工具清单。")
    rows("Skill 方法 动作 步骤 代码位置 实际发现", ((v["skill"], k, v["action"], v["job"], v["anchor"], v["finding"])
          for k, v in model["methods"].items()))
    chapter(7, s["data_scale"]+"。两端逐档使用同一组输入，按操作编号排序轮转。", 1)
    rows("档位 秒 重复轮数 并发 最低成功吞吐", ((b["name"], b["seconds"], b["repeats"], b["parallel"], b["min_rps"])
          for b in s["bands"]))
    chapter(8, "每窗独立判定。指标映射为 "+s["metric"]+"。停止条件为"+s["stop"])
    pairs(docs["targets"])
    chapter(9, "分位数按原始样本最近秩计算。表中时延单位为毫秒。", 2)
    rows("档位 旧P99 新P99 增量 允许最大增量", ((b["name"], old["p99_ms"], b["p99_ms"], change["delta_ms"],
        s["max_p99_delta_ms"]) for b, old, change in zip(bands, r["compare_performance"]["legacy"]["bands"],
                                                        r["compare_performance"]["changes"])))
    for i, category in enumerate(("modules", "apis", "fields"), 10):
        chapter(i, "下表按 G12 重跑步骤计时，毫秒精度。字段约束可能在本地执行。独立负载结果按启用操作另列。")
        rows("对象 操作步骤数 P99毫秒 验收标准", ((k, len(v["jobs"]), v["p99_ms"], encode(v["criteria"]))
             for k, v in docs[category].items()))
        if category == "apis":
            rows("操作 档位 吞吐 P99毫秒 错误率 超时率", ((k, i+1, v["throughput"], v["p99_ms"], v["error_pct"],
                 v["timeout_pct"]) for k, item in docs[category].items() for i, v in enumerate(item["load"])))
    scenarios(13, "核对批准身份下的拒绝结果及提交次数。", "security")
    chapter(14, "对照数据归属、独立快照和外发。每条链须按顺序完成全部步骤，逐项满足以下标准。")
    rows("操作链 步骤 接口 字段 规则与验收标准 实际结果 用时毫秒", ((flow, k, j["operation"],
        j["input"]["binding"]["slot"], encode([j["criterion"], j["input"]["binding"]["constraint"], j["expected"]]),
        encode(docs["calls"][k]["response"]), docs["calls"][k]["elapsed_ms"]) for flow, keys in ctx.consumer_flows.items()
        for k in keys for j in (ctx.consumer_jobs[k],)))
    scenarios(15, "核对请求实际重叠时间和最终提交结果。", "concurrency", 5)
    scenarios(16, "同一键重复执行并核对副作用。", "idempotency")
    scenarios(17, "逐项检查事务结果与独立读回。", "transaction")
    chapter(18, "按表、记录键、归属和列值复核。原始快照见附件。")
    rows("场景 表 记录键 归属 实测字段值", ((k, t, key, v["owner"], encode(v["values"]))
         for k, obs in r["reconcile_data"]["rows"].items() for t, values in obs["snapshot"].items()
         for key, v in values.items()))
    chapter(19, "冷启动、预热、负载、峰值、持续和恢复窗口分别核算。")
    rows("档位 样本 成功 失败 超时 P50 P95 P99 最大毫秒 吞吐", (tuple(b[k] for k in
         "name samples successes errors timeouts p50_ms p95_ms p99_ms max_ms throughput".split()) for b in bands))
    chapter(20, "峰值档实测结果如下。")
    pairs(r["run_stress_test"][0])
    chapter(21, "容量结论限定在本次实测负载内，未外推最大承载能力。", 3)
    pairs(r["assess_capacity"])
    chapter(22, f'持续测试 {s["bands"][-2]["seconds"]} 秒，随后降压观察 {s["bands"][-1]["seconds"]} 秒。')
    pairs({b["name"]: b for b in r["run_endurance_test"]})
    chapter(23, f'每 {s["interval"]} 秒采集一次。按窗口分别报告峰值。', 4)
    rows("档位 CPU百分比 内存字节 句柄 任务", ((b["name"], b["cpu_pct"], b["memory_bytes"], b["handles"], b["tasks"])
          for b in bands))
    chapter(24, "核验连接峰值和恢复后的连接数变化。")
    pairs(docs["connections"])
    chapter(25, "按实际依赖清单和队列采样判定。无相关中间件时，结论限于已观测的队列。")
    pairs(dict(dependencies=sorted(ctx.integration_scope["dependencies"]), queue=[b["queue"] for b in bands]))
    chapter(26, "比较末次和初始采样差值，核对允许留存量。短窗口无法排除长期泄漏。")
    rows("资源 净变化 允许上限", ((k, v, s["retained"][k]) for k, v in r["analyze_resource_leaks"].items()))
    scenarios(27, "按批准的故障类型在隔离环境执行。", "fault", 6)
    chapter(28, s["restoration"])
    pairs(r["verify_recovery"]["rows"])
    chapter(29, "原始样本逐条重算。全局分位数与逐窗最差值分别列示。")
    pairs(dict(overall=result["overall"], worst=result["measurements"]))
    slow = max(bands, key=lambda b:b["p99_ms"])
    chapter(30, f'尾延迟最高的是 {slow["name"]} 档，P99 为 {slow["p99_ms"]} ms。'
            '应先对照该窗口的资源曲线和调用明细，再决定优化范围。')
    chapter(31, docs["causes"])
    chapter(32, f'以相同输入和环境核对修复结果。本轮复验 {len(r["run_retest"])} 个步骤。')
    pairs({k: v["retest"] for k, v in model["defects"].items()})
    chapter(33, docs["regression"])
    chapter(34, "双向索引保留从本轮步骤至前九阶段的关联。完整明细见 quality-trace.json。", 7)
    rows("类别 对象数 关联数", ((k, len(v), sum(map(len, v.values()))) for k, v in ctx.quality_trace["reverse"].items()))
    chapter(35, model["limitations"])
    rows("检查维度 已验或问题数 应验或允许上限", ((k, v.get("verified", v.get("actual")),
          v.get("required", v.get("maximum")) if v.get("required") != 0 else "不适用") for k, v in ctx.quality_metrics.items()))
    chapter(36, "本轮满足已声明范围的技术判据。独立复核并完成 G13 收件后方可进入 G14，未授予上线权限。")
    lines.extend(["", "### 配套文件", "", *(f"- [{n}]({n})" for n in FILES[1:])])
    return "\n".join(lines)+"\n"

def outputs(ctx):
    cfg, s, r = ctx.quality_config, ctx.quality_scope, ctx.quality_results
    model, trace, metrics = ctx.quality_model, ctx.quality_trace, ctx.quality_metrics
    verdict = dict(status="passed", release_authorized=False, receipt=ctx.quality_receipt,
                   limitations=model["limitations"], coverage=metrics)
    nested = ctx.quality_regression
    runs = nested.consumer_results
    calls, reads = runs["run_journeys"], runs["verify_terminal_states"]["rows"]
    targets = dict(r["verify_quality_targets"], metric=s["metric"], per_api=s["per_api"],
                   retained=s["retained"], max_p99_delta_ms=s["max_p99_delta_ms"])
    observations = {k: v for name in engine.SCENARIOS for k, v in r[name].items()}
    modules = {k: dict(v, criteria=ctx.design["modules"][k]["acceptance"]) for k, v in r["run_module_performance"].items()}
    apis, slots = {}, {}
    for op, item in r["run_api_performance"].items():
        apis[op] = dict(item, criteria=dict(compatibility=ctx.design["operations"][op]["compatibility"],
                        bounds=s["per_api"].get(op)), load=[])
        if op in cfg["targets"]:
            for b, w in zip(s["bands"], r["run_load_test"]["windows"]):
                apis[op]["load"].append(engine.distribution([v for v in w["samples"] if v["operation"] == op], b["seconds"]))
        for field, rule in ctx.contract_scope["operations"][op]["target"]["fields"].items():
            slot = encode([op, field])
            slots[slot] = dict(r["run_field_boundaries"][slot], criteria=rule)
    stats = r["recalculate_metrics"]
    def series(k):
        return dict(unit=engine.UNITS[k], limit=s["ceilings"][k]["target"],
                    peaks=[b[k] for b in stats["bands"]], points=[[v[k] for v in g] for g in r["collect_resources"]])
    data = r["reconcile_data"]["rows"]
    records = {encode([k, t, n]): row for k, rec in data.items() for t, tab in rec["snapshot"].items()
               for n, row in tab.items()}
    columns = {encode([k, f]): value for k, row in records.items() for f, value in row["values"].items()}
    raw = "".join(encode(dict(row, band=i, side=side, run_id=ctx.quality_run))+"\n"
                  for side, action in (("legacy", "run_baseline"), ("candidate", "run_load_test"))
                  for i, w in enumerate(r[action]["windows"]) for row in w["samples"])
    causes = "\n".join(f'- {label(k)}。{label(v["cause"])}。{label(v["fix"])}。' for k, v in model["defects"].items())
    causes = causes or "本轮缺陷登记为空。历史失败按独立执行台账复核。"
    replay = nested.consumer_regression
    regression = (f'本轮验证 {len(r["run_regression"])} 项嵌套执行记录，{len(calls)} 个调用步骤，'
                  f'{len(replay["run_paired_tests"])} 项差分，{len(replay["run_regression"]["cases"])} 条累计用例，'
                  f'{len(replay["run_regression"]["properties"])} 组属性。')
    for batch in ctx.batches:
        regression += f'\n\n批次 {label(batch.wave["id"])} 复验 {len(batch.run["cases"])} 条用例。'
    docs = dict(causes=causes, regression=regression, targets=targets, modules=modules, apis=apis, fields=slots,
                observations=observations, calls=calls, connections=series("connections"))
    comparison = r["compare_performance"]
    return dict(zip(FILES, [
        markdown(ctx, docs), s, cfg, ctx.quality_inputs, targets, r["verify_environment"], r["verify_candidate"],
        model["methods"], dict(targets=cfg["targets"], snapshot=cfg["snapshot"]), dict(bands=s["bands"]),
        comparison["legacy"], comparison, modules, apis, slots, stats, dict(peak=r["run_stress_test"]),
        r["assess_capacity"], dict(overall=stats["overall"], bands=stats["bands"]),
        dict(rps=[b["throughput"] for b in stats["bands"]]),
        r["run_security_acceptance"], dict(scenarios=r["verify_permissions"], steps=runs["verify_permissions"]),
        {k: data[k] for k in r["verify_permissions"]}, r["run_concurrency"], r["verify_idempotency"],
        r["verify_transactions"], r["reconcile_data"], records, columns, dict(calls=calls, reads=reads,
            flows=ctx.consumer_flows, scenarios=observations), dict(windows=r["run_endurance_test"]),
        dict(interval=s["interval"], windows=r["collect_resources"]), series("cpu_pct"), series("memory_bytes"),
        series("connections"), r["analyze_resource_leaks"], engine.experiments(cfg, "fault"), r["inject_faults"],
        r["verify_recovery"], dict(cleanup=r["cleanup"], faults={k: data[k] for k in r["inject_faults"]}),
        raw, stats["detail"], stats, model["defects"], "# 根因分析\n\n"+causes+"\n", r["run_retest"],
        "# 累计回归\n\n"+regression+"\n", trace, metrics, verdict], strict=True))


def readme(ctx):
    base = prefix(ctx.batches[-1].wave["id"])
    return "\n".join(["# G13 专项质量验收", "", "先读 G12.md 及上游说明。审核所有程序和负载方案。",
        "仅在经授权且资源受控的隔离环境运行。每轮使用新的短目录及运行号。", "", "\x60\x60\x60sh",
        f"python -B {base}run_batch.py unpack --project candidate",
        f"python -B {base}run_batch.py build --project candidate --run-id build-1 --output build-1.json",
        "python -B scripts/quality/run_all.py --project candidate --authorize-isolated --run-id quality-1 --output quality-1",
        "\x60\x60\x60", "", "保留失败，核验全部清理回执，复跑数据需重新见证并独立审核。", ""])

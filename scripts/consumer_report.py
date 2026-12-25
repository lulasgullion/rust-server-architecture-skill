"""G12 derived links, mandatory coverage and the canonical consumer handoff."""
from collections import Counter
import consumer_runner as engine
from consumer_model import config
from gate_checks import digest, encode, fields, require
from gate_contracts import same
from implementation_model import prefix
from project_analysis import cell, label, table

FILES = """consumer-integration-report.md consumer-scope.json consumer-baseline.json consumer-plan.json
consumer-inventory.json consumer-versions.json consumer-compatibility.json consumer-source-manifest.json
consumer-artifact-manifest.json consumer-configuration.json consumer-environment.json consumer-runtime-modes.json
consumer-module-mapping.json consumer-api-mapping.json consumer-request-fields.json consumer-response-fields.json
consumer-identities.json consumer-permissions.json journey-inventory.json journey-steps.json journey-inputs.json
journey-expectations.json journey-results.json journey-intermediate-states.json journey-terminal-states.json
consumer-messages.json consumer-events.json consumer-callbacks.json consumer-async-tasks.json consumer-retries.json
consumer-snapshots.json consumer-reconciliation.json consumer-side-effects.json consumer-readbacks.json
consumer-faults.json consumer-recovery.json consumer-workarounds.json reachable-operations.json enabled-vs-tested.json
consumer-defects.json consumer-retest.json consumer-regression.md consumer-trace.json consumer-coverage.json
consumer-acceptance.json""".split()
TITLES = """项目联调与验收概述 前八阶段输入与验收基线 联调范围及验收标准 新系统候选版本及制品信息 真实调用方资产清单
调用方版本及兼容性矩阵 调用方源码及实际调用分析 调用方与服务端架构关系 调用方与模块映射关系 调用方与接口映射关系
调用方与请求字段映射关系 调用方与响应字段映射关系 身份、角色及权限验证 正式运行环境及配置一致性 调用方源码、制品及配置一致性验证
端到端操作链清单及生命周期 正常操作场景联调验证 异常与拒绝场景联调验证 同步操作流程验证 异步任务及最终一致性验证
消息、事件及回调流程验证 超时、重试及幂等性验证 并发及重复操作验证 数据库、存储及历史数据验证 数据变化与副作用逐项核对
操作终态及独立读回验证 调用方临时改造及绕行检测 正式启用与实际可达覆盖分析 缺陷清单及根因分析 缺陷修复与复测结果
自动化执行与累计回归验证 前八阶段完整双向追溯矩阵 联调覆盖率及剩余风险 最终验收结论与后续阶段准入""".split()
VIEWS = """调用方与服务端整体架构图 调用方、模块、接口及字段映射图 联调环境部署拓扑图 端到端操作流程图
调用方与服务端交互时序图 数据流与状态变化图 异步任务、消息与回调链路图 前八阶段至联调验收完整追溯图""".split()
DIMENSIONS = """真实调用方清单覆盖率 调用方版本覆盖率 调用方源码分析覆盖率 调用方制品一致性验证覆盖率 调用方配置一致性验证覆盖率
调用方与模块映射覆盖率 调用方与接口映射覆盖率 请求字段联调覆盖率 响应字段联调覆盖率 字段校验规则联调覆盖率 身份与角色覆盖率
权限场景覆盖率 关键操作链覆盖率 操作步骤执行覆盖率 正常操作场景通过率 异常与拒绝场景通过率 同步操作验证覆盖率 异步任务终态验证覆盖率
消息及事件验证覆盖率 回调确认验证覆盖率 超时与重试验证覆盖率 幂等及重复执行验证覆盖率 并发操作验证覆盖率 数据表及记录对账覆盖率
数据字段一致性验证覆盖率 副作用验证覆盖率 操作终态独立读回覆盖率 正式启用操作验收覆盖率 实际可达入口验收覆盖率
累计回归执行及通过率 前八阶段双向追溯覆盖率 未批准的调用方修改或绕行 未完成操作链及缺失终态读回 未解决阻断缺陷 非预期数据变化及副作用""".split()


def trace(ctx):
    upstream = ctx.comparison_trace
    index, rows = {}, {}
    reads = ctx.consumer_results["verify_terminal_states"]["rows"]
    for k, j in ctx.consumer_jobs.items():
        profile, op = j["profile"], j["operation"]
        client = ctx.consumer_scope["profiles"][profile]
        ref = "case/" + j["case"]
        source = upstream["jobs"][ref]
        links = dict(source["links"])
        for kind, names in links.items():
            for name in names:
                require(ref in upstream["reverse"][kind][name], "missing G11 reverse link")
        links.update(profiles=[profile], consumers=[client["consumer"]], versions=[encode([client["consumer"],
                     client["version"]])], journeys=[encode([profile, j["journey"]])], upstream=[ref],
                     calls=[encode([profile, op])], identities=[encode([client["role"], client["identity"]])])
        for kind in ("records", "record_columns"):
            links[kind] = []
        for t, records in reads[k]["snapshot"].items():
            for key, row in records.items():
                links["records"].append(encode([t, key]))
                links["record_columns"].extend(encode([t, key, c]) for c in row["values"])
        links["consumer_methods"] = [n for n, v in ctx.consumer_model["methods"].items() if v["job"] == k]
        for attr, names in links.items():
            for name in names:
                index.setdefault(attr, {}).setdefault(name, []).append(k)
        rows[k] = dict(links=links, anchors=source["anchors"], consumer=client["operations"][op],
                       correlation=reads[k]["correlation"], observed=digest(reads[k]))
    fields(index["consumer_methods"], ctx.consumer_model["methods"])
    return dict(inputs=ctx.consumer_inputs, comparison=upstream, jobs=rows, reverse=index,
                methods=ctx.consumer_model["methods"], regression=ctx.consumer_results["run_regression"])


def evaluate(ctx):
    results, jobs, flows = ctx.consumer_results, ctx.consumer_jobs, ctx.consumer_flows
    clients, oracles = ctx.consumer_scope["profiles"], ctx.consumer_oracles
    rows, reads = results["run_journeys"], results["verify_terminal_states"]["rows"]
    index = ctx.consumer_trace["reverse"]
    obligations = {}
    def cover(needed, found):
        label = DIMENSIONS[len(obligations)]
        required, observed = set(needed), set(found)
        require(required == observed, label + " " + str(sorted(required ^ observed)[:3]))
        obligations[label] = dict(required=len(required), verified=len(observed), ids=sorted(observed),
                                  missing=[], percent=100 if required else None)
    seen = rows.keys() & reads.keys() & results["verify_requests"].keys() & results["verify_responses"].keys()
    verified = {k for k in seen if reads[k]["state"] == "completed" and
                digest(rows[k]["response"]) == digest(reads[k]["response"]) == digest(jobs[k]["expected"])
                and digest(rows[k]["request"]) == digest(reads[k]["request"]) == digest(oracles[k]["request"])}
    def select(test, group=None):
        needed = {k for k, j in jobs.items() if test(k, j)}
        found = verified if not group else verified & results[group].keys()
        cover(needed, needed & found)
    def active(group):
        return {n for n, keys in index.get(group, {}).items() if verified.intersection(keys)}
    cover({p["consumer"] for p in clients.values()}, active("consumers"))
    cover({encode([p["consumer"], p["version"]]) for p in clients.values()}, active("versions"))
    cover(clients, (k for k, row in results["analyze_consumer_sources"].items()
                    if set(row["operations"]) == set(clients[k]["operations"])))
    launched = results["run_consumers"]["profiles"]
    for kind, name in (("artifact", "verify_consumer_artifacts"), ("config", "verify_consumer_config")):
        cover(clients, (k for k, h in results[name].items() if h == clients[k][kind] == launched[k][kind]))
    wanted = {(p, op) for p, client in clients.items() for op in client["operations"]}
    tests = ctx.test_model["cases"]
    modules = {encode([p, m]) for p, op in wanted for t in tests.values() if t["binding"]["operation"] == op
               for m in t["binding"]["modules"]}
    cover(modules, (encode([jobs[k]["profile"], name]) for name, keys in index["modules"].items()
                    for k in keys if k in verified))
    cover((encode([p, op]) for p, op in wanted), active("calls"))
    slots = {(p, op, n): f for p, op in wanted
             for n, f in ctx.contract_scope["operations"][op]["target"]["fields"].items()}
    actual = {(jobs[k]["profile"], jobs[k]["operation"], row["slot"], row["constraint"])
              for k in verified & results["verify_contracts"].keys()
              for row in [jobs[k]["input"]["binding"]] if row["slot"]}
    for direction in ("request", "response"):
        required = {key for key, spec in slots.items() if spec["direction"] == direction}
        cover(map(encode, required), (encode(key) for *parts, rule in actual for key in [tuple(parts)] if key in required))
    required = {encode([*key, rule]) for key, spec in slots.items() for rule in spec["constraints"]}
    cover(required, (encode(v) for v in actual if v[3] and encode(v) in required))
    cover((encode([p["role"], p["identity"]]) for p in clients.values()), active("identities"))
    cover(jobs, (k for k in verified if rows[k]["permission"] == reads[k]["permission"]
                 == results["verify_permissions"][k]["permission"]))
    cover(flows, (name for name, keys in flows.items() if set(keys) <= verified and
                  set(keys) == set(index["journeys"][name]) and [jobs[k]["ordinal"] for k in keys] == list(range(len(keys)))))
    cover(jobs, verified)
    for state in ("completed", "rejected"):
        select(lambda k, j: oracles[k]["events"][-1]["kind"] == state)
    select(lambda k, j: not oracles[k]["async"])
    select(lambda k, j: oracles[k]["async"], "verify_async_tasks")
    def event(k, kinds):
        return any(row["kind"] in kinds for row in oracles[k]["events"])
    for kinds, group in [(("message", "event"), "verify_messages"), (("callback", "ack"), "verify_callbacks"),
                         (("timeout", "retry"), "verify_retries"), (("idempotence",), "verify_retries"),
                         (("concurrency",), "verify_retries")]:
        select(lambda k, j: event(k, kinds), group)
    def record_keys(samples, columns):
        for sample, db in samples.items():
            for name, records in db.items():
                if not columns:
                    yield encode([sample, name])
                for key, row in records.items():
                    if not columns:
                        yield encode([sample, name, key, row["owner"]])
                    else:
                        for col, value in row["values"].items():
                            yield encode([sample, name, key, col, digest(value)])
    before = {"before": ctx.snapshot, "restored": ctx.snapshot}
    expected = dict(before, **{k: v["snapshot"] for k, v in oracles.items()})
    observed = dict(results["reconcile_data"], before=results["prepare_snapshot"], restored=results["cleanup"]["restored"])
    for columns in (False, True):
        cover(record_keys(expected, columns), record_keys(observed, columns))
    select(lambda k, j: True, "verify_side_effects")
    cover(jobs, verified & reads.keys())
    complete = {j["operation"] for k, j in jobs.items() if k in verified and j["operation"] in ctx.enabled}
    cover(ctx.enabled, complete)
    cover(ctx.enabled, results["run_consumers"]["reachable"])
    regress = ctx.consumer_regression
    passed = {k for k, result in regress["run_regression"]["cases"].items() if result == "accepted"}
    needed = {encode(["G11", k]) for k in ctx.comparison_jobs}
    needed.update(encode([b.wave["id"], k]) for b in ctx.batches for k in b.run["cases"])
    needed.update(encode([stage, k]) for stage in ("G06", "G07", "G10") for k in tests)
    found = {encode(["G11", k]) for k in regress["run_paired_tests"]}
    found.update(encode([b.wave["id"], k]) for b in ctx.batches for k in b.run["cases"] if k in passed)
    found.update(encode([stage, k]) for stage in ("G06", "G07", "G10") for k in passed)
    cover(needed, found)
    edges = {encode([kind, name, k]) for k, row in ctx.consumer_trace["jobs"].items()
             for kind, names in row["links"].items() for name in names}
    cover(edges, (encode([kind, name, k]) for kind, entries in index.items()
                  for name, keys in entries.items() for k in keys))
    workarounds = [k for k, r in rows.items() if r["workarounds"]] + results["run_consumers"]["proxies"]
    missing = jobs.keys() ^ verified
    defects = [k for k, d in ctx.consumer_model["defects"].items() if d["status"] != "closed"]
    effects = [k for k, r in reads.items() if r["forbidden_effects"] or
               digest(r["effects"]) != digest(oracles[k]["effects"]) or
               digest(r["snapshot"]) != digest(oracles[k]["snapshot"])]
    for label, bad in zip(DIMENSIONS[31:], (workarounds, missing, defects, effects), strict=True):
        require(not bad, label)
        obligations[label] = dict(maximum=0, actual=len(bad))
    fields(obligations, DIMENSIONS)
    return obligations


def diagrams(ctx):
    graphs = [["flowchart LR"] for _ in VIEWS]
    graphs[4] = ["sequenceDiagram", "    participant C as 调用端", "    participant S as 候选服务",
                 "    participant R as 独立读者"]
    ids = [{} for _ in VIEWS]
    def node(i, name):
        if name not in ids[i]:
            token = ids[i][name] = "N" + str(len(ids[i]))
            graphs[i].append(f'    {token}["{label(name)}"]')
        return ids[i][name]
    def edge(i, a, b, note):
        line = f'    {node(i, a)} -->|"{label(note)}"| {node(i, b)}'
        if line not in graphs[i]:
            graphs[i].append(line)
    clients = ctx.consumer_scope["profiles"]
    for key, p in clients.items():
        ident = key + " " + p["version"]
        edge(0, ident, "候选服务", p["role"])
        edge(2, p["environment"], ident, p["identity"])
        edge(2, ident, "候选服务", ctx.consumer_scope["mode"])
        for op in p["operations"]:
            for step in ctx.design["operations"][op]["steps"]:
                edge(0, "候选服务", step["module"], step["action"])
                edge(1, ident, step["module"], "调用")
                edge(1, step["module"], op, "路由")
            for slot, f in ctx.contract_scope["operations"][op]["target"]["fields"].items():
                path = " / ".join("每一项" if n == "*" else n for n in f["at"])
                edge(1, op, f["outcome"] + " " + path, f["direction"])
            graphs[4].extend([f'    C->>S: {label(key)} / {label(op)}', "    S-->>C: 实际响应",
                              "    R->>S: 同一关联键读回", "    S-->>R: 最终状态和副作用"])
            for flow in ctx.design["operations"][op]["data"]:
                edge(5, flow["origin"], flow["target"], flow["value"])
    for name, dep in ctx.integration_scope["dependencies"].items():
        edge(2, "候选服务", name, dep["kind"])
    edge(3, "独立配置", "发起操作", "载入制品")
    for key, job in ctx.consumer_jobs.items():
        events = ctx.consumer_results["run_journeys"][key]["events"]
        prev = "发起操作"
        for event in events:
            edge(3, prev, event["kind"], job["operation"])
            if ctx.consumer_oracles[key]["async"]:
                edge(6, prev, event["kind"], "按序确认")
            prev = event["kind"]
        edge(3, prev, "终态复核", "独立读回")
    if not ids[6]:
        edge(6, "冻结范围", "无异步样本", "不适用")
        edge(6, "无异步样本", "同步终态", "核对无额外投递")
    edge(5, "输入快照", "独立读回", "核对副作用")
    for name, meta in ctx.integration_scope["tables"].items():
        edge(5, "独立读回", name, "逐条核对")
        for col in meta["columns"]:
            edge(5, name, col, "逐列核对")
    for gate in sorted(ctx.consumer_inputs["seals"]):
        edge(7, gate, "G12 证据索引", "冻结输入")
    edge(7, "G12 证据索引", "35 项检查", "正反向复核")
    return ["### " + title + "\n\n\x60\x60\x60mermaid\n" + "\n".join(g) + "\n\x60\x60\x60"
            for title, g in zip(VIEWS, graphs, strict=True)]


def md(lines):
    return "\n".join(lines) + "\n"


def outputs(ctx):
    scope, jobs, flows = ctx.consumer_scope, ctx.consumer_jobs, ctx.consumer_flows
    results, trace, metrics = ctx.consumer_results, ctx.consumer_trace, ctx.consumer_metrics
    model, oracles = ctx.consumer_model, ctx.consumer_oracles
    clients, index = scope["profiles"], trace["reverse"]
    rows, reads = results["run_journeys"], results["verify_terminal_states"]["rows"]
    reg = ctx.consumer_regression
    ops = ctx.contract_scope["operations"]
    inventory = results["discover_consumers"]
    versions = {key: dict(consumer=p["consumer"], version=p["version"], steps=index["profiles"][key])
                for key, p in clients.items()}
    enabled = dict(planned=sorted(ctx.enabled), reachable=results["run_consumers"]["reachable"],
                   tested=index["operations"], disabled=sorted(op for op, v in ops.items() if v["target"]["disabled"]))
    compatibility = {k: dict(profile=p, operations={op: index["calls"][encode([k, op])] for op in p["operations"]},
                             mode=scope["mode"]) for k, p in clients.items()}
    modules = {k: dict(steps=v, acceptance=ctx.design["modules"][k]["acceptance"])
               for k, v in index["modules"].items()}
    calls = {op: dict(steps=index["operations"][op], entry=item["target"]["entry"],
                      acceptance=ctx.design["operations"][op]["compatibility"]) for op, item in ops.items()}
    bindings = {"request": {}, "response": {}}
    for profile, client in clients.items():
        for op in client["operations"]:
            for slot, f in ops[op]["target"]["fields"].items():
                steps = [k for k in index["calls"][encode([profile, op])] if jobs[k]["input"]["binding"]["slot"] == slot]
                bindings[f["direction"]][encode([profile, op, slot])] = dict(
                    profile=profile, operation=op, slot=slot, field=f, steps=steps,
                    criteria={k: jobs[k]["criterion"] for k in steps})
    steps = {k: dict({a: v for a, v in j.items() if a not in ("expected", "input")},
                     sequence=rows[k]["sequence"], previous=rows[k]["previous"], flow=rows[k]["flow"])
             for k, j in jobs.items()}
    inputs = {k: j["input"] for k, j in jobs.items()}
    expectations = {k: dict(o, response=jobs[k]["expected"], criterion=jobs[k]["criterion"]) for k, o in oracles.items()}
    events = {k: v["events"] for k, v in rows.items()}
    states = {k: dict(terminal=v["state"], result=events[k][-1], correlation=v["correlation"]) for k, v in reads.items()}
    snapshots = dict(before=results["prepare_snapshot"], after=results["reconcile_data"], restored=results["cleanup"]["restored"])
    records = []
    for k, sample in snapshots["after"].items():
        for t, dataset in sample.items():
            for key in sorted(dataset.keys() | snapshots["before"][t].keys()):
                before, after = snapshots["before"][t].get(key), dataset.get(key)
                records.append(dict(job=k, table=t, key=key, before=before, expected=oracles[k]["snapshot"][t].get(key),
                                    observed=after, restored=snapshots["restored"][t].get(key)))
    identity = {k: dict(role=v["role"], identity=v["identity"]) for k, v in clients.items()}
    faults = results["inject_faults"]
    recovery = {k: v["recovery"] for k, v in faults.items()}
    modes = dict(mode=scope["mode"], live=scope["mode"] == "consumer", history=scope["history"])
    verdict = dict(status="passed", receipt=ctx.consumer_receipt, coverage=metrics, mode=scope["mode"],
                   limitations=model["limitations"], release_authorized=False,
                   requires_live_before_G14=scope["mode"] != "consumer")
    lines = ["# 项目真实调用方联调与端到端操作验收报告", ""]
    graphs = diagrams(ctx)
    def chapter(n, note, graph=None):
        lines.extend(["", f"## {n}. {TITLES[n-1]}", "", note])
        if graph is not None:
            lines.extend(["", graphs[graph], ""])
    def mapping(data):
        if data:
            table(lines, ("标识", "内容"), [(k, encode(v)) for k, v in data.items()])
        else:
            lines.append("\n本次冻结范围无对应记录。")
    def show(keys):
        if not keys:
            lines.append("\n无对应样本，该项不适用。")
            return
        table(lines, ("步骤", "验收条件", "实发请求或输入", "实际结果", "事件序列", "耗时 ms"),
              [(k, jobs[k]["criterion"], encode(rows[k]["request"]), encode(rows[k]["response"]),
                encode(events[k]), rows[k]["elapsed_ms"]) for k in keys])
    chapter(1, f"本轮 {cell(ctx.consumer_run)} 覆盖 {len(clients)} 组调用配置、{len(flows)} 条操作链和 "
            f"{len(jobs)} 个步骤。模式为 {scope['mode']}。{cell(scope['limitations'])}")
    chapter(2, "由来源、设计、契约、测试、试点、批次、依赖与差分记录逐项追溯。")
    mapping(ctx.consumer_inputs["seals"])
    chapter(3, "强制完成冻结用例及额外操作链。按同一关联键复核请求、响应、状态、事件和副作用。"
            + cell(scope["authorization"]))
    chapter(4, "使用 G09 末批候选，按 G11 版本核验。")
    mapping(dict(version=ctx.consumer_inputs["version"], **ctx.batches[-1].composition))
    chapter(5, "调用方与实载制品逐一绑定。")
    mapping(inventory)
    chapter(6, "按调用方、版本、身份及入口逐组合验收。")
    table(lines, ("配置", "调用方", "版本", "角色", "入口", "通过步骤"),
          [(k, p["consumer"], p["version"], p["role"], op, len(index["calls"][encode([k, op])]))
           for k, p in clients.items() for op in p["operations"]])
    chapter(7, "按冻结行号及标记复核调用点。")
    mapping(results["analyze_consumer_sources"])
    chapter(8, "每个入口从调用程序追到实现模块。", 0)
    chapter(9, "按模块核对承担的调用及验收条件。", 1)
    mapping(modules)
    chapter(10, "启用操作有实际调用，停用操作须保持拒绝。")
    mapping(calls)
    for n, side in ((11, "request"), (12, "response")):
        chapter(n, "逐字段核验类型、约束、边界和使用该字段的步骤。具体判据见字段映射附件。")
        if bindings[side]:
            table(lines, ("配置", "操作", "字段", "路径", "约束", "覆盖步骤"),
                  [(v["profile"], v["operation"], v["slot"], encode(v["field"]["at"]),
                    encode(v["field"]["constraints"]), ", ".join(v["steps"])) for v in bindings[side].values()])
        else:
            lines.append("\n契约中没有该方向的字段。")
    chapter(13, "各调用身份独立执行，拒绝操作需保留结果。")
    mapping(identity)
    mapping(dict(Counter(v["permission"] for v in results["verify_permissions"].values())))
    chapter(14, cell(scope["isolation"]), 2)
    mapping(results["verify_environment"])
    chapter(15, "核对载入与清理后的制品、配置摘要及代理修改。")
    mapping(results["cleanup"]["artifacts"])
    mapping(results["cleanup"]["configurations"])
    chapter(16, "每一步均需在观察窗口内完成并可独立读回。", 3)
    table(lines, ("调用方", "链路", "序号", "步骤", "用例", "操作", "窗口 ms", "通过条件"),
          [(jobs[k]["profile"], jobs[k]["journey"], jobs[k]["ordinal"]+1, k, jobs[k]["case"],
            jobs[k]["operation"], oracles[k]["window_ms"], jobs[k]["criterion"]) for keys in flows.values() for k in keys])
    for n in (17, 18):
        chapter(n, "逐步核对输入、结果与终态。")
        show(metrics[DIMENSIONS[n-3]]["ids"])
    chapter(19, "同步调用需要结果和独立确认。", 4)
    show(metrics[DIMENSIONS[16]]["ids"])
    chapter(20, "受理、提交、确认与最后读回分别核对。")
    show(results["verify_async_tasks"])
    chapter(21, "逐一核对关联编号、内容、顺序与回调确认。", 6)
    mapping(results["verify_messages"])
    mapping(results["verify_callbacks"])
    chapter(22, "按冻结时限检查超时恢复和重试次数。")
    mapping(results["verify_retries"])
    chapter(23, "比较重复或并发操作的提交次数及最终结果。")
    show(sorted(set(metrics[DIMENSIONS[21]]["ids"] + metrics[DIMENSIONS[22]]["ids"])))
    chapter(24, "逐键比较归属、记录增删及列值，按基线恢复。", 5)
    if records:
        table(lines, ("步骤", "表", "键", "初始", "预期", "实际", "恢复"),
              [(r["job"], r["table"], r["key"], *[encode(r[k]) for k in ("before", "expected", "observed", "restored")])
               for r in records])
    else:
        lines.append("\n范围内无持久化样本。")
    chapter(25, "写入和外发均须与逐步骤判据相符。")
    mapping(results["verify_side_effects"])
    chapter(26, "独立读者 " + cell(results["verify_terminal_states"]["reader"]) + " 按关联编号复核最终状态。")
    table(lines, ("步骤", "关联编号", "状态", "调用方结果"),
          [(k, v["correlation"], v["terminal"], encode(v["result"])) for k, v in states.items()])
    chapter(27, "调用时、独立读回及清理时复核制品与配置。未批准修改及绕行记录为零。")
    chapter(28, "核对计划启用、实际可达、测试覆盖和禁用操作。")
    mapping(enabled)
    chapter(29, "开放的阻断缺陷为零。")
    mapping(model["defects"])
    chapter(30, cell(scope["restoration"]))
    mapping(recovery)
    regression = ["# 累计回归", "", f"同场重跑 {len(reg['run_regression']['cases'])} 条累计用例、"
                  f"{len(reg['run_regression']['properties'])} 组属性样本、{len(ctx.integration_cases)} 个探针和 "
                  f"{len(reg['run_paired_tests'])} 项差分。"]
    table(regression, ("批次", "冻结用例", "已复测"),
          [(b.wave["id"], len(b.run["cases"]), len(b.run["cases"])) for b in ctx.batches])
    chapter(31, regression[2])
    lines.extend(regression[3:])
    chapter(32, "按方法、调用点、服务源码与用例双向检索。完整索引见 consumer-trace.json。", 7)
    table(lines, ("方法", "步骤", "调用行", "服务源码", "发现"), [(r["skill"]+" / "+name, r["job"],
          r["consumer_line"], r["anchor"], r["finding"]) for name, r in model["methods"].items()])
    chapter(33, cell(model["limitations"]))
    table(lines, ("检查项", "要求", "实测", "覆盖率"),
          [(k, v.get("required", 0), v.get("verified", 0), "100%" if v.get("percent") else
            ("不适用" if "percent" in v else "零容忍")) for k, v in metrics.items()])
    chapter(34, "本轮满足 35 项检查。独立复核并完成 G12 收件后可进入 G13。等效回放不能用于 G14 放行。")
    lines.extend(["", "### 配套材料", "", *[f"- [{f}]({f})" for f in FILES[1:]]])
    return dict(zip(FILES, [md(lines), scope, ctx.consumer_inputs, config(ctx), inventory, versions, compatibility,
        results["analyze_consumer_sources"], results["verify_consumer_artifacts"], results["verify_consumer_config"],
        results["verify_environment"], modes, modules, calls, bindings["request"], bindings["response"], identity,
        results["verify_permissions"], flows, steps, inputs, expectations, rows,
        {k: v[:-1] for k, v in events.items()}, states, results["verify_messages"], events, results["verify_callbacks"],
        results["verify_async_tasks"], results["verify_retries"], snapshots, dict(records=records),
        results["verify_side_effects"], results["verify_terminal_states"], faults, recovery,
        results["detect_workarounds"], dict(operations=enabled["reachable"]), enabled, model["defects"],
        {k: v["retest"] for k, v in model["defects"].items()}, md(regression), trace, metrics, verdict], strict=True))


def readme(ctx):
    base = prefix(ctx.batches[-1].wave["id"])
    return md(["# G12 真实调用方联调与端到端操作验收", "",
               "先读 G11.md，审查程序、适配器与授权范围。只在受控隔离环境使用，Windows 请解压至短路径。",
               "使用新工程目录、输出目录和运行号。", "", "\x60\x60\x60sh",
               f"python -B {base}run_batch.py unpack --project ./candidate",
               f"python -B {base}run_batch.py build --project ./candidate --run-id build-1 --output build-1.json",
               "python -B scripts/consumer/run_all.py --project ./candidate --authorize-isolated --run-id live-1 --output live-1",
               "\x60\x60\x60", "", "核对两层恢复和清理日志。失败时保留现场并按预案处置，复跑需要新的独立见证。"])

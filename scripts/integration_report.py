"""Derive G10 metrics, links, diagrams and human-readable results from verified inputs."""
from collections import Counter
from gate_checks import digest, encode, fields, read, require, safe_path
from gate_contracts import same
from project_analysis import table, label, cell
import integration_model as m


FILES = """integration-report.md integration-scope.json integration-baseline.json dependency-inventory.json
dependency-version-map.json dependency-mode-matrix.json environment-manifest.json configuration-verification.json
isolation-verification.json storage-inventory.json database-schema.json database-compatibility.json field-mapping.json
transaction-verification.json cache-verification.json message-verification.json object-storage-verification.json
external-service-verification.json snapshot-manifest.json historical-data-coverage.json migration-plan.json
migration-results.json data-reconciliation.json data-differences.json fault-injection-plan.json fault-timeline.json
recovery-verification.json rollback-verification.json test-execution.json regression-report.md defect-register.json
integration-trace.json integration-coverage.json integration-coverage.md integration-acceptance.json""".split()
DIMENSIONS = """真实依赖清单覆盖率 必需真实依赖验证覆盖率 依赖版本一致率 环境配置验证覆盖率 模块依赖验证覆盖率
接口依赖验证覆盖率 数据库表结构验证覆盖率 数据库字段验证覆盖率 数据约束验证覆盖率 新旧数据读写兼容覆盖率
事务一致性验证覆盖率 缓存验证覆盖率 消息系统验证覆盖率 文件与对象存储验证覆盖率 外部服务验证覆盖率
历史数据样本覆盖率 数据迁移验证覆盖率 数据对账覆盖率 故障场景验证覆盖率 回退与恢复验证覆盖率
必测用例执行及通过率 前六阶段双向追溯覆盖率 未解决数据差异 非预期写入及残留资源 未解决阻断缺陷""".split()
TITLES = """项目集成验证概述 前六阶段输入与验证基线 验证范围与验收标准 真实依赖完整清单 依赖版本及配置一致性
验证环境与部署拓扑 数据安全、授权与隔离 历史数据采集与脱敏 数据快照与样本覆盖 数据库结构及约束验证
数据库读写兼容性验证 事务与数据一致性验证 缓存集成验证 消息系统集成验证 文件与对象存储验证 外部服务及SDK集成验证
模块级依赖验证 接口级真实链路验证 字段级数据映射验证 新旧系统数据兼容性验证 历史数据迁移验证 数据对账及差异分析
幂等、并发及重复处理验证 故障注入及异常恢复验证 数据回退与环境恢复验证 自动化测试与累计回归 缺陷、根因、修复与复测
前六阶段完整双向追溯矩阵 集成验证覆盖率与剩余风险 最终验收结论与后续阶段准入""".split()
VIEWS = """真实依赖集成架构图 模块、接口与基础设施依赖关系图 验证环境及实际部署拓扑图 数据库实体关系及数据模型图
跨系统数据流与状态变化图 外部服务调用与消息交互时序图 历史数据迁移、对账与回退流程图 故障注入、异常处理与恢复流程图""".split()


def trace(ctx, regression):
    upstream = read(safe_path(ctx.root, "evidence/implementation/implementation-trace.json"))
    cases, reverse = upstream["cases"], upstream["reverse"]
    fields(cases, regression)
    pairs = {}
    for k, info in cases.items():
        for kind, values in info["links"].items():
            for value in values:
                pairs.setdefault(kind, {}).setdefault(value, []).append(k)
        info.update(integration=digest(regression[k]), probes=[])
    same(pairs, {kind: {v: sorted(ids) for v, ids in idx.items()} for kind, idx in reverse.items() if idx}, "G09 reverse links")
    checks, idx = {}, {}
    for key, probe in ctx.integration_cases.items():
        details = ctx.integration_model["checks"][key]
        case = details["case"]
        cases[case]["probes"].append(key)
        links = {n: probe[n] for n in ("dependency", "operation", "module", "table") if n in probe}
        if probe["check"] == "columns":
            links["column"] = encode([probe["table"], probe["subject"]])
        for kind, value in links.items():
            idx.setdefault(kind, {}).setdefault(value, []).append(key)
        checks[key] = dict(details, links=links, result=digest(ctx.integration_observed[key]))
    destinations = {}
    for op, slots in ctx.integration_scope["mapping"].items():
        for field, mapping in slots.items():
            subject = encode([op, field])
            bound = reverse["slot"][subject]
            require(bound and all(k in regression for k in bound), "untested mapped field")
            for name, columns in mapping["columns"].items():
                for col in columns:
                    target = encode([name, col])
                    require(idx["column"].get(target), "missing mapped column")
                    destinations.setdefault(target, {})[subject] = sorted(bound)
    return dict(baseline=ctx.integration_inputs, upstream=upstream, probes=checks, reverse=idx,
                column_fields=destinations,
                mapping=ctx.integration_scope["mapping"], methods=ctx.integration_model["methods"])


def reconcile(expected, actual):
    result = []
    for table in sorted(set(expected) | set(actual)):
        left, right = expected.get(table, {}), actual.get(table, {})
        for key in sorted(set(left) | set(right)):
            a, b = left.get(key), right.get(key)
            if a is None or b is None:
                result.append(dict(table=table, key=key, missing=a is not None, extra=b is not None))
                continue
            for attr in ("owner", "sample", "values"):
                if encode(a[attr]) == encode(b[attr]):
                    continue
                changes = [attr]
                if attr == "values":
                    changes = sorted(k for k in a[attr] if encode(a[attr][k]) != encode(b[attr][k]))
                result.append(dict(table=table, key=key, different=changes))
    return result


def evaluate(ctx):
    s, observed = ctx.integration_scope, ctx.integration_observed
    required = m.probes(s, ctx.snapshot)
    fields(observed, required)
    run = ctx.integration_logs["run_regression"]["results"]
    ctx.integration_trace = trace(ctx, run["cases"])
    drift, writes, states = {}, [], {}
    for k, r in ctx.integration_cases.items():
        check, value = r["check"], observed[k]
        if check in ("before", "after", "restored"):
            m.validate_rows(value, s["tables"], check != "after")
            states[check] = value
            drift[check] = reconcile(r["expected"], value)
        if check == "residue":
            writes = [x for items in value.values() for x in items]
        same(value, r["expected"], "integration " + r["action"] + " " + k)
    ctx.integration_diff, ctx.integration_states = drift, states
    scores = {}
    def compare(expected, found):
        name = DIMENSIONS[len(scores)]
        needed, verified = set(expected), set(found)
        require(needed == verified, name + " " + str(sorted(needed ^ verified)[:5]))
        scores[name] = dict(required=len(needed), verified=len(verified),
                            ids=[list(k) if type(k) is tuple else k for k in sorted(verified)],
                            missing=[], percent=100 if needed else None)
    def probes(actions=(), checks=()):
        def select(pool):
            return [k for k in pool if (not actions or required[k]["action"] in actions)
                    and (not checks or required[k]["check"] in checks)]
        compare(select(required), select(observed))
    deps = s["dependencies"]
    instances = {required[k]["dependency"]: v for k, v in observed.items() if required[k]["check"] == "instance"}
    compare(ctx.strategy["dependencies"], deps)
    compare(deps, (k for k, v in instances.items() if v["mode"] in m.MODES))
    compare(deps, (k for k, v in instances.items() if v["version"] == deps[k]["version"]))
    probes(("prepare_environment", "verify_environment"))
    probes(checks=("module",))
    probes(checks=("route",))
    probes(checks=("table",))
    probes(checks=("columns",))
    probes(checks=("constraints", "indexes", "relations"))
    probes(("verify_compatibility",))
    probes(checks=m.KINDS["database"][1])
    for kind in ("cache", "message", "storage", "external"):
        probes((m.KINDS[kind][0],))
    def rows(data):
        return [(t, key, item["sample"]) for t, records in data.items() for key, item in records.items()]
    compare(rows(ctx.snapshot), rows(states["before"]))
    probes(("verify_migration",))
    def columns(data):
        return [(t, key, col) for t, records in data.items() for key, r in records.items() for col in r["values"]]
    compare([(stage, *key) for stage, data in (("before", ctx.snapshot), ("after", s["after"]),
                                                ("restored", ctx.snapshot)) for key in columns(data)],
            [(stage, *key) for stage, data in states.items() for key in columns(data)])
    probes(("inject_faults",))
    probes(("verify_recovery", "rollback", "restore_snapshot", "cleanup"))
    compare(ctx.test_model["cases"], (k for k, r in run["cases"].items() if r["cleanup"] and r["reason"] == "accepted"))
    upstream = ctx.integration_trace["upstream"]
    def links():
        for k, item in upstream["cases"].items():
            for kind, values in item["links"].items():
                for value in values:
                    yield kind, value, k
    compare(links(), ((kind, v, k) for kind, idx in upstream["reverse"].items() for v, keys in idx.items() for k in keys))
    defects = [k for k, r in ctx.integration_model["defects"].items() if r["status"] != "closed"]
    for name, issues in zip(DIMENSIONS[22:], (sum(drift.values(), []), writes, defects)):
        require(not issues, name)
        scores[name] = dict(maximum=0, actual=len(issues))
    fields(scores, DIMENSIONS)
    return scores


def diagrams(ctx):
    s = ctx.integration_scope
    env = ctx.integration_inputs["environment"]
    graphs = [["flowchart LR"] for _ in VIEWS]
    graphs[5] = ["sequenceDiagram", "    participant C as 调用方", "    participant S as 候选服务"]
    ids = [{} for _ in VIEWS]
    def node(i, text):
        if text not in ids[i]:
            ident = "N" + str(len(ids[i]))
            ids[i][text] = ident
            graphs[i].append(f'    {ident}["{label(text)}"]')
        return ids[i][text]
    def edge(i, start, end, note):
        line = f'    {node(i, start)} -->|"{label(note)}"| {node(i, end)}'
        if line not in graphs[i]:
            graphs[i].append(line)
    edge(0, "冻结测试", "候选服务", "累计回归")
    edge(2, "隔离执行端", "候选服务", env)
    for module in ctx.design["modules"]:
        node(1, "模块 " + module)
    for i, (dep, spec) in enumerate(sorted(s["dependencies"].items())):
        edge(0, "候选服务", dep, spec["kind"])
        edge(2, "候选服务", spec["id"], spec["mode"] + " " + spec["version"])
        for module in spec["modules"]:
            edge(1, "模块 " + module, dep, "访问")
        graphs[5].append(f"    participant D{i} as " + label(dep))
    for op, routes in sorted(s["routes"].items()):
        graphs[5].append("    C->>S: " + label(op))
        for task in ctx.design["tasks"].values():
            if op in task["operations"]:
                edge(1, op, "模块 " + task["module"], "调用")
        for step in ctx.design["operations"][op]["data"]:
            edge(4, step["origin"], step["target"], step["value"])
        for dep in sorted(routes):
            i = sorted(s["dependencies"]).index(dep)
            exchange = ctx.contract_model["operations"][op]["target"]["dependencies"][dep]["exchange"]
            graphs[5].extend([f"    S->>D{i}: " + label(exchange), f"    D{i}-->>S: 独立回执与读回"])
            edge(4, op, dep, exchange)
        graphs[5].append("    S-->>C: 验证响应与终态")
    for name, spec in sorted(s["tables"].items()):
        edge(3, spec["dependency"], name, "表")
        for col, data in sorted(spec["columns"].items()):
            edge(3, name, name + "." + col, data["type"])
        for key, target in spec["relations"].items():
            edge(3, name, target, key)
        edge(6, "隔离快照", name, "装载")
        edge(6, name, "逐键对账", "升级与续跑" if spec["migration"] else "兼容读写")
        edge(4, spec["dependency"], name, "读写前后核对")
    if not s["tables"]:
        node(3, "范围内无数据库表")
        edge(6, "无历史表", "逐键对账", "检查空清单")
    edge(6, "逐键对账", "恢复快照", "回退后复读")
    for fault in m.FAULTS if s["dependencies"] else ("无注入目标",):
        edge(7, "隔离边界", fault, "核对")
        edge(7, fault, "权威读回", "核实终态")
    edge(7, "权威读回", "清理", "无重复提交及未决项")
    return graphs


def md(lines):
    return "\n".join(lines) + "\n"


def scoreboard(metrics):
    lines = ["# 集成验证覆盖率", "", "无适用对象时不计百分比。各项明细见 integration-coverage.json。"]
    table(lines, ["维度", "应有", "实测", "结论"], [
        (name, row["required"], row["verified"], "100%" if row["required"] else "不适用")
        if "percent" in row else (name, "上限 0", row["actual"], "通过")
        for name, row in metrics.items()])
    return lines


def outputs(ctx):
    s, logs, model = ctx.integration_scope, ctx.integration_logs, ctx.integration_model
    deps, tables = s["dependencies"], s["tables"]
    inputs, trace = ctx.integration_inputs, ctx.integration_trace
    last = ctx.batches[-1]
    run = logs["run_regression"]["results"]
    regression = run["cases"]
    prior = trace["upstream"]
    links = prior["reverse"]
    checks = {k: dict(r, **model["checks"][k], actual=ctx.integration_observed[k])
              for k, r in sorted(ctx.integration_cases.items())}
    def select(*actions, names=None):
        return {k: v for k, v in checks.items() if (not actions or v["action"] in actions)
                and (not names or v["check"] in names)}
    def plan(action):
        return {k: ctx.integration_cases[k] for k in select(action)}
    distribution = {t: dict(Counter(r["sample"] for r in rows.values())) for t, rows in ctx.snapshot.items()}
    states = ctx.integration_states
    differences = ctx.integration_diff
    schema = select("verify_database", names=("table", "columns", "indexes", "constraints", "relations"))
    transactions = select("verify_database", names=m.KINDS["database"][1])
    faults = select("inject_faults")
    compat = select("verify_compatibility")
    migration = select("verify_migration")
    recovery = select("verify_recovery")
    rollback = select("rollback", "restore_snapshot", "cleanup")
    versions = select(names=("instance",))
    config = select("verify_environment")
    modes = dict(required=s["routes"], supplemental=s["supplemental"], checks=select("verify_dependencies"))
    env = dict(environment=inputs["environment"], settings=s["settings"], run_id=ctx.integration_final["run_id"],
               actions={k: {n: v for n, v in log.items() if n != "results"} for k, log in logs.items()})
    isolation = dict(authorization=s["authorization"], isolation=s["isolation"], restoration=s["restoration"],
                     checks=select("prepare_environment", "cleanup"))
    snapshot = dict(sha256=s["snapshot_sha256"], redaction=s["redaction"], distribution=distribution)
    regression_lines = ["# 累计回归", "", "采用 G06 冻结断言、G07 审查后的测试资产和 G09 末批工程。"]
    counts = [(g, len(idx), len(regression.keys() & set(idx))) for g, idx in [
        ("G06 / G07", ctx.test_model["cases"]), ("G08", links["pilot"]),
        *((v.wave["id"], v.run["cases"]) for v in ctx.batches)]]
    table(regression_lines, ["来源", "历史用例", "本次通过"], counts)
    table(regression_lines, ["操作", "通过属性试验数"], [(k, len(rows)) for k, rows in run["properties"].items()])
    acceptance = dict(status="PASS", scope="G10 evidence", candidate=inputs["version"], run_id=env["run_id"], observer=ctx.integration_receipt["observer"],
                      coverage=ctx.integration_metrics, receipt=ctx.integration_receipt,
                      limitations=model["limitations"], next_gate="G11")
    scores = scoreboard(ctx.integration_metrics)
    graphs = diagrams(ctx)
    lines = ["# 项目真实依赖、存储与历史数据集成验证报告", "", cell(s["limitations"]), "",
             f'本次共核验 {len(deps)} 个依赖、{len(tables)} 张表和 {len(checks)} 个验证项。'
             f'累计回归 {len(regression)} 条用例，属性试验 {sum(map(len, run["properties"].values()))} 次。']
    def section(n):
        lines.extend(["", f"## {n}. " + TITLES[n-1], ""])
    def view(n):
        lines.extend(["", "### " + VIEWS[n], "", "\x60\x60\x60mermaid", *graphs[n], "\x60\x60\x60"])
    def grid(head, rows):
        rows = list(rows)
        if rows:
            table(lines, head.split(), rows)
        else:
            lines.extend(["", "本项没有适用对象，依据见冻结范围和依赖清单。"])
    def details(rows):
        grid("标识 对象 检查 验证方法 验收标准 预期 实测 用例 源码", (
            (k, r.get("table", r.get("dependency", "")) + " " + r["subject"], r["check"], r["verification"],
             r["criterion"], encode(r["expected"]), encode(r["actual"]), r["case"], r["anchor"])
            for k, r in rows.items()))
    section(1)
    lines.append("运行编号 " + cell(env["run_id"]) + "，独立观测者 " + cell(acceptance["observer"]) + "。")
    view(0)
    section(2)
    grid("门禁或批次 基线摘要", [*inputs["seals"].items(), *inputs["batches"].items(),
                           ("候选版本", inputs["version"]), ("源码", inputs["source"]), ("测试", inputs["tests"])])
    section(3)
    lines.append("适用项须全部通过。逐键差异、意外写入、残留资源和未闭合缺陷均须为零。")
    grid("辅助方法 观测项 用例 源码 结论", ((r["skill"] + " / " + k, r["probe"], r["case"], r["anchor"], r["finding"])
                                     for k, r in sorted(model["methods"].items())))
    section(4)
    grid("依赖 类型 实例 模式 使用模块", ((k, v["kind"], v["id"], v["mode"], ", ".join(v["modules"])) for k, v in deps.items()))
    view(1)
    section(5)
    details(versions)
    details(config)
    section(6)
    view(2)
    grid("动作 开始 结束", ((k, r["started"], r["ended"]) for k, r in env["actions"].items()))
    section(7)
    grid("项目 授权与措施", ((k, isolation[k]) for k in ("authorization", "isolation", "restoration")))
    details(isolation["checks"])
    section(8)
    lines.extend([cell(s["redaction"]), "", "快照摘要 " + s["snapshot_sha256"]])
    section(9)
    grid("表 样本分组 记录数", ((t, k, n) for t, rows in distribution.items() for k, n in rows.items()))
    section(10)
    view(3)
    details(schema)
    section(11)
    details(compat)
    for n, action in enumerate(("verify_database", "verify_cache", "verify_messages", "verify_storage",
                                "verify_external_services"), 12):
        section(n)
        details(transactions if n == 12 else select(action))
    view(5)
    section(17)
    grid("模块 验收标准 源码 通过用例数", ((k, r["acceptance"], r["anchor"], len(links["modules"][k]))
                                  for k, r in last.model["modules"].items()))
    details(select(names=("module",)))
    section(18)
    grid("接口 依赖路由 验收标准 通过用例数", ((op, encode(s["routes"][op]), r["detail"]["acceptance"], len(links["operations"][op]))
                                         for op, r in last.model["operations"].items()))
    details(select(names=("route", "supplemental")))
    view(4)
    section(19)
    grid("接口 字段 方向 表列 映射依据 验收标准 通过用例", (
        (op, key, ctx.contract_model["operations"][op]["target"]["fields"][key]["direction"], encode(r["columns"]),
         r["basis"], last.model["operations"][op]["fields"][key]["acceptance"], ", ".join(links["slot"][encode([op, key])]))
        for op, slots in s["mapping"].items() for key, r in slots.items()))
    section(20)
    grid("表 组合 独立读回", ((r["table"], r["check"], encode(r["actual"])) for r in compat.values()))
    section(21)
    view(6)
    grid("表 需要迁移 依据", ((k, r["migration"], r["basis"]) for k, r in tables.items()))
    details(migration)
    section(22)
    grid("表 记录键 变更前 预期 实测 回退读回", ((t, k, *(encode(rows[t].get(k)) for rows in
         (states["before"], s["after"], states["after"], states["restored"]))) for t in tables
         for k in sorted(states["before"][t].keys() | states["after"][t].keys())))
    lines.append("\n逐字段、归属和样本类别差异数为 " + str(sum(map(len, differences.values()))) + "。")
    section(23)
    details(select(names=("concurrent", "repeat", "deduplication", "redelivery")))
    section(24)
    view(7)
    details(faults)
    details(recovery)
    section(25)
    lines.append(cell(s["restoration"]))
    details(rollback)
    section(26)
    lines.extend(regression_lines[1:])
    section(27)
    if model["defects"]:
        grid("问题 失败原因 修复 复测", ((k, r["cause"], r["fix"], encode(r["retest"])) for k, r in model["defects"].items()))
    else:
        lines.append("本次登记缺陷为零。")
    section(28)
    grid("用例 来源模块 任务 批次 接口 实现位置 集成项 实测", (
        (k, ", ".join(r["links"]["origins"]), ", ".join(r["links"]["tasks"]), ", ".join(r["links"]["executions"]),
         ", ".join(r["links"]["operations"]), ", ".join(r["anchors"].values()), ", ".join(r["probes"]),
         encode(regression[k]["observed"])) for k, r in prior["cases"].items()))
    section(29)
    lines.extend([cell(model["limitations"]), *scores[1:]])
    section(30)
    lines.extend(["本次集成证据满足 25 项检查要求。G10 收集封存后方可进入 G11，发布仍需后续门禁。", "",
                  "### 配套材料", "", *[f"- [{f}]({f})" for f in FILES[1:]]])
    return dict(zip(FILES, [
        md(lines), s, inputs, deps, versions, modes, env, config, isolation,
        dict(tables=tables, dependencies={k: r for k, r in deps.items() if r["kind"] in ("storage", "database")}),
        schema, compat, s["mapping"], transactions, select("verify_cache"), select("verify_messages"),
        select("verify_storage"), select("verify_external_services"), snapshot, dict(distribution=distribution, before=states["before"]),
        plan("verify_migration"), migration, dict(states=states, expected=s["after"]), differences, plan("inject_faults"),
        {k: logs[k] for k in ("inject_faults", "verify_recovery")}, recovery, rollback, run, md(regression_lines),
        model["defects"], trace, ctx.integration_metrics, md(scores), acceptance], strict=True))


def readme(ctx):
    base = m.batches.prefix(ctx.batches[-1].wave["id"])
    return md(["# G10 隔离集成验证", "", "先阅读 G09.md，审查源码、适配器、配置、访问授权和隔离措施。禁止连接生产。",
               "在隔离目录中执行以下命令。每次使用不同的工程目录、输出目录和运行编号。",
               "", "\x60\x60\x60sh", f"python -B {base}run_batch.py unpack --project ./candidate",
               f"python -B {base}run_batch.py build --project ./candidate --run-id build-1 --output build-1.json",
               "python -B scripts/integration/run_all.py --authorize-isolated --project ./candidate --run-id run-1 --output run-1",
               "\x60\x60\x60", "", "失败时核查回退、快照恢复和清理日志，按授权预案处置。不覆盖原始证据。",
               "复跑记录需重新取得独立见证，不能沿用包内验收结论。"])

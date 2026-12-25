"""G11 evidence lineage, compatibility metrics and 40 canonical deliverables."""
import json
from collections import Counter

import comparison_runner as engine
from comparison_model import config as model_config
from gate_checks import digest, encode, fields, require
from gate_contracts import LEVELS, same
from project_analysis import cell, label, table


FILES = """comparison-report.md comparison-scope.json comparison-baseline.json comparison-plan.json comparison-levels.json
version-manifest.json environment-comparison.json configuration-comparison.json snapshot-comparison.json module-mapping.json
api-mapping.json field-mapping.json behavior-mapping.json comparison-rules.json normalization-rules.json
test-case-manifest.json test-data-manifest.json legacy-results.json candidate-results.json paired-results.json
request-differences.json response-differences.json field-differences.json validation-differences.json error-differences.json
permission-differences.json database-differences.json middleware-differences.json external-service-differences.json
state-differences.json side-effect-differences.json fault-differences.json diff-register.json approved-differences.json
defect-register.json regression-report.md comparison-trace.json comparison-coverage.json comparison-coverage.md
compatibility-verdict.json""".split()
TITLES = """项目差分验证概述 前七阶段输入与验证基线 验证范围与验收标准 新旧系统版本及制品信息 新旧系统架构对照
新旧模块映射关系 新旧接口映射关系 新旧字段映射关系 新旧行为与状态映射 差分验证等级及适用范围 双端运行环境及配置一致性
初始数据快照及状态一致性 测试数据与用例覆盖 差分比较规则及归一化策略 模块级差分验证 接口级差分验证
请求字段及校验规则差分验证 响应字段及返回结构差分验证 错误码与异常行为差分验证 权限与访问控制差分验证
数据库及历史数据差分验证 缓存、消息、文件及外部调用差分验证 状态转换及副作用差分验证 异步任务及最终一致性验证
幂等、并发及重复处理差分验证 故障注入及恢复行为差分验证 差异清单与根因分析 批准变化、缺陷修复与复测
自动化执行与累计回归 前七阶段完整双向追溯矩阵 差分覆盖率、兼容性等级及剩余风险 最终验收结论与后续阶段准入""".split()
VIEWS = """新旧系统架构对照图 新旧模块、接口及字段映射图 双端差分验证环境部署拓扑图 双端测试执行与差分比较流程图
新旧系统调用链与交互时序对照图 新旧系统数据流与状态变化对照图 差异分类、根因分析、修复与复测流程图
前七阶段至差分验收的完整追溯图""".split()
DIMENSIONS = """新旧模块映射覆盖率 新旧接口映射覆盖率 新旧字段映射覆盖率 行为场景映射覆盖率 最低验证等级满足率
双端版本及制品核验覆盖率 环境配置一致性验证覆盖率 初始数据快照一致性验证覆盖率 必测用例执行覆盖率 双端输入配对覆盖率
接口响应差分验证覆盖率 请求字段差分验证覆盖率 响应字段差分验证覆盖率 字段约束与校验规则差分覆盖率 错误码及异常行为差分覆盖率
权限与访问控制差分覆盖率 数据库表及记录差分覆盖率 数据库字段差分覆盖率 缓存、消息及文件差分覆盖率 外部服务及SDK差分覆盖率
状态转换差分覆盖率 副作用差分覆盖率 异步最终状态差分覆盖率 并发、幂等及故障恢复差分覆盖率 累计回归执行及通过率
前七阶段双向追溯覆盖率 未配对必测用例 未批准差异 未解决阻断差异 未解决数据错误及非预期副作用""".split()


def trace(ctx):
    base = ctx.integration_trace
    index, forward = {}, {}
    cases = base["upstream"]["cases"]
    fields(cases, ctx.test_model["cases"])
    fields(base["probes"], ctx.integration_cases)
    for k, job in sorted(ctx.comparison_jobs.items()):
        case = job["case"]
        source = cases[case]
        same(source["binding"], ctx.test_model["cases"][case]["binding"], "comparison case binding")
        links = dict(source["links"], case=[case])
        if job["source"] == "probe":
            probe = job["id"]
            require(probe in source["probes"] and base["probes"][probe]["case"] == case, "G10 reverse link")
            links["probe"] = [probe]
            for attr, name in base["probes"][probe]["links"].items():
                require(probe in base["reverse"][attr][name], "G10 trace mismatch")
                links[attr] = [name]
            if job["action"] in ("prepare_snapshot", "reconcile_data", "restore_snapshot"):
                values = ctx.comparison_candidate[k]
                links["records"] = [encode([t, key]) for t, rows in values.items() for key in sorted(rows)]
                links["record_columns"] = [encode([t, key, col]) for t, rows in values.items()
                                           for key, row in rows.items() for col in row["values"]]
        for attr, ids in links.items():
            for name in ids:
                if attr in source["links"]:
                    require(case in base["upstream"]["reverse"][attr][name], "G09 reverse link")
                index.setdefault(attr, {}).setdefault(name, []).append(k)
        forward[k] = dict(case=case, level=job["level"], links=links, anchors=source["anchors"],
                          evidence=ctx.comparison_results["run_paired_tests"][k])
    fields(index.get("probe", {}), ctx.integration_cases)
    fields(index.get("case", {}), ctx.test_model["cases"])
    methods = {}
    for name, row in ctx.comparison_model["methods"].items():
        job = row["job"]
        forward[job]["links"].setdefault("methods", []).append(name)
        index.setdefault("methods", {})[name] = [job]
        methods[name] = dict(row, observation=forward[job]["evidence"])
    return dict(inputs=ctx.comparison_inputs, integration=base, jobs=forward, reverse=index, methods=methods)


def evaluate(ctx):
    scope, jobs = ctx.comparison_scope, ctx.comparison_jobs
    tests, probes = ctx.test_model["cases"], ctx.integration_cases
    paired = ctx.comparison_results["run_paired_tests"]
    old, new = ctx.comparison_legacy, ctx.comparison_candidate
    ops = ctx.contract_scope["operations"]
    seen = set(paired) & old.keys() & new.keys()
    checks = {}
    def cover(needed, passed):
        name = DIMENSIONS[len(checks)]
        required, verified = set(needed), set(passed)
        require(required == verified, name + " " + str(sorted(required ^ verified)[:3]))
        checks[name] = dict(required=len(required), verified=len(verified), missing=[],
                            ids=sorted(verified), percent=100 if required else None)
    selected_jobs = {}
    for kind in engine.KINDS:
        rows = ctx.comparison_results["compare_" + kind]["checked"]
        required = sorted(k for k, job in jobs.items() if kind in job["groups"])
        same(rows, required, "missing or unexpected comparison " + kind)
        selected_jobs[kind] = set(rows) & seen
    def selected(kind):
        return selected_jobs[kind]
    def jobs_for(predicate, groups=None):
        required = {k for k, j in jobs.items() if predicate(j)}
        cover(required, required & (selected(groups) if groups else seen))
    trace_data = ctx.comparison_trace
    bindings = {k: r["binding"] for k, r in tests.items()}
    index = trace_data["reverse"]
    cover(ctx.design["modules"], (k for k, values in index["modules"].items() if set(values) & seen))
    cover(ops, (k for k, values in index["operations"].items() if set(values) & seen))
    slots = {encode([op, n]): spec for op, item in ops.items() for n, spec in item["target"]["fields"].items()}
    scenes = {encode([op, n]) for op, item in ops.items() for n in item["target"]["scenarios"]}
    def bound(attr, group):
        return {encode([b["operation"], b[attr]]) for k, b in bindings.items()
                if b[attr] and "case/" + k in selected(group)}
    cover(slots, bound("slot", "fields"))
    cover(scenes, bound("scenario", "states"))
    cover(ops, (op for op in ops if LEVELS.index(scope["levels"][op]) >=
                LEVELS.index(ctx.strategy["comparison"].get(op, "paired")) and all(
                    paired[k]["level"] == scope["levels"][op] for k, j in jobs.items() if j["operation"] == op)))
    cover(["legacy", "candidate"], [k for k, value in dict(legacy=scope["legacy_artifact"] or scope["history"],
          candidate=ctx.batches[-1].composition["artifact"]).items() if value])
    for key in ("run_candidate", "run_legacy", "replay_history"):
        result = ctx.comparison_results[key]
        if result:
            same(result["context"], scope["context"], "observed context " + key)
    jobs_for(lambda j: j["kind"] in ("verify_environment", "verify_dependencies", "prepare_environment"))
    jobs_for(lambda j: j["kind"] == "prepare_snapshot", "database")
    cover(tests, (j["id"] for k, j in jobs.items() if k in seen and j["source"] == "case"))
    cover(jobs, (k for k in seen if paired[k]["input_sha256"] == digest(jobs[k]["input"])))
    jobs_for(lambda j: j["kind"] in ("matrix", "scenario"), "api")
    for direction in ("request", "response"):
        required = {k for k, v in slots.items() if v["direction"] == direction}
        cover(required, required & bound("slot", "fields"))
    rules = {encode([op, n, rule]) for op, item in ops.items() for n, spec in item["target"]["fields"].items()
             for rule in spec["constraints"]}
    cover(rules, rules & {encode([b["operation"], b["slot"], b["constraint"]]) for k, b in bindings.items()
                          if "case/" + k in selected("validation")})
    def risk(j):
        return bindings[j["id"]]["risk"] if j["source"] == "case" else ""
    jobs_for(lambda j: j["kind"] == "scenario" and j["input"]["binding"]["scenario"] != "success", "api")
    jobs_for(lambda j: risk(j) == "authorization" or j["kind"] == "scenario", "side_effects")
    tables = ctx.integration_scope["tables"]
    def keys(snapshot, columns):
        for t, rows in snapshot.items():
            for key, row in rows.items():
                if columns:
                    for col in row["values"]:
                        yield encode([t, key, col])
                else:
                    yield encode([t, key])
    for columns in (False, True):
        required, observed = set(), set()
        for name, spec in tables.items():
            if columns:
                required.update(encode([name, c]) for c in spec["columns"])
            else:
                required.add(encode([name]))
        for k, p in probes.items():
            key = "probe/" + k
            if key not in selected("database"):
                continue
            if p["check"] == ("columns" if columns else "table"):
                observed.add(encode([p["table"], p["subject"]] if columns else [p["table"]]))
            if p["check"] in ("before", "after", "restored"):
                required.update(p["check"] + v for v in keys(p["expected"], columns))
                observed.update(p["check"] + v for v in set(keys(new[key], columns)) & set(keys(old[key], columns)))
        cover(required, observed)
    jobs_for(lambda j: j["kind"] in ("verify_messages", "verify_storage", "verify_cache"), "middleware")
    jobs_for(lambda j: j["kind"] == "verify_external_services", "external_services")
    jobs_for(lambda j: j["kind"] == "scenario", "states")
    jobs_for(lambda j: j["kind"] in ("scenario", "verify_dependencies", "cleanup"), "side_effects")
    jobs_for(lambda j: j["kind"] == "verify_messages" or risk(j) in ("ordering", "timeout", "recovery")
             or j["input"].get("check") in ("callback", "terminal"))
    jobs_for(lambda j: j["kind"] in ("inject_faults", "verify_recovery") or
             risk(j) in ("concurrency", "idempotence", "retry", "recovery") or j["input"].get("check") == "concurrent")
    required = {encode([b.wave["id"], k]) for b in ctx.batches for k in b.run["cases"]}
    required.update(encode(["G08", k]) for k in ctx.integration_trace["upstream"]["reverse"]["pilot"])
    required.update(encode(["G06", k]) for k in tests)
    required.update(encode(["G10", k]) for k in ctx.integration_logs["run_regression"]["results"]["cases"])
    passes = {k for k, v in ctx.comparison_results["run_regression"]["cases"].items() if v == "accepted"}
    cover(required, (item for item in required if json.loads(item)[1] in passes))
    edges = {encode([kind, name, k]) for k, row in trace_data["jobs"].items()
             for kind, ids in row["links"].items() for name in ids}
    cover(edges, (encode([kind, name, k]) for kind, ids in index.items() for name, items in ids.items() for k in items))
    unmatched = jobs.keys() ^ seen
    unapproved = ctx.comparison_results["run_regression"]["unapproved"]
    unresolved = [k for k, v in ctx.comparison_model["defects"].items() if v["status"] != "closed"]
    harmful = [k for k, row in ctx.comparison_results["normalize_results"].items()
               if row["job"] in selected("database") or row["path"].startswith("/effects")]
    for name, items in zip(DIMENSIONS[26:], (unmatched, unapproved, unresolved, harmful)):
        require(not items, name)
        checks[name] = dict(maximum=0, actual=len(items))
    fields(checks, DIMENSIONS)
    return checks


def diagrams(ctx):
    ids = [{} for _ in VIEWS]
    graphs = [["flowchart LR"] for _ in VIEWS]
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
    scope = ctx.comparison_scope
    dual = ["旧端 " + scope["legacy_version"], "候选 " + ctx.comparison_inputs["version"]]
    for end in dual:
        edge(2, scope["context"]["environment"], end, "隔离副本")
        edge(2, end, "独立见证", "原始观测")
        edge(3, "冻结输入", end, "同一摘要")
        edge(3, end, "逐路径对照", "按键配对")
        edge(5, "初始快照", end, "恢复后读回")
        edge(5, end, "终态及副作用", "核对归属")
    graphs[4] = ["sequenceDiagram", "    participant C as 测试端", "    participant L as 旧端或存档",
                 "    participant R as 候选端", "    participant D as 差分器"]
    for op, row in sorted(ctx.design["operations"].items()):
        for step in row["steps"]:
            mod = step["module"]
            edge(0, dual[0], op, row["disposition"])
            edge(0, op, mod, step["action"])
            edge(0, mod, dual[1], "实现")
            edge(1, "模块 " + mod, op, "处理")
        for slot, f in ctx.contract_scope["operations"][op]["target"]["fields"].items():
            edge(1, op, slot + " " + f["label"], f["direction"])
        for item in row["data"]:
            edge(5, item["origin"], item["target"], item["value"])
        for end in ("L", "R"):
            graphs[4].extend([f'    C->>{end}: {label(op)}', f'    {end}-->>D: {label(scope["levels"][op])}'])
        graphs[4].append("    D-->>C: 结构、状态和副作用")
    for name, row in ctx.integration_scope["dependencies"].items():
        edge(2, dual[1], name, row["kind"])
    for name in ctx.integration_scope["tables"]:
        edge(5, "终态及副作用", "表 " + name, "逐键逐列")
    edge(3, "逐路径对照", "累计回归", str(len(ctx.comparison_jobs)) + " 项")
    edge(3, "累计回归", "恢复及清理", "含失败路径")
    for k, count in Counter(x["status"] for x in ctx.comparison_results["normalize_results"].values()).items():
        edge(6, "差异", k, str(count))
    edge(6, "差异", "根因与修复", "未授权")
    edge(6, "差异", "复测", "批准及规则")
    edge(6, "根因与修复", "复测", "独立重跑")
    edge(6, "复测", "阻断", "仍有偏差")
    edge(6, "复测", "验收", "零阻断")
    for gate in sorted(ctx.comparison_inputs["seals"]):
        edge(7, gate, "G11 用例与探针", "输入")
    edge(7, "G11 用例与探针", "双向索引", "反查")
    edge(7, "双向索引", "30 项检查", "计量")
    return ["### " + title + "\n\n\x60\x60\x60mermaid\n" + "\n".join(g) + "\n\x60\x60\x60"
            for title, g in zip(VIEWS, graphs, strict=True)]


def md(lines):
    return "\n".join(lines) + "\n"


def outputs(ctx):
    s, jobs, inputs = ctx.comparison_scope, ctx.comparison_jobs, ctx.comparison_inputs
    old, new, results = ctx.comparison_legacy, ctx.comparison_candidate, ctx.comparison_results
    model, trace = ctx.comparison_model, ctx.comparison_trace
    reverse = trace["reverse"]
    diff = results["normalize_results"]
    paired = results["run_paired_tests"]
    run = results["run_regression"]
    operations = ctx.contract_scope["operations"]
    modules = {name: dict(design=row, jobs=reverse["modules"][name])
               for name, row in ctx.design["modules"].items()}
    api = {op: dict(design=ctx.design["operations"][op], jobs=reverse["operations"][op],
                    **{side: {k: v for k, v in row[side].items() if k not in ("fields", "scenarios")}
                       for side in ("baseline", "target")}) for op, row in operations.items()}
    def mapping(kind, attr):
        entries = {}
        for op, row in operations.items():
            a, b = row["baseline"][kind], row["target"][kind]
            for name in sorted(a.keys() | b.keys()):
                key = encode([op, name])
                links = reverse.get(attr, {}).get(key, [])
                entries[key] = dict(operation=op, name=name, baseline=a.get(name), target=b.get(name),
                                    jobs=links or api[op]["jobs"],
                                    changes=[k for k, v in ctx.contract_scope["approvals"].items()
                                             if v["operation"] == op and v["path"][:2] == [kind, name]])
        return entries
    slots, scenes = mapping("fields", "slot"), mapping("scenarios", "scenario")
    levels = {k: dict(required=ctx.strategy["comparison"].get(k, "paired"), actual=v)
              for k, v in s["levels"].items()}
    versions = dict(legacy=s["legacy_version"], artifact=s["legacy_artifact"], history=s["history"],
                    candidate=inputs["version"], source=inputs["source"], binary=ctx.batches[-1].composition["artifact"])
    environments = dict(candidate=results["run_candidate"]["context"], legacy=results["verify_environment"],
                        history=results["replay_history"].get("context"), isolation=s["isolation"])
    config = {k: dict(input=j["input"], legacy=old[k], candidate=new[k]) for k, j in jobs.items()
              if j["kind"] in ("verify_environment", "verify_dependencies")}
    snapshots = {j["input"]["check"]: dict(job=k, legacy=old[k], candidate=new[k])
                 for k, j in jobs.items() if j["input"].get("check") in ("before", "after", "restored")}
    records = []
    for phase, pair in snapshots.items():
        for t, rows in pair["candidate"].items():
            for key, row in rows.items():
                prev = pair["legacy"][t][key]
                for col, value in row["values"].items():
                    records.append(dict(phase=phase, table=t, key=key, owner=row["owner"], column=col,
                                        legacy=prev["values"][col], candidate=value, job=pair["job"]))
    def select(kind, predicate=None):
        chosen = {k for k in results["compare_" + kind]["checked"] if not predicate or predicate(jobs[k])}
        return dict(checks={k: dict(legacy=old[k], candidate=new[k], criterion=jobs[k]["criterion"])
                            for k in sorted(chosen)}, differences={k: r for k, r in diff.items() if r["job"] in chosen})
    def side(j, direction):
        b = j["input"].get("binding", {})
        f = slots.get(encode([j["operation"], b.get("slot")]), {}).get("target")
        return not f or f["direction"] == direction
    request = select("fields", lambda j: side(j, "request"))
    for k, item in request["checks"].items():
        item.update(input=jobs[k]["input"], paired=paired[k])
    response = select("fields", lambda j: side(j, "response"))
    errors = select("api", lambda j: j["input"]["binding"]["scenario"] not in ("", "success"))
    permissions = select("side_effects", lambda j: j["kind"] == "scenario" or
                         j["input"].get("binding", {}).get("risk") == "authorization")
    rules = dict(approvals=s["approvals"], contract=ctx.contract_scope["approvals"],
                 criteria={k: j["criterion"] for k, j in jobs.items()})
    approved = {k: dict(r, resolution=model["resolutions"][k]) for k, r in diff.items() if r["status"] == "approved"}
    database = dict(select("database"), records=records, tables=ctx.integration_scope["tables"])
    regression = ["# 累计回归", "", "同一候选版本重新执行封存用例、属性样本、原生测试及集成探针。"]
    table(regression, ("批次", "用例", "本轮通过"),
          [(b.wave["id"], len(b.run["cases"]), sum(run["cases"][k] == "accepted" for k in b.run["cases"]))
           for b in ctx.batches])
    table(regression, ("对照键", "等级", "输入摘要", "差分条数"),
          [(k, r["level"], r["input_sha256"], sum(v["job"] == k for v in diff.values()))
           for k, r in paired.items()])
    scores = ["# 差分覆盖率", "", "分母来自冻结范围。空分母显示不适用，阻断项必须为零。"]
    table(scores, ("检查项", "要求", "实测", "覆盖率"),
          [(k, v.get("required", 0), v.get("verified", 0), "100%" if v.get("percent") else
            ("不适用" if "percent" in v else "零容忍")) for k, v in ctx.comparison_metrics.items()])
    grade = min([s["shared"], *s["levels"].values()], key=LEVELS.index)
    verdict = dict(status="passed", minimum=grade, levels=levels, receipt=ctx.comparison_receipt,
                   coverage=ctx.comparison_metrics, limitations=model["limitations"], next_gate="G12",
                   release_authorized=False)
    graphs = diagrams(ctx)
    lines = ["# 项目新旧系统差分测试与兼容性验证报告", ""]
    def chapter(n, note, graph=None):
        lines.extend(["", f"## {n}. {TITLES[n-1]}", "", note])
        if graph is not None:
            lines.extend(["", graphs[graph], ""])
    def checks(keys):
        if not keys:
            lines.append("\n冻结范围内没有相应样本，不推断未覆盖行为。")
            return
        table(lines, ("对照键", "验收条件", "旧端", "候选", "差异"),
              [(k, jobs[k]["criterion"], encode(old[k]), encode(new[k]),
                ", ".join(i for i, v in diff.items() if v["job"] == k) or "一致") for k in sorted(keys)])
    def group(name):
        checks(results["compare_" + name]["checked"])
    chapter(1, f"运行 {cell(ctx.comparison_run)} 共配对 {len(jobs)} 项，记录 {len(diff)} 项原始差异，"
            f"其中 {len(approved)} 项获批。未批准差异为零。{cell(s['limitations'])}")
    chapter(2, "封存凭据与测试数据按内容摘要绑定。")
    table(lines, ("门禁", "输入凭据"), sorted(inputs["seals"].items()))
    chapter(3, f"覆盖 {len(modules)} 个模块、{len(api)} 个操作。每项均需同输入、同等级和独立读回。"
            "结构、类型、缺失与空值、顺序及重复次数默认严格比较。")
    chapter(4, "旧端制品或存档与候选构建分别固定。")
    table(lines, ("对象", "版本或摘要"), versions.items())
    chapter(5, "按原调用方、路由和目标模块对照。", 0)
    chapter(6, "从设计任务定位目标源码。", 1)
    table(lines, ("模块", "路径", "验收标准", "关联项"),
          [(k, v["design"]["path"], v["design"]["acceptance"], len(v["jobs"])) for k, v in modules.items()])
    chapter(7, "按稳定操作标识核对启用和停用行为。")
    table(lines, ("操作", "调用方", "处置", "兼容要求"),
          [(k, v["design"]["caller"], v["design"]["disposition"], v["design"]["compatibility"])
           for k, v in api.items()])
    for n, data in ((8, slots), (9, scenes)):
        chapter(n, "按操作和标识联合匹配。新增或删除也保留原侧记录及契约决策。")
        table(lines, ("操作", "标识", "旧约定", "目标约定", "覆盖项", "批准变更"),
              [(v["operation"], v["name"], encode(v["baseline"]), encode(v["target"]), len(v["jobs"]),
                ", ".join(v["changes"]) or "无") for v in data.values()])
    chapter(10, "按操作检查下限。静态材料只支持静态结论，历史回放只证明样本范围。")
    table(lines, ("操作", "最低等级", "实际等级"), [(k, v["required"], v["actual"]) for k, v in levels.items()])
    chapter(11, cell(s["isolation"]), 2)
    table(lines, ("检查", "实测"), [(k, encode(v)) for k, v in environments.items()])
    chapter(12, cell(s["restoration"]))
    table(lines, ("快照", "旧端摘要", "候选摘要"),
          [(k, digest(v["legacy"]), digest(v["candidate"])) for k, v in snapshots.items()])
    chapter(13, f"{len(run['cases'])} 条回归用例，{len(run['properties'])} 组属性序列，"
            f"{len(ctx.integration_cases)} 个集成探针。输入与步骤见测试清单。", 3)
    chapter(14, "仅按预先批准的响应字段路径处理动态值，保留双侧原值。禁止忽略归属、持久化及副作用。")
    table(lines, ("规则", "内容"), [("归一化", encode(s["rules"])), ("批准项", encode(s["approvals"]))])
    chapter(15, "模块关联全部用例、批次和探针。")
    table(lines, ("模块", "对照键"), [(k, ", ".join(v["jobs"])) for k, v in modules.items()])
    chapter(16, "各操作按同一请求分别核验返回结构、结果和影响。", 4)
    group("api")
    chapter(17, "由同一输入驱动，按字段和约束检查接受、拒绝和优先级。")
    group("validation")
    chapter(18, "逐字段核对返回结构、类型、顺序和空值。")
    checks(response["checks"])
    chapter(19, "错误类型、失败状态与副作用均需一致。")
    checks(errors["checks"])
    chapter(20, "核对身份上下文和授权场景。仅在冻结身份与角色范围内成立。")
    checks(permissions["checks"])
    chapter(21, "按阶段、表、记录键和列核对。记录集合、归属、类型与列值全部相同才通过。", 5)
    table(lines, ("阶段", "表", "记录", "归属", "列", "旧值", "新值", "探针"),
          [[r[k] for k in ("phase", "table", "key", "owner", "column", "legacy", "candidate", "job")] for r in records])
    group("database")
    chapter(22, "依赖调用与配置来自本轮重跑。")
    checks(set(config) | set(select("middleware")["checks"]) | set(select("external_services")["checks"]))
    chapter(23, "状态、写入及清理结果必须与封存预期相符。")
    checks(set(select("states")["checks"]) | set(select("side_effects")["checks"]))
    for n in (24, 25):
        chapter(n, f"在冻结的 {s['context']['window_ms']} 毫秒观察窗口内按用例核对。")
        checks(ctx.comparison_metrics[DIMENSIONS[n-2]]["ids"])
    chapter(26, "逐项核对故障结果、恢复终态和残留。")
    group("faults")
    chapter(27, "所有原始差异均保留路径、双端值和分类依据。" if diff else "本轮未发现原始差异。", 6)
    if diff:
        table(lines, ("差异", "明细"), [(k, encode(v)) for k, v in diff.items()])
    chapter(28, f"获批差异 {len(approved)} 项，已关闭缺陷 {len(model['defects'])} 项。")
    if approved or model["defects"]:
        table(lines, ("编号", "处置及复测"), [(k, encode(v)) for d in (approved, model["defects"]) for k, v in d.items()])
    chapter(29, "双端执行、回归和恢复按时间顺序验收。")
    lines.extend(regression[3:6+len(ctx.batches)])
    table(lines, ("检查", "本轮结果"), [("属性试验", sum(len(new[k]) for k, j in jobs.items()
          if j["source"] == "property")), ("集成步骤", len(run["actions"])), ("恢复及清理", "已核对")])
    chapter(30, "从方法、用例和源码反查原始依据，完整索引见 comparison-trace.json。", 7)
    table(lines, ("对照键", "用例", "任务", "模块", "操作", "文件", "原始依据"),
          [(k, r["case"], *[", ".join(r["links"].get(f, [])) for f in
            ("tasks", "modules", "operations", "files", "origins")]) for k, r in trace["jobs"].items()])
    table(lines, ("方法", "证据项", "源码", "发现"), [(r["skill"] + " / " + r["heading"], r["job"],
          r["anchor"], r["finding"]) for r in model["methods"].values()])
    chapter(31, f"最低证据等级为 {grade}。{cell(model['limitations'])}")
    lines.extend(scores[2:])
    chapter(32, "本轮满足 30 项差分检查。独立见证与 G11 收集封存后方可进入 G12。发布需另行验收。")
    lines.extend(["", "### 配套材料", "", *[f"- [{f}]({f})" for f in FILES[1:]]])
    return dict(zip(FILES, [
        md(lines), s, inputs, model_config(ctx), levels, versions, environments, config, snapshots,
        modules, api, slots, scenes, rules, s["rules"], {k: {n: v for n, v in j.items() if n != "input"}
        for k, j in jobs.items()}, {k: j["input"] for k, j in jobs.items()}, old, new, paired, request, response,
        select("fields"), select("validation"), errors, permissions, database, select("middleware"),
        select("external_services"), select("states"), select("side_effects"), select("faults"), diff,
        approved, model["defects"], md(regression), trace, ctx.comparison_metrics, md(scores), verdict], strict=True))


def readme(ctx):
    import implementation_model as batches
    base = batches.prefix(ctx.batches[-1].wave["id"])
    return md(["# G11 新旧系统差分验证", "", "先读 G10.md，审查源码、双端适配器和授权范围。仅在受控隔离环境执行。",
               "使用新工程目录、输出目录和运行编号。Windows 请解压至短路径。", "", "\x60\x60\x60sh",
               f"python -B {base}run_batch.py unpack --project ./candidate",
               f"python -B {base}run_batch.py build --project ./candidate --run-id build-1 --output build-1.json",
               "python -B scripts/comparison/run_all.py --project ./candidate --authorize-isolated --run-id pair-1 --output pair-1",
               "\x60\x60\x60", "", "检查失败时核查两端回退、快照和清理日志，按预案处置。新观测须重新取得独立见证。"])

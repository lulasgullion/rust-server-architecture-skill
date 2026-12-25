"""Derive release evidence, coverage, diagrams and the sealed handoff from verified observations."""
from gate_checks import digest, encode, fields, require
from project_analysis import label, table
import release_model as m
import release_runner as engine


FILES = """release-readiness-report.md release-scope.json release-plan.json release-baseline.json release-manifest.json
source-manifest.json artifact-manifest.json dependency-manifest.json configuration-manifest.json build-reproducibility.json
deployment-plan.json deployment-topology.json deployment-results.json environment-comparison.json configuration-diff.json
dependency-readiness.json health-check-results.json security-readiness.json observability-results.json resource-readiness.json
module-final-acceptance.json api-final-acceptance.json field-final-acceptance.json consumer-final-acceptance.json
final-test-matrix.json final-regression-results.json historical-defect-retest.json quality-revalidation.json
enabled-vs-verified.json version-coexistence.json cutover-plan.json cutover-steps.json cutover-events.jsonl
traffic-switch-results.json database-cutover.json message-handover.json task-handover.json inflight-operations.json
execution-ownership.json cutover-fault-results.json rollback-runbook.md rollback-plan.json rollback-triggers.json
rollback-events.jsonl rollback-results.json data-restoration.json record-reconciliation.json recovery-metrics.json
post-rollback-regression.json alternative-recovery.json release-trace.json release-coverage.json release-risks.json
release-blockers.json release-readiness.json""".split()
TITLES = """项目最终验收概述 前十阶段输入及验收基线 发布范围及验收标准 发布候选版本清单 工程源码及制品完整性
辅助Skill使用及方法应用记录 干净环境构建及复现验证 部署环境及基础设施 配置及环境差异分析 依赖及中间件就绪验证
服务部署及启动验证 健康检查及运行状态 身份、权限及安全配置 日志、监控及告警验证 模块级最终验收 接口级最终验收
字段级最终验收 真实调用方最终验收 累计回归及历史缺陷复测 性能、安全性及稳定性复核 新旧系统共存及兼容验证
系统切换总体方案 流量及入口切换验证 数据库迁移及读写接管 消息及后台任务接管 在途操作处理及最终归属
切换异常及故障注入验证 回退触发条件与决策机制 回退操作手册 不可逆变更及替代恢复方案 实际回退演练结果
数据恢复及逐记录对账 RTO、RPO及数据损失复算 回退后系统功能及运行复验 前十阶段双向追溯 最终验收覆盖率
风险、例外及发布阻断事项 上线准备清单与验收结论""".split()
VIEWS = """最终发布部署架构图 候选制品构建与发布流程图 新旧系统共存及依赖拓扑图 流量切换及系统接管流程图
在途操作与任务交接时序图 数据迁移与恢复数据流图 故障回退与恢复时间线图 前十阶段至发布终验双向追溯图""".split()
DIMENSIONS = """发布候选清单完整率 工程源码一致性 构建制品一致性 干净环境构建复现率 配置及功能开关一致性 依赖版本一致性
部署环境验证覆盖率 实例部署及启动成功率 健康检查通过率 身份及权限验证覆盖率 日志、监控及告警验证覆盖率 资源预算达标率
辅助Skill实际应用覆盖率 模块最终验收覆盖率 接口最终验收覆盖率 字段最终验收覆盖率 行为场景最终验收覆盖率
真实调用方最终验收覆盖率 关键操作链最终验收覆盖率 工程原生测试通过率 累计回归执行及通过率 历史缺陷复测覆盖率
专项质量复验达标率 正式启用操作验收覆盖率 实际可达入口验收覆盖率 新旧版本共存验证覆盖率 流量切换步骤验证覆盖率
数据库迁移及接管覆盖率 消息及消费游标交接覆盖率 定时任务及后台任务接管覆盖率 在途操作最终状态确认率
切换故障场景验证覆盖率 回退操作执行及验证覆盖率 不可逆变更替代恢复验证覆盖率 恢复后数据逐记录对账覆盖率
回退后累计回归通过率 前十阶段双向追溯覆盖率 恢复时间RTO 恢复点RPO及数据损失数量 无归属在途操作数量
非预期重复执行数量 未解释数据差异及副作用数量 未执行、失效及缺失必测项数量 未解决发布阻断问题数量 未恢复资源及演练残留数量""".split()


def preparation(ctx):
    """Index materials inside the offline kit. Paths are relative to the kit root."""
    cfg = ctx.release_config
    files = {
        "候选版本与构建": ["release-manifest.json", "source-manifest.json", "artifact-manifest.json",
                       "build-reproducibility.json"],
        "部署环境与配置": ["deployment-plan.json", "deployment-topology.json", "configuration-manifest.json",
                       "configuration-diff.json", "environment-comparison.json"],
        "依赖与数据迁移": ["dependency-manifest.json", "dependency-readiness.json", "database-cutover.json",
                       "data-restoration.json", "record-reconciliation.json"],
        "健康、权限与监控": ["health-check-results.json", "security-readiness.json", "observability-results.json",
                        "resource-readiness.json"],
        "流量与在途交接": ["cutover-plan.json", "message-handover.json", "task-handover.json",
                       "inflight-operations.json", "execution-ownership.json"],
        "停止条件与回退": ["rollback-triggers.json", "rollback-runbook.md", "rollback-plan.json",
                       "alternative-recovery.json", "recovery-metrics.json"],
        "回归与验收": ["final-test-matrix.json", "final-regression-results.json", "quality-revalidation.json",
                    "post-rollback-regression.json", "release-trace.json", "release-coverage.json"],
        "风险与阻断": ["release-risks.json", "release-blockers.json"],
    }
    materials = {key: [m.BASE + name for name in names] for key, names in files.items()}
    materials["实物与复验脚本"] = [cfg["base"] + p for p in (
        "source.zip", "artifact.bin", "dependencies.bin", "configuration.bin", "instances.bin",
        "flags.bin", "run_batch.py")] + [m.SCRIPTS + "run_all.py"]
    return materials


def trace(ctx):
    rows, reverse = {}, {}
    prior = ctx.quality_trace
    s = ctx.release_config["scope"]
    fields(prior["jobs"], ctx.consumer_jobs)
    for k, step in ctx.consumer_jobs.items():
        source = prior["jobs"][k]
        links = dict(source["links"])
        for group, ids in links.items():
            for entry in ids:
                require(k in prior["reverse"][group][entry], "lost G13 reverse link")
        links.update(quality_steps=[k], cutover=[v["id"] for v in s["cutover"]],
                     rollback=[v["id"] for v in s["rollback"]], faults=list(s["faults"]),
                     inflight=[key for key,v in s["inflight"].items() if v["operation"] == step["operation"]],
                     release_methods=[key for key,v in ctx.release_model["methods"].items() if v["job"] == k],
                     defects=[key for key,job in s["defects"].items() if job == k])
        evidence = {}
        for phase, replay in ctx.release_replays.items():
            reads = replay.quality_regression.consumer_results["verify_terminal_states"]["rows"]
            evidence[phase] = dict(replay.quality_results["run_retest"][k], terminal=digest(reads[k]))
            links[phase] = [evidence[phase]["id"]]
        for group, ids in links.items():
            for entry in ids:
                reverse.setdefault(group, {}).setdefault(entry, []).append(k)
        rows[k] = dict(links=links, anchors=source["anchors"], evidence=evidence, criterion=step["criterion"])
    return dict(inputs=ctx.release_inputs, jobs=rows, reverse=reverse, methods=ctx.release_model["methods"],
                upstream=digest(prior), upstream_file="../quality/quality-trace.json")


def evaluate(ctx):
    cfg, r, trace = ctx.release_config, ctx.release_results, ctx.release_trace
    s, checks, rec = cfg["scope"], {}, ctx.release_record
    def cover(need, found):
        name = DIMENSIONS[len(checks)]
        expected, actual = set(need), set(found)
        require(expected == actual, name+" "+str(sorted(expected ^ actual)[:2]))
        checks[name] = dict(required=len(expected), verified=len(actual), ids=sorted(actual),
                            percent=100 if expected else None, missing=[])
    def zero(n):
        name = DIMENSIONS[len(checks)]
        require(n == 0, name)
        checks[name] = dict(actual=n, maximum=0)

    manifest = cfg["manifest"]
    cover(manifest, r["verify_artifact"])
    cover(cfg["files"], r["verify_source"])
    cover(s["instances"], (k for k,v in r["deploy_candidate"].items() if v["artifact"] == manifest["artifact"]))
    cover([digest([ctx.release_run,i]) for i in range(2)], (v["run_id"] for v in r["build_candidate"]
          if v["artifact"] == manifest["artifact"] and v["exit_code"] == 0))
    cover(("configuration", "flags", "instances"), r["verify_configuration"])
    cover(cfg["dependencies"], r["verify_dependencies"])
    cover(cfg["environment"], r["verify_environment"])
    for k in ("deploy_candidate","verify_health","verify_security","verify_observability","verify_resources"):
        cover(s["instances"], r[k]["data"] if k in engine.READS else r[k])
    cover(m.METHODS, trace["reverse"]["release_methods"])
    ops = ctx.contract_scope["operations"]
    verified = set.intersection(*(set(v.quality_results["run_retest"]) for v in ctx.release_replays.values()))
    for group, expected in (("verify_modules", ctx.design["modules"]), ("verify_apis", ops),
                            ("verify_fields", [encode([op, f]) for op,x in ops.items() for f in x["target"]["fields"]])):
        cover(expected, (k for k, jobs in r[group].items() if jobs and set(jobs) <= verified))
    cover(ctx.consumer_jobs, verified)
    cover(ctx.consumer_scope["profiles"], (ctx.consumer_jobs[k]["profile"] for k in verified))
    cover(ctx.consumer_flows, (k for k,jobs in r["verify_consumers"].items() if jobs and set(jobs) <= verified))
    cover(ctx.release_inputs["commands"], (k for k,job in rec["commands"].items() if not job["exit_code"]
                                           and job["executed"] and not job["failed"] and not job["ignored"]))
    cover(m.REGRESSION, r["run_final_regression"])
    cover(s["defects"], (k for k,v in s["defects"].items() if v in verified))
    cover(ctx.quality_scope["scenarios"], (k for k in ctx.quality_scope["scenarios"] if all(
        k in v.quality_results["reconcile_data"]["rows"] for v in ctx.release_replays.values())))
    cover(ctx.enabled, (ctx.consumer_jobs[k]["operation"] for k in verified if ctx.consumer_jobs[k]["operation"] in ctx.enabled))
    cover(ctx.enabled, rec["reachable"])
    cover(ctx.enabled, r["verify_coexistence"]["candidate"].keys() & r["verify_coexistence"]["legacy"].keys())
    cover((v["id"] for v in s["cutover"]), r["verify_traffic"]["data"])
    cover(ctx.snapshot, r["verify_database_cutover"]["data"]["after"])
    for group in ("message", "task"):
        cover(s[group+"s"], r["verify_"+group+"_handover"]["data"])
    book = r["reconcile_inflight"]["data"]
    ledger = r["reconcile_data"]["data"]
    cover(s["inflight"], list(ledger["committed"])+r["calculate_recovery_metrics"]["lost"])
    cover(engine.FAULTS, r["inject_cutover_faults"]["faults"])
    cover((digest([ctx.release_run,"rollback",v["id"]]) for v in s["rollback"]), (v["id"] for v in r["rehearse_rollback"]))
    cover(s["alternatives"], r["verify_restoration"]["data"]["alternatives"])
    def coords(snapshot):
        return [encode([t,k,col]) for t,rows in snapshot.items() for k,row in rows.items() for col in row["values"]]
    cover(coords(s["restored"]), coords(ledger["rows"]))
    cover(m.REGRESSION, r["run_post_rollback_regression"])
    fields(trace["inputs"]["seals"], [f"G{i:02}" for i in range(3,14)])
    cover((encode([g,n,k]) for k,row in trace["jobs"].items() for g,ids in row["links"].items() for n in ids),
          (encode([g,n,k]) for g,group in trace["reverse"].items() for n,ids in group.items() for k in ids))
    measured = engine.recovery(cfg, r)["measurements"]
    for group in (("recovery_seconds",), ("rpo_seconds","lost_units")):
        checks[DIMENSIONS[len(checks)]] = {k:dict(actual=measured[k], **cfg["limits"][k]) for k in group}
    zero(sum(not v["owner"] for v in book.values()))
    zero(sum(abs(v["commits"]-1) for v in book.values()))
    zero(len(ledger["unexpected"])+int(digest(ledger["rows"]) != digest(s["restored"])))
    zero(len(set(engine.ACTIONS)-r.keys())+len(set(ctx.consumer_jobs)-verified))
    zero(sum(v["status"] != "closed" for v in s["risks"].values()))
    zero(sum(len(r["cleanup"][k]) for k in ("remaining","writes","outbound")))
    fields(checks, DIMENSIONS)
    return checks


def diagrams(ctx):
    cfg, r = ctx.release_config, ctx.release_results
    s, data = cfg["scope"], r["calculate_recovery_metrics"]
    deployment = ["flowchart LR", '    I["隔离入口"] --> O["旧端"]']
    for i, (k,v) in enumerate(s["instances"].items()):
        deployment.append(f'    I --> C{i}["{label(k)} {label(v)}"] --> A["独立探测"]')
    build = ["flowchart LR", f'    S["源码 {cfg["manifest"]["source"][:12]}"] --> A["干净构建一"]',
             '    S --> B["干净构建二"]', f'    A --> H["制品 {cfg["manifest"]["artifact"][:12]}"]',
             '    B --> H --> D["隔离部署"] --> Q["累计复验"]']
    topology = ["flowchart LR", f'    P["{len(ctx.consumer_scope["profiles"])} 个调用配置"] --> L["旧端"]',
                f'    P --> N["候选 {cfg["version"][:12]}"]']
    for i,k in enumerate(cfg["dependencies"]):
        topology += [f'    L --> D{i}["{label(k)}"]', f'    N --> D{i}']
    traffic = ["flowchart LR", "    "+" --> ".join(
        f'C{i}["{x["id"]} 候选 {x["percent"]}% 写入方 {x["writer"]}"]' for i,x in enumerate(s["cutover"]))]
    timing = ["sequenceDiagram", "    participant L as 旧端", "    participant R as 移交账本",
              "    participant C as 候选", "    participant A as 独立读回"]
    for k,v in r["reconcile_inflight"]["data"].items():
        owner = "C" if v["owner"] == "candidate" else "L"
        timing += [f'    L->>R: {label(k)} 已受理', f'    R->>{owner}: 唯一执行权',
                   f'    {owner}-->>A: {v["commits"]} 次生效']
    for group in ("messages","tasks"):
        for k,v in s[group].items():
            timing += [f'    L->>C: {label(k)} 游标 {v["before"]}', f'    C-->>L: 恢复游标 {v["after"]}']
    flow = ["flowchart LR", '    S["权威快照"] --> M["迁移及接管"] --> R["恢复与比对"]']
    for i,(k,rows) in enumerate(s["restored"].items()):
        flow.append(f'    R --> T{i}["{label(k)} 复核 {len(rows)} 条"]')
    trigger = engine.stamp(data["trigger"])
    timeline = ['F["故障触发 0 秒"]']
    for i, (step, observed) in enumerate(zip(s["rollback"], r["rehearse_rollback"], strict=True)):
        elapsed = (engine.stamp(observed["ended"]) - trigger).total_seconds()
        timeline.append(f'R{i}["{step["id"]} 完成 {elapsed:g} 秒"]')
    timeline.append(f'H["旧端可用 {data["measurements"]["recovery_seconds"]} 秒"]')
    rollback = ["flowchart LR", "    " + " --> ".join(timeline)]
    trace = ["flowchart LR", "    G03 <--> G04 <--> G05 <--> G06 <--> G07 <--> G08 <--> G09",
             "    G09 <--> G10 <--> G11 <--> G12 <--> G13 <--> G14",
             f'    G14 <--> J["{len(ctx.consumer_jobs)} 个步骤"] <--> B["切换前及恢复后"]']
    return [deployment, build, topology, traffic, timing, flow, rollback, trace]


def step_table(lines, plan, events):
    table(lines, "步骤 前置条件 执行人 操作 写入方 候选占比 时限秒 验收标准 开始和结束 实测 失败处置".split(), (
        (p["id"], p["precondition"], p["operator"], p["command"], p["writer"], p["percent"], p["seconds"],
         encode(p["expected"]), e["started"]+" / "+e["ended"], encode(e["observations"]), p["failure"])
        for p,e in zip(plan, events, strict=True)))


def markdown(ctx, acceptance, jobs, history):
    cfg, r = ctx.release_config, ctx.release_results
    s = cfg["scope"]
    graphs = diagrams(ctx)
    lines = ["# 项目发布候选制品终验、系统切换与回退演练报告", "", ctx.release_model["limitations"]]
    def chapter(n, text, graph=None):
        lines.extend(["",f"## {n}. {TITLES[n-1]}", "", text])
        if graph is not None:
            lines.extend(["", "### "+VIEWS[graph], "", "\x60\x60\x60mermaid", *graphs[graph], "\x60\x60\x60"])
    def pairs(values):
        table(lines, ["项目", "观察或判据"], ((k,encode(v)) for k,v in values.items()))
    chapter(1, f'演练 {ctx.release_run}，覆盖 {len(ctx.consumer_flows)} 条操作链、{len(jobs)} 个步骤。只评价隔离演练。')
    chapter(2, "以下封存标识连接分析、设计、契约、测试、试点、批次、依赖、差分、调用方和专项质量验收。")
    pairs(ctx.release_inputs["seals"])
    chapter(3, s["authorization"]+"。"+s["isolation"]+"。停止条件为"+s["stop"])
    pairs(cfg["limits"])
    chapter(4, "候选版本为 "+cfg["version"])
    pairs(cfg["manifest"])
    chapter(5, "按 G09 最终批次快照核对各文件 SHA-256。")
    pairs(cfg["files"])
    chapter(6, "每段方法按原文摘要、执行证据摘要和源码行复核。")
    table(lines, "辅助Skill 方法 动作 步骤 代码位置 观察结论".split(), ((v["skill"], k, v["action"], v["job"],
          v["anchor"], v["finding"]) for k,v in ctx.release_model["methods"].items()))
    chapter(7, "同源解包两次，两个构建目录均须独立且初始为空。两次产物均须与冻结制品字节一致。", 1)
    table(lines, "运行 构建命令 返回码 制品摘要".split(), ((v["run_id"], encode(v["command"]), v["exit_code"],
          v["artifact"]) for v in r["build_candidate"]))
    chapter(8, s["deployment"], 0)
    pairs(s["instances"])
    chapter(9, "环境逐项匹配 G13，配置、开关及实例快照须与 G09 一致。")
    pairs(r["verify_environment"])
    pairs(r["verify_configuration"])
    chapter(10, "按依赖清单复核版本、隔离模式和配置。")
    pairs(r["verify_dependencies"])
    for n,k,text in ((11,"deploy_candidate","逐实例读回制品并确认启动。"),(12,"verify_health","存活及就绪均须成功。"),
                     (13,"verify_security","授权调用可达，未授权调用被拒且无写入。"),
                     (14,"verify_observability","按日志关联标识复核指标增长及告警触发、消退。")):
        chapter(n,text)
        pairs(r[k]["data"] if k in engine.READS else r[k])
    pairs(dict(budget=s["budget"], samples=r["verify_resources"]))
    for n,group in enumerate(("modules","operations","fields"),15):
        chapter(n, "所有关联步骤均需在切换前和回退后重跑，逐步结果见第十八章。")
        table(lines, ["对象","验收标准","关联步骤"], ((k,encode(v["criterion"]), ", ".join(v["steps"]))
              for k,v in acceptance[group].items()))
    chapter(18,"逐调用配置和操作链按顺序校验输入、行为、返回值及独立终态。下表两次复验均使用冻结的调用方矩阵。")
    table(lines, "链路 步骤 调用配置 模块 接口 字段 行为及预期 切换前 回退后".split(), (
        (flow, k, j["profile"], ", ".join(j["modules"]), j["operation"], j["slot"], encode(j["criterion"]),
         encode(j["before"]), encode(j["after"])) for flow,keys in ctx.consumer_flows.items() for k in keys
        for j in (jobs[k],)))
    chapter(19, f'每轮核对 {len(m.REGRESSION)} 份原始记录。覆盖 G06 用例和属性、G09 各批次、G10 至 G13。')
    pairs({b.wave["id"]:len(b.run["cases"]) for b in ctx.batches})
    pairs(ctx.release_record["commands"])
    pairs(history)
    chapter(20,"两轮均逐窗检查原始样本、资源预算、权限拒绝、竞争、幂等、事务与故障恢复。")
    pairs({k:v.quality_results["recalculate_metrics"]["measurements"] for k,v in ctx.release_replays.items()})
    chapter(21,"实际请求分别与原系统和候选的冻结预期对照。",2)
    pairs(r["verify_coexistence"])
    chapter(22,"分档验证写入权限，移交期间停止双方写入。",3)
    step_table(lines,s["cutover"],r["rehearse_cutover"])
    chapter(23,"按每个入口的实测分流计数复算占比。")
    pairs(r["verify_traffic"]["data"])
    chapter(24,"检查接管前后每张表的记录、归属和字段。",5)
    pairs(r["verify_database_cutover"]["data"])
    chapter(25,"按唯一执行方核对游标推进和回退后的租约。不适用项见第三十七章。")
    pairs({k:r["verify_"+k+"_handover"]["data"] for k in ("message","task")})
    chapter(26,"每个已受理编号只允许一次生效，重试次数另记。",4)
    pairs(r["reconcile_inflight"]["data"])
    chapter(27,"五种故障逐项确认只有候选持有执行权、无悬挂操作。")
    table(lines, ["故障","操作","预期","实测"], ((k,v["action"],v["expected"],
          encode(r["inject_cutover_faults"]["faults"][k])) for k,v in s["faults"].items()))
    chapter(28, s["trigger"]+"。决策责任人为"+s["rollback_owner"])
    chapter(29,s["restore"])
    step_table(lines,s["rollback"],r["rehearse_rollback"])
    chapter(30,"每个不可逆项均须提供替代执行动作和独立回读。")
    pairs(dict(plan=s["alternatives"], results=r["verify_restoration"]["data"]["alternatives"]))
    chapter(31,"恢复旧入口后重新校验响应、写入方和任务租约。",6)
    pairs(r["verify_restoration"]["data"])
    chapter(32,"逐键比对批准的恢复集，同时核对提交账本和副作用。")
    table(lines, ["表","记录","预期","独立读回"], ((t,k,encode(s["restored"][t][k]),encode(row))
          for t,rows in r["reconcile_data"]["data"]["rows"].items() for k,row in rows.items()))
    chapter(33,"RTO 取触发至健康复验的秒数，RPO 取恢复点至触发的秒数。丢失量按唯一提交键差集计算。")
    pairs(r["calculate_recovery_metrics"])
    chapter(34,"先经恢复入口实测旧端，再在隔离副本重跑两端累计矩阵及专项检查。")
    pairs({k:dict(run=v.quality_run, calls=len(v.quality_results["run_retest"]),
           paired=len(v.quality_regression.consumer_regression["run_paired_tests"])) for k,v in ctx.release_replays.items()})
    chapter(35,"可由上游对象反查步骤，也可由步骤定位两轮终态、源码、方法与上下游判据。",7)
    pairs({k:len(v) for k,v in ctx.release_trace["reverse"].items()})
    chapter(36,"冻结分母为空时单列不适用。其余覆盖率须达 100%，限制项逐一复算，阻断项须为零。")
    table(lines,["检查维度","结果与标准"], ((k,encode({a:b for a,b in v.items() if a!="ids"}))
          for k,v in ctx.release_metrics.items()))
    chapter(37,ctx.release_model["limitations"])
    pairs(dict(exclusions=s["exclusions"], risks=s["risks"], blockers=[]))
    chapter(38,"本次重构以提交上线准备材料为终点。下表路径相对 release-kit.zip 根目录。"
            "核对候选版本、包摘要及独立收件结果。隔离演练不构成生产授权。")
    table(lines, ["准备事项", "材料与复验入口"], ((k, "、".join(paths)) for k,paths in preparation(ctx).items()))
    lines.append("实际上线前仍需由发布方确认生产环境差异、密钥引用、审批与变更窗口、值守人员、告警接收人和回退权限。")
    lines.extend(["", "### 附件", "", *[f"- [{p}]({p})" for p in FILES[1:]], ""])
    return "\n".join(lines)



def outputs(ctx):
    cfg, r = ctx.release_config, ctx.release_results
    s, trace = cfg["scope"], ctx.release_trace
    jobs = {}
    for k, j in ctx.consumer_jobs.items():
        b = j["input"]["binding"]
        jobs[k] = dict(profile=j["profile"], modules=b["modules"], operation=j["operation"], slot=b["slot"],
                       case=j["case"], criterion=[j["criterion"], b["constraint"], j["expected"]],
                       **{key:v.quality_regression.consumer_results["run_journeys"][k]["response"]
                          for key,v in ctx.release_replays.items()}, evidence=trace["jobs"][k]["evidence"])
    criteria = dict(modules={k:v["acceptance"] for k,v in ctx.design["modules"].items()},
                    operations={k:v["compatibility"] for k,v in ctx.design["operations"].items()},
                    fields={encode([op,k]):v for op,x in ctx.contract_scope["operations"].items()
                            for k,v in x["target"]["fields"].items()})
    acceptance = {g:{key:dict(criterion=criteria[g][key], steps={k:jobs[k] for k in keys})
                      for key,keys in cfg["groups"][g].items()} for g in criteria}
    history = {k:jobs[job] for k,job in s["defects"].items()}
    verdict = dict(status="rehearsed", release_authorized=False, materials=preparation(ctx), receipt=ctx.release_receipt,
                   limitations=ctx.release_model["limitations"], coverage=ctx.release_metrics)
    def events(phase):
        return "".join(encode(dict(x, step=p["id"], run_id=ctx.release_run))+"\n"
                       for x,p in zip(r["rehearse_"+phase],s[phase],strict=True))
    def replay(phase):
        v = ctx.release_replays[phase]
        return dict(run=v.quality_run, records=r[next(k for k,p in engine.REPLAYS.items() if p==phase)],
                    results=v.quality_results["run_retest"], quality=v.quality_results["recalculate_metrics"],
                    batches={b.wave["id"]:sorted(b.run["cases"]) for b in ctx.batches})
    runbook = ["# 回退操作手册", "", s["trigger"], s["rollback_owner"], s["stop"], s["restore"], ""]
    step_table(runbook,s["rollback"],r["rehearse_rollback"])
    runbook += ["", "各步骤由审核过的回退适配器执行。失败时停止放量，保留日志并核实唯一写入方。",
                "替代恢复方案与验收条件见 alternative-recovery.json。", ""]
    manifest = cfg["manifest"]
    return dict(zip(FILES, [
        markdown(ctx,acceptance,jobs,history), s, cfg, ctx.release_inputs,
        dict(version=cfg["version"], candidate=manifest, legacy=cfg["assets"][cfg["legacy"]], migrations=s["migrations"]),
        dict(source=manifest["source"], files=cfg["files"]), dict(candidate=manifest["artifact"], path=cfg["artifact"]),
        dict(snapshot=manifest["dependencies"], dependencies=cfg["dependencies"]), r["verify_configuration"],
        dict(builds=r["build_candidate"]), dict(method=s["deployment"], targets=s["instances"]),
        dict(instances=s["instances"], dependencies=cfg["dependencies"]), r["deploy_candidate"],
        dict(expected=cfg["environment"], actual=r["verify_environment"], differences=[]),
        dict(expected={k:manifest[k] for k in r["verify_configuration"]}, actual=r["verify_configuration"], differences=[]),
        r["verify_dependencies"],r["verify_health"],r["verify_security"],r["verify_observability"],
        dict(budget=s["budget"], actual=r["verify_resources"]),acceptance["modules"],acceptance["operations"],
        acceptance["fields"],dict(flows=ctx.consumer_flows, jobs=jobs),
        dict(cases=ctx.release_inputs["cases"], native=ctx.release_record["commands"], groups=cfg["groups"]),
        replay("before"), history, r["revalidate_quality"],
        dict(enabled=sorted(ctx.enabled),reachable=ctx.release_record["reachable"],verified=sorted(cfg["targets"])),
        r["verify_coexistence"],dict(steps=s["cutover"],stop=s["stop"]),dict(steps=r["rehearse_cutover"]),
        events("cutover"),r["verify_traffic"],r["verify_database_cutover"],r["verify_message_handover"],
        r["verify_task_handover"],r["reconcile_inflight"],r["reconcile_data"]["data"]["committed"],
        r["inject_cutover_faults"],"\n".join(runbook),dict(steps=s["rollback"],owner=s["rollback_owner"]),
        dict(trigger=s["trigger"],limits=cfg["limits"]),events("rollback"),dict(steps=r["rehearse_rollback"]),
        r["verify_restoration"],r["reconcile_data"],r["calculate_recovery_metrics"],replay("after"),
        dict(plan=s["alternatives"],observed=r["verify_restoration"]["data"]["alternatives"]),
        trace,ctx.release_metrics,dict(risks=s["risks"],exclusions=s["exclusions"]),
        dict(blockers=[],cleanup=r["cleanup"],release_authorized=False),verdict],strict=True))


def readme(ctx):
    base = ctx.release_config["base"]
    return "\n".join(["# G14 上线准备包", "", "本包供上线前审查和隔离复验使用，不执行生产发布。",
        "先读 [上线准备清单与演练报告](evidence/release/release-readiness-report.md) 第 38 章。",
        "机器可读清单见 [release-readiness.json](evidence/release/release-readiness.json) 的 materials。",
        "确认报告中的演练范围、实际限制和回退条件，再读 G13.md 及上游说明，审核所有输入与适配器。",
        "仅限已授权的隔离环境，每次使用全新短目录和运行号。", "", "\x60\x60\x60sh",
        f"python -B {base}run_batch.py unpack --project candidate",
        f"python -B {base}run_batch.py build --project candidate --run-id build-1 --output build-1.json",
        "python -B scripts/release/run_all.py --project candidate --authorize-isolated --run-id demo-1 --output demo-1",
        "\x60\x60\x60", "", "复核本轮原始记录和清理回执。失败时保留现场和阻断原因。", ""])

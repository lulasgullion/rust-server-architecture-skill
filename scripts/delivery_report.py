"""Derive a reviewable packet from live observations and a sealed upstream stage."""
from gate_checks import digest, require
from requirement_report import Graph,table,text
from requirements import dump,sha
from delivery_model import RULES,TITLES
import delivery_build as rust


def review(ctx,s,results,raw,acceptance):
    rows = {}
    for cid,case in ctx.suite.items():
        path = ctx.matrix["forward"][cid]
        observed = results.get("observations",{}).get(cid)
        rows[cid] = dict(module=path["module"],feature=path["feature"],batch=path["batch"],
                         origin=case.get("origin",cid),field=case.get("field"),request=digest(case),
                         status=case["status"],observed=observed,obligations=path["stages"][s])
        require(rows[cid]["obligations"] and (s=="4" or observed and observed["status"]==case["status"]),
                "missing stage execution "+cid)
    return dict(stage=s,mode=ctx.mandate["mode"],receipt=acceptance["receipt"],cases=rows,
                planned=len(rows),executed=sum(v["observed"] is not None for v in rows.values()),
                prior=acceptance["previous"],raw=digest(raw),recovered=acceptance["recoveries"],
                methods=acceptance["tasks"],release_authorized=False)


def report(ctx,s,results,checks,links,reviewed):
    graph = Graph()
    for k in ctx.order:
        graph.node(k,k+" "+TITLES[k])
    for a,b in zip(ctx.order,ctx.order[1:]):
        graph.edge(a,b,"证据绑定")
    lines = ["# "+TITLES[s],f"**{ctx.app}** · 阶段 {s} · {ctx.mandate['mode']} · 技术检查通过",
             "正式验收状态见外部回执。生产发布授权始终单独处理。",
             "## 阶段与上下游","\x60\x60\x60mermaid\n"+graph.render()+"\x60\x60\x60",
             "## 检查结果",table("门禁 验收项 结果",[(k,v,"通过") for k,v in checks.items()])]
    lines.extend(["## 验收范围与原件",
        f"冻结场景 {reviewed['planned']} 个，本阶段执行 {reviewed['executed']} 个。"
        "逐项来源及输入摘要见 [场景索引](acceptance-index.json)。",
        table("检查 判据 期望 实际 原件",[(k,v["criterion"],v["expected"],v["observed"],v["evidence"])
                                      for k,v in reviewed["checks"].items()]),
        "## 失败与恢复",table("原因 修复 复核 依据",[(r["cause"],r["repair"],r["restored"],r["evidence"])
             for r in reviewed["recovered"]]) if reviewed["recovered"] else "本阶段未记录失败重试。"])
    paths = Graph()
    for fid in sorted({row["feature"] for row in reviewed["cases"].values()}):
        f = ctx.data["functional-requirements"][fid]
        paths.node(f["module"],f["module"]+" "+ctx.data["modules"][f["module"]]["name"])
        paths.node(fid,fid+" "+f["method"]+" "+f["path"])
        paths.edge(f["module"],fid,"提供")
        seen = [v for v in reviewed["cases"].values() if v["feature"]==fid]
        paths.node("cases/"+fid,"场景 "+str(len(seen))+" · 运行 "+str(sum(bool(v["observed"]) for v in seen)))
        paths.edge(fid,"cases/"+fid,"核验")
    lines.extend(["## 模块与场景","\x60\x60\x60mermaid\n"+paths.render()+"\x60\x60\x60"])
    if s=="4":
        lines.extend(["## 字段与合法边界",table("功能 位置 阈值 成功用例",
            [(fid,k,v["bound"],v["cases"]) for fid,targets in results["boundaries"].items() for k,v in targets.items()]),
            "## 变异与独立判据",table("反例 来源 字段 预期状态",
            [(k,v["origin"],v["field"],v["status"]) for k,v in
             results["skill-execution"]["property-based-testing"]["result"]["mutants"].items()])])
        lines.extend(["## 接口与模块",
            table("功能 模块 方法 路径 许可 验收条件",[(k,f["module"],f["method"],f["path"],f["permission"],f["acceptance"])
                for k,f in ctx.data["functional-requirements"].items()]),
            "字段、约束和成败示例见 [OpenAPI](openapi.json)，执行输入和判据见 [用例](suite.json)。"])
    if s=="5":
        lines.extend(["## 批次与实现",table("功能 批次 模块 变更入口 原生测试 恢复",[
            (k,v["batch"],v["module"],list(v["files"]),v["tests"],v["recovery"])
            for k,v in results["changes"]["implementation"].items()]),
            "入口和行号见 [代码变更](changes.json)。先在旧制品观察新路径拒绝，再对新实现全量复测。"])
    if "observations" in results:
        r = results["lifecycle"]
        lines.extend(["## 启动和退出",f"制品 SHA-256 为 `{r['binary']}`，PID 为 {r['pid']}。"
                      f"{r['listener']}。已验证错误地址和端口冲突，服务优雅关闭，端口已释放。",
                      "## 实际调用",table("用例 方法 地址 状态 结果码 关联标识 毫秒",[
                        (k,ctx.suite[k]["method"],ctx.suite[k]["path"],v["status"],v["code"],v["request_id"],
                         round(v["elapsed_ns"]/1e6,3)) for k,v in results["observations"].items()])])
    lines.extend(["## 场景和预期",table("用例 功能 依据",[
        (k,v.get("feature","F1"),ctx.data["use-cases"].get(k,{}).get("expected","拒绝非法字段"))
        for k,v in ctx.suite.items()])])
    if "performance" in results:
        perf = results["performance"]
        lines.extend(["## 负载与尾延迟",table("窗口 次数 每秒请求 峰值并发 P99毫秒",
            [(v["profile"],v["count"],round(v["rps"],2),v["observed_parallel"],round(v["p99_ns"]/1e6,3))
             for v in perf["windows"]]),table("场景 次数 P95毫秒 P99毫秒",
            [(k,v["count"],round(v["p95_ns"]/1e6,3),round(v["p99_ns"]/1e6,3)) for k,v in perf["by_case"].items()]),
            "结果仅适用于本次隔离窗口。短测无法推断生产容量或长期稳定性。"])
    if s=="7":
        recovery = results["recovery"]
        lines.extend(["## 数据恢复演练",table("步骤 用时毫秒",
            [(k,round(v/1e6,3)) for k,v in recovery.get("elapsed_ns",{}).items()])
            if recovery["applicable"] else "本次无持久化写入或迁移，数据恢复演练不适用。"])
    if "quality" in results:
        lines.extend(["## 质量与风险",table("编号 目标 观测",[
            (k,v["expected"].get("metric",v["expected"].get("trigger")),v.get("value","已触发并核对恢复"))
            for k,v in results["quality"].items()])])
    if s=="7":
        lines.extend(["## 离线交接",f"解包后执行 `cargo xtask verify`，再执行 `cargo run --locked -p {ctx.app}`。"
            "使用 SERVICE_BIND_ADDR 指定地址。保留上一个已验收版本与数据恢复点，部署前另行核验环境、备份和恢复条件。",
            "本次交付范围为 "+("基础骨架。" if ctx.mandate["scope"]=="skeleton" else "冻结需求范围。")+
            "验收仅覆盖本次验证环境，不含生产切换。"])
    lines.extend(["## 双向追溯",table("任务 用例",[(k,v["cases"]) for k,v in links.items()]),
                  "## 辅助方法",table("方法 采用章节 结果摘要",[(k,list(v["methods"]),v["output_sha256"])
                        for k,v in results["skill-execution"].items()])])
    return ("\n\n".join(lines)+"\n").encode()


def recoveries(ctx,stage,parent,journal):
    import json
    from acceptance_core import restoration
    from gate_checks import read,safe_path
    repairs = []
    require(len(journal)%2==0,"E22 outstanding recovery")
    for i in range(0,len(journal),2):
        failure,repair = journal[i:i+2]
        incident = read(safe_path(ctx.root,f"failures-{stage}/{i+1:06}.json"))
        fix = json.loads(repair["reason"])
        receipt = fix.pop("verification")
        require(repair["parent"]==digest(failure) and
                incident["stage"]==fix["recheck"]==stage and incident["parent"]==fix["parent"]==parent and
                incident["inputs"]==digest(ctx.data),"E22 stale recovery evidence")
        expected = restoration(incident,incident["error"],fix["reason"],
                               "rechecked prerequisites for stage "+stage,digest(fix))
        require(receipt==expected,"E22 altered recovery statement")
        repairs.append(receipt)
    return repairs


def packet(ctx,s,raw,results,parent,extra,journal):
    prefix,names = RULES[s]
    checks = {f"{prefix}{i:02}":n for i,n in enumerate(names.split(),1)}
    links = {k:v for k,v in ctx.matrix["reverse"].items() if v["stage"]==s}
    require(links and all(set(v["cases"])<=set(ctx.data["use-cases"] if s=="3" else ctx.suite)
                          for v in links.values()),"missing stage coverage")
    inverse = {cid:[k for k,v in links.items() if cid in v["cases"]] for cid in (ctx.data["use-cases"] if s=="3" else ctx.suite)}
    require(all(inverse.values()) and all(v["cases"] for v in links.values()),"N18 orphan case or obligation")
    meta = dict(stage=s,previous=parent,mandate=digest(ctx.mandate),revision=ctx.mandate["revision"],
                mode=ctx.mandate["mode"],checks=checks,recovery=journal,release_authorized=False,
                raw_sha256=digest(raw),source=digest(rust.hashes(ctx.files)),binary=sha(ctx.binary))
    from acceptance_core import record
    from delivery_model import METHODS
    repairs = recoveries(ctx,s,parent,journal)
    meta["acceptance"] = record(meta["mode"],s,results["skill-execution"],METHODS[s],
                                meta["raw_sha256"],parent,repairs,results.get("regression",{}))
    data = dict(results,verification=meta,obligations=links,by_case=inverse)
    docs = {k+".json":dump(v) for k,v in data.items()}
    from seven_proofs import downstream
    meta["checks"] = downstream(ctx,s,raw,results,checks,{**docs,"raw.json":dump(raw)})
    docs["verification.json"] = dump(meta)
    reviewed = review(ctx,s,results,raw,meta["acceptance"])
    reviewed["checks"] = meta["checks"]
    docs["acceptance-index.json"] = dump(reviewed)
    docs["report.md"] = report(ctx,s,results,checks,links,reviewed)
    require(docs["report.md"].count(b"\x60\x60\x60mermaid")==2,"missing stage diagrams")
    packet_files = dict(extra,**docs)
    packet_files["raw.json"] = dump(raw)
    if s=="7":
        delivery = dict(ctx.files)
        for stage,artifacts in {**ctx.checks,s:docs}.items():
            for rel,body in artifacts.items():
                name = f"docs/0{stage}-delivery/"+rel
                require(name not in delivery,"H08 occupied delivery path "+name)
                delivery[name] = body
        packet_files["delivery-manifest.json"] = dump(rust.hashes(delivery))
        packet_files["project.zip"] = rust.archive(delivery)
    ctx.checks[s] = docs
    ctx.past[s] = results
    return packet_files

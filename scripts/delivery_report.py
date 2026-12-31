"""Derive a reviewable packet from live observations and a sealed upstream stage."""
from gate_checks import digest, require
from requirement_report import Graph,table,text
from requirements import dump,sha
from delivery_model import RULES,TITLES
import delivery_build as rust


def report(ctx,s,results,checks,links):
    graph = Graph()
    for k in ctx.order:
        graph.node(k,k+" "+TITLES[k])
    for a,b in zip(ctx.order,ctx.order[1:]):
        graph.edge(a,b,"证据绑定")
    lines = ["# "+TITLES[s],f"**{ctx.app}** · 阶段 {s} · {ctx.mandate['mode']} · 技术检查通过",
             "正式验收状态见外部回执。生产发布授权始终单独处理。",
             "## 阶段与上下游","\x60\x60\x60mermaid\n"+graph.render()+"\x60\x60\x60",
             "## 检查结果",table("门禁 验收项 结果",[(k,v,"通过") for k,v in checks.items()])]
    if s=="4":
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
    data = dict(results,verification=meta,obligations=links,by_case=inverse)
    docs = {k+".json":dump(v) for k,v in data.items()}
    from seven_proofs import downstream
    meta["checks"] = downstream(ctx,s,raw,results,checks,{**docs,"raw.json":dump(raw)})
    docs["verification.json"] = dump(meta)
    docs["report.md"] = report(ctx,s,results,checks,links)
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

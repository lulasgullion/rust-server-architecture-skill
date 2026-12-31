"""Deterministic gate receipts. Always reconstructed from the inputs and actual evidence."""
import hashlib
from gate_checks import digest, require


def bind(checks, files, conditions, run):
    for (gate,entry),(criterion,expected,actual) in zip(checks.items(),conditions,strict=True):
        paths = entry["evidence"]
        if isinstance(paths,str):
            paths = [paths]
        pins = {name:hashlib.sha256(body).hexdigest() for name,body in files.items()
                if name in paths or name.startswith("diagrams/") and "diagrams" in paths}
        require(pins and all(p in pins or p=="diagrams" and len(pins)>=8 for p in paths),
                gate+" missing evidence")
        require(digest(actual)==digest(expected), f"{gate} {criterion} expected {expected} observed {actual}")
        entry.update(result="PASS",run_id=run,criterion=criterion,expected=expected,observed=actual,
                     sources=pins,receipt=digest([run,gate,criterion,actual,pins]))
    return checks


def planning(d,m,files,checks):
    features = d["functional-requirements"]
    cases = d["use-cases"]
    modules = d["modules"]
    matrix = d["traceability-matrix"]
    entity = d["data-entities"]
    metrics = d["nonfunctional-requirements"]
    jobs = d["skill-execution"]
    capacity = jobs["capacity-planning"]["findings"]
    return bind(checks,files,[
        ("项目绑定",m["destination"],d["project-profile"]["destination"]),
        ("目标已分配",sorted(d["project-scope"]["goals"]),sorted({v["goal"] for v in features.values()})),
        ("逐行覆盖",sorted(m["sources"]),sorted({s for f in features.values() for s in f["sources"]})),
        ("操作无重复",len(features),len({(v["method"],v["path"]) for v in features.values()})),
        ("模块均有功能",sorted(modules),sorted({v["module"] for v in features.values()})),
        ("依赖可排序",sorted(modules),sorted(sum(jobs["architecture-blueprint-generator"]["findings"]["layers"],[]))),
        ("未授权功能",[],[k for k,v in features.items() if v["permission"] not in d["roles"][v["role"]]["permissions"]]),
        ("功能正反分区",2*len(features),len({(c["feature"],c["kind"]) for c in cases.values()})),
        ("缺失输入输出",[],[k for k,v in features.items() if not v["inputs"] or not v["outputs"]]),
        ("对象归属",sorted(entity),sorted(jobs["domain-modeling"]["findings"]["owners"])),
        ("拒绝场景改变状态",[],[k for k,v in cases.items() if v["status"]>=400 and v["before"]!=v["after"]]),
        ("依赖均有使用方",sorted(d["external-dependencies"]),sorted({x for v in features.values() for x in v["dependencies"]})),
        ("选型未覆盖约束",[],[k for k,v in jobs["technology-selection"]["findings"].items() if not v]),
        ("质量指标覆盖模块",sorted(modules),sorted({x for v in metrics.values() for x in v["modules"]})),
        ("预估可用吞吐不足",False,capacity.get("usable_rps",0)<d["capacity-plan"].get("peak_rps",0)),
        ("风险与模块",sorted(modules),sorted({r["module"] for r in d["risk-register"].values()})),
        ("不同图数",8,len({v for k,v in files.items() if k.endswith(".mmd")})),
        ("正反索引不符",[],[k for k,v in matrix["reverse"].items() for c in v["cases"]
                       if k not in matrix["forward"][c]["stages"][v["stage"]]]),
        ("已复算辅助任务",8,len({v["task"] for v in jobs.values()})),
        ("未结阻断项",[],[k for k,v in d["unresolved-items"].items() if v["blocking"]]),
    ],digest([m,d["skill-execution"]]))


def engineering(d,m,files,checks):
    tool = d["toolchain-manifest"]
    a,b = tool["runs"].values()
    crates = d["crate-inventory"]
    matrix = d["traceability-matrix"]
    return bind(checks,files,[
        ("已通过需求门禁",20,sum(x["result"]=="PASS" for x in d["requirements-baseline"]["checks"].values())),
        ("修订与目标",[m["revision"],m["destination"]],[d["project-profile"][k] for k in ("revision","destination")]),
        ("工具齐备",["cargo","clippy","rustc","rustfmt"],sorted(tool["tools"])),
        ("受控模板文件",34,len(d["template-manifest"]["files"])),
        ("源文件总数",len(d["source-file-manifest"]["files"]),len({k for k in matrix["reverse"] if k.startswith("file/")})),
        ("工作区成员",sorted(crates),sorted(d["workspace-manifest"]["members"])),
        ("允许的依赖方向",[],[k for k,v in crates.items() if not set(v["direct"])<=set(v["allow"])]),
        ("已解析特性",sorted(d["dependency-inventory"]),sorted(d["feature-matrix"]["resolved"])),
        ("锁内悬空依赖",[],sorted({k for r in d["dependency-inventory"].values() for k in r["dependencies"]}-set(d["dependency-inventory"]))),
        ("架构规则",12,len(d["architecture-rules"]["gates"])),
        ("缺失成员目录",[],[k for k,v in crates.items() if v["path"] not in d["directory-manifest"]]),
        ("共享库",4,sum(k.startswith("server-") and k!=m["name"] for k in crates)),
        ("应用入口",m["name"],d["component-inventory"]["transport"]["owner"]),
        ("非法配置测试",tool["tests"]["E14"],d["configuration-schema"]["SERVICE_BIND_ADDR"]["test"]),
        ("生命周期步骤",5,len(d["lifecycle-model"]["steps"])),
        ("请求限制",int(d["project-profile"]["constraints"].get("K_BODY_BYTES","4096")),d["http-foundation"]["limit"]),
        ("校验与嵌套测试",2,sum(k in tool["tests"] for k in ("E17","nested"))),
        ("诊断和错误处理",2,sum(k in tool["tests"] for k in ("E18","diagnostics"))),
        ("提前建立连接",0,d["infrastructure-plan"]["connections"]),
        ("本地执行 CI 任务数",7,sum(v["argv"][0]=="python3" and v["exit"]==0 for v in a["commands"].values())),
        ("重建制品",a["binary"],b["binary"]),
        ("未恢复失败",0,len(d["recovery-plan"]["events"])%2),
        ("工程方法数",10,len({r["task"] for r in d["skill-execution"].values()})),
        ("无反向来源的目标",[],[k for k,v in matrix["reverse"].items() if not v]),
        ("工程章节",25,files["engineering-report.md"].count(b"\n## ")),
    ],a["id"])


def downstream(ctx,s,raw,results,names,docs):
    calls = results.get("observations",{})
    run = raw.get("runtime",{})
    suite = ctx.suite
    before = results.get("regression",{}).get("prior",[])
    if s=="3":
        conditions = [
            ("lifecycle","初始制品",hashlib.sha256(ctx.initial).hexdigest(),run["binary"]),
            ("lifecycle","非法地址、端口、冲突被拒",3,sum(run[k]["status"]!=0 for k in ("invalid","port_error","conflict"))),
            ("observations","超时或状态不符",[],[k for k,v in calls.items() if v["status"]!=suite[k]["status"]
                                or not 0<v["elapsed_ns"]<=10**10]),
            ("observations","健康结果码","OK",calls["C1"]["code"]),
            ("observations","独立请求标识",len(suite),len({v["request_id"] for v in calls.values()})),
            ("raw","禁止缓存响应",len(suite),sum(v["response"]["headers"]["Cache-Control"]=="no-store"
                                for v in run["calls"].values())),
            ("observations","方法拒绝",405,calls["C2"]["status"]),
            ("raw","两次正常退出并回收",2,sum(r["exit"]==0 and r["closed"] for r in (run,run["restart"]))),
            ("raw","重启前后末次健康探测",[200,200],[r["ready_after"]["status"] for r in (run,run["restart"])]),
        ]
    elif s=="4":
        features = ctx.data["functional-requirements"]
        operations = results["operations"]
        conditions = [
            ("schedule","分批功能覆盖",sorted(set(features)-{"F1"}),sorted(k for v in results["schedule"].values() for k in v["features"])),
            ("openapi","操作与契约",sorted(features),sorted(operations)),
            ("suite","路径占位残留",[],[k for k,v in suite.items() if "{" in v["path"]]),
            ("suite","未提供认证的受保护成功例",[],[k for k,v in suite.items() if v["status"]<300 and
               features[v.get("feature","F1")]["protected"] and "authorization" not in {h.lower() for h in v["headers"]}]),
            ("mapping","全部场景映射",sorted(suite),sorted(results["mapping"])),
            ("suite","无来源的生成用例",[],[k for k,v in suite.items() if k not in ctx.data["use-cases"]
                                              and v.get("origin") not in ctx.data["use-cases"]]),
            ("operations","OpenAPI 成功响应",len(features),sum(any(k.startswith("2") for k in v["statuses"])
                                                            for v in operations.values())),
            ("skill-execution","决策分区",sorted(features),sorted(results["skill-execution"]["test-design-techniques"]["result"])),
            ("skill-execution","变异控制",sorted(k for k,v in suite.items() if v.get("origin")),
             sorted(results["skill-execution"]["property-based-testing"]["result"]["mutants"])),
        ]
    elif s=="5":
        from engineering_build import TESTS
        changes = results["changes"]
        tasks = changes["implementation"]
        conditions = [
            ("source-manifest","构建源清单",raw["build"]["source"],digest(results["source-manifest"])),
            ("raw","锁定构建退出码",0,raw["build"]["logs"]["build"]["exit"]),
            ("raw","架构与质量命令",2,sum(raw["build"]["logs"][k]["exit"]==0 for k in ("architecture","verify"))),
            ("tests","丢失基线测试",[],sorted(set(TESTS.values())-{t.split("::")[-1] for t in results["tests"]})),
            ("changes","已实现功能",sorted(ctx.plan["interfaces"]),sorted(tasks)),
            ("changes","缺失锚点",[],[k for k,v in tasks.items() if not all(v["files"].values())]),
            ("tests","未执行原生测试",[],sorted({t for v in tasks.values() for t in v["tests"]}-set(results["tests"]))),
            ("batches","累计变更范围",sorted(changes["changes"]),sorted({p for b in results["batches"].values() for p in b["files"]})),
            ("before","旧版失败样本",sorted(k+"-red" for k,v in suite.items() if v.get("feature") and v["status"]<300),
             sorted(k for k,v in results["before"].items() if v["status"]>=400)),
            ("regression","所有批次成功重放",sorted(suite),sorted(calls)),
            ("skill-execution","实现复核",sorted(tasks),sorted(results["skill-execution"]["pilot-code-review"]["result"])),
        ]
    elif s=="6":
        observed = {k:v for k,v in run["calls"].items() if suite[k].get("observe")}
        deps = {d for v in observed.values() for d in v["independent"]["before"]}
        conditions = [
            ("lifecycle","制品一致",hashlib.sha256(ctx.binary).hexdigest(),run["binary"]),
            ("raw","请求输入偏差",[],[k for k,v in run["calls"].items() if v["request"]!=digest(suite[k])]),
            ("observations","响应结果码偏差",[],[k for k,v in calls.items() if v["code"]!=suite[k]["code"]]),
            ("raw","读回用例",sorted(k for k,v in suite.items() if v.get("observe")),sorted(observed)),
            ("raw","未独立观察的依赖",[],sorted(set(ctx.data["external-dependencies"])-deps)),
            ("raw","未恢复读回",[],[k for k,v in observed.items() if v["independent"]["before"]!=v["independent"]["cleanup"]]),
            ("performance","连续容量窗口",3,len(results["performance"]["windows"])),
            ("quality","未覆盖风险",[],sorted(set(ctx.data["risk-register"])-set(results["quality"]))),
            ("regression","累计回归缺口",[],sorted((set(before)|set(suite))-set(calls))),
        ]
        conditions.append(("performance","安全负载全集",sorted(k for k,v in suite.items() if v.get("feature") and
                              v["status"]<300),sorted(results["performance"]["by_case"])))
    else:
        conditions = [
            ("verification","已验收阶段",list(ctx.order[:-1]),list(ctx.past)),
            ("source-manifest","已验收源码",raw["build"]["source"],digest(results["source-manifest"])),
            ("raw","重新构建",0,raw["build"]["logs"]["build"]["exit"]),
            ("lifecycle","制品一致",raw["build"]["binary"],run["binary"]),
            ("tests","缺少历史测试",[],sorted(set(ctx.past.get("5",{}).get("tests",[]))-set(results["tests"]))),
            ("regression","缺少历史用例",[],sorted((set(before)|set(suite))-set(calls))),
            ("handoff","恢复制品",hashlib.sha256(ctx.initial).hexdigest(),results["handoff"]["rollback"]["binary"]),
            ("handoff","配置示例随附",True,results["handoff"]["config"] in ctx.files),
            ("handoff","生产授权",False,results["handoff"]["production"]),
            ("recovery","恢复演练适用性",any(v.get("writes") for v in suite.values()) or
             bool(results["handoff"]["migrations"]),results["recovery"]["applicable"]),
        ]
    checks = {k:dict(name=name,evidence=(src+".json" if src!="verification" else "regression.json"))
              for (k,name),(src,*_) in zip(names.items(),conditions,strict=True)}
    return bind(checks,docs,[row[1:] for row in conditions],run.get("id",digest(raw)))

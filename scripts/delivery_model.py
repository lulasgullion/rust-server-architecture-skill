"""Stage-specific acceptance derived from original artifacts, including cumulative replay."""
import json
from pathlib import Path
import re
from types import SimpleNamespace

import delivery_contract as contracts
import delivery_recovery as recovery
import delivery_batches as batches
import delivery_methods
import delivery_samples as samples
import delivery_runtime as live
import delivery_build as rust
from gate_checks import digest, fields, read, require, safe_path, string
from requirement_model import draft as initial
from requirement_report import Graph,table,text
from requirements import dump,sha

TITLES = {"3":"项目真实启动与服务基线验证报告","4":"项目模块设计、接口契约与测试设计规范",
          "5":"项目功能实现与开发验证报告","6":"项目行为、真实依赖与累计回归验证报告","7":"项目最终验收与交付报告"}
RULES = {
    "3":("S","制品与监听地址 非法配置与冲突 状态与时限 JSON响应 请求关联 缓存与媒体类型 方法限制 优雅关闭与端口回收 时序与重启后复测"),
    "4":("D","模块和变更范围 字段约束 实际请求路径 身份与拒绝 成败样例 用例及字段覆盖 OpenAPI与追溯 合法边界与决策分区 属性与变异"),
    "5":("I","干净源码 锁定构建 架构和质量 原有测试 变更范围 入口与锚点 实现测试 逐文件预算 先失败后通过 累计用例 逐模块实现复核"),
    "6":("V","真实进程 身份输入 状态和字段 独立读回 依赖身份 副作用与恢复 非功能指标 风险验证 全量回归 分档与分场景负载"),
    "7":("H","前序证据 全量源码 封存重建 制品一致 架构和测试 累计复验 风险与恢复 交付清单 交付边界 重建与数据恢复"),
}
METHODS = {"3":["end-to-end-testing","observability-validation","deployment-validation"],
           "4":["openapi-spec-generation","api-to-testcase-generator","test-design-techniques", "property-based-testing"],
           "5":["batch-code-implementation","pilot-test-driven-development","regression-impact-analysis","architecture-conformance-review", "pilot-code-review"],
           "6":["end-to-end-testing","dependency-integration-testing","observability-validation","regression-impact-analysis","performance-testing", "load-testing"],
           "7":["release-readiness-review","regression-impact-analysis","documentation","reproducible-build-verification", "rollback-rehearsal"]}


def assist(stage):
    refs = Path(__file__).resolve().parents[1]/"references"
    registry = read(refs/"delivery-methods.json")
    require(digest(registry)=="905825f97cfebabcc3d9855097cfc2834d2a8fe0a3991703e7c48d51a87480a4",
            "changed delivery method registry")
    result = {}
    for name in METHODS[stage]:
        spec = registry[name]
        body = safe_path(refs/"skills",name+"/SKILL.md").read_text("utf8")
        require(sha(body.encode())==spec["sha256"],"changed method "+name)
        sections = {}
        for title in spec["sections"]:
            match = re.search(r"^## "+re.escape(title)+r"\n(.*?)(?=^## |\Z)",body,re.M|re.S)
            require(match and match[1].strip(),"missing method "+name)
            sections[title] = match[1].strip()
        result[name] = dict(sha256=spec["sha256"],sections=sections)
    return result


def context(root,mandate,baseline):
    data = {k[:-5]:json.loads(v) for k,v in baseline.items() if k.endswith(".json")}
    original = rust.export(root/"engineering/candidate")
    binary = safe_path(root,"engineering/logs/a.bin").read_bytes()
    return SimpleNamespace(root=root,project=Path(mandate["destination"]),mandate=mandate,data=data,
        original=original,files=original,initial=binary,binary=binary,app=mandate["name"],suite=live.HEALTH,
        plan=None,checks={},past={},ids=set(),matrix=data["traceability-matrix"],
        order="37" if mandate["scope"]=="skeleton" else "34567")


def extend_matrix(matrix,suite):
    for cid,item in suite.items():
        if not item.get("origin"):
            continue
        origin = item["origin"]
        row = matrix["forward"][origin]
        require(row["feature"]==item["feature"] and cid not in matrix["forward"],"N18 invalid derived case")
        subjects = [k for k in row["subjects"] if k not in (origin,"A-"+origin)]+[cid,"field/"+item["feature"]+"/"+item["field"]]
        stages = {s:list(v) if s in "457" else [] for s,v in row["stages"].items()}
        stages["6"] = ["P6-"+cid]+[k for k in row["stages"]["6"] if k!="P6-"+origin]
        matrix["forward"][cid] = dict(row,origin=origin,subjects=subjects,stages=stages)
        for key in subjects:
            matrix["by_subject"].setdefault(key,[]).append(cid)
        for s,links in stages.items():
            for key in links:
                matrix["reverse"].setdefault(key,dict(stage=s,cases=[]))["cases"].append(cid)


def handoff(ctx):
    migrations = sorted(k for k in ctx.files if k.startswith("migrations/"))
    operations = (ctx.plan or {}).get("operations",{})
    if migrations or ctx.data["external-dependencies"]:
        fields(operations,{"backup","restore","readiness","migrations"}|(set(operations)&{"drill"}))
        for key in ("backup","restore","readiness"):
            string(operations[key])
        fields(operations["migrations"],migrations)
        for path,rollback in operations["migrations"].items():
            require(ctx.files[path].strip() and string(rollback),"H07 missing migration rollback "+path)
    return dict(config="config/service.env.example",run="cargo run --locked -p "+ctx.app,
                readiness="GET /health",operations=operations,migrations=migrations,
                rollback=dict(source="engineering/candidate",binary=sha(ctx.initial),
                              command="delivery.py restore "+str(ctx.root)+" --batch 0 --output <empty>"),
                production=False)


def special(ctx):
    original = initial(ctx.mandate)
    result = {}
    for key in ("nonfunctional-requirements","risk-register"):
        for ident,v in ctx.data[key].items():
            default = original[key].get(ident,{})
            if {k:x for k,x in v.items() if k!="modules"}!={k:x for k,x in default.items() if k!="modules"}:
                result[ident] = v
    return result


def design(ctx,plan):
    required = ["acceptance/measure.py"] if special(ctx) else []
    return contracts.contract(ctx.data,plan,required)


def load_plan(ctx):
    return dict(ctx.data["capacity-plan"],load_profile=(ctx.plan or {}).get("load_profile",{}))


def validation_cases(ctx,risk,item):
    message = "V08 invalid rejection controls"
    require(not risk["dependencies"] and item["trigger"]==risk["trigger"] and
            item.get("kind")=="validation" and not item.get("dependency"),message)
    ids = item["cases"]
    require(type(ids) is list and len(ids)==3 and ids[0]==ids[2] and ids[1]!=ids[0] and
            all(cid in ctx.data["use-cases"] for cid in ids),message)
    rows = [ctx.suite[cid] for cid in ids]
    fid = rows[0]["feature"]
    require(all(row["feature"]==fid and not row.get("observe") and not row.get("effects") and
                row["path"]==rows[0]["path"] and row.get("headers",{})==rows[0].get("headers",{})
                for row in rows) and ctx.data["functional-requirements"][fid]["module"]==risk["module"] and
            200<=rows[0]["status"]<300 and rows[1]["status"] in (400,422) and
            [row["status"] for row in rows]==[item["before"],item["during"],item["restored"]],message)
    spec = ctx.plan["interfaces"][fid]["request"]
    require(spec and contracts.conforms(rows[0]["body"],spec)
            and not contracts.conforms(rows[1]["body"],spec),message)
    return dict(zip(("1-before","2-reject","3-restored"),rows))


def measure(ctx,project,raw):
    if not special(ctx):
        return
    raw["measure"] = live.observe(safe_path(project,"acceptance/measure.py"),dict(
        run=raw["runtime"]["id"],observed=raw["runtime"]["calls"],targets=special(ctx)))
    raw["trials"] = {key:live.execute(ctx.binary,validation_cases(ctx,ctx.data["risk-register"][key],item))
                     for key,item in raw["measure"].items() if item.get("kind")=="validation"}


def trial(ctx,run,risk,item,record):
    cases = validation_cases(ctx,risk,item)
    observed,_ = live.lifecycle(record,ctx.binary,cases)
    ids = {record["id"],record["restart"]["id"]}
    require(len(ids)==2 and run["id"] not in ids and ctx.ids.isdisjoint(ids),"V08 reused validation run")
    ctx.ids.update(ids)
    return dict(run=record["id"],proof=digest(record),
                sequence=[observed[c]["request_id"] for c in sorted(cases)])


def capture(ctx,s):
    assist(s)
    raw,extra = {},{}
    if s=="4":
        raw["plan"] = json.loads(dump(read(safe_path(ctx.root,"delivery-plan.json"))))
        return raw,extra
    if s=="5":
        state = batches.walk(ctx)
        require(state.files==rust.export(ctx.project),"I08 project changed after final batch")
        return dict(build=state.raw["build"],batches=state.rows,runtime=state.raw["runtime"]), {
            "application.bin":state.exe,"source.zip":rust.archive(state.files)}
    exe = ctx.binary
    if s=="7":
        files = rust.export(ctx.project)
        require(files==ctx.files,"H02 source changed since acceptance")
        raw["build"],exe = rust.build(files,ctx.app)
        extra["application.bin"] = exe
        extra["source.zip"] = rust.archive(files)
    observer = None
    if any(v.get("observe") for v in ctx.suite.values()):
        observer = safe_path(ctx.project,"acceptance/observer.py")
    raw["runtime"] = live.execute(exe,ctx.suite,observer,load_plan(ctx) if s in "67" else None)
    if s=="7" and ctx.plan:
        raw["drill"] = recovery.capture(ctx.plan,ctx.project,raw["runtime"]["id"],ctx.suite,raw["runtime"]["calls"])
    if s in "67":
        measure(ctx,ctx.project,raw)
    return raw,extra


def check_recovery(ctx,run,risk,item,key):
    """Bind each phase to a unique, time-ordered sample on the same resource."""
    message = "V08 incomplete or unordered recovery "+key
    require(item["trigger"]==risk["trigger"],message)
    cases = item.get("cases")
    dep = item.get("dependency")
    expected = [item[x] for x in ("before","during","restored")]
    require(isinstance(cases,list) and all(cid in run["calls"] and cid in ctx.suite for cid in cases),message)
    require(len(cases)==3 and len(set(cases))==len(cases),message)
    rows = [ctx.suite[cid] for cid in cases]
    feature = rows[0].get("feature","F1")
    require(ctx.data["functional-requirements"][feature]["module"]==risk["module"] and
            all(r.get("feature","F1")==feature and "origin" not in r for r in rows),message)
    calls = [run["calls"][cid] for cid in cases]
    require(len({digest([r["method"],r["path"],r["body"],r.get("headers",{})]) for r in rows})==1,message)
    require(len({v["response"]["headers"]["X-Request-Id"] for v in calls})==3 and
            all(a["sequence"]<b["sequence"] and 0<a["started_ns"]<a["ended_ns"]<=b["started_ns"]<b["ended_ns"]
                for a,b in zip(calls,calls[1:])),message)
    statuses = [v["response"]["status"] for v in calls]
    require(200<=statuses[0]<300 and statuses[1]>=400 and statuses[2]==statuses[0],message)
    if dep:
        require(dep in risk["dependencies"] and all(dep in r["witnesses"] for r in rows),message)
        states = [c["independent"]["before"][dep] for c in calls]
        require(len({s["identity"] for s in states})==1 and [s["sha256"] for s in states]==expected,message)
    else:
        require(statuses==expected,message)


def quality(ctx,raw,observed):
    metrics = {}
    more = raw.get("measure",{})
    fields(more,special(ctx))
    fields(raw.get("trials",{}),[k for k,v in more.items() if v.get("kind")=="validation"])
    for key,condition in ctx.data["nonfunctional-requirements"].items():
        if key in more:
            item = more[key]
            require(item["run"]==raw["runtime"]["id"] and item["samples"] and string(item["method"]) and
                    item["unit"]==condition["unit"],"V07 sample "+key)
            values = item["samples"]
            samples.percentile(values,95)
            require(len(values)>=3 and item["statistic"] in ("min","max","mean","p95","p99"),"V07 statistic "+key)
            value = {"min":min(values),"max":max(values),"mean":sum(values)/len(values),
                     "p95":samples.percentile(values,95),"p99":samples.percentile(values,99)}[item["statistic"]]
            require(value==item["value"],"V07 recomputed metric differs "+key)
        elif key=="Q1":
            value = max(v["elapsed_ns"] for v in observed.values())/1e9
        elif key=="Q2":
            value = sum(bool(set(json.loads(v["response"]["body"]))-{"code","message","request_id"})
                        for v in raw["runtime"]["calls"].values()
                        if v["response"]["status"]>=400 and v["response"]["body"])
        else:
            require(key=="Q3","V07 unmapped metric")
            calls = raw["runtime"]["calls"]
            value = 100*sum(v["request_id"]==calls[k]["response"]["headers"]["X-Request-Id"]
                            for k,v in observed.items())/len(calls)
        target = condition["target"]
        require(type(value) in (int,float) and {"<=":value<=target,">=":value>=target,"=":value==target}[condition["op"]],
                "V07 budget failed "+key)
        metrics[key] = dict(expected=condition,value=value)
    for key,risk in ctx.data["risk-register"].items():
        if key in more:
            item = more[key]
            require(item["run"]==raw["runtime"]["id"] and string(item["trigger"]) and
                    item["before"]!=item["during"] and item["before"]==item["restored"] and
                    item["before"] is not None and item["verified"] is True,"V08 risk recovery "+key)
            if item.get("kind")=="validation":
                proof = trial(ctx,raw["runtime"],risk,item,raw["trials"][key])
                item = dict(item,independent=proof)
            else:
                check_recovery(ctx,raw["runtime"],risk,item,key)
        else:
            require(key=="X1","V08 unmeasured risk")
            item = dict(conflict=raw["runtime"]["conflict"],restored=raw["runtime"]["closed"])
        metrics[key] = dict(expected=risk,observation=item)
    return metrics


def apply(ctx,s,raw,extra):
    results = {}
    if s=="4":
        fields(raw,["plan"])
        ctx.plan = raw["plan"]
        contract = design(ctx,ctx.plan)
        ctx.suite = contract["suite"]
        results.update(contract)
        extend_matrix(ctx.matrix,ctx.suite)
    else:
        keys = ["runtime"]
        if s in "57":
            keys.append("build")
            files = rust.unpack(extra["source.zip"]) if getattr(ctx,"archived",False) else rust.export(ctx.project)
            require(extra["source.zip"]==rust.archive(files),"H02 sealed export differs")
            exe = extra["application.bin"]
            tests = rust.verify(raw["build"],exe,files,ctx.app)
            results["source-manifest"] = rust.hashes(files)
            results["tests"] = tests
            if s=="5":
                keys.append("batches")
                state = batches.walk(ctx)
                require(raw==dict(build=state.raw["build"],runtime=state.raw["runtime"],batches=state.rows)
                        and state.files==files and state.exe==exe,"I10 batch chain or final snapshot differs")
                results.update(batches=state.rows,before=state.before,
                               changes=rust.implementation(ctx.data,ctx.plan,ctx.original,files,tests))
                ctx.ids.update(state.ids-{raw["runtime"]["id"],raw["runtime"]["restart"]["id"]})
                ctx.files,ctx.binary = files,exe
            else:
                require(exe==ctx.binary and files==ctx.files,"H04 rebuilt binary differs")
                require(set(ctx.past)==set(ctx.order[:-1]),"H01 missing acceptance")
        run = raw["runtime"]
        require(run["id"] not in ctx.ids,"V09 reused run ID")
        require(run["restart"]["id"] not in ctx.ids,"S08 reused restart")
        ctx.ids.update([run["id"],run["restart"]["id"]])
        observed,perf = live.lifecycle(run,ctx.binary,ctx.suite,load_plan(ctx) if s in "67" else None)
        results["observations"] = observed
        if perf:
            results["performance"] = perf
            results["load-plan"] = load_plan(ctx)
        if s in "67" and special(ctx):
            keys.extend(["measure","trials"])
        if s=="7":
            if ctx.plan:
                keys.append("drill")
            results["recovery"] = recovery.verify(ctx.plan or {"interfaces":{},"shared_files":[]},
                    raw.get("drill",{}),run["id"],run["calls"],ctx.suite)
        fields(raw,keys)
        results["lifecycle"] = {k:run[k] for k in ("id","binary","listener","pid","conflict","invalid","port_error","startup_ns","shutdown_ns","exit","closed")}
        if s in "67" or s=="3" and ctx.mandate["scope"]=="skeleton":
            results["quality"] = quality(ctx,raw,observed)
        prior = set().union(*(set(v.get("observations",{})) for v in ctx.past.values()))
        from acceptance_core import cumulative
        results["regression"] = dict(cumulative(prior,observed,ctx.suite,"V09"),run_id=run["id"])
        if s=="7":
            results["handoff"] = handoff(ctx)
            results["reproduction"] = dict(accepted=sha(ctx.binary),source=digest(rust.hashes(ctx.files)),
                                           baseline=sha(ctx.initial))
    results["skill-execution"] = delivery_methods.jobs(s,results,ctx,raw,ctx.suite)
    return results

"""Stage-specific acceptance derived from original artifacts, including cumulative replay."""
import json
from pathlib import Path
import re
from types import SimpleNamespace

import delivery_contract as contracts
import delivery_runtime as live
import delivery_build as rust
from gate_checks import digest, fields, read, require, safe_path, string
from requirement_model import draft as initial
from requirement_report import Graph,table,text
from requirements import dump,sha

TITLES = {"3":"项目真实启动与服务基线验证报告","4":"项目模块设计、接口契约与测试设计规范",
          "5":"项目功能实现与开发验证报告","6":"项目行为、真实依赖与累计回归验证报告","7":"项目最终验收与交付报告"}
RULES = {
    "3":("S","制品与监听地址 非法配置与冲突 状态与时限 JSON响应 请求关联 缓存与媒体类型 方法限制 优雅关闭与端口回收"),
    "4":("D","模块和变更范围 字段约束 实际请求路径 身份与拒绝 成败样例 用例及字段覆盖 OpenAPI与追溯"),
    "5":("I","干净源码 锁定构建 架构和质量 原有测试 变更范围 入口与锚点 实现测试 逐文件预算 先失败后通过 累计用例"),
    "6":("V","真实进程 身份输入 状态和字段 独立读回 依赖身份 副作用与恢复 非功能指标 风险验证 全量回归"),
    "7":("H","前序证据 全量源码 封存重建 制品一致 架构和测试 累计复验 风险与恢复 交付清单 交付边界"),
}
METHODS = {"3":["end-to-end-testing","observability-validation"],
           "4":["openapi-spec-generation","api-to-testcase-generator"],
           "5":["batch-code-implementation","pilot-test-driven-development","regression-impact-analysis"],
           "6":["end-to-end-testing","dependency-integration-testing","observability-validation","regression-impact-analysis"],
           "7":["release-readiness-review","regression-impact-analysis","documentation"]}


def assist(stage):
    refs = Path(__file__).resolve().parents[1]/"references"
    registry = read(refs/"delivery-methods.json")
    require(digest(registry)=="1a047e0670e7f1ac1e32174656005a817ce4eb2473c04f993d0b55e2af63007c",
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


def red_suite(ctx):
    result = dict(live.HEALTH)
    for fid in ctx.plan["interfaces"]:
        case = next(v for v in ctx.suite.values() if v.get("feature")==fid and v["status"]<300)
        result[fid+"-red"] = live.probe(case["method"],case["path"],404,"NOT_FOUND",body=case["body"])
    return result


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


def capture(ctx,s):
    assist(s)
    raw,extra = {},{}
    if s=="4":
        raw["plan"] = read(safe_path(ctx.root,"delivery-plan.json"))
        return raw,extra
    if s in "57":
        files = rust.export(ctx.project)
        if s=="5":
            rust.implementation(ctx.data,ctx.plan,ctx.original,files,None)
            raw["red"] = live.execute(ctx.initial,red_suite(ctx))
        else:
            require(files==ctx.files,"H02 source changed since acceptance")
        raw["build"],exe = rust.build(files,ctx.app)
        extra["application.bin"] = exe
        extra["source.zip"] = rust.archive(files)
    else:
        exe = ctx.binary
    if s=="5":
        rust.implementation(ctx.data,ctx.plan,ctx.original,files,
                            rust.verify(raw["build"],exe,files,ctx.app))
    observer = None
    if any(v.get("observe") for v in ctx.suite.values()):
        observer = safe_path(ctx.project,"acceptance/observer.py")
    raw["runtime"] = live.execute(exe,ctx.suite,observer)
    if s in "67" and special(ctx):
        raw["measure"] = live.observe(safe_path(ctx.project,"acceptance/measure.py"),dict(
            run=raw["runtime"]["id"],observed=raw["runtime"]["calls"],targets=special(ctx)))
    return raw,extra


def quality(ctx,raw,observed):
    metrics = {}
    more = raw.get("measure",{})
    fields(more,special(ctx))
    for key,condition in ctx.data["nonfunctional-requirements"].items():
        if key in more:
            item = more[key]
            require(item["run"]==raw["runtime"]["id"] and item["samples"] and string(item["method"]) and
                    item["value"] in item["samples"] and item["unit"]==condition["unit"],"V07 sample "+key)
            value = item["value"]
        elif key=="Q1":
            value = max(v["elapsed_ns"] for v in observed.values())/1e9
        elif key=="Q2":
            value = 0  # live.validate checked the exact rejection envelope.
        else:
            require(key=="Q3","V07 unmapped metric")
            value = 100  # Every response ID was checked and is distinct.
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
        findings = {"openapi-spec-generation":contract["openapi"]["paths"],
                    "api-to-testcase-generator":contract["mapping"]}
    else:
        keys = ["runtime"]
        if s in "57":
            keys.append("build")
            files = rust.export(ctx.project)
            require(extra["source.zip"]==rust.archive(files),"H02 sealed export differs")
            exe = extra["application.bin"]
            tests = rust.verify(raw["build"],exe,files,ctx.app)
            results["source-manifest"] = rust.hashes(files)
            results["tests"] = tests
            if s=="5":
                keys.append("red")
                results["changes"] = rust.implementation(ctx.data,ctx.plan,ctx.original,files,tests)
                results["before"] = live.validate(raw["red"],ctx.initial,red_suite(ctx))
                require(raw["red"]["id"] not in ctx.ids,"I09 reused red observation")
                ctx.ids.add(raw["red"]["id"])
                ctx.files,ctx.binary = files,exe
            else:
                require(exe==ctx.binary and files==ctx.files,"H04 rebuilt binary differs")
                require(set(ctx.past)==set(ctx.order[:-1]),"H01 missing acceptance")
        run = raw["runtime"]
        require(run["id"] not in ctx.ids,"V09 reused run ID")
        ctx.ids.add(run["id"])
        observed = results["observations"] = live.validate(run,ctx.binary,ctx.suite)
        if s in "67" and special(ctx):
            keys.append("measure")
        fields(raw,keys)
        results["lifecycle"] = {k:run[k] for k in ("id","binary","listener","pid","conflict","invalid","exit","closed")}
        if s in "67" or s=="3" and ctx.mandate["scope"]=="skeleton":
            results["quality"] = quality(ctx,raw,observed)
        prior = set().union(*(set(v.get("observations",{})) for v in ctx.past.values()))
        require(prior<=set(observed),"V09 incomplete cumulative replay")
        results["regression"] = dict(prior=sorted(prior),current=sorted(observed),run_id=run["id"])
        findings = {
            "end-to-end-testing":observed,
            "observability-validation":{cid:[x["request_id"],x["elapsed_ns"]] for cid,x in observed.items()},
            "batch-code-implementation":results.get("changes"),
            "pilot-test-driven-development":dict(before=results.get("before"),after=observed),
            "dependency-integration-testing":dict(inventory=ctx.data["external-dependencies"],receipts={
                k:v["after"] for k,v in run["calls"].items() if v["after"]}),
            "regression-impact-analysis":results["regression"],
            "release-readiness-review":dict(stages=list(ctx.past),recovery=results.get("quality"),authorized=False),
            "documentation":dict(name=ctx.app,command="cargo run --locked -p "+ctx.app,
                                 rollback="保留前一已验收版本与数据恢复点，部署前另行验证切换条件"),
        }
    evidence = {}
    for key,entry in assist(s).items():
        require(findings[key],"empty method result "+key)
        evidence[key] = dict(skill_sha256=entry["sha256"],methods={k:digest(v) for k,v in entry["sections"].items()},
                             input_sha256=digest([ctx.mandate,ctx.matrix,raw]),result=findings[key],
                             output_sha256=digest(findings[key]))
    results["skill-execution"] = evidence
    return results

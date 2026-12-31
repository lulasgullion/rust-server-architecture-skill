"""Typed inputs and acceptance checks for planning a new Rust service, before Cargo scaffolding."""
import re
import unicodedata
from decimal import Decimal

from gate_checks import count, fields, ids, number, require, string, texts

GATES = dict(zip((f"N{i:02}" for i in range(1, 21)),
                 "项目基础信息 建设目标 需求完整性 需求一致性 功能覆盖 模块完整性 用户角色覆盖 用例覆盖 输入输出完整性 数据需求 "
                 "副作用完整性 外部依赖 技术选型 非功能需求 容量规划 风险管理 图表完整性 需求追溯 辅助方法执行 交付完整性".split()))
INPUTS = ("project-profile project-scope functional-requirements nonfunctional-requirements modules roles "
          "use-cases data-entities external-dependencies technology-selection capacity-plan risk-register "
          "unresolved-items").split()
HEALTH = "初始化独立 Rust 服务，验证健康响应、错误方法和请求标识。"


def draft(mandate):
    """The built-in scope is limited to existing template behavior. All thresholds are plans."""
    app = mandate["name"]
    public = "公开访问，不需要身份凭据"
    stable = "未修改应用状态"
    plan = {
        "project-profile": dict(name=app, owner=mandate["owner"], mode=mandate["mode"],
                                destination=mandate["destination"], scope=mandate["scope"],
                                revision=mandate["revision"], background="为新服务建立可运行和可回归的起点",
                                terms={"请求标识": "由服务生成并写入响应头与正文的关联标识"},
                                architecture="由应用入口装配 Axum 路由，使用共享协议和运行时库，保持应用模块私有",
                                constraints={"K1": "使用 Rust 与 Cargo 锁定的工作区依赖"}),
        "project-scope": dict(goals={"G1": dict(objective=HEALTH, measure="启动后正例与拒绝用例全部符合预期")},
                              excluded=["生产部署与放量"], decisions=[]),
        "modules": {"M1": dict(name="服务入口", responsibility="接收健康探测并生成统一协议响应",
                               depends=[], acceptance="实际监听地址可达，健康路由返回约定结构，错误方法被拒绝")},
        "roles": {"R1": dict(name="健康探测客户端", permissions=[public])},
        "functional-requirements": {"F1": dict(title="获取进程健康状态", module="M1", goal="G1",
            sources=["S0"], description="仅表明进程能响应，不能作为依赖就绪依据", priority=1, batch=1,
            role="R1", permission=public, protected=False, method="GET", path="/health",
            inputs="无请求体", outputs="code、data.status、request_id 和 X-Request-Id",
            entities=[], dependencies=[], effects=[], recovery="只读，调用失败后可重试",
            acceptance="GET 返回健康状态，POST 返回 405，响应头与正文中的请求标识一致")},
        "use-cases": {
            "C1": dict(feature="F1", kind="success", given="服务已监听隔离地址", request="GET /health",
                       steps=["不带凭据发起请求", "比较状态码、响应体和请求标识"], status=200,
                       expected="code=OK 且 data.status=ok", before=stable, after=stable, effects=[],
                       readback="响应头 X-Request-Id 与正文 request_id 相等且非空"),
            "C2": dict(feature="F1", kind="rejection", given="服务已监听隔离地址", request="POST /health",
                       steps=["向只读入口提交 POST", "核对拒绝结果及请求标识"], status=405,
                       expected="code=METHOD_NOT_ALLOWED 且没有 data", before=stable, after=stable, effects=[],
                       readback="检查拒绝响应的请求标识与 Allow 头中的 GET"),
            "C404": dict(feature="F1", kind="rejection", given="未注册模板测试专用路径",
                      request="POST /v1/probe", steps=["访问测试专用路由","检查未注册路径的拒绝响应"],
                      status=404, expected="code=NOT_FOUND", before=stable, after=stable, effects=[],
                      readback="检查路由清单及拒绝响应的请求标识")},
        "nonfunctional-requirements": {
            "Q1": dict(category="performance", metric="健康检查响应时限", op="<=", target=10, unit="s",
                       modules=["M1"], verify="用设置十秒超时的客户端发起健康探测"),
            "Q2": dict(category="security", metric="拒绝响应泄露内部诊断次数", op="=", target=0, unit="次",
                       modules=["M1"], verify="逐条比对拒绝响应字段与允许清单"),
            "Q3": dict(category="reliability", metric="正反例请求标识一致率", op="=", target=100, unit="%",
                       modules=["M1"], verify="逐请求比较头部和正文标识，统计相同比例")},
        "data-entities": {}, "external-dependencies": {},
        "technology-selection": {"T1": dict(area="服务端工程", constraints=["K1"], selected="Rust + Axum",
            alternatives=[], fixed=True, basis="沿用委托指定的 Rust 模板与框架，减少初始化差异",
            cost="依赖对应 Rust 工具链和锁定的依赖版本", verify="用锁文件构建并运行应用包测试")},
        "capacity-plan": dict(reason="仅交付工程骨架，未承诺部署容量，不推断实测吞吐"),
        "risk-register": {"X1": dict(module="M1", dependencies=[], trigger="配置地址已被占用",
            impact=3, probability=2, owner="工程维护者", mitigation="在隔离环境分配独立端口",
            recovery="释放冲突资源或更新监听地址后重启", verify="验证冲突时启动失败并在恢复后重新探测")},
        "unresolved-items": {}
    }
    if mandate["scope"] == "service":
        plan["capacity-plan"] = dict(peak_rps=None, concurrency=None, instances=None, instance_rps=None,
                                     reserve_percent=None, basis="", validate="")
    return plan


def records(rows, prefix, keys, labels, *, empty=False):
    require(type(rows) is dict and (empty or rows), f"missing {prefix} records")
    for key, row in rows.items():
        require(re.fullmatch(prefix+r"[A-Za-z0-9_-]+", key), f"invalid ID {key}")
        fields(row, keys.split())
        texts(row, labels)
        yield key, row


def refs(seq, pool, name, required=False):
    items = ids(seq, name)
    require((not required or items) and items <= set(pool), f"missing or unknown {name}: {items-set(pool)}")
    return items


def unique_values(values, description):
    require(len(values) == len(set(values)), "conflict: "+description)


def normalize(text):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",text).casefold()).strip("。.!！")


def conflicts(sources,decisions):
    """Flag opposite unqualified assertions, keeping the source IDs for review."""
    statements = {}
    for source,line in sources.items():
        if source=="S0":
            continue
        for phrase in re.split(r"[。；;\n]",line):
            match = re.fullmatch(r"(.*?)(不允许|禁止|不得|不支持|必须|允许|支持)(.+)",normalize(phrase))
            if not match:
                continue
            key = match[1]+match[3]
            positive = match[2] in ("必须","允许","支持")
            opposites = statements.setdefault(key,{})
            for other in opposites.get(not positive,[]):
                require(any({source,other}<=set(re.findall(r"S[0-9]+",row["conflict"]))
                            for row in decisions),"opposing requirements "+other+" "+source)
            opposites.setdefault(positive,[]).append(source)


def comparable(metric):
    units = {"ms":("time",1),"毫秒":("time",1),"s":("time",1000),"秒":("time",1000),
             "min":("time",60000),"分钟":("time",60000),"B":("bytes",1),
             "KiB":("bytes",1024),"MiB":("bytes",1048576)}
    dimension,scale = units.get(metric["unit"],(metric["unit"],1))
    return (normalize(metric["metric"]),dimension),Decimal(str(metric["target"]))*scale


def validate(data, mandate):
    gate = "N01"
    try:
        fields(data, INPUTS)
        p, scope, features, metrics, modules, roles, cases, entities, deps, decisions, capacity, risks, issues = (
            data[k] for k in INPUTS)
        fixed = "name destination owner scope mode revision".split()
        fields(p, fixed + ["background", "terms", "architecture", "constraints"])
        require(all(p[k] == mandate[k] for k in fixed), "project binding changed")
        texts(p, "name destination owner revision background architecture")
        require(p["scope"] in ("skeleton", "service") and p["mode"] in ("personal", "enterprise"), "mode/scope")
        for key in ("terms", "constraints"):
            require(type(p[key]) is dict and p[key], "missing "+key)
            for k, value in p[key].items():
                string(k)
                string(value)
        require(all(re.fullmatch(r"K[A-Za-z0-9_-]+", key) for key in p["constraints"]),
                "technical constraint IDs must begin with K")
        limit = p["constraints"].get("K_BODY_BYTES", "4096")
        require(re.fullmatch("[1-9][0-9]{3,6}",limit) and 1024 <= int(limit) <= 1048576,
                "K_BODY_BYTES must be 1024..1048576")
        gate = "N02"
        fields(scope, ("goals", "excluded", "decisions"))
        goals = scope["goals"]
        list(records(goals, "G", "objective measure", "objective measure"))
        require(ids(scope["excluded"], "excluded"), "describe excluded scope")
        require(type(scope["decisions"]) is list, "expected conflict decisions")
        gate = "N03"
        covered = set()
        for fid, f in records(features, "F",
                "title description sources goal module priority batch role permission protected method path inputs outputs "
                "entities dependencies effects recovery acceptance", "title description acceptance"):
            covered |= refs(f["sources"], mandate["sources"], "source", True)
            require(count(f["batch"], 1) and count(f["priority"], 1) and f["priority"] <= 3, fid+" plan")
        require(covered == set(mandate["sources"]), "missing brief lines "+str(set(mandate["sources"])-covered))
        if p["scope"] == "service":
            require(any(set(f["sources"])-{"S0"} for k,f in features.items() if k != "F1"),
                    "service requires concrete features beyond template health")
        gate = "N04"
        for decision in scope["decisions"]:
            fields(decision, ("conflict", "resolution", "basis"))
            texts(decision, "conflict resolution basis")
        unique_values([(f["method"], re.sub(r"\{[^/{}]+\}", "{}", f["path"]))
                       for f in features.values()], "duplicate HTTP operation")
        unique_values([v["title"] for v in features.values()], "duplicate feature title")
        require(not set(scope["excluded"]).intersection({x["objective"] for x in goals.values()} |
                {f[k] for f in features.values() for k in ("title", "description")}), "included and excluded")
        conflicts(mandate["sources"],scope["decisions"])
        exclusions = {normalize(x) for x in scope["excluded"]}
        require(not any(normalize(f["title"]) in exclusions or normalize(f["description"]) in exclusions
                        for f in features.values()), "scope contradiction")
        unique_values([normalize(d["conflict"]) for d in scope["decisions"]], "conflicting resolutions")
        for d in scope["decisions"]:
            require(normalize(d["resolution"]) != normalize(d["conflict"]), "unresolved conflict")
        gate = "N05"
        require(set(goals) == {f["goal"] for f in features.values()}, "unmapped goal")
        require(set(modules) == {f["module"] for f in features.values()}, "unmapped module")
        gate = "N06"
        for mid, mod in records(modules, "M", "name responsibility depends acceptance", "name responsibility acceptance"):
            refs(mod["depends"], modules, mid+" dependencies")
        unique_values([m["name"] for m in modules.values()], "duplicate module")
        first = {m:min(f["batch"] for f in features.values() if f["module"] == m) for m in modules}
        for mid, mod in modules.items():
            require(all(first[parent] <= first[mid] for parent in mod["depends"]), mid+" unavailable prerequisite")
        pending = set(modules)
        while pending:
            ready = {m for m in pending if pending.isdisjoint(modules[m]["depends"])}
            require(ready, "cyclic modules "+str(sorted(pending)))
            pending -= ready
        batches = sorted({f["batch"] for k,f in features.items() if k != "F1"})
        require(batches == list(range(1,len(batches)+1)), "development batch gap")
        gate = "N07"
        for rid, role in records(roles, "R", "name permissions", "name"):
            require(ids(role["permissions"], rid+" permissions"), "empty permissions")
        require(set(roles) == {f["role"] for f in features.values()}, "missing or unused role")
        for fid, f in features.items():
            require(type(f["protected"]) is bool and f["permission"] in roles[f["role"]]["permissions"],
                    fid+" permission not assigned")
        gate = "N08"
        groups = {k:[] for k in features}
        for cid, c in records(cases, "C", "feature kind given request steps status expected before after effects readback",
                              "given"):
            require(c["feature"] in features and c["kind"] in ("success", "rejection"), cid+" kind/feature")
            require(ids(c["steps"], "steps"), cid+" steps")
            groups[c["feature"]].append(c)
        for fid, group in groups.items():
            require({c["kind"] for c in group} == {"success", "rejection"}, fid+" missing success or rejection")
            unique_values([(c["given"], c["request"]) for c in group], fid+" duplicate scenario")
            if features[fid]["protected"]:
                require(any(c["status"] in (401,403) for c in group), fid+" missing denied access")
        gate = "N09"
        for fid, f in features.items():
            texts(f, "inputs outputs method path")
            require(fid=="F1" or not (f["method"]=="POST" and re.fullmatch(
                re.sub(r"\\\{[^/]+?\\\}", "[^/]+", re.escape(f["path"])), "/health")),"reserved probe POST /health")
            require(fid=="F1" or f["path"]!="/v1/probe","reserved probe path")
            require(f["method"] in ("GET","POST","PUT","PATCH","DELETE","HEAD","OPTIONS") and
                    re.fullmatch(r"/[^\s?#]*", f["path"]), fid+" HTTP entry")
        for cid, c in cases.items():
            texts(c, "request expected")
            low, high = (200,299) if c["kind"] == "success" else (400,599)
            require(count(c["status"], low) and c["status"] <= high, cid+" HTTP status")
        gate = "N10"
        used = set()
        for fid, f in features.items():
            used |= refs(f["entities"], entities, fid+" entities")
        require(set(entities) == used, "unmapped entities")
        for eid, e in records(entities, "E", "name module source lifecycle relations", "name source lifecycle", empty=True):
            require(e["module"] in modules and type(e["relations"]) is dict, eid+" ownership")
            for dest, relation in e["relations"].items():
                require(dest in entities, eid+" unknown relation")
                string(relation)
        for fid,f in features.items():
            allowed = {f["module"], *modules[f["module"]]["depends"]}
            require(all(entities[e]["module"] in allowed for e in f["entities"]),
                    fid+" undeclared entity owner dependency")
        gate = "N11"
        for fid, group in groups.items():
            f = features[fid]
            string(f["recovery"])
            effects = ids(f["effects"], fid+" effects")
            observed = set()
            for c in group:
                texts(c, "before after readback")
                actual = refs(c["effects"], effects, fid+" case effects")
                if c["kind"] == "rejection":
                    require(not actual and c["before"] == c["after"], fid+" rejected state change")
                else:
                    require(actual or c["before"] == c["after"], fid+" undeclared write")
                    observed |= actual
            require(effects == observed, fid+" missing effect verification")
        gate = "N12"
        used = set()
        for fid, f in features.items():
            used |= refs(f["dependencies"], deps, fid+" dependencies")
        require(set(deps) == used, "unmapped external dependency")
        for did, d in records(deps, "D", "name purpose prerequisite failure recovery probe",
                              "name purpose prerequisite failure recovery probe", empty=True):
            require(d["failure"] != d["recovery"], did+" vague recovery")
        gate = "N13"
        mapped = set()
        for tid, t in records(decisions, "T", "area constraints selected alternatives fixed basis cost verify",
                             "area selected basis cost verify"):
            mapped |= refs(t["constraints"], p["constraints"], tid+" constraints", True)
            options = ids(t["alternatives"], tid+" alternatives")
            require(type(t["fixed"]) is bool and (options or t["fixed"]) and t["selected"] not in options,
                    tid+" need distinct alternatives or fixed constraint")
        require(mapped == set(p["constraints"]), "unaddressed technology constraints")
        gate = "N14"
        categories = {m:set() for m in modules}
        for qid, q in records(metrics, "Q", "category metric op target unit modules verify", "category metric unit verify"):
            require(q["op"] in ("<=", ">=", "=") and number(q["target"]) and q["target"] >= 0 and
                    (q["unit"] != "%" or q["target"] <= 100), qid+" invalid metric")
            for mid in refs(q["modules"], modules, qid+" metric scope", True):
                categories[mid].add(q["category"])
        for mid, cats in categories.items():
            require({"performance", "security", "reliability"} <= cats, mid+" missing quality target")
        for key,left in metrics.items():
            for other,right in metrics.items():
                if key == other or not set(left["modules"]).intersection(right["modules"]):
                    continue
                a,lo = comparable(left)
                b,hi = comparable(right)
                if a == b:
                    require(left["op"] == "<=" or right["op"] == ">=" or lo <= hi,
                            "incompatible thresholds "+key+" "+other)
        gate = "N15"
        if p["scope"] == "skeleton":
            fields(capacity, ("reason",))
            string(capacity["reason"])
        else:
            fields(capacity, "peak_rps concurrency instances instance_rps reserve_percent basis validate".split())
            texts(capacity, "basis validate")
            require(all(count(capacity[k],1) for k in ("instances", "concurrency", "peak_rps", "instance_rps"))
                    and count(capacity["reserve_percent"]) and capacity["reserve_percent"] < 100, "invalid capacity")
            require(capacity["concurrency"]<=64,"local runner supports up to 64 clients")
            require(capacity["instances"]*capacity["instance_rps"]*(100-capacity["reserve_percent"]) >=
                    capacity["peak_rps"]*100, "insufficient estimated headroom")
        gate = "N16"
        tracked = set()
        for xid, x in records(risks, "X", "module dependencies trigger impact probability owner mitigation recovery verify",
                              "trigger owner mitigation recovery verify"):
            require(x["module"] in modules and all(count(x[k],1) and x[k] <= 5 for k in ("impact","probability")),
                    xid+" invalid risk")
            for dep in refs(x["dependencies"], deps, xid+" dependencies"):
                tracked.add((x["module"], dep))
        require(set(modules) == {x["module"] for x in risks.values()}, "missing module risks")
        require(tracked == {(f["module"], d) for f in features.values() for d in f["dependencies"]},
                "external risk coverage")
        gate = "N20"
        for key, issue in records(issues, "I", "issue blocking subject owner action", "issue owner action", empty=True):
            require(issue["blocking"] is False and issue["subject"] in (modules | features | cases | risks),
                    "blocked or unbound open issue "+key)
        template = draft(mandate)
        if p["scope"] == "skeleton":
            require(data == template, "changed skeleton, prepare a service mandate")
        else:
            require(features["F1"] == template["functional-requirements"]["F1"] and all(
                cases[k] == c for k,c in template["use-cases"].items()), "baseline health contract changed")
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError(f"{gate} {GATES[gate]}: {exc}") from exc


def criteria(data):
    rows = {k:dict(subject=k, standard=r["acceptance"], method="核对下属用例、实测结果与独立读回")
            for table in ("modules","functional-requirements") for k,r in data[table].items()}
    for rule in rows.values():
        rule.update(required_cases=[], required_percent=100, allowed_failures=0)
    for cid, c in data["use-cases"].items():
        feature = c["feature"]
        module = data["functional-requirements"][feature]["module"]
        for parent in (feature, module):
            rows[parent]["required_cases"].append(cid)
        rows[cid] = dict(subject=cid, standard=c["expected"], status=c["status"], method=c["readback"],
                         state=c["after"], effects=c["effects"])
    return {"A-"+k:v for k,v in rows.items()}

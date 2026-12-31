"""Executable stage-two methods. Instructions are read as data, never as programs."""
from collections import defaultdict
from pathlib import Path
import re
import tomllib

from engineering_scripts import TASKS
from gate_checks import digest, fields, read, require, safe_path
from requirements import sha

REF = Path(__file__).resolve().parents[1]/"references"
REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"
PURPOSE = dict(app="装配路由与监听入口", runtime="接收关闭信号", web="提取请求与转换 HTTP 错误",
               validation="规范化和校验 DTO", infra="隔离资源池约束", tooling="实施架构和质量检查")
USES = dict(axum="路由、响应及提取器",tokio="异步运行时和信号",serde="数据编解码",serde_json="严格 JSON",
            uuid="请求关联标识",tower="路由行为测试",garde="声明式字段校验",syn="解析 Rust 语法树",toml="读取架构契约")


def instructions():
    spec = read(REF/"engineering-methods.json")
    require(digest(spec) == "f770b0fe4b419408621446b19b02aeac38eeaa7ca4d6767c982cef91db59b26d",
            "E23 changed methods")
    fields(spec, METHODS)
    for name, item in spec.items():
        body = safe_path(REF/"skills",name+"/SKILL.md").read_text("utf8")
        require(sha(body.encode())==item["sha256"],"E23 changed Skill "+name)
        sections = {}
        for heading in item["sections"]:
            depth = "3" if name=="architecture-blueprint-generator" else "2"
            pattern = r"^#{2,3} "+re.escape(heading)+r"\n(.*?)(?=^#{1,"+depth+r"} |\Z)"
            match = re.search(pattern,body,re.M|re.S)
            require(match and match[1].strip(),"E23 missing section "+heading)
            sections[heading] = match[1].strip()
        item["sections"] = sections
    return spec


def workspace(c):
    meta, src, app = c.meta, c.src, c.app
    members = {app:"apps/"+app,"xtask":"xtask",**{"server-"+r:"crates/server-"+r
              for r in ("runtime","web","validation","infra")}}
    packages = {p["name"]:p for p in meta["packages"] if p["source"] is None}
    root = Path(meta["workspace_root"])
    require(root==Path(c.evidence["runs"]["a"]["root"])/"source" and set(packages)==set(members)
            and set(meta["workspace_members"])=={p["id"] for p in packages.values()}, "E06 workspace members")
    rules = tomllib.loads(src["architecture.toml"].decode())["crates"]
    require({r["name"]:r["path"] for r in rules}==members and len(rules)==6, "E06 registered paths")
    crates = {}
    for r in rules:
        k, rel, role = r["name"],r["path"],r["role"]
        p = packages[k]
        kind = "bin" if k in (app,"xtask") else "lib"
        entry = rel+"/src/"+("main" if kind=="bin" else "lib")+".rs"
        require(Path(p["manifest_path"])==root/rel/"Cargo.toml" and entry in src and
                p["edition"]=="2021" and p["publish"]==[] and any(kind in t["kind"] and
                Path(t["src_path"])==root/entry for t in p["targets"]),"E06 crate target "+k)
        crates[k] = dict(path=rel, role=role, version=p["version"], entry=entry, basis=PURPOSE[role],
                         acceptance=f"{entry} 是已登记的 {kind} 目标，依赖限于许可清单，工作区测试通过",
                         allow=r["allow"], direct=sorted(d["name"] for d in p["dependencies"]))
    files, dirs = {}, defaultdict(list)
    for rel, body in sorted(src.items()):
        require(body.strip() and not rel.endswith((".key",".pem",".local",".env")), "E05 invalid file "+rel)
        owner = next((k for k,path in members.items() if rel.startswith(path+"/")),"workspace")
        basis = crates[owner]["basis"] if owner in crates else "独立工作区和工程规范"
        acceptance = "模板摘要一致，名称替换符合清单"
        if rel.startswith("scripts/"):
            basis, acceptance = TASKS[Path(rel).stem], "脚本可执行，语法检查通过，命令与入口一致"
        elif rel.startswith("docs/01-"):
            basis, acceptance = "继承已验收的需求基线", "与 N01–N20 原件逐字节一致"
        elif rel.startswith(".github/"):
            basis, acceptance = "变更时运行质量检查", "引用受控脚本且使用只读权限"
        elif rel.startswith("config/"):
            basis, acceptance = "本机启动配置", "地址与类型化默认值一致，不含凭据"
        elif rel=="docs/module-plan.md":
            basis, acceptance = "明确各模块建设边界", "完整覆盖第一阶段模块及其功能"
        elif rel.endswith(".rs"):
            acceptance = "A001–A012、格式、Clippy 与测试通过，源码摘要一致"
        elif rel.endswith(("Cargo.toml","Cargo.lock")):
            acceptance = "Cargo 锁定解析通过，成员和版本与清单一致"
        files[rel] = dict(sha256=sha(body), owner=owner, basis=basis, acceptance=acceptance)
        for directory in Path(rel).parents:
            dirs[directory.as_posix()].append(rel)
    require(all(r in dirs for r in ("apps","crates","xtask","docs","scripts","config",".cargo")),"E11 layout")
    return {"workspace-manifest":dict(members=members,edition="2021",resolver="2"),
            "crate-inventory":crates,"directory-manifest":dict(dirs),"source-file-manifest":dict(files=files)}


def dependencies(c):
    lock = tomllib.loads(c.src["Cargo.lock"].decode())
    require(lock["version"]==4, "E09 lock format")
    key = lambda p:p["name"]+"@"+p["version"]
    packages = {p["id"]:p for p in c.meta["packages"]}
    ids = {i:key(p) for i,p in packages.items()}
    locked = {key(p):p for p in lock["package"]}
    nodes = {n["id"]:n for n in c.meta["resolve"]["nodes"]}
    require(set(nodes)==set(ids) and set(locked)==set(ids.values()) and
            len(locked)==len(ids)==len(lock["package"]), "E09 metadata differs from Cargo.lock")
    used, versions = defaultdict(list), defaultdict(list)
    direct, features, inventory = {}, {}, {}
    for i,node in nodes.items():
        for dep in node["dependencies"]:
            used[dep].append(ids[i])
        versions[packages[i]["name"]].append(packages[i]["version"])
    crates = c.out["crate-inventory"]
    for i,p in packages.items():
        k, name, node = ids[i],p["name"],nodes[i]
        row = locked[k]
        local = name in crates
        require(p["source"]==row.get("source")== (None if local else REGISTRY) and
                (local or (used[i] and re.fullmatch("[a-f0-9]{64}",row.get("checksum","")))), "E08 source "+k)
        actual = {ids[dep] for dep in node["dependencies"]}
        expected = {x.replace(" ","@") if " " in x else x+"@"+versions[x][0] for x in row.get("dependencies",[])}
        require(actual==expected, "E09 lock edges "+k)
        basis = crates[name]["basis"] if local else USES.get(name,"传递依赖，供 "+", ".join(sorted(used[i]))+" 使用")
        inventory[k] = dict(name=name,version=p["version"],source=p["source"] or crates[name]["path"],
                            checksum=row.get("checksum"),used_by=sorted(used[i]),dependencies=sorted(actual),
                            basis=basis, acceptance="锁定解析匹配版本、来源、依赖边及"+("成员路径" if local else "包校验值"))
        features[k] = sorted(node["features"])
        if local:
            direct[name] = []
            for d in p["dependencies"]:
                matches = [j for j in node["dependencies"] if packages[j]["name"]==d["name"]]
                require(len(matches)==1 and d["source"]==packages[matches[0]]["source"] and
                        set(d["features"])<=set(nodes[matches[0]]["features"]), "E08 feature "+d["name"])
                direct[name].append(dict(package=ids[matches[0]],requirement=d["req"],kind=d["kind"] or "normal",
                                         target=d["target"], optional=d["optional"],default=d["uses_default_features"],
                                         requested=d["features"],alias=d["rename"]))
    return {"dependency-inventory":inventory,"feature-matrix":dict(declarations=direct,resolved=features,
            multiple={k:sorted(v) for k,v in versions.items() if len(v)>1})}


def architecture(c):
    graph = {k:[d for d in r["direct"] if d in c.out["crate-inventory"]]
             for k,r in c.out["crate-inventory"].items()}
    modules = {}
    for mid,m in c.data["modules"].items():
        features = {i:f for i,f in c.data["functional-requirements"].items() if f["module"]==mid}
        resources = sorted({d for f in features.values() for d in f["dependencies"]})
        modules[mid] = dict(**m,features=list(features),resources=resources,
                            boundary="apps/"+c.app+"/src/"+("http.rs" if mid=="M1" else "modules/mod.rs"),
                            stage2="健康入口" if mid=="M1" else "预留私有模块边界",
                            criterion="规划清单包含职责与依赖，入口可达" if mid=="M1" else "仅保留边界，不向路由注册未实现接口")
    return {"architecture-model":dict(graph=graph,modules=modules,design=c.data["project-profile"]["architecture"])}


def review(c):
    crates = c.out["crate-inventory"]
    pending = dict(c.out["architecture-model"]["graph"])
    layers = []
    while pending:
        ready = sorted(k for k,v in pending.items() if set(v).isdisjoint(pending))
        require(ready, "E07 crate cycle")
        layers.append(ready)
        for k in ready:
            del pending[k]
            require(set(crates[k]["direct"])<=set(crates[k]["allow"]),"E07 forbidden edge "+k)
    require(not any(b"todo!(" in v or b"unimplemented!(" in v for k,v in c.src.items()
                    if k.startswith(("apps/","crates/")) and k.endswith(".rs")), "E07 unfinished implementation")
    return {"architecture-rules":dict(layers=layers,policy=sha(c.src["architecture.toml"]),
            gates=[f"A{i:03}" for i in range(1,13)], command="cargo xtask architecture", evidence="a-architecture.stdout")}


def tokens(c, gate, rel, *markers):
    source = c.src[rel].decode()
    for marker in markers:
        require(marker in source, f"{gate} {rel} missing {marker}")
    return source


def configuration(c):
    main = tokens(c,"E14","apps/"+c.app+"/src/main.rs","bind_address","SocketAddr","VarError::NotPresent",
                  "127, 0, 0, 1","8090","address.parse()?",'std::env::var("SERVICE_BIND_ADDR")')
    require(re.findall(r'env::var\("([^"]+)"\)',main)==["SERVICE_BIND_ADDR"] and
            c.src["config/service.env.example"].splitlines()[-1]==b"SERVICE_BIND_ADDR=127.0.0.1:8090",
            "E14 configuration drift")
    return {"configuration-schema":{"SERVICE_BIND_ADDR":dict(type="SocketAddr",source="进程环境优先，缺失时使用默认值",
             default="127.0.0.1:8090", invalid="监听前失败退出",test=c.evidence["tests"]["E14"])},
            "environment-matrix":{"本机":"缺省使用回环地址，示例需显式导出","隔离测试":"127.0.0.1:0，由操作系统分配端口",
                                  "生产":"不交付实际配置或凭据，部署前由运行环境提供地址"}}


def foundation(c):
    base = "apps/"+c.app+"/src/"
    main = tokens(c,"E13",base+"main.rs","bootstrap::router()","TcpListener::bind","axum::serve")
    tokens(c,"E13",base+"bootstrap.rs","crate::http::router")
    sequence = ['bind_address(std::env', 'bootstrap::router()', 'TcpListener::bind', 'axum::serve',
                'with_graceful_shutdown(server_runtime::shutdown_signal())']
    require(all(step in main for step in sequence) and [main.index(s) for s in sequence]==
            sorted(main.index(s) for s in sequence),"E15 lifecycle order")
    for lib, markers in {"runtime":["ctrl_c()","SignalKind::terminate()"],"validation":["Normalize","garde::Validate"],
                         "infra":["PoolLimits","NonZeroU32"],"web":["ValidatedJson","ApiError","ErrorCode"]}.items():
        tokens(c,"E12","crates/server-"+lib+"/src/lib.rs",*markers)
    limit = int(c.data["project-profile"]["constraints"].get("K_BODY_BYTES","4096"))
    http = tokens(c,"E16",base+"http.rs",'"/health", get(health)',"x-request-id","no-store","Uuid::new_v4",
                  f"DefaultBodyLimit::max({limit})","Success<T>","Failure<")
    tokens(c,"E17",base+"http.rs","ValidatedJson","trim_bounded","deny_unknown_fields")
    errors = {"400":["BAD_REQUEST","VALIDATION_ERROR"],"404":["NOT_FOUND"],"405":["METHOD_NOT_ALLOWED"],
              "413":["PAYLOAD_TOO_LARGE"],"415":["UNSUPPORTED_MEDIA_TYPE"],"其他错误":["REQUEST_FAILED"]}
    require(all(code in http for row in errors.values() for code in row),"E18 errors")
    technical = {}
    for key, (owner,rel,basis,accept) in {
        "lifecycle":("server-runtime","lib.rs","控制优雅退出","Ctrl+C 与 Unix 终止信号进入关闭流程"),
        "transport":(c.app,"http.rs","提供健康探测","GET 200、错误方法 405、未知路径 404"),
        "protocol":("server-web","lib.rs","统一拒绝响应","错误正文与请求标识匹配，不返回成功数据"),
        "input":("server-validation","lib.rs","隔离 DTO 校验","先做字节限制，再规范化并校验字段"),
        "pool":("server-infra","lib.rs","预留资源池类型","连接数非零，不自行创建连接"),
        "configuration":(c.app,"main.rs","控制监听范围","地址非法时在监听前退出"),
        "diagnostics":(c.app,"http.rs","关联请求和响应","请求 ID 一致，拒绝消息不暴露验证器内部细节"),
        "quality":("xtask","main.rs","持续执行架构审查","架构、格式、Clippy 和测试通过"),
    }.items():
        technical[key] = dict(owner=owner,file=c.out["crate-inventory"][owner]["path"]+"/src/"+rel,
                              basis=basis,acceptance=accept,enabled=key!="pool")
    resources = {}
    for key,x in c.data["external-dependencies"].items():
        users = [m for m,v in c.out["architecture-model"]["modules"].items() if key in v["resources"]]
        require(users and x["probe"] and x["failure"] and x["recovery"],"E19 unmapped dependency "+key)
        resources[key] = dict(**x,modules=users,enabled=False,stage="第五阶段实现，第六阶段联调")
        technical[key] = dict(owner="server-infra",file="docs/module-plan.md",basis=x["purpose"],
                              acceptance=x["probe"],enabled=False)
    return {"component-inventory":technical, "infrastructure-plan":dict(resources=resources,connections=0),
            "lifecycle-model":dict(steps=sequence,signals=["Ctrl+C","Unix SIGTERM"],live_check="阶段三"),
            "http-foundation":dict(route="GET /health",limit=limit,success=["code","message","data","request_id"],
                                   chain=["Router","protocol","RequestId","health","Success","X-Request-Id"]),
            "error-catalog":errors,"observability-plan":dict(correlation="UUID v4，正文与 X-Request-Id 一致",
            output="标准输出记录监听地址，标准错误记录请求标识、状态码及退出结果",boundary="未接通外部日志、指标或追踪系统")}


def automation(c):
    ci = c.src[".github/workflows/engineering.yml"].decode()
    scripts = {k:v for k,v in c.src.items() if k.startswith("scripts/")}
    require(set(scripts)=={"scripts/"+k+".py" for k in TASKS} and "contents: read" in ci,"E20 scripts")
    for path,body in scripts.items():
        compile(body,path,"exec")
        if Path(path).stem not in ("recover","reproduce","template"):
            require("python3 "+path in ci, "E20 CI missing "+path)
    return {"recovery-plan":dict(operations=TASKS, events=c.events, restore="保留原有 .git，撤销本次创建的文件和目录",
                                  retry="修复原因后运行 engineering.py recover，复验需求和空目标，再重试失败步骤",
                                  blocked="候选内容变化时使用新修订，禁止覆盖已验收目录")}


def reproducibility(c):
    a,b = c.evidence["runs"].values()
    require(a["binary"]==b["binary"] and a["source"]==b["source"] and a["root"]!=b["root"],"E21 isolated builds")
    return {"toolchain-manifest":c.evidence}


def engineering(c):
    verify = c.data["verification-report"]
    stack = " ".join(t["selected"] for t in c.data["technology-selection"].values()).casefold()
    require(all(name in stack for name in ("rust","axum")),
            "E02 reconcile the Rust + Axum template with the approved technology selection")
    require(len(verify["checks"])==20 and all(v["result"]=="PASS" for v in verify["checks"].values()),
            "E01 baseline not accepted")
    require(all(c.data["project-profile"][k]==c.mandate[k] for k in ("name","mode","destination","revision","scope")),
            "E02 mandate")
    return {"project-profile":c.data["project-profile"],"template-manifest":c.pin,
            "requirements-baseline":dict(**c.bound,checks=verify["checks"],revision=c.mandate["revision"]),
            "engineering-scope":dict(scope=c.data["project-scope"],choices=c.data["technology-selection"],
            route="GET /health", source="apps/"+c.app+"/src/main.rs",planned="后续按契约实现新增用例",
            restore="发布前独立构建，发布失败仅撤销本次写入")}


def documentation(c):
    matrix = c.data["traceability-matrix"]
    forward, inverse = {}, defaultdict(list)
    modules = c.out["architecture-model"]["modules"]
    files = c.out["source-file-manifest"]["files"]
    catalogs = {"file":files, "component":c.out["component-inventory"], "crate":c.out["crate-inventory"],
                "package":c.out["dependency-inventory"]}
    all_targets = {group+"/"+k for group,items in catalogs.items() for k in items}
    shared = "P2-WORKSPACE"
    for cid, row in matrix["forward"].items():
        f = c.data["functional-requirements"][row["feature"]]
        deps = f["dependencies"]
        mid = row["module"]
        boundary = modules[mid]["boundary"]
        selected = ["transport","protocol","diagnostics"] if row["feature"]=="F1" else ["input"]
        if deps:
            selected.append("pool")
        selected.extend(deps)
        owners = {catalogs["component"][k]["owner"] for k in selected} | {c.app}
        paths = {boundary, "docs/module-plan.md", "docs/01-requirements/use-cases.json"}
        paths.update(catalogs["component"][k]["file"] for k in selected)
        packages = [k for k,p in catalogs["package"].items() if p["name"] in owners]
        entries = sorted({"module/"+mid,"feature/"+row["feature"],"case/"+cid,
                          *("subject/"+s for s in row["subjects"]), *("component/"+k for k in selected),
                          *("dependency/"+k for k in deps), *("file/"+k for k in paths),
                          *("crate/"+k for k in owners), *("package/"+k for k in packages)})
        require(mid==f["module"] and boundary in files and set(paths)<=set(files) and
                set(deps)<=set(modules[mid]["resources"]) and row["stages"]["2"]==[shared],
                "E24 invalid case binding "+cid)
        forward[cid] = dict(module=mid,feature=row["feature"],subjects=row["subjects"],
                            obligations=row["stages"],shared=shared,resources=deps,boundary=boundary,
                            targets=entries,acceptance=c.data["use-cases"][cid]["expected"])
        for key in entries:
            inverse[key].append(cid)
    shared_targets = sorted(all_targets-set(inverse))
    for key in shared_targets:
        inverse[key].append(shared)
    shared_row = dict(cases=sorted(forward),targets=shared_targets)
    expected = {(k,cid) for cid,row in forward.items() for k in row["targets"]}
    expected.update((k,shared) for k in shared_targets)
    require(expected=={(k,cid) for k,rows in inverse.items() for cid in rows} and
            set(forward)==set(c.data["use-cases"]) and all_targets<=set(inverse) and
            all(sorted(inverse["subject/"+s])==sorted(cases) for s,cases in matrix["by_subject"].items()),
            "E24 incomplete reverse index")
    return {"traceability-matrix":dict(requirements=c.bound["baseline_sha256"],forward=forward,reverse=dict(inverse),
                                        shared={shared:shared_row},by_subject=matrix["by_subject"],handoff="P3-BASELINE")}


METHODS = {
    "rust-workspace-engineering":workspace,
    "rust-dependency-management":dependencies,
    "architecture-blueprint-generator":architecture,
    "architecture-conformance-review":review,
    "rust-configuration-management":configuration,
    "rust-service-foundation":foundation,
    "engineering-quality-automation":automation,
    "reproducible-build-verification":reproducibility,
    "pilot-project-engineering":engineering,
    "documentation":documentation,
}


def run(c):
    refs = instructions()
    records = {}
    source = digest([c.bound,c.pin,c.evidence,c.meta,c.events])
    for name, apply in METHODS.items():
        result = apply(c)
        require(result and not set(c.out).intersection(result), "E23 invalid method output "+name)
        from acceptance_core import application
        proof = application("2",name,refs[name]["sha256"],
                            {k:digest(v) for k,v in refs[name]["sections"].items()},source,result)
        records[name] = dict(proof, outputs={k+".json":digest(v) for k,v in result.items()},
                             result_sha256=proof["output_sha256"])
        c.out.update(result)
    require(len(records)==10, "E23 incomplete methods")
    c.out["skill-execution"] = records

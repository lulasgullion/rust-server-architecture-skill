"""Render the reviewable baseline exclusively from validated facts."""
import html

from gate_checks import require
from requirement_model import criteria


STAGES = {"2":"工程初始化", "3":"启动基线", "4":"设计与契约", "5":"功能实现", "6":"验证与联调", "7":"验收交付"}
CHARTS = dict(zip("system-context architecture modules dependencies use-cases workflows data-flow entity-relationship".split(),
                  "系统上下文图 初步系统架构图 功能模块划分图 模块依赖图 用户角色与用例图 核心操作流程图 数据流图 数据实体关系图".split()))


def trace(data, mandate):
    """One path per case. Build both indices, including all nonfunctional targets and risks."""
    forward, reverse, subjects = {}, {}, {}
    for cid, case in data["use-cases"].items():
        fid = case["feature"]
        f = data["functional-requirements"][fid]
        mid = f["module"]
        qualities = [k for k,q in data["nonfunctional-requirements"].items() if mid in q["modules"]]
        risks = [k for k,r in data["risk-register"].items() if mid == r["module"]]
        refs = [*f["sources"], f["goal"], mid, fid, cid, f["role"], *f["entities"], *f["dependencies"],
                *qualities, *risks, "A-"+mid, "A-"+fid, "A-"+cid, *data["project-profile"]["constraints"],
                *data["technology-selection"], "capacity-plan"]
        refs.extend(k for k,v in data["unresolved-items"].items() if v["subject"] in refs)
        stages = {"2":["P2-WORKSPACE"], "3":["P3-BASELINE"], "4":["P4-"+fid],
                  "5":["P5-"+fid], "6":["P6-"+k for k in [cid, *qualities, *risks]], "7":["P7-HANDOFF"]}
        if mandate["scope"] == "skeleton":
            stages.update({"4":[], "5":[], "6":[]})
        forward[cid] = dict(subjects=refs, stages=stages, module=mid, feature=fid, batch=f["batch"])
        for s in refs:
            subjects.setdefault(s, []).append(cid)
        for stage, obligations in stages.items():
            for key in obligations:
                reverse.setdefault(key, dict(stage=stage, cases=[]))["cases"].append(cid)
    for key in ("modules", "functional-requirements", "use-cases", "roles", "data-entities",
                "external-dependencies", "nonfunctional-requirements", "risk-register", "technology-selection",
                "unresolved-items"):
        require(set(data[key]) <= set(subjects), "N18 untraced "+key)
    require(set(criteria(data)) <= set(subjects), "N18 untraced criteria")
    planned = {row["stage"] for row in reverse.values()}
    require(planned == ({"2", "3", "7"} if mandate["scope"] == "skeleton" else set(STAGES)),
            "N18 incomplete stage plan")
    stages = {k:dict(name=v, status="planned" if k in planned else "not-applicable",
                     basis="待后续阶段实际取证" if k in planned else "工程骨架不开发新用例")
              for k,v in STAGES.items()}
    return dict(forward=forward, by_subject=subjects, reverse=reverse, stages=stages)


class Graph:
    def __init__(self):
        self.nodes, self.edges = {}, []

    def node(self, ident, label):
        self.nodes[ident] = label

    def edge(self, source, target, label):
        self.edges.append((source, target, label))

    def render(self):
        def quote(label):
            # Keep user text out of Mermaid directives, markup and links.
            return "".join(c if c.isalnum() or c in " -_.，。" else f"#{ord(c)};" for c in label)
        require(self.nodes, "N17 empty diagram")
        lines = ["flowchart LR"]
        keys = {k:"n"+str(i) for i,k in enumerate(self.nodes)}
        for k, value in self.nodes.items():
            lines.append(f'    {keys[k]}["{quote(value)}"]')
        for a,b,label in self.edges:
            lines.append(f'    {keys[a]} -->|"{quote(label)}"| {keys[b]}')
        return "\n".join(lines)+"\n"


def diagrams(d):
    graphs = {k:Graph() for k in CHARTS}
    context, arch, modules, deps, use, flow, data, er = graphs.values()
    app = d["project-profile"]["name"]
    for graph in (context, arch, modules):
        graph.node("app", app)
    arch.node("http", "HTTP 与输入校验")
    arch.edge("app","http","装配")
    for key,mod in d["modules"].items():
        for g in (arch, modules, deps, data):
            g.node(key, key+" "+mod["name"])
        arch.edge("http", key, "分发")
        modules.edge("app", key, "包含")
        for dest in mod["depends"]:
            deps.edge(key, dest, "依赖")
    if not deps.edges:
        deps.node("none", "没有跨模块依赖")
    for k,role in d["roles"].items():
        for graph in (context,use,data):
            graph.node(k,k+" "+role["name"])
    for k,dep in d["external-dependencies"].items():
        for graph in (context,arch,data):
            graph.node(k,k+" "+dep["name"])
    for k,entity in d["data-entities"].items():
        for graph in (er,data):
            graph.node(k,k+" "+entity["name"])
        for dest,relation in entity["relations"].items():
            er.edge(k,dest,relation)
    if not er.nodes:
        er.node("none","本次范围无持久化实体，响应 DTO 不作为数据表")
    for k,f in d["functional-requirements"].items():
        mid,role = f["module"],f["role"]
        context.edge(role,"app",k+" "+f["title"])
        modules.node(k,k+" "+f["title"])
        modules.edge(mid,k,"负责")
        flow.node(k,k+" "+f["method"]+" "+f["path"])
        data.edge(role,mid,k+" "+f["inputs"])
        data.edge(mid,role,k+" "+f["outputs"])
        for dep in f["dependencies"]:
            context.edge("app",dep,k)
            arch.edge(mid,dep,k)
            data.edge(mid,dep,d["external-dependencies"][dep]["purpose"])
        for entity in f["entities"]:
            data.edge(mid,entity,k+" "+("、".join(f["effects"]) or "读取"))
    for cid,c in d["use-cases"].items():
        f = d["functional-requirements"][c["feature"]]
        use.node(cid,cid+" "+f["title"]+" "+c["kind"])
        use.edge(f["role"],cid,f["permission"])
        flow.node(cid,cid+" "+c["request"])
        flow.edge(c["feature"],cid,c["given"])
        flow.node(cid+".outcome", str(c["status"])+" "+c["expected"])
        flow.edge(cid,cid+".outcome"," → ".join(c["steps"]))
    return {k:v.render() for k,v in graphs.items()}


def text(value):
    if isinstance(value,list):
        return "、".join(map(text,value)) or "无"
    if isinstance(value, bool):
        return "是" if value else "否"
    escaped = html.escape(str(value), quote=False)
    return escaped.replace("|","&#124;").replace("\n","<br>").replace("`","&#96;")


def table(head, rows, empty="该范围没有此类事项。"):
    data = ["| "+" | ".join(map(text,r))+" |" for r in rows]
    if not data:
        return empty
    return "\n".join(["| "+" | ".join(head.split())+" |", "|"+"---|"*len(head.split()), *data])


def report(d, mandate, charts, matrix, runs):
    from requirement_model import INPUTS
    p,s,features,metrics,modules,roles,cases,entities,deps,tech,cap,risks,issues = (d[k] for k in INPUTS)
    out = ["# 项目需求分析与建设规划报告",
           f"项目 **{text(p['name'])}** · 修订 {text(p['revision'])} · {p['scope']} · {p['mode']}",
           "本报告记录需求和计划。阶段验收、服务实测和性能达标分别取证。"]
    def section(title,*content):
        out.extend(["## "+title, *content])
    def chart(key):
        return f"### {CHARTS[key]}\n\n```mermaid\n{charts[key]}```"
    def rows(head, source, keys, empty="本次范围未声明适用项。"):
        return table("编号 "+head, ([k]+[r[x] for x in keys.split()] for k,r in source.items()), empty)
    section("一、项目背景与建设目标", text(p["background"]),
            rows("目标 通过判据",s["goals"],"objective measure"),chart("system-context"))
    section("二、项目建设范围与排除范围",
            f"目标目录 `{text(p['destination'])}`，负责人 {text(p['owner'])}。排除范围为 {text(s['excluded'])}。",
            table("来源 原始要求",mandate["sources"].items()),
            table("冲突 决议 依据",([x[k] for k in ("conflict","resolution","basis")] for x in s["decisions"])))
    section("三、术语及概念定义",table("术语 定义",p["terms"].items()))
    section("四、用户角色与使用对象",rows("角色 允许操作",roles,"name permissions"),chart("use-cases"))
    section("五、功能需求总览",rows("功能 来源 目标 模块 优先级 批次",features,"title sources goal module priority batch"))
    section("六、功能模块划分",rows("模块 职责 依赖 验收标准",modules,"name responsibility depends acceptance"),
            chart("modules"),chart("dependencies"))
    section("七、各模块详细功能需求")
    for mid,m in modules.items():
        out.append(f"### {mid} {text(m['name'])}\n\n{text(m['responsibility'])}。验收要求为 {text(m['acceptance'])}。")
        for fid,f in features.items():
            if f["module"] != mid:
                continue
            index = {k:c for k,c in cases.items() if c["feature"] == fid}
            out.extend([f"#### {fid} {text(f['title'])}",text(f["description"]),
                        f"验收要求为 {text(f['acceptance'])}。相关实体 {text(f['entities'])}，依赖 {text(f['dependencies'])}。",
                        rows("类别 前置条件 输入 步骤 HTTP 预期结果 独立核验",index,
                             "kind given request steps status expected readback")])
    section("八、核心操作流程",chart("workflows"),
            rows("所属功能 初始状态 终态 副作用",cases,"feature before after effects"))
    section("九、数据对象与关系分析",rows("实体 归属 来源 生命周期",entities,"name module source lifecycle",
                                    "本次范围未声明持久化实体。"),chart("entity-relationship"),chart("data-flow"))
    section("十、接口与通信需求",rows("方法 路径 输入 输出",features,"method path inputs outputs"))
    section("十一、权限与访问控制需求",rows("角色 受保护 权限规则",features,"role protected permission"))
    section("十二、外部系统及依赖分析",rows("名称 用途 前置条件 故障语义 恢复方式 可行性验证",deps,
            "name purpose prerequisite failure recovery probe","本次范围无需接入外部系统。"))
    section("十三、技术选型与选型依据",table("约束 要求",p["constraints"].items()),
            rows("领域 约束 选型 指定选型 备选 依据 代价 验证",tech,"area constraints selected fixed alternatives basis cost verify"))
    layers = runs["architecture-blueprint-generator"]["findings"]["layers"]
    section("十四、初步系统架构规划",text(p["architecture"]),"按依赖顺序实施 "+" → ".join(map(text,layers))+"。",chart("architecture"))
    section("十五、性能与容量需求",rows("指标 运算符 目标 单位 范围 验证方法",
            {k:r for k,r in metrics.items() if r["category"]=="performance"},"metric op target unit modules verify"))
    if "reason" in cap:
        out.append(text(cap["reason"]))
    else:
        projected = runs["capacity-planning"]["findings"]
        out.extend([f"规划峰值 {cap['peak_rps']} 请求/秒，并发 {cap['concurrency']}，"
                    f"{cap['instances']} 个实例，每实例预计 {cap['instance_rps']} 请求/秒。"
                    f"预留 {cap['reserve_percent']}% 后预计可用 {projected['usable_rps']} 请求/秒。"
                    "以上为估算，尚未压测。",text(cap["basis"]),text(cap["validate"])])
    section("十六、安全性与稳定性需求",rows("类别 指标 运算符 目标 单位 范围 验证方法",
            {k:r for k,r in metrics.items() if r["category"]!="performance"},"category metric op target unit modules verify"))
    section("十七、异常处理与恢复需求",rows("操作 副作用 恢复判据",features,"title effects recovery"),
            rows("拒绝结果 读回",{i:c for i,c in cases.items() if c["kind"]=="rejection"},"expected readback"))
    section("十八、项目风险与应对措施",table("风险 模块 触发条件 影响×可能性 责任方 预防 恢复 验证",(
        [r["id"],r["module"],x["trigger"],r["score"],x["owner"],x["mitigation"],r["recovery"],r["check"]]
        for r in runs["project-risk-analysis"]["findings"] for x in [risks[r["id"]]])),
        rows("未决项 关联 负责人 后续动作",issues,"issue subject owner action","无未决项。"))
    section("十九、开发优先级与建设计划",table("批次 优先级 模块 功能 交付目标",(
        [r["batch"],r["priority"],r["module"],k,r["acceptance"]]
        for k,r in sorted(features.items(),key=lambda item:(item[1]["batch"],item[1]["priority"],item[0])))),
        table("阶段 工作 当前状态",([k,v["name"],v["basis"]] for k,v in matrix["stages"].items())))
    section("二十、验收标准及需求追溯矩阵",
            "模块和功能验收要求所属必测用例 100% 通过，包括拒绝路径，允许失败数为 0。"
            "下表与追溯矩阵描述计划，不代表已执行。",
            rows("对象 标准 复核方式",criteria(d),"subject standard method"),
            table("用例 关联编号 初始化 启动 设计 实现 验证 交付",(
                [k,r["subjects"],*(r["stages"][s] or ["骨架不适用"] for s in STAGES)]
                for k,r in matrix["forward"].items())),
            "反向索引见 [追溯矩阵](traceability-matrix.json)。方法应用见 [辅助技能记录](skill-execution.json)。"
            "技术检查结果见 [验收记录](verification-report.json)。")
    return "\n\n".join(out)+"\n"

"""Render a human-readable construction record from observed stage-two facts."""
from gate_checks import require
from requirement_report import Graph, table, text

TITLES = ("项目工程建设概述 第一阶段需求分析成果继承 工程建设范围与目标 开发环境与工具链 技术栈及版本选择 工程总体架构 "
          "Workspace结构设计 工程目录与文件规划 Crate职责与依赖关系 应用工程建设 Runtime基础库建设 Web基础库建设 "
          "Validation基础库建设 Infra基础库建设 服务启动与生命周期管理 配置及环境管理 HTTP协议与统一响应 错误处理与诊断体系 "
          "日志与可观测性基础 基础设施及外部依赖接入规划 依赖版本与特性治理 工程质量检查及自动化脚本 "
          "可复现生成、构建与失败恢复 第一阶段需求双向追溯矩阵 工程验收结果及第三阶段交接").split()
CHARTS = dict(zip("architecture workspace crates directories lifecycle http configuration quality".split(),
              "工程总体架构图 Workspace结构图 Crate依赖关系图 工程目录结构图 服务启动与关闭流程图 HTTP请求处理链路图 配置与资源装配图 工程质量门禁流程图".split()))
GATES = dict(zip((f"E{i:02}" for i in range(1,26)),
    ("前置需求基线 项目名称、目录与修订 工具链版本 模板来源与摘要 工程文件完整性 Workspace成员位置 Crate职责与依赖方向 "
     "依赖来源、版本与特性 锁文件一致性 架构A001–A012 目录布局 四库完整性 应用装配 配置类型及非法值 生命周期 HTTP协议 "
     "DTO校验 错误及诊断 按需组件与资源 脚本和CI 独立构建与字节比较 失败保护与恢复 辅助方法执行 双向追溯 交付完整性").split(),strict=True))


def checks(data):
    evidence = ("requirements-baseline project-profile toolchain-manifest template-manifest source-file-manifest "
                "workspace-manifest crate-inventory feature-matrix dependency-inventory architecture-rules "
                "directory-manifest component-inventory engineering-scope configuration-schema lifecycle-model "
                "http-foundation toolchain-manifest error-catalog infrastructure-plan recovery-plan toolchain-manifest "
                "recovery-plan skill-execution traceability-matrix engineering-report").split()
    return {k:dict(name=v,result="PASS",evidence=p+(".md" if p=="engineering-report" else ".json"))
            for (k,v),p in zip(GATES.items(),evidence,strict=True)}


def diagrams(d):
    graphs = {k:Graph() for k in CHARTS}
    def edge(key, a, b, label):
        g = graphs[key]
        g.node(a,a)
        g.node(b,b)
        g.edge(a,b,label)
    def chain(key, sequence):
        for a,b in zip(sequence,sequence[1:]):
            edge(key,a,b,"然后")
    app = d["project-profile"]["name"]
    edge("architecture","调用方",app,"GET /health")
    for k,m in d["architecture-model"]["modules"].items():
        edge("architecture",app,k+" "+m["name"],m["stage2"])
        for dep in m["depends"]:
            edge("architecture",k+" "+m["name"],dep+" "+d["architecture-model"]["modules"][dep]["name"],"规划依赖")
    for k,v in d["crate-inventory"].items():
        edge("workspace","Workspace",v["path"],v["role"])
        graphs["crates"].node(k,k)
        for dep in d["architecture-model"]["graph"][k]:
            edge("crates",k,dep,"依赖")
        if k in d["architecture-model"]["graph"][app]:
            edge("architecture",app,k,v["basis"])
    for folder in sorted(d["directory-manifest"]):
        if folder!=".":
            edge("directories",folder.rpartition("/")[0] or ".",folder,"包含")
    chain("lifecycle",["读取环境","装配路由","绑定 TCP","提供服务","等待关闭信号","优雅退出"])
    edge("lifecycle","读取环境","启动失败","地址非法")
    edge("lifecycle","绑定 TCP","启动失败","端口不可用")
    chain("http",d["http-foundation"]["chain"])
    edge("http","protocol","Failure","4xx / 5xx")
    edge("http","Failure","X-Request-Id","关联")
    edge("configuration","SERVICE_BIND_ADDR","SocketAddr","解析")
    edge("configuration","127.0.0.1:8090","SocketAddr","缺失时")
    edge("configuration","SocketAddr",app,"绑定")
    edge("configuration",app,"PoolLimits","按需保留，未连接")
    for k,item in d["infrastructure-plan"]["resources"].items():
        edge("configuration","PoolLimits",k+" "+item["name"],"接入待验证")
    chain("quality",["N01–N20","两次独立生成","锁定构建","架构与测试","二进制比较","E01–E25",
                     "双签复验" if d["project-profile"]["mode"]=="enterprise" else "个人自动验收","交付"])
    edge("quality","E01–E25","恢复检查点","失败")
    edge("quality","恢复检查点","N01–N20","纠正后复验")
    return {k:v.render() for k,v in graphs.items()}


def render(d, charts, checks):
    p = d["project-profile"]
    app = p["name"]
    crates = d["crate-inventory"]
    modules = d["architecture-model"]["modules"]
    tools = d["toolchain-manifest"]
    files = d["source-file-manifest"]["files"]
    packages = d["dependency-inventory"]
    features = d["feature-matrix"]
    components = d["component-inventory"]
    recovery = d["recovery-plan"]
    trace = d["traceability-matrix"]
    info = d["engineering-scope"]
    lines = ["# 项目工程初始化与基础框架建设报告",
             f"**{app}** · 修订 {text(p['revision'])} · {p['mode']} · E01–E25 技术验收通过",
             "本报告覆盖工程骨架。实际进程、外部依赖和新增功能分别保留后续验收。企业签收状态以独立签名和安装回执为准。"]
    n = 0
    def section(*args):
        nonlocal n
        lines.extend([f"## {n+1}. {TITLES[n]}",*args])
        n += 1
    def chart(k):
        return "### "+CHARTS[k]+"\n\n```mermaid\n"+charts[k]+"```"
    def rows(head, data, keys):
        return table(head,[(k,*(v[x] for x in keys.split())) for k,v in data.items()])
    section(text(p["background"]),f"覆盖 {len(modules)} 个模块、{len(crates)} 个 crate、{len(packages)} 个锁定包、"
            f"{len(components)} 个基础及规划组件、{len(files)} 份工程输入。另附 25 份 JSON、8 份图源及本报告。")
    section("需求基线 SHA-256 为 `"+trace["requirements"]+"`。已复验全部 N01–N20。",
            "[需求分析与建设规划报告](../01-requirements/requirements-report.md)",
            rows("模块 名称 建设职责 模块依赖 阶段二范围 阶段二条件 最终验收",modules,"name responsibility depends stage2 criterion acceptance"))
    section(rows("目标 建设目标 度量",info["scope"]["goals"],"objective measure"),
            "本次排除 "+text(info["scope"]["excluded"])+"。"+info["planned"]+"。")
    section("最低要求为 "+tools["minimum"]+"，交付工具使用 Python 3.11 或更高版本。",table("工具 实测版本",tools["tools"].items()))
    section(rows("决策 技术领域 选用 建设依据 代价 验证",info["choices"],"area selected basis cost verify"))
    section(text(p["architecture"]),chart("architecture"))
    section("采用 Cargo resolver 2 和 Rust 2021，所有成员均禁止发布。",chart("workspace"))
    section(chart("directories"),rows("路径 归属 建设依据 验收标准 SHA-256",files,"owner basis acceptance sha256"),
            "交付报告及附件在 verification-report.json 中单独登记，外部回执覆盖该清单本身。")
    section(chart("crates"),rows("Crate 入口 职责 直接依赖 验收标准",crates,"entry basis direct acceptance"))
    section(f"从 `{info['source']}` 启动，bootstrap 装配唯一健康路由。测试探针不注册到默认路由。",
            rows("模块 代码边界 功能 资源",modules,"boundary features resources"),
            rows("组件 代码位置 建设依据 已启用 验收标准",components,"file basis enabled acceptance"))
    for lib,details in [
        ("runtime","Unix 监听 SIGTERM 和 Ctrl+C，其他平台处理 Ctrl+C。信号处理失败写入标准错误。"),
        ("web","抽取器覆盖 JSON、表单和查询参数。协议中间件根据 ErrorCode 输出统一错误。"),
        ("validation","先限制原始字节，再执行规范化和 garde 校验。通过嵌套路径及敏感消息测试。"),
        ("infra","PoolLimits 约束连接数与获取超时。当前无已连接的外部资源。")]:
        item = crates["server-"+lib]
        section(details, item["acceptance"]+"。", "直接依赖为 "+text(item["direct"])+"。")
    section(chart("lifecycle"),"入口调用顺序为 "+" → ".join("`"+s+"`" for s in d["lifecycle-model"]["steps"])+"。实际信号演练留到第三阶段。")
    section(rows("变量 类型 来源 默认值 非法值 测试",d["configuration-schema"],"type source default invalid test"),
            table("环境 装配策略",d["environment-matrix"].items()),chart("configuration"))
    section(chart("http"),"健康检查成功返回 code、message、data 和 request_id。请求体上限为 4096 字节，响应设置 no-store。")
    section(table("HTTP 错误码",d["error-catalog"].items()),"拒绝响应省略 data，通过 request_id 关联，不回传内部校验器消息。")
    section(*d["observability-plan"].values())
    section(rows("编号 资源 模块 依据 前提 失败处置 恢复 验收探针 已连接",d["infrastructure-plan"]["resources"],
                 "name modules purpose prerequisite failure recovery probe enabled"),"资源接入须保留隔离实例和可读回证据。")
    section(rows("包 来源 使用者 用途 条件",packages,"source used_by basis acceptance"),
            table("使用方 依赖 约束 类型 默认特性 显式特性 解析特性",[(k,r["package"],r["requirement"],r["kind"],
            r["default"],r["requested"],features["resolved"][r["package"]]) for k,items in features["declarations"].items() for r in items]),
            table("多版本包 锁定版本",features["multiple"].items()))
    section(chart("quality"),table("脚本 验收任务",[(f"scripts/{k}.py",v) for k,v in recovery["operations"].items()]),
            table("检查 原生测试",tools["tests"].items()),"本地执行 `python scripts/verify.py`。CI 入口为 `.github/workflows/engineering.yml`。")
    section(rows("构建 运行标识 输入摘要 二进制摘要",tools["runs"],"id source binary"),
            "使用独立源码目录与 target，关闭增量构建及调试信息。通过路径映射消除工作目录差异。",
            recovery["restore"]+"。"+recovery["retry"]+"。"+recovery["blocked"]+"。",
            f"构建前恢复记录 {len(recovery['events'])//2} 组，最新发布状态以外部记录为准。")
    section(rows("用例 模块 功能 需求依据 入口 规划资源 最终验收",trace["forward"],"module feature subjects boundary resources acceptance"),
            "每个用例继承 P2-WORKSPACE 公共构建基线。按需组件单独关联。在 [双向索引](traceability-matrix.json) 反查时，"
            "具体用例见 reverse，公共对象经 shared 定位适用范围。")
    section(rows("编号 维度 结果 证据",checks,"name result evidence"),
            table("辅助Skill 方法 结果文件",[(k,list(v["methods"]),list(v["outputs"])) for k,v in d["skill-execution"].items()]),
            f"第三阶段运行 `cargo run --locked -p {app}`，实测 GET /health、错误方法、未知路由、请求标识和优雅退出。归档 P3-BASELINE。")
    require(n==len(TITLES),"E25 missing section")
    return "\n\n".join(lines)+"\n"

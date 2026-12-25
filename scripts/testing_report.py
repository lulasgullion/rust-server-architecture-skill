"""Human-readable G06/G07 reports and independently enumerable test coverage."""
from collections import defaultdict
import re

import api_contract
from gate_checks import encode, read, safe_path
from project_analysis import cell, label, table

VIEWS = ("测试总体架构图", "测试分层图", "模块测试覆盖图", "接口与测试用例映射图",
         "测试执行流程图", "测试交互时序图", "状态转换与异常测试图", "跨阶段测试追溯图")
METRICS = dict(origins="原模块", modules="目标模块", waves="批次", tasks="任务", operations="接口与操作",
               slots="目标字段", constraints="目标约束", scenarios="契约场景", outcomes="终态",
               transitions="状态迁移", effects="副作用", risks="适用风险", matrix="必测分支",
               fields="冻结字段用例", environments="操作环境", properties="属性计划")


def index(ctx, cases):
    source = read(safe_path(ctx.root, api_contract.FILES["trace"]))
    ops = ctx.contract_model["operations"]
    wanted = {k: set() for k in METRICS}
    reverse = {k: defaultdict(list) for k in METRICS}
    wanted.update(origins=set(ctx.analysis_model["modules"]), modules=set(ctx.design["modules"]),
                  tasks=set(ctx.design["tasks"]), waves={w["id"] for w in ctx.design["waves"]},
                  operations=set(ops), matrix={r["id"] for r in ctx.matrix}, fields=set(ctx.cases),
                  environments={encode([r["subject"], r["environment"]]) for r in ctx.matrix}, properties=set(ops))
    for op, info in ops.items():
        target = info["target"]
        for slot, f in target["fields"].items():
            wanted["slots"].add(encode([op, slot]))
            wanted["constraints"].update(encode([op, slot, c]) for c in f["constraints"])
        for name, s in target["scenarios"].items():
            wanted["scenarios"].add(encode([op, name]))
            wanted["transitions"].add(encode([op, name, s["before"], s["after"]]))
            wanted["effects"].update(encode([op, name, effect]) for effect in s["effects"])
        wanted["outcomes"].update(encode([op, code]) for code in target["outcomes"])
        for risk, row in ctx.test_scope["risks"][op].items():
            wanted["risks"].update(encode([op, risk, name]) for name in row["scenarios"])
    for name, case in sorted(cases.items()):
        b = case["binding"]
        op, slot, scene = b["operation"], b["slot"], b["scenario"]
        for dim in ("origins", "modules", "tasks", "waves"):
            for key in b[dim]:
                reverse[dim][key].append(name)
        if not op:
            continue
        t = ops[op]["target"]
        if b["kind"] in ("matrix", "field"):
            reverse["matrix"][name].append(name)
            reverse["environments"][encode([op, b["environment"]])].append(name)
        if b["kind"] == "field":
            reverse["fields"][name].append(name)
        if slot in t["fields"] and b["constraint"] in t["fields"][slot]["constraints"]:
            reverse["slots"][encode([op, slot])].append(name)
            reverse["constraints"][encode([op, slot, b["constraint"]])].append(name)
        if b["kind"] == "scenario":
            s = t["scenarios"][scene]
            reverse["operations"][op].append(name)
            reverse["scenarios"][encode([op, scene])].append(name)
            reverse["outcomes"][encode([op, s["outcome"]])].append(name)
            reverse["transitions"][encode([op, scene, s["before"], s["after"]])].append(name)
            for effect in s["effects"]:
                reverse["effects"][encode([op, scene, effect])].append(name)
        if b["kind"] == "risk":
            reverse["risks"][encode([op, b["risk"], scene])].append(name)
    for op, p in ctx.test_scope["properties"].items():
        reverse["properties"][op].append(p["subject"])
    cov = {}
    for dim, expected in wanted.items():
        actual = set(reverse[dim])
        covered = len(expected & actual)
        cov[dim] = dict(total=len(expected), covered=covered, missing=sorted(expected-actual),
                        extra=sorted(actual-expected), percent=round(covered*100/len(expected), 2) if expected else None,
                        status="GAP" if expected != actual else "COMPLETE" if expected else "NOT_APPLICABLE")
    trace = dict(inputs=ctx.test_model["inputs"], upstream=source, reverse=reverse,
                 cases={k: c["binding"] for k, c in sorted(cases.items())})
    return trace, cov


def diagrams(ctx, trace):
    charts = [["flowchart LR"] for _ in VIEWS]
    nodes = defaultdict(dict)

    def node(i, name):
        if name not in nodes[i]:
            key = "N" + str(len(nodes[i]))
            nodes[i][name] = key
            text = re.sub(r"#123;([\w.-]+)#125;", r"{\1}", label(name))
            charts[i].append(f'    {key}["{text}"]')
        return nodes[i][name]

    def edge(i, a, b, action):
        charts[i].append(f'    {node(i, a)} -->|"{label(action)}"| {node(i, b)}')

    cases = ctx.test_model["cases"]
    groups = defaultdict(list)
    for name, case in sorted(cases.items()):
        groups[case["level"]].append(name)
    for layer, names in groups.items():
        edge(1, "测试设计", layer, f"{len(names)} 条")
        for kind in sorted({cases[k]["binding"]["kind"] for k in names}):
            edge(1, layer, kind + " 用例", "覆盖")
    edge(0, "冻结测试数据", "独立执行器", str(len(cases)) + " 条用例")
    edge(0, "独立执行器", "原生适配器", "输入和步骤")
    edge(0, "原生适配器", "比较器", "实际返回和独立读回")
    edge(0, "冻结判据", "比较器", "精确断言")
    for module, names in sorted(trace["reverse"]["modules"].items()):
        unit = ctx.design["modules"][module]["unit"]
        edge(2, "部署单元 " + unit, module, "包含")
        for kind in sorted({cases[n]["binding"]["kind"] for n in names}):
            ids = [n for n in names if cases[n]["binding"]["kind"] == kind]
            edge(2, module, kind + " / " + ids[0], str(len(ids)) + " 条")
    for op, row in sorted(ctx.contract_model["operations"].items()):
        target = row["target"]
        edge(0, "原生适配器", op, target["protocol"])
        for scene, s in sorted(target["scenarios"].items()):
            names = trace["reverse"]["scenarios"][encode([op, scene])]
            edge(3, op, scene + " / " + names[0], str(len(names)) + " 条")
            edge(6, op + " / " + s["before"], op + " / " + s["after"],
                 scene + " / " + (s["status"] or s["outcome"]) + " / " + s["code"])
        info = trace["upstream"]["operations"][op]
        for m, tasks in sorted(info["origins"].items()):
            for task in sorted(tasks):
                edge(7, "G03 " + m, "G04 " + task, ctx.design["tasks"][task]["wave"])
                edge(7, "G04 " + task, "G05 " + op, ctx.design["tasks"][task]["module"])
        edge(7, "G05 " + op, "G06 " + trace["reverse"]["operations"][op][0], "场景用例")
    charts[4] = ["flowchart LR", "    A[复位与准备] --> B[按环境执行]", "    B --> C[取响应和读回]",
                 "    C --> D[清理并核实复位]", "    D --> E{断言与清理都通过}",
                 "    E -->|是| F[归档证据]", "    E -->|否| G[保留失败并阻断]"]
    charts[5] = ["sequenceDiagram", "    participant R as 执行器", "    participant A as 原生适配器",
                 "    participant S as 被测组件", "    participant O as 独立观察点",
                 "    R->>A: 脱敏输入和执行步骤", "    A->>S: 准备并发起调用", "    S-->>A: 返回值或错误",
                 "    A->>O: 读取终态及副作用", "    O-->>A: 独立观察", "    A->>S: 清理并验证恢复",
                 "    A-->>R: 观察值和复位回执", "    R->>R: 对照冻结判据"]
    return dict(zip(VIEWS, charts))


def markdown(lines):
    return "\n".join(lines) + "\n"


def tables(ctx, cov):
    cases = ctx.test_model["cases"]
    overview = []
    steps = []
    for name, c in sorted(cases.items()):
        b = c["binding"]
        overview.append([name, c["title"], c["level"], b["operation"], b["scenario"], b["slot"],
                         b["constraint"], b["rule"], b["variant"], b["risk"], b["environment"], b["gate"],
                         "、".join(b["modules"]), "、".join(b["waves"]), "、".join(b["tasks"])])
        steps.append([name, c["setup"], c["identity"], encode(c["input"]), " → ".join(c["steps"]),
                      c["observe"], encode(c["oracle"]), c["acceptance"], c["deadline"], c["cleanup"], c["basis"]])
    metrics = [[METRICS[k], v["covered"], v["total"], str(v["percent"]) + "%" if v["total"] else "不适用",
                "、".join(v["missing"]) or "无", "、".join(v["extra"]) or "无"] for k, v in cov.items()]
    return {"用例索引": ("编号 名称 层级 操作 场景 字段 约束 规则 变体 风险 环境 执行门 模块 批次 任务".split(), overview),
            "执行与断言": ("编号 前置 身份 测试数据 执行步骤 观察点 断言 验收标准 时限秒 清理 复核依据".split(), steps),
            "设计覆盖率": ("维度 覆盖数 应覆盖 比例 缺失ID 额外ID".split(), metrics)}


def plans(ctx, trace, cov, sheets):
    coverage = ["# 测试设计覆盖率", "", "分母来自已收件的分析、设计、契约及受控风险清单。"
                "按 ID 去重，零分母显示不适用。运行通过率、字段实际命中及发布资格由后续阶段验证。"]
    table(coverage, *sheets["设计覆盖率"])
    env = ["# 测试环境与数据复位", "", "运行前核实授权的隔离环境、脱敏数据和依赖。凭证由原生适配器按身份获取。"
           "每次调用独立准备和清理，失败也必须复位并保留失败证据。"]
    table(env, ("用例", "环境", "身份", "准备", "观察", "复位"),
          ((k, c["binding"]["environment"], c["identity"], c["setup"], c["observe"], c["cleanup"])
           for k, c in sorted(ctx.test_model["cases"].items())))
    execution = ["# 分批测试执行计划", "", "在 evidence 目录中运行。仅在确认本地适配器可信、隔离环境已就绪后调用原生程序。",
                 "", "\x60\x60\x60text", "python -B tests/run_tests.py self-test",
                 "python -B tests/run_tests.py verify --run-id RUN_ID --version VERSION --output test-validation.json",
                 "python -B tests/run_tests.py execute --output observed.json",
                 "python -B tests/run_tests.py execute --case CASE_ID", "\x60\x60\x60",
                 "", "全量执行要求每条用例返回实际观察和清理回执。单项补跑保留原记录。"
                 "断言、实际读回或恢复失败时停止放行，按任务回退并重验。"]
    for w in ctx.design["waves"]:
        execution += ["", "## " + cell(w["id"]) + " · " + cell(w["goal"])]
        table(execution, ("进入条件", "通过标准", "停止", "回退", "恢复验证"),
              [[w[k] for k in ("entry", "acceptance", "trigger", "rollback", "restored")]])
        table(execution, ("用例", "模块", "任务", "执行门", "环境"),
              ((k, "、".join(b["modules"]), "、".join(b["tasks"]), b["gate"], b["environment"])
               for k, b in trace["cases"].items() if w["id"] in b["waves"]))
    return markdown(coverage), markdown(env), markdown(execution)


def audit(ctx):
    lines = ["# 独立用例复核报告", "", "复核对象为 G06 已签收用例。差异及修订沿用 case-audit，缺口未关闭不得放行。"]
    table(lines, ("用例", "定位", "独立依据", "复核结论"),
          ((k, r["anchor"], r["basis"], r["finding"]) for k, r in sorted(ctx.test_review["cases"].items())))
    return markdown(lines)


def mutation(ctx):
    lines = ["# 变异测试报告", "", "以下逐项改变冻结值，在隔离比较器中验证断言。原生字段变异另列，真实流量不参与。"]
    table(lines, ("用例", "目标断言", "错误值", "检出原因", "变异摘要"),
          ((k, a, encode(v["changed"]), v["reason"], v["sha256"])
           for k, record in sorted(ctx.test_replay["controls"].items()) for a, v in sorted(record["faults"].items())))
    if ctx.cases:
        controls = read(safe_path(ctx.root, "evidence/field-controls.json"))
        lines += ["", "## 原生字段变异"]
        table(lines, ("规则", "拒绝用例", "原始执行", "变异执行"), ((k, r["case"], encode(r["executions"]["original"]),
               encode(r["executions"]["mutant"])) for k, r in sorted(controls.items())))
    return markdown(lines)


def selftest(ctx, run):
    detail = read(safe_path(ctx.root, run["detail"]))
    lines = ["# 验收工具自检", "", "运行 " + cell(run["run_id"])]
    table(lines, ("控制项", "输入", "预期", "实际", "原始日志"),
          ([k] + [r[n] for n in ("input", "expected", "actual", "log")] for k, r in sorted(detail.items())))
    return markdown(lines)


def render(ctx, trace, cov, run):
    model = ctx.test_model
    cases = model["cases"]
    lines = ["# 项目测试设计与验收规范", "", "## 1. 测试目标与范围", "",
             "逐项核对已冻结契约、行为和实施任务。下列覆盖数据反映测试设计，实际系统验证另行取证。"]
    table(lines, ("范围", "基线", "修订", "终验运行", "用例", "任务", "操作"),
          [[ctx.project[k] for k in ("scope", "baseline", "revision")] +
           [run["run_id"], len(cases), len(ctx.design["tasks"]), len(ctx.contract_model["operations"])]])
    lines += ["", "## 2. 测试依据与输入基线"]
    table(lines, ("来源", "摘要"), sorted(model["inputs"].items()))
    table(lines, ("门禁", "辅助 Skill", "章节", "用例", "定位", "应用结果"),
          ((g, m["skill"], m["heading"], m["case"], m["anchor"], m["finding"])
           for g, doc in (("G06", model), ("G07", ctx.test_review)) for _, m in sorted(doc["methods"].items())))
    lines += ["", "## 3. 总体测试架构", "", "关系图按模块与场景分组，连线标注数量，完整编号见追溯矩阵。"]
    for title, code in diagrams(ctx, trace).items():
        lines += ["", "### " + title, "", "\x60\x60\x60mermaid", *code, "\x60\x60\x60"]
    lines += ["", "## 4. 测试策略与分层"]
    table(lines, ("测试层级", "用例数", "操作"), ((level, len(rows), "、".join(sorted({x["binding"]["operation"]
          for x in rows if x["binding"]["operation"]})) or "模块任务") for level in sorted({v["level"] for v in cases.values()})
          for rows in [[v for v in cases.values() if v["level"] == level]]))
    lines += ["", "## 5. 测试环境与依赖", "", "逐条前置、身份与复位见[环境说明](test-environment.md)。"]
    table(lines, ("操作", "协议", "目标入口", "依赖"), ((op, r["target"]["protocol"], r["target"]["entry"],
          encode(r["target"]["dependencies"])) for op, r in sorted(ctx.contract_model["operations"].items())))
    lines += ["", "## 6. 测试数据设计", "", "数据按用例 ID 隔离。[输入](test-data.json)与[独立判据](test-oracles.json)"
              "分开保存。字段探针保留出现标志，明确区分缺失、空值和空报文。"]
    for k, title in (("modules", "7. 模块级测试设计"), ("operations", "8. 接口级测试设计"),
                     ("constraints", "9. 字段级测试设计"), ("transitions", "10. 行为与状态转换测试")):
        lines += ["", "## " + title]
        table(lines, ("对象", "用例 ID"), ((item, "、".join(names)) for item, names in sorted(trace["reverse"][k].items())))
        if not trace["reverse"][k]:
            lines += ["", "独立清单未列本维度的适用项。"]
    for title, kinds in zip(("11. 权限与访问控制测试", "12. 数据一致性与事务测试", "13. 并发与幂等性测试",
                             "14. 异常与故障恢复测试", "15. 新旧系统兼容性测试"),
                            (("authorization",), ("transaction", "rollback", "forbidden-transition"),
                             ("concurrency", "idempotence", "ordering"),
                             ("timeout", "retry", "dependency", "recovery"), ("compatibility",))):
        lines += ["", "## " + title]
        table(lines, ("操作", "风险", "关联场景", "依据", "定位"),
              ((op, k, "、".join(rows[k]["scenarios"]) or "不适用", rows[k]["basis"], rows[k]["anchor"])
               for op, rows in sorted(ctx.test_scope["risks"].items()) for k in kinds))
    lines += ["", "## 16. 属性测试与变异测试", "", "种子、固定样本和生成边界可复算。"
              "失败保留原始输入与缩减反例，复核后加入回归。[变异报告](mutation-report.md)区分判定变异和原生字段变异。"]
    table(lines, ("操作", "属性", "目标", "生成域", "种子", "实测次数", "依据"),
          ((op, p["kind"], p["subject"], f'{p["domain"]} [{p["min"]}, {p["max"]}]', p["seed"],
            len(ctx.test_replay["properties"][op]), p["basis"]) for op, p in sorted(ctx.test_scope["properties"].items())))
    lines += ["", "## 17. 测试用例详细清单", "", "[电子表格](test-cases.xlsx) · [结构化用例](test-cases.json)"]
    for name, c in sorted(cases.items()):
        b = c["binding"]
        lines += ["", "### " + cell(name) + " · " + cell(c["title"])]
        table(lines, ("操作", "模块", "批次", "任务", "规则", "字段", "场景", "风险", "变体"),
              [[b["operation"], "、".join(b["modules"]), "、".join(b["waves"]), "、".join(b["tasks"]),
                b["rule"] or b["constraint"], b["slot"], b["scenario"], b["risk"], b["variant"]]])
        table(lines, ("环境", "前置", "身份", "测试数据", "执行步骤", "时限秒"),
              [[b["environment"], c["setup"], c["identity"], encode(c["input"]), " → ".join(c["steps"]), c["deadline"]]])
        table(lines, ("观察点", "预期断言", "验收标准", "清理", "来源"),
              [[c["observe"], encode(c["oracle"]), c["acceptance"], c["cleanup"], c["basis"]]])
    lines += ["", "## 18. 测试判定与比较规则", "", "默认逐字段精确比较。集合、上下界只用于矩阵明确声明的 result。"
              "未声明的副作用、缺行、额外观察和清理失败均阻断。", "", "## 19. 测试工具可信度验证", "",
              "[正反例自检](tool-selftest.md) · [用例复核](test-audit.md)", "", "## 20. 测试覆盖率报告"]
    table(lines, *tables(ctx, cov)["设计覆盖率"])
    lines += ["", "## 21. 跨阶段追溯矩阵", "", "[双向索引](test-trace.json)保留源码与注册来源、任务、契约场景和用例。"]
    table(lines, ("原模块", "定位", "任务", "目标模块", "文件", "批次", "用例数"),
          ((m, info["anchor"], k, t["module"], t["file"], t["wave"], len(trace["reverse"]["tasks"][k]))
           for m, info in sorted(trace["upstream"]["modules"].items()) for k in sorted(info["tasks"])
           for t in [ctx.design["tasks"][k]]))
    lines += ["", "## 22. 分批测试执行计划", "", "[按批次与任务执行](test-execution-plan.md)，保留失败历史与补跑编号。",
              "", "## 23. 测试准入与验收标准", "", "先验证工作区、制品、版本、数据和适配器。"
              "逐项断言、独立读回及清理均须通过。G07 通过仅准许进入已委托的试点。", "",
              "## 24. 测试资产冻结与版本管理", "", "[冻结清单](test-manifest.json)记录各文件摘要。"
              "更换规则、环境、判据或执行器时保留旧版本并按影响范围重验。", "",
              "## 25. 风险、缺口与恢复措施", "", "未执行项和环境缺口按 G16 收件状态交接。"
              "出现差异先保留证据、隔离现场并按任务回退，重新核查判据后复验。"]
    return markdown(lines)

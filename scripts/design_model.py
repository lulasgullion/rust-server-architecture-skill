"""G04 design model and consistency checks against G03 and the independent strategy."""
import re
from pathlib import PureWindowsPath

from assistants import instructions
from deliveries import meaningful
from gate_checks import digest, fields, ids, read, require, string
from gate_contracts import same
from project_analysis import TOPICS as ANALYSIS_TOPICS, ROLE as ANALYSIS_ROLE
from source_analysis import check_anchor

MODEL = "evidence/refactoring-model.json"
REPORT = "evidence/refactoring-plan.md"
TRACE = "evidence/refactoring-trace.json"
ROLE = "refactoring-plan"
TOPICS = {**ANALYSIS_TOPICS, "components": "模块拆分与公开接口", "implementation": "工程实现方式",
          "evolution": "兼容与迁移顺序", "runbook": "执行、停止与恢复"}
MODULE = "unit path wave responsibility interface types storage errors config acceptance rollback"
WAVE = "id owner goal entry resources risk acceptance trigger rollback restored"
TASK = "module wave owner file work verify expected trigger rollback restored"
TITLES = {"architecture": "拓扑、信任边界与写入责任", "waves": "批次复核",
          "risk-register": "风险登记", "decision-log": "决策与备选方案", "review-diff": "独立复核与修订"}


def blank(keys):
    return dict.fromkeys(keys.split(), "")


def forms():
    return dict(wave=dict(blank(WAVE), depends=[], operations=[]),
                task=dict(blank(TASK), operations=[]))


def source_path(row):
    calls = {s["module"] for s in row["steps"]}
    endpoints = {edge[end] for edge in row["data"] for end in ("origin", "target")}
    return sorted((calls | endpoints) - {"@caller"})


def template(ctx):
    source, strategy = ctx.analysis_model, ctx.strategy
    base = ctx.delivered["G03"][ANALYSIS_ROLE]["content"]
    inputs = dict(project=digest(ctx.project), analysis_seal=ctx.report["G03"]["seal"],
                  analysis_sha256=base["report_sha256"], model_sha256=base["model_sha256"],
                  sources_sha256=base["sources_sha256"], strategy=digest(strategy))
    methods = {}
    for name, spec in instructions("G04").items():
        for topic, section in spec["sections"].items():
            methods[topic] = dict(skill=name, heading=section["heading"], task="", anchor="", finding="",
                                  method_sha256=digest([spec["sha256"], section]))
    fields(methods, TOPICS)
    modules = {m: dict(blank(MODULE), depends=sorted(deps)) for m, deps in strategy["graph"]["components"].items()}
    migration = {m: dict(tasks=[], rationale="") for m in source["modules"]}
    rules = {op: set() for op in source["operations"]}
    for key, rule in ctx.rules.items():
        rules[rule["subject"]].add(key)
    for row in strategy["requirements"]:
        rules[row["subject"]].add(row["rule"])
    ops = {}
    for kind, group in ctx.groups.items():
        for op in group:
            old = source["operations"][op]
            ops[op] = dict(disposition=kind, caller=old["caller"], compatibility="",
                           origins={m: [] for m in source_path(old)}, rules=dict.fromkeys(sorted(rules[op]), ""),
                           steps=[dict(module="", action="")],
                           data=[dict(origin="@caller", target="", value="")])
    return dict(inputs=inputs, methods=methods, modules=modules, migration=migration,
                operations=ops, waves=[], tasks={})


def identifier(value):
    string(value)
    require(value == value.strip() and value.isprintable() and value.casefold() not in
            ("x", "unknown", "placeholder", "待定", "待补充", "@caller"), "invalid design identifier")
    return value


def path_parts(value):
    parts = string(value).split("/")
    require(all(p not in ("", ".", "..") and not p.endswith((" ", ".")) and p.isprintable()
                and not re.search(r'[\\:*?"<>|]', p) and not PureWindowsPath(p).is_reserved()
                for p in parts), "unsafe implementation path")
    return parts


def details(row, keys):
    for key in keys.split():
        meaningful(row[key])


def validate_waves(model):
    waves, ops = model["waves"], model["operations"]
    require(type(waves) is list and waves, "missing implementation waves")
    upstream, owners = {}, {}
    for wave in waves:
        fields(wave, forms()["wave"])
        name = identifier(wave["id"])
        require(name not in upstream, "duplicate wave")
        deps = ids(wave["depends"], "wave dependencies")
        require(deps <= upstream.keys(), "unknown, late or cyclic wave dependency")
        upstream[name] = {name}.union(*(upstream[d] for d in deps))
        for op in ids(wave["operations"], "wave operations"):
            require(op in ops and op not in owners, "unknown or duplicate wave operation " + op)
            owners[op] = name
        string(wave["owner"])
        details(wave, "goal entry resources risk acceptance trigger rollback restored")
        require(len({wave[k].strip() for k in ("trigger", "rollback", "restored")}) == 3,
                "indistinguishable wave recovery steps")
    fields(owners, ops)
    return upstream, owners


def validate_tasks(model, expected, upstream, owners):
    mods, tasks = model["modules"], model["tasks"]
    fields(mods, expected["modules"])
    for name, row in mods.items():
        identifier(name)
        fields(row, expected["modules"][name])
        identifier(row["unit"])
        require(string(row["wave"]) in upstream, "unassigned module")
        if row["path"] != ".":
            path_parts(row["path"])
        details(row, "responsibility interface types storage errors config acceptance rollback")
        same(row["depends"], expected["modules"][name]["depends"], "target dependencies")
        for dep in row["depends"]:
            require(dep != name and mods[dep]["wave"] in upstream[row["wave"]],
                    "module dependency unavailable in wave " + name)

    require(type(tasks) is dict and tasks, "missing development tasks")
    assigned, scheduled = set(), set()
    by_op = {op: set() for op in owners}
    for key, row in tasks.items():
        identifier(key)
        fields(row, forms()["task"])
        m, w = string(row["module"]), string(row["wave"])
        require(m in mods and w in upstream and mods[m]["wave"] in upstream[w], "task before module " + key)
        parts = path_parts(row["file"])
        prefix = [] if mods[m]["path"] == "." else path_parts(mods[m]["path"])
        require(len(parts) > len(prefix) and parts[:len(prefix)] == prefix, "task file outside module")
        string(row["owner"])
        details(row, "work verify expected trigger rollback restored")
        require(len({row[k].strip() for k in ("work", "verify", "expected", "trigger", "rollback", "restored")}) == 6,
                "indistinguishable task instructions")
        assigned.add((m, w))
        scheduled.add(w)
        for op in ids(row["operations"], "task operations"):
            require(op in owners and w in upstream[owners[op]], "task outside operation schedule " + key)
            by_op[op].add(key)
    require(all((m, r["wave"]) in assigned for m, r in mods.items()), "module missing implementation task")
    require(scheduled == upstream.keys(), "wave missing implementation task")
    return by_op


def validate_operation(op, row, expected, tasks, assigned, owner, targets, routes):
    fields(row, expected)
    same(row["disposition"], expected["disposition"], "G02 disposition")
    identifier(row["caller"])
    meaningful(row["compatibility"])
    require({tasks[t]["module"] for t in assigned} == targets, "operation target modules " + op)
    require(any(tasks[t]["wave"] == owner for t in assigned), "missing delivery task " + op)
    fields(row["origins"], expected["origins"])
    for old, keys in row["origins"].items():
        links = ids(keys, "source module tasks")
        require(links and links <= routes[old] & assigned, "broken operation origin " + op)
    fields(row["rules"], expected["rules"])
    for key, task in row["rules"].items():
        require(string(task) in assigned, "uncovered rule " + key)
    require(type(row["steps"]) is list and row["steps"], "missing target call chain")
    calls = set()
    for step in row["steps"]:
        fields(step, ("module", "action"))
        require(string(step["module"]) in targets, "unbound target call")
        identifier(step["action"])
        calls.add(step["module"])
    require(type(row["data"]) is list and row["data"], "missing target data flow")
    for flow in row["data"]:
        fields(flow, ("origin", "target", "value"))
        ends = {string(flow["origin"]), string(flow["target"])}
        require(len(ends) == 2 and ends <= targets | {"@caller"} and ends & calls, "unbound target data flow")
        identifier(flow["value"])


def validate(ctx, model):
    expected = template(ctx)
    fields(model, expected)
    same(model["inputs"], expected["inputs"], "G03 analysis or G04 strategy")
    fields(model["operations"], expected["operations"])
    upstream, owners = validate_waves(model)
    tasks = model["tasks"]
    by_op = validate_tasks(model, expected, upstream, owners)
    fields(model["migration"], expected["migration"])
    routes = {}
    for old, row in model["migration"].items():
        fields(row, expected["migration"][old])
        meaningful(row["rationale"])
        routes[old] = ids(row["tasks"], "migration tasks")
        require(routes[old] and routes[old] <= tasks.keys(), "unassigned source module " + old)
    linked = set().union(*routes.values(), *by_op.values())
    require(linked == tasks.keys(), "task missing source or operation link")
    for op, row in model["operations"].items():
        targets = set(ctx.strategy["graph"]["operations"][op])
        validate_operation(op, row, expected["operations"][op], tasks, by_op[op], owners[op], targets, routes)
    prior = {x["finding"].strip() for x in ctx.analysis_model["methods"].values()}
    fields(model["methods"], expected["methods"])
    for key, method in model["methods"].items():
        spec = expected["methods"][key]
        fields(method, spec)
        for k in ("skill", "heading", "method_sha256"):
            same(method[k], spec[k], "G04 skill method")
        meaningful(method["finding"])
        require(method["finding"].strip() not in prior, "copied G03 finding instead of a design decision")
        check_anchor(ctx.source_index, method["anchor"])
        require(string(method["task"]) in tasks, "method missing task " + key)
    ids([m["finding"].strip() for m in model["methods"].values()], "design findings")


def final_evidence(ctx, proof):
    model = read(proof.add(MODEL))
    validate(ctx, model)
    ctx.design = model

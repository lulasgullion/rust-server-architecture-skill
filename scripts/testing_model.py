"""G06 case population from the independent G04 matrix and the accepted G05 target."""
import api_contract
from assistants import instructions
from contract_runtime import portable
from contract_wire import published
from deliveries import meaningful
from field_cases import verify_value
from field_sources import identity, variants
from gate_checks import digest, encode, fields, ids, read, require, safe_path, string
from gate_contracts import execution_key, hash_value, outside, same
from source_analysis import check_anchor
from suite_runner import samples

MODEL = "evidence/test-model.json"
ADAPTER = "evidence/tests/native_adapter.py"
REVIEW = "evidence/test-review.json"
REPLAY = "evidence/test-validation.json"
RISKS = ("authorization", "idempotence", "concurrency", "ordering", "timeout", "retry",
         "transaction", "rollback", "dependency", "recovery", "compatibility", "forbidden-transition")
DETAILS = "title level setup identity observe cleanup acceptance basis"


def key(prefix, *parts):
    return prefix + "-" + digest(parts)[:24]


def matrix_template(ctx):
    rows = []
    for request in ctx.strategy["requirements"]:
        branch = execution_key(request)
        rows.append(ctx.cases.get(identity(branch)) or
                    dict(request, id=key("M", *branch), input="", op="eq", expected=None, gate="G09"))
    return rows


def target_probes(ctx):
    """Reuse unchanged, frozen field branches. Changed/new and untested fields need separate probes."""
    probes = {}
    existing = {r["rule"] for r in ctx.cases.values()}
    covered = {(ctx.rules[r]["subject"], ctx.rules[r]["slot"], ctx.rules[r]["constraint"]) for r in existing}
    for op, entry in sorted(ctx.contract_model["operations"].items()):
        baseline = ctx.contract_scope["operations"][op]["baseline"]["fields"]
        for slot, f in sorted(entry["target"]["fields"].items()):
            old = baseline.get(slot, {})
            for kind, cap in sorted(f["constraints"].items()):
                if (op, slot, kind) in covered and encode(old) == encode(f):
                    continue
                tests = variants(kind, cap)
                if kind == "identity":
                    tests = {"alternative-" + str(i): True for i in range(len(cap))}
                    tests.update(anonymous={} in cap, invalid=False)
                elif kind == "noBody":
                    tests = dict(absent=True, unexpected=False)
                elif kind == "default":
                    tests = dict(omitted=None, supplied=None)
                for variant, ok in tests.items():
                    name = key("T", op, slot, kind, variant)
                    probes[name] = dict(operation=op, slot=slot, constraint=kind, variant=variant,
                                        sample=dict(present=variant not in ("missing", "absent", "omitted"),
                                                    value=None, context={}), accepted=ok, basis="")
    return probes


def scope_template(ctx):
    risks, properties = {}, {}
    for op in ctx.contract_model["operations"]:
        risks[op] = {r: dict(anchor="", basis="", scenarios=[], trigger=None, observed=None) for r in RISKS}
        properties[op] = dict(kind="", subject="", domain="", min=None, max=None, count=None,
                              seed=None, regressions=[], invariant=None, deadline=None, anchor="", basis="")
    return dict(adapter_sha256="", risks=risks, targets=target_probes(ctx), properties=properties,
                tasks={k: dict(input=None, expected=None, basis="") for k in ctx.design["tasks"]})


def check_scope(ctx, scope, proof):
    ref = scope_template(ctx)
    fields(scope, ref)
    hash_value(scope["adapter_sha256"])
    adapter = proof.add(ADAPTER)
    same(proof.files[ADAPTER], scope["adapter_sha256"], "native adapter")
    try:
        compile(adapter.read_bytes(), ADAPTER, "exec")
    except SyntaxError as exc:
        raise ValueError("invalid Python adapter syntax") from exc
    for part in ("risks", "properties", "targets", "tasks"):
        fields(scope[part], ref[part])
    for task, item in scope["tasks"].items():
        fields(item, ref["tasks"][task])
        require(item["input"] is not None and item["expected"] is not None, "missing task data or assertion")
        meaningful(item["basis"])
    for op, rows in scope["risks"].items():
        target = ctx.contract_model["operations"][op]["target"]
        fields(rows, RISKS)
        mandatory = set()
        if target["dependencies"]:
            mandatory.add("dependency")
        if target["schemes"]:
            mandatory.add("authorization")
        if any(r["operation"] == op for r in ctx.contract_scope["approvals"].values()):
            mandatory.add("compatibility")
        for risk, item in rows.items():
            fields(item, ref["risks"][op][risk])
            check_anchor(ctx.source_index, item["anchor"])
            meaningful(item["basis"])
            names = ids(item["scenarios"], "risk scenarios")
            require(names <= target["scenarios"].keys(), "unknown risk scenario " + risk)
            require(names or risk not in mandatory, "missing applicable risk " + risk)
            if names:
                meaningful(item["trigger"])
                require(type(item["observed"]) is dict and item["observed"], "missing risk assertion " + risk)
            else:
                require(item["trigger"] is None and item["observed"] is None, "unmapped risk assertion")
    for op, plan in scope["properties"].items():
        fields(plan, ref["properties"][op])
        check_anchor(ctx.source_index, plan["anchor"])
        meaningful(plan["basis"])
        string(plan["subject"])
        require(plan["kind"] in ("roundtrip", "idempotence", "invariant", "oracle"), "unknown property")
        require((plan["invariant"] is not None) == (plan["kind"] == "invariant"), "invariant value")
        require(type(plan["deadline"]) is int and plan["deadline"] > 0, "property timeout")
        samples(plan)
    for name, item in scope["targets"].items():
        fixed = ref["targets"][name]
        fields(item, fixed)
        for k in ("operation", "slot", "constraint", "variant"):
            same(item[k], fixed[k], "target probe " + k)
        meaningful(item["basis"])
        ok, sample = item["accepted"], item["sample"]
        require(type(ok) is bool and (fixed["accepted"] is None or ok == fixed["accepted"]), "target verdict")
        t = ctx.contract_model["operations"][item["operation"]]["target"]
        f = t["fields"][item["slot"]]
        if f["security"] == "secret" and sample["present"]:
            require(sample["value"] in ("<redacted>", "***"), "unmasked test value")
        children = [g["at"][-1] for g in t["fields"].values() if g["at"][:-1] == f["at"]]
        kind = item["constraint"]
        rule = dict(constraint=kind, value=f["constraints"][kind], shape=dict(properties=children),
                    source=dict(kind="wire", semantics=f["semantics"]))
        verify_value(rule, item["variant"], sample, ok)
        outcome = portable(rule, sample["present"], sample["value"])
        if outcome is not None and kind != "default":
            same(ok, outcome, "target predicate")


def methods(ctx, gate):
    notes = {}
    for skill, spec in ctx.testing_methods[gate].items():
        for topic, section in spec["sections"].items():
            notes[topic] = dict(skill=skill, heading=section["heading"], case="", finding="", anchor="",
                                method_sha256=digest([spec["files"], section]))
    return notes


def plan_evidence(ctx, gate, proof, previous):
    if gate == "G06":
        ctx.testing_methods = {}
        ctx.test_scope = outside(ctx, "test-scope")
        check_scope(ctx, ctx.test_scope, proof)
        previous = dict(policy=previous, test_scope=ctx.test_scope)
    ctx.testing_methods[gate] = instructions(gate, http=ctx.contract_http)
    return dict(policy=previous, methods=ctx.testing_methods[gate])


def inputs(ctx):
    data = dict(project=digest(ctx.project), inventory=digest(ctx.source_index),
                matrix=digest(ctx.matrix), execution=digest(ctx.execution), scope=digest(ctx.test_scope),
                oracles=digest(ctx.case_oracles), api=digest(ctx.contract_model))
    for gate, role in (("G03", "project-analysis"), ("G04", "refactoring-plan"), ("G05", "api-contract")):
        data[gate + "_seal"] = ctx.report[gate]["seal"]
        for name, value in ctx.delivered[gate][role]["content"].items():
            if name.endswith("_sha256"):
                data[gate + "_" + name] = value
    return data


def population(ctx):
    cases = {}
    ops = ctx.contract_model["operations"]
    tasks = ctx.design["tasks"]
    trace = read(safe_path(ctx.root, api_contract.FILES["trace"]))["operations"]
    entries = {}
    if ctx.contract_spec:
        spec = read(safe_path(ctx.root, api_contract.FILES["openapi"]))
        same(spec, ctx.contract_spec, "G05 OpenAPI")
        for path, routes in spec["paths"].items():
            for verb, route in routes.items():
                entries[route["operationId"]] = (verb.upper() + " " + path, route)

    def add(name, kind, op, links, env, data, values, *, operator="eq", gate="G09",
            slot="", scenario="", rule="", variant="", risk="", constraint=""):
        require(name not in cases, "duplicate generated case " + name)
        links = sorted(set(links))
        require(links and all(k in tasks for k in links), "unlinked test " + name)
        modules = sorted({tasks[k]["module"] for k in links})
        origins = sorted(m for m, info in ctx.design["migration"].items() if set(links) & set(info["tasks"]))
        source = dict(kind=kind, operation=op, environment=env, gate=gate, tasks=links, modules=modules,
                      origins=origins, waves=sorted({tasks[k]["wave"] for k in links}),
                      slot=slot, scenario=scenario, rule=rule, variant=variant, risk=risk, constraint=constraint)
        cases[name] = dict(binding=source, input=data, oracle=dict(operator=operator, values=values))

    for row in ctx.matrix:
        op, rule, name = row["subject"], row["rule"], row["id"]
        info = trace[op]
        target = info["rules"][rule]
        slot, constraint = "", ""
        data = row["input"]
        values = dict(result=row["expected"])
        if name in ctx.cases:
            slot = ctx.rules[rule]["slot"]
            constraint = ctx.rules[rule]["constraint"]
            data = ctx.examples[name]["input"]
            values.update(emission=ctx.judgments[name]["output"])
        elif name in ctx.case_oracles:
            oracle = ctx.case_oracles[name]
            values.update(outcome=oracle["outcome"], emission=oracle["emission"])
            if name in ctx.execution["positives"]:
                goal = ctx.execution["positives"][name]
                values.update(code=goal["code"], effects=goal["effects"])
        add(name, "field" if slot else "matrix", op, [target], row["environment"], data, values,
            gate=row["gate"], slot=slot, rule=rule, variant=row["variant"], operator=row["op"], constraint=constraint)
    for op, row in sorted(ops.items()):
        target, info = row["target"], trace[op]
        for scene, example in sorted(row["examples"].items()):
            s = target["scenarios"][scene]
            links = {example["task"]} | {info["rules"][k] for k in s["rules"]}
            envs = {r["environment"] for r in info["requirements"] if r["rule"] in s["rules"]}
            request, response = example["request"], example["response"]
            if published(row):
                entry, spec = entries[op]
                same(entry, target["entry"], "OpenAPI endpoint")
                test = spec["x-contract-scenarios"][scene]
                same(test, dict(s, example=example), "OpenAPI behavior")
                request, response = test["example"]["request"], test["example"]["response"]
                require(s["outcome"] in spec["responses"], "uncovered HTTP status")
            risks = [k for k, v in ctx.test_scope["risks"][op].items() if scene in v["scenarios"]]
            for env in sorted(envs or {ctx.project["environment"]}):
                values = dict(response=response, code=s["code"], status=s["status"], outcome=s["outcome"],
                              after=s["after"], effects=s["effects"], violations=s["violations"])
                for risk in ["", *sorted(risks)]:
                    kind = "risk" if risk else "scenario"
                    data = dict(request=request, before=s["before"], condition=s["condition"],
                                protocol=target["protocol"], entry=target["entry"])
                    expected = dict(values)
                    if risk:
                        check = ctx.test_scope["risks"][op][risk]
                        data["trigger"] = check["trigger"]
                        expected["risk"] = check["observed"]
                    add(key("S", op, scene, env, risk), kind, op, links, env, data, expected,
                        scenario=scene, variant=s["kind"], risk=risk)
    for name, item in sorted(ctx.test_scope["targets"].items()):
        op, slot = item["operation"], item["slot"]
        f = ops[op]["target"]["fields"][slot]
        data = dict(item["sample"], at=f["at"], direction=f["direction"], outcome=f["outcome"])
        add(name, "target", op, trace[op]["tasks"], ctx.project["environment"], data,
            dict(accepted=item["accepted"]), slot=slot, constraint=item["constraint"], variant=item["variant"])
    for task, item in sorted(ctx.test_scope["tasks"].items()):
        add(key("U", task), "task", "", [task], ctx.project["environment"], item["input"],
            dict(result=item["expected"]))
    return cases


def template(ctx):
    cases = population(ctx)
    for case in cases.values():
        case.update(dict.fromkeys(DETAILS.split(), ""), deadline=None, steps=[])
    return dict(inputs=inputs(ctx), methods=methods(ctx, "G06"), cases=cases)


def check_methods(ctx, actual, expected, cases, prior=()):
    fields(actual, expected)
    used = {m["finding"].strip() for m in prior}
    for topic, method in actual.items():
        fields(method, expected[topic])
        for k in ("skill", "heading", "method_sha256"):
            same(method[k], expected[topic][k], "unapplied method " + topic)
        check_anchor(ctx.source_index, method["anchor"])
        require(method["case"] in cases, "method outside case population")
        meaningful(method["finding"])
        require(method["finding"].strip() not in used, "repeated method finding")
        used.add(method["finding"].strip())


def validate(ctx, model):
    expected = template(ctx)
    fields(model, expected)
    same(model["inputs"], expected["inputs"], "test baseline")
    fields(model["cases"], expected["cases"])
    check_methods(ctx, model["methods"], expected["methods"], model["cases"])
    for name, ref in expected["cases"].items():
        item = model["cases"][name]
        fields(item, ref)
        for k in ("binding", "input", "oracle"):
            same(item[k], ref[k], "frozen " + name + "/" + k)
        for k in DETAILS.split():
            if k == "level":
                require(item[k] in ("unit", "integration", "contract", "system", "acceptance"), "test level")
            else:
                meaningful(item[k])
        require(type(item["deadline"]) is int and item["deadline"] > 0, "case timeout")
        require(ids(item["steps"], "ordered steps"), "missing execution steps")
        for step in item["steps"]:
            meaningful(step)
        require(item["acceptance"] != item["cleanup"], "indistinct acceptance and cleanup")
    return model


def review_template(ctx):
    return dict(suite=digest(ctx.test_model), seal=ctx.report["G06"]["seal"], methods=methods(ctx, "G07"),
                cases={k: dict(anchor="", basis="", finding="") for k in ctx.test_model["cases"]})


def review(ctx, obj):
    expected = review_template(ctx)
    fields(obj, expected)
    for k in ("suite", "seal"):
        same(obj[k], expected[k], "independent test review")
    fields(obj["cases"], expected["cases"])
    check_methods(ctx, obj["methods"], expected["methods"], obj["cases"], ctx.test_model["methods"].values())
    for name, row in obj["cases"].items():
        fields(row, expected["cases"][name])
        check_anchor(ctx.source_index, row["anchor"])
        meaningful(row["basis"])
        meaningful(row["finding"])
        require(row["basis"] != row["finding"] and row["finding"] != ctx.test_model["cases"][name]["acceptance"],
                "circular case review")
    return obj

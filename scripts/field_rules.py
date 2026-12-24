"""Mandatory cross-stage field checks. The scope comes from sources, never run counts."""

from gate_checks import Evidence, digest, fields, read, require, string
from gate_contracts import execution_key, outside, same
from field_cases import example_template, markdown, matrix
from field_sources import branches, identity, inventory, requirement

INVENTORY = "evidence/field-inventory.json"
EXAMPLES = "evidence/field-examples.json"
DOCUMENT = "evidence/field-api.md"
CONTROLS = "evidence/field-controls.json"


def artifacts(ctx, action):
    proof = Evidence(ctx.root)
    groups = outside(ctx, "G02")["operations"]
    rules = inventory(outside(ctx, "fields"), groups, proof)
    if action == "extract":
        return {INVENTORY: rules}
    same(read(proof.add(INVENTORY)), rules, "field inventory")
    subjects = set(groups["enable"])
    if ctx.project["through"] >= "G04":
        from gate_contracts import scope_graph
        subjects |= scope_graph(groups, outside(ctx, "G04")["graph"])
    required = branches(rules, subjects)
    if action == "examples":
        return {"field-requirements.json": [requirement(k) for k in required],
                EXAMPLES: example_template(required)}
    examples = read(proof.add(EXAMPLES))
    rows = matrix(rules, required, examples)
    return {DOCUMENT: markdown(rules, rows, examples), "field-matrix.json": rows}


def field_plan(ctx, gate, plan, proof, external):
    if gate == "G03":
        external = outside(ctx, "fields")
        ctx.rules = inventory(external, ctx.groups, proof)
        ctx.required = branches(ctx.rules)
        same(read(proof.add(INVENTORY)), ctx.rules, "field inventory")
    if gate == "G04":
        ctx.required = branches(ctx.rules, ctx.enabled | ctx.affected)
        actual = {execution_key(r) for r in ctx.strategy["requirements"]
                  if r["rule"].startswith("field-")}
        missing, extra = ctx.required.keys() - actual, actual - ctx.required.keys()
        require(not missing and not extra, f"field requirements missing={sorted(missing)} extra={sorted(extra)}")
        for subject, _, env, _ in map(execution_key, ctx.strategy["requirements"]):
            for rule in ctx.rules.values():
                if rule["subject"] == subject:
                    require(env in rule["source"]["environments"], f"unmapped field environment {env}")
    if gate == "G05":
        examples = read(proof.add(EXAMPLES))
        rows = matrix(ctx.rules, ctx.required, examples)
        external = outside(ctx, "oracles")
        same(external, {key: digest(row) for key, row in examples.items()}, "independent field oracle")
        ctx.cases = {r["id"]: r for r in rows}
        same(proof.add(DOCUMENT).read_text(encoding="utf-8"),
             markdown(ctx.rules, rows, examples), "field API document")
    if gate == "G06":
        same({r["id"]: r for r in plan["matrix"] if r["rule"].startswith("field-")},
             ctx.cases, "field case matrix")
    if "G08" <= gate <= "G14":
        planned = {r["id"] for r in plan["cases"] if r["rule"].startswith("field-")}
        require(planned <= ctx.cases.keys(), "unknown field case")
        if gate == "G08" and ctx.cases:
            require(planned, "pilot needs a frozen field case")
    return external


def controls(ctx, record, proof):
    # One original and one deliberately broken probe per rejectable rule, in isolation.
    groups = {}
    for name, case in ctx.cases.items():
        if not case["expected"]["accepted"]:
            groups.setdefault(case["rule"], set()).add(name)
    data = read(proof.add(CONTROLS))
    fields(data, groups)
    for rule, options in groups.items():
        item = data[rule]
        fields(item, "run_id version case input_sha256 original mutant".split())
        require(item["case"] in options, "wrong field control")
        case = ctx.cases[item["case"]]
        for key in ("version", "run_id"):
            same(item[key], record[key], "control run")
        same(item["input_sha256"], case["input"], "control input")
        same(item["original"], case["expected"], "control baseline")
        same(item["mutant"], dict(field=case["expected"]["field"], accepted=True), "surviving field mutation")


def trace_name(gate, phase):
    return f"evidence/{gate}-{phase}-hits.json"


def field_observation(ctx, gate, phase, record, proof, stats):
    if gate == "G07" and phase == "final" and ctx.cases:
        controls(ctx, record, proof)
    if not "G08" <= gate <= "G14":
        return
    actual = {row["id"]: row["actual"] for row in record["runs"] if row["id"] in ctx.cases}
    if not actual:
        require(phase != "interim" or not any(c["id"] in ctx.cases for c in ctx.plans[gate]["cases"]),
                "missing interim field probe")
        return
    data = read(proof.add(trace_name(gate, phase)))
    fields(data, actual)
    for name, value in actual.items():
        case = ctx.cases[name]
        trace = data[name]
        fields(trace, "trace_id run_id version subject environment variant input_sha256 events result".split())
        token = string(trace["trace_id"])
        require(token not in ctx.trace_ids, "reused field trace")
        same(token, ctx.trace_links[(record["run_id"], name)], "raw trace ID")
        ctx.trace_ids.add(token)
        for k in ("version", "run_id"):
            same(trace[k], record[k], "trace " + k)
        for k in ("subject", "environment", "variant"):
            same(trace[k], case[k], "trace " + k)
        same(trace["input_sha256"], case["input"], "trace input")
        same(trace["result"], value, "trace readback")
        require(type(trace["events"]) is list, "missing validator events")
        hits = [e for e in trace["events"] if e["rule"] == case["rule"]]
        expected = dict(rule=case["rule"], field=value["field"], accepted=value["accepted"],
                        normalized=value["normalized"])
        same(hits, [expected], f"missing or ambiguous validator hit {name}")
    stats["verified_fields"] = sorted(actual)


def coverage(ctx):
    if not hasattr(ctx, "required"):
        return dict(status="UNKNOWN", required=None)
    keys = {identity(k): k for k in ctx.required}
    required = set(keys)
    total = len(required)

    def measure(names):
        missing = sorted(required - set(names))
        n = total - len(missing)
        return dict(count=n, percent=round(100*n/total, 6) if total else None, missing=missing)

    def frozen(gate):
        return ctx.report.get(gate, {}).get("sealed") is not None

    def stage(gate):
        return measure(required if frozen(gate) else set())

    result = dict(status=("UNKNOWN" if not frozen("G03") else "TRACKED" if total else "NO_FIELDS"),
                  extracted_rules=len(ctx.rules), required=total, inventory=stage("G03"),
                  planned=stage("G04"), documented=stage("G05"), designed=stage("G06"),
                  branches={name: requirement(key) for name, key in keys.items()}, executions={})
    for gate in ctx.route:
        if not "G08" <= gate <= "G14":
            continue
        row = ctx.report.get(gate, {})
        verified = set()
        if row.get("sealed") in ("final", "collect"):
            verified.update(row["final"].get("verified_fields", []))
        results = row.get("final", {}).get("results", {})
        done = {name for name in required if results.get(name) in ("PASS", "FAIL")}
        if not frozen(gate) or row.get("status") == "STALE":
            done = set()
        failed = {name for name in required if results.get(name) == "FAIL"}
        passed = {name for name in verified if results.get(name) == "PASS"}
        rules = {k[1] for k in keys.values()}
        incomplete = {keys[name][1] for name in required - passed}
        result["executions"][gate] = dict(
            executed=measure(done), hit=measure(verified), passed=measure(passed),
            failed=sorted(failed), stale=sorted(name for name in required if results.get(name) == "STALE"),
            complete_ratio=round(100 * (1 - len(incomplete)/len(rules)), 6) if rules else None,
            complete_rules=len(rules - incomplete),
            incomplete_rules=sorted(incomplete))
    return result

"""Mandatory cross-stage field checks. The scope comes from sources, never run counts."""

from assurance import check_control, outcomes, reconcile, validate_chain
from api_contracts import PROFILES, bind, draft, expand, verify_trace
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
    policy = outside(ctx, "fields")
    rules = inventory(policy, groups, proof)
    if action == "discover":
        return {"api.template.json": draft(policy, rules)}
    contracts = outside(ctx, "api")
    if action == "expand":
        return {"api.expanded.json": expand(contracts, rules)}
    bind(policy, rules, contracts, proof)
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
                EXAMPLES: example_template(required, rules)}
    examples = read(proof.add(EXAMPLES))
    rows = matrix(rules, required, examples, contracts)
    return {DOCUMENT: markdown(rules, rows, examples, contracts), "field-matrix.json": rows}


def field_plan(ctx, gate, plan, proof, external):
    if gate == "G03":
        external = outside(ctx, "fields")
        ctx.rules = inventory(external, ctx.groups, proof)
        ctx.contracts = outside(ctx, "api")
        bind(external, ctx.rules, ctx.contracts, proof)
        from api_contracts import group_fields
        ctx.by_slot = group_fields(ctx.rules)
        review = outside(ctx, "review")
        reconcile(ctx.contracts, ctx.rules, review, proof, external)
        external = {"sources": external, "contracts": ctx.contracts, "review": review}
        ctx.required = branches(ctx.rules)
        same(read(proof.add(INVENTORY)), ctx.rules, "field inventory")
    if gate == "G04":
        ctx.required = branches(ctx.rules, ctx.enabled | ctx.affected)
        actual = {execution_key(r) for r in ctx.strategy["requirements"]
                  if r["rule"].startswith("field-")}
        missing, extra = ctx.required.keys() - actual, actual - ctx.required.keys()
        require(not missing and not extra, f"field requirements missing={sorted(missing)} extra={sorted(extra)}")
        environments = {}
        for subject, _, env, _ in map(execution_key, ctx.strategy["requirements"]):
            environments.setdefault(subject, set()).add(env)
        for rule in ctx.rules.values():
            missing = environments.get(rule["subject"], set()) - set(rule["source"]["environments"])
            require(not missing, f"unmapped field environments {sorted(missing)}")
    if gate == "G05":
        examples = read(proof.add(EXAMPLES))
        ctx.examples = examples
        rows = matrix(ctx.rules, ctx.required, examples, ctx.contracts)
        external = outside(ctx, "oracles")
        same(external, {key: digest(row) for key, row in examples.items()}, "independent field oracle")
        ctx.cases = {r["id"]: r for r in rows}
        judges = outside(ctx, "judgments")
        ctx.judgments = outcomes(ctx, judges, proof)
        external = dict(oracles=external, judgments=judges)
        same(proof.add(DOCUMENT).read_text(encoding="utf-8"),
             markdown(ctx.rules, rows, examples, ctx.contracts), "field API document")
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
        if not case["expected"]["state"].get("rule_accepted", case["expected"]["accepted"]) and not case["variant"].startswith("priority"):
            groups.setdefault(case["rule"], set()).add(name)
    data = read(proof.add(CONTROLS))
    fields(data, groups)
    invocations = {}
    for rule, options in groups.items():
        item = data[rule]
        fields(item, "run_id version case input_sha256 original mutant executions".split())
        require(item["case"] in options, "wrong field control")
        case = ctx.cases[item["case"]]
        for key in ("version", "run_id"):
            same(item[key], record[key], "control run")
        same(item["input_sha256"], case["input"], "control input")
        same(item["original"], case["expected"], "control baseline")
        same(item["mutant"], dict(field=case["expected"]["field"], accepted=True), "surviving field mutation")
        fields(item["executions"], ("original", "mutant"))
        check_control(item, rule, proof, invocations)
    batch = read(proof.add("evidence/mutation-runs.json"))
    fields(batch, ("run_id", "version", "invocations", "artifacts"))
    same(batch["run_id"], record["run_id"], "mutation batch")
    same(batch["version"], record["version"], "mutation candidate")
    same(batch["invocations"], invocations, "mutation child execution log")
    artifacts = {}
    for obs in invocations.values():
        path = obs["artifact"]
        if path in artifacts:
            same(artifacts[path], obs["changed"], "reused mutation artifact")
        artifacts[path] = obs["changed"]
    same(batch["artifacts"], artifacts, "mutation build manifest")
    ctx.attempt_ids.update(invocations)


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
        fields(trace, "trace_id run_id version subject environment variant input_sha256 events result wire".split())
        token = string(trace["trace_id"])
        require(token not in ctx.trace_ids and token not in ctx.attempt_ids, "reused field trace")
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
        expected = dict(rule=case["rule"], field=value["field"],
                        accepted=value["state"].get("rule_accepted", value["accepted"]),
                        normalized=value["normalized"])
        same(hits, [expected], f"missing or ambiguous validator hit {name}")
        verify_trace(ctx, case, trace, value)
        validate_chain(ctx.rules, ctx.contracts, case, trace["events"], value)
        same(trace["events"], ctx.judgments[name]["events"], "frozen validation chain")
        same(ctx.chain_links[(record["run_id"], name)], digest(trace), "raw chain digest")
    stats["run_id"] = record["run_id"]
    stats["verified_fields"] = sorted(actual)


def failed_hits(ctx, gate, phase, record, proof, stats):
    """Diagnostic only. Failed unsealed attempts confer no successful gate credit."""
    if not ("G08" <= gate <= "G14" and phase == "final" and stats.get("results")):
        return
    data = read(proof.add(trace_name(gate, phase)))
    verified, tokens, logs = [], set(), {}
    for row in record["runs"]:
        name = row["id"]
        if name not in ctx.cases or stats["results"].get(name) not in ("PASS", "FAIL"):
            continue
        case = ctx.cases[name]
        trace = data[name]
        if row["evidence"] not in logs:
            logs[row["evidence"]] = read(proof.add(row["evidence"]))
        raw = logs[row["evidence"]][name]
        token = string(raw["trace_id"])
        require(token not in tokens | ctx.trace_ids, "reused field trace")
        tokens.add(token)
        same(trace["trace_id"], token, "trace ID")
        same(raw["chain_sha256"], digest(trace), "raw chain digest")
        for k in ("run_id", "version"):
            same(raw[k], record[k], "failed attempt")
            same(trace[k], record[k], "failed trace")
        for k in ("environment", "variant"):
            same(raw[k], case[k], "failed execution")
            same(trace[k], case[k], "failed trace")
        same(trace["subject"], case["subject"], "failed subject")
        same(trace["input_sha256"], case["input"], "failed input")
        same(raw["actual"], row["actual"], "failed raw result")
        same(trace["result"], row["actual"], "failed result")
        verify_trace(ctx, case, trace, row["actual"])
        validate_chain(ctx.rules, ctx.contracts, case, trace["events"], row["actual"])
        verified.append(name)
    stats["observed_hits"] = sorted(verified)
    stats["run_id"] = record["run_id"]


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
    def population(names, gate):
        names = sorted(set(names))
        known = frozen(gate)
        return dict(required=len(names), count=len(names) if known else 0,
                    missing=[] if known else names, percent=100 if names and known else None)

    result["operations"] = population(sum(ctx.groups.values(), []), "G02")
    result["fields"] = population((r["slot"] for r in ctx.rules.values()), "G03")
    result["designed_rules"] = population((k[1] for k in keys.values()), "G06")
    result["denominator"] = digest(sorted(keys.values()))
    result["dispositions"] = ctx.groups
    result["excluded_operations"] = sorted(set(ctx.contracts) - (ctx.enabled | getattr(ctx, "affected", set())))
    result["case_history"] = {name: [] for name in required}
    segments = {}
    for name, key in keys.items():
        rule = ctx.rules[key[1]]
        meta = ctx.contracts[rule["subject"]]["fields"][rule["slot"]]
        labels = ["direction/" + rule["direction"], "field/" + rule["slot"],
                  "operation/" + key[0], "environment/" + key[2], "variant/" + key[3],
                  "rule/" + key[1]]
        if rule["direction"] == "response":
            labels.append("outcome/" + rule["outcome"])
            outcome = ctx.required[key]
            if frozen("G05"):
                outcome = ctx.cases[name]["expected"]["accepted"]
            labels.append("response/pending" if outcome is None else
                          "response/live" if outcome else "response/mutation")
        if rule["constraint"] == "profile":
            labels.append("specialist/all")
            labels += ["profile/" + p for p in meta["profiles"] if key[3] in PROFILES[p].split()]
        for label in labels:
            segments.setdefault(label, set()).add(name)
        result["branches"][name].update(slot=rule["slot"], direction=rule["direction"],
                                        path=rule["path"], outcome=rule["outcome"])
    result["segments"] = {label: dict(required=len(names),
                                      designed=len(names) if frozen("G06") else 0,
                                      documented=len(names) if frozen("G05") else 0)
                          for label, names in sorted(segments.items())}
    for gate in ctx.route:
        if not "G08" <= gate <= "G14":
            continue
        row = ctx.report.get(gate, {})
        verified = set()
        if row.get("sealed") in ("final", "collect"):
            verified.update(row["final"].get("verified_fields", []))
        results = row.get("final", {}).get("results", {})
        observed = set(row.get("final", {}).get("observed_hits", []))
        if row.get("status") == "STALE":
            verified.clear()
            observed.clear()
        hits = verified | observed
        done = {name for name in required if results.get(name) in ("PASS", "FAIL")}
        if not frozen(gate) or row.get("status") == "STALE":
            done = set()
        failed = {name for name in required if results.get(name) == "FAIL"}
        passed = {name for name in verified if results.get(name) == "PASS"}
        for name in sorted(required & results.keys()):
            result["case_history"][name].append(dict(gate=gate, version=row.get("version"),
                status=results[name], hit=name in hits, valid=name in passed,
                run=row.get("final", {}).get("run_id")))
        rules = {k[1] for k in keys.values()}
        incomplete = {keys[name][1] for name in required - passed}
        result["executions"][gate] = dict(
            executed=measure(done), hit=measure(hits), passed=measure(passed),
            failed=sorted(failed), stale=sorted(name for name in required if results.get(name) == "STALE"),
            complete_ratio=round(100 * (1 - len(incomplete)/len(rules)), 6) if rules else None,
            complete_rules=len(rules - incomplete),
            incomplete_rules=sorted(incomplete))
        detail = result["executions"][gate]["segments"] = {}
        for label, names in sorted(segments.items()):
            detail[label] = dict(required=len(names), executed=len(names & done),
                                 hit=len(names & hits), passed=len(names & passed),
                                 percent=round(100 * len(names & passed) / len(names), 6),
                                 missing=sorted(names - passed))
    return result

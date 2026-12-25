"""G05 independent scope, trace inputs, behavior examples and compatibility decisions."""
from copy import deepcopy
import re

from api_contracts import FIELD_TEXT, OP_TEXT, parameter
from assistants import OPENAPI, instructions
from contract_wire import build, check_examples, check_wire, coordinates, roundtrip, route
from deliveries import meaningful
from gate_checks import digest, encode, fields, ids, read, require, safe_path, string, texts
from gate_contracts import outside, same
from runtime_evidence import http_entry
from source_analysis import check_anchor

MODEL = "evidence/api-model.json"
BEHAVIOR = "preconditions encoding ordering transaction retry timeout recovery"
SCENARIO = "condition code priority before after"
FIELD = "direction outcome at types constraints semantics profiles order conflicts " + FIELD_TEXT
KEYS = OP_TEXT + " outcomes absent fields schemes disabled scenarios dependencies calls " + BEHAVIOR


def scenario(kind, outcome):
    return dict(kind=kind, outcome=outcome, status="", **dict.fromkeys(SCENARIO.split(), ""),
                effects=[], violations=[], predicates={}, rules=[], application_error=False)


def baseline(ctx, op):
    item = ctx.contracts.get(op)
    if not item:
        return dict(**dict.fromkeys(OP_TEXT.split(), ""), fields={}, absent={}, outcomes={}, schemes={})
    result = {key: item[key] for key in OP_TEXT.split() + ["absent", "outcomes"]}
    result.update(fields={}, schemes={})
    for slot, meta in item["fields"].items():
        group = ctx.by_slot[slot]
        source = next(iter(group.values()))["source"]
        require(source["kind"] != "openapi" or http_entry(item), "OpenAPI cannot use a non-HTTP entry")
        caps = {k: parameter(r) for k, r in group.items() if k != "profile"}
        f = {k: meta[k] for k in ("direction outcome types profiles order conflicts " + FIELD_TEXT).split()}
        f.update(at=coordinates(item, meta), constraints=caps, semantics=source["semantics"])
        result["fields"][slot] = f
        if "identity" in group and group["identity"]["source"]["kind"] == "openapi":
            doc = read(safe_path(ctx.root, group["identity"]["source"]["file"]))
            for alternative in caps["identity"]:
                for name in alternative:
                    result["schemes"][name] = doc["components"]["securitySchemes"][name]
    return result


def scope_template(ctx):
    rows = {}
    for op, design in sorted(ctx.design["operations"].items()):
        base = baseline(ctx, op)
        disabled = design["disposition"] == "disable"
        names = sorted(base["outcomes"])
        samples = {k: scenario(k, names[0 if k == "success" else -1] if names else "")
                   for k in (["failure"] if disabled else ["success", "failure"])}
        before = dict(base, disabled=False, **dict.fromkeys(BEHAVIOR.split(), ""),
                      scenarios=samples, dependencies={}, calls=[])
        after = deepcopy(before)
        after["disabled"] = disabled
        rows[op] = dict(anchor="", basis="", baseline=before, target=after)
    return dict(operations=rows, approvals={})


def comparison(scope):
    result = {}
    for op, row in sorted(scope["operations"].items()):
        old, new = row["baseline"], row["target"]

        def line(path, left, right):
            key = "D-" + digest([op, path])[:24]
            changed = encode(left) != encode(right)
            result[key] = dict(operation=op, path=path, old=left, target=right, changed=changed)
            if changed:
                result[key]["approval"] = scope["approvals"].get(key)

        for name in sorted(set(old) | set(new)):
            if name not in ("fields", "scenarios"):
                line([name], old.get(name), new.get(name))
                continue
            for key in sorted(set(old[name]) | set(new[name])):
                a, b = old[name].get(key), new[name].get(key)
                if a is None or b is None:
                    line([name, key], a, b)
                else:
                    for attr in sorted(set(a) | set(b)):
                        if attr == "constraints":
                            for rule in sorted(set(a[attr]) | set(b[attr])):
                                line([name, key, attr, rule], {rule: a[attr][rule]} if rule in a[attr] else {},
                                     {rule: b[attr][rule]} if rule in b[attr] else {})
                        else:
                            line([name, key, attr], a.get(attr), b.get(attr))
    return result


def changes(scope):
    return {key: dict(operation=v["operation"], path=v["path"], old=v["old"], target=v["target"],
                      binding=digest([v["old"], v["target"]]), reason="", consumers=[], expiry="",
                      approval="", task="")
            for key, v in comparison(scope).items() if v["changed"]}


def validate_item(ctx, op, item, target):
    fields(item, KEYS.split())
    texts(item, OP_TEXT)
    for key in BEHAVIOR.split():
        meaningful(item[key])
    http = http_entry(item)
    if http:
        route(item)
        require(type(item["schemes"]) is dict, "missing HTTP schemes")
    else:
        same(item["schemes"], {}, "non-HTTP security schemes")
    disabled = target and ctx.design["operations"][op]["disposition"] == "disable"
    require(item["disabled"] is disabled, "G02 disposition conflict " + op)
    for f in item["fields"].values():
        fields(f, FIELD.split())
        texts(f, FIELD_TEXT)
        require(type(f["at"]) is list and f["at"], "missing wire coordinate")
        require(ids(f["order"], "validation order") == f["constraints"].keys(), "missing validation rule")
        ids(f["profiles"], "profiles")
        if "password" in f["profiles"] or (f["at"][0] in ("header", "cookie") and len(f["at"]) > 1 and
                                          f["at"][1].lower() in ("authorization", "cookie", "set-cookie")):
            same(f["security"], "secret", "sensitive field")
        for conflict, rules in f["conflicts"].items():
            require(ids(rules, conflict) <= f["constraints"].keys(), "unknown validation conflict")
    check_wire(item)
    absent = {"request", "response"} - {f["direction"] for f in item["fields"].values()}
    fields(item["absent"], absent)
    for basis in item["absent"].values():
        string(basis)
    outcomes = item["outcomes"]
    require(type(outcomes) is dict and outcomes, "missing outcomes")
    for name, text in outcomes.items():
        string(name)
        string(text)
    if "response" not in absent:
        fields(outcomes, {f["outcome"] for f in item["fields"].values() if f["direction"] == "response"})
    branches = item["scenarios"]
    require(type(branches) is dict and branches, "missing scenarios")
    for key, s in branches.items():
        string(key)
        fields(s, scenario("", ""))
        texts(s, SCENARIO)
        meaningful(s["condition"])
        effects = ids(s["effects"], "effects")
        violations = ids(s["violations"], "violations")
        require(type(s["predicates"]) is dict, "predicate table")
        if disabled:
            require(not effects and s["before"] == s["after"], "disabled operation changed state")
        if s["kind"] == "success":
            require(not violations, "positive example violates input contract")
        if target:
            mapped = ctx.design["operations"][op]["rules"]
            links = ids(s["rules"], "scenario rules")
            required = {r["rule"] for r in ctx.strategy["requirements"] if r["subject"] == op}
            require(links <= mapped.keys() and (links or not mapped) and (not required or links & required),
                    "unbound G04 rule " + op)
        if http:
            code = s["status"]
            require(re.fullmatch("[1-5][0-9]{2}", code), "concrete HTTP example status required")
            choice = next((c for c in (code, code[0] + "XX", "default") if c in outcomes), None)
            same(choice, s["outcome"], "HTTP status dispatch")
            require(s["kind"] != "success" or code.startswith("2"), "invalid HTTP success status")
            require(s["application_error"] is (s["kind"] == "failure" and code.startswith("2")),
                    "explicit application error for a 2xx rejection")
        else:
            same(s["status"], "", "non-HTTP status")
            require(s["application_error"] is False, "HTTP indicator on native protocol")
    require({s["kind"] for s in branches.values()} == ({"failure"} if disabled else {"success", "failure"}),
            "missing success or failure scenario " + op)
    require({s["outcome"] for s in branches.values()} == outcomes.keys(), "uncovered outcome " + op)
    require(type(item["dependencies"]) is dict, "dependency map")
    for key, dep in item["dependencies"].items():
        string(key)
        fields(dep, ["exchange", "failure"])
        meaningful(dep["exchange"])
        meaningful(dep["failure"])
    require(ids(item["calls"], "operation calls") <= ctx.design["operations"].keys(), "unknown operation call")


def plan_evidence(ctx, external):
    scope = ctx.contract_scope = outside(ctx, "contract-scope")
    fields(scope, ("operations", "approvals"))
    fields(scope["operations"], ctx.design["operations"])
    dependencies = set()
    for op, row in scope["operations"].items():
        fields(row, ["anchor", "basis", "baseline", "target"])
        check_anchor(ctx.source_index, row["anchor"])
        meaningful(row["basis"])
        if op in ctx.contracts:
            for name, value in baseline(ctx, op).items():
                same(row["baseline"][name], value, "G03 baseline " + op + " " + name)
        validate_item(ctx, op, row["baseline"], False)
        validate_item(ctx, op, row["target"], True)
        dependencies.update(row["target"]["dependencies"])
    same(sorted(dependencies), sorted(ctx.strategy["dependencies"]), "G04 dependency coverage")
    expected = changes(scope)
    fields(scope["approvals"], expected)
    for key, change in expected.items():
        decision = scope["approvals"][key]
        fields(decision, change)
        for name in ("operation", "path", "old", "target", "binding"):
            same(decision[name], change[name], "stale compatibility decision " + key)
        meaningful(decision["reason"])
        meaningful(decision["expiry"])
        require(ids(decision["consumers"], "affected consumers"), "missing consumer")
        require(re.fullmatch(r"\S+[:#]\S+", string(decision["approval"])), "approval reference")
        require(change["operation"] in ctx.design["tasks"][decision["task"]]["operations"], "wrong change task")
    ctx.contract_http = any(http_entry(row[k]) for row in scope["operations"].values()
                            for k in ("baseline", "target"))
    ctx.contract_methods = instructions("G05", http=ctx.contract_http)
    return dict(policy=external, scope=scope, contract_methods=ctx.contract_methods)


def template(ctx):
    inputs = dict(project=digest(ctx.project), sources=digest(ctx.source_index), scope=digest(ctx.contract_scope),
                  api=digest(ctx.contracts), rules=digest(ctx.rules), cases=digest(ctx.cases),
                  examples=digest(ctx.examples), judgments=digest(ctx.judgments))
    for gate, role in (("G03", "project-analysis"), ("G04", "refactoring-plan")):
        inputs[gate + "_seal"] = ctx.report[gate]["seal"]
        for k, v in ctx.delivered[gate][role]["content"].items():
            if k.endswith("_sha256"):
                inputs[gate + "_" + k] = v
    methods = {}
    for name, spec in ctx.contract_methods.items():
        for topic, section in spec["sections"].items():
            methods[topic] = dict(skill=name, heading=section["heading"], operation="", anchor="", finding="",
                                  method_sha256=digest([spec["files"], section]))
    operations = {}
    for op, row in sorted(ctx.contract_scope["operations"].items()):
        examples = {k: dict(request={}, response={}, anchor="", task="", evidence="")
                    for k in row["target"]["scenarios"]}
        operations[op] = dict(target=deepcopy(row["target"]), examples=examples,
                              disposition=ctx.design["operations"][op]["disposition"])
    return dict(inputs=inputs, methods=methods, operations=operations)


def validate(ctx, model):
    expected = template(ctx)
    fields(model, expected)
    same(model["inputs"], expected["inputs"], "stale G03/G04/G05 inputs")
    fields(model["methods"], expected["methods"])
    findings = {v["finding"].strip() for m in (ctx.analysis_model, ctx.design) for v in m["methods"].values()}
    for topic, ref in expected["methods"].items():
        method = model["methods"][topic]
        fields(method, ref)
        for k in ("skill", "heading", "method_sha256"):
            same(method[k], ref[k], "unapplied skill " + topic)
        op = method["operation"]
        require(op in expected["operations"], "unknown skill operation")
        if ref["skill"] == OPENAPI:
            row = ctx.contract_scope["operations"][op]
            require(any(http_entry(row[k]) for k in ("baseline", "target")), "HTTP method on non-HTTP operation")
        check_anchor(ctx.source_index, method["anchor"])
        meaningful(method["finding"])
        require(method["finding"].strip() not in findings, "reused skill finding")
        findings.add(method["finding"].strip())
    fields(model["operations"], expected["operations"])
    for op, ref in expected["operations"].items():
        entry = model["operations"][op]
        fields(entry, ref)
        same(entry["disposition"], ref["disposition"], "G02 disposition")
        same(entry["target"], ref["target"], "unapproved target " + op)
        fields(entry["examples"], ref["examples"])
        for name, example in entry["examples"].items():
            fields(example, ref["examples"][name])
            check_anchor(ctx.source_index, example["anchor"])
            meaningful(example["evidence"])
            task = string(example["task"])
            require(op in ctx.design["tasks"][task]["operations"], "wrong example task")
            rules = entry["target"]["scenarios"][name]["rules"]
            require(not rules or task in {ctx.design["operations"][op]["rules"][k] for k in rules},
                    "example outside rule tasks")
        check_examples(entry["target"], entry["examples"])
    spec = build(model["operations"], ctx.project["revision"])
    if spec:
        roundtrip(spec, model["operations"])
    return spec


def final_evidence(ctx, proof):
    model = read(proof.add(MODEL))
    ctx.contract_spec = validate(ctx, model)
    ctx.contract_model = model

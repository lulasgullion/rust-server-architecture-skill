"""Cross-stage requirements. External inputs are owned by the caller, never by a receipt."""

import datetime as dt
import hashlib
import json
import re

from gate_checks import (
    compare, count, digest, encode, equal_sets, fields, ids, number, passed, read,
    require, safe_path, string, texts, timestamp,
)
from gate_policy import CONTROLS, ENGINEERING, LIMITS, case_template

LEVELS = ("static", "replay", "paired")
UNITS = {"duration_seconds": "s", "recovery_seconds": "s", "rpo_seconds": "s", "samples": "count",
         "lost_units": "count", "traffic_percent": "%"}
PACKAGES = {"documents": {"documents"},
            "runnable": {"documents", "source", "dependencies", "startup"},
            "release": {"documents", "source", "dependencies", "startup", "artifact", "restore"}}


def package(through):
    if through >= "G14":
        return "release"
    return "runnable" if through >= "G08" else "documents"


def hash_value(value):
    require(re.fullmatch("[0-9a-f]{64}", string(value)) is not None, "expected SHA-256")


def same(left, right, label):
    require(encode(left) == encode(right), f"{label} mismatch")


def outside(ctx, name):
    return read(safe_path(ctx.trust, name + ".json"))


def execution_key(row):
    return tuple(row[k] for k in ("subject", "rule", "environment", "variant"))


def scope_graph(groups, graph):
    """Derive affected operations by traversing consumers of changed components."""
    fields(graph, "components changed operations".split())
    components = graph["components"]
    require(type(components) is dict and components, "missing dependency graph")
    for name, deps in components.items():
        string(name)
        require(ids(deps, name) <= components.keys(), "unknown component")
    closure = ids(graph["changed"], "changes")
    require(closure <= components.keys(), "unknown changed component")
    while True:
        previous = len(closure)
        closure.update(k for k, deps in components.items() if closure.intersection(deps))
        if len(closure) == previous:
            break
    all_ops = set(sum(groups.values(), []))
    fields(graph["operations"], all_ops)
    affected = set()
    for op, deps in graph["operations"].items():
        require(ids(deps, op) and set(deps) <= components.keys(), "unmapped consumer")
        if closure.intersection(deps):
            affected.add(op)
    return affected


def validate_inventory(groups, external):
    fields(external, ("sources", "operations"))
    same(external["operations"], groups, "external dispositions")
    sources = external["sources"]
    require(type(sources) is dict and sources, "missing discovery sources")
    found = set()
    for key, values in sources.items():
        found.update(ids(values, string(key)))
    equal_sets(found, set(sum(groups.values(), [])), "discovery union")


def validate_strategy(ctx, strategy):
    fields(strategy, "graph requirements comparison dependencies commands limits".split())
    ctx.affected = scope_graph(ctx.groups, strategy["graph"])
    required = ctx.enabled | set(ctx.groups["disable"]) | ctx.affected
    rows = strategy["requirements"]
    require(isinstance(rows, list) and (rows or (not required and ctx.project["through"] <= "G05")),
            "missing required branches")
    keys = set()
    for row in rows:
        fields(row, "subject rule environment variant".split())
        texts(row, "subject rule environment variant")
        key = execution_key(row)
        require(key not in keys, "duplicate required branch")
        keys.add(key)
    equal_sets(required, {k[0] for k in keys}, "affected operation coverage")
    fields(strategy["comparison"], required)
    require(all(mode in LEVELS for mode in strategy["comparison"].values()), "unknown comparison level")
    ids(strategy["dependencies"], "dependencies")
    through = ctx.project["through"]
    fields(strategy["limits"], [g for g in LIMITS if g <= through])
    fields(strategy["commands"], [g for g in ENGINEERING if g <= through])
    for gate, metrics in strategy["limits"].items():
        require(LIMITS[gate].keys() <= metrics.keys(), "missing external limits")
        for key, item in metrics.items():
            fields(item, ("op", "target", "unit"))
            texts(item, "op unit")
            require(number(item["target"]) and item["op"] in ("<=", ">="), "bad bound")
            if key in UNITS:
                require(item["unit"] == UNITS[key], f"wrong unit {key}")
    ctx.strategy = strategy


def validate_matrix(ctx, plan):
    expected = {execution_key(row) for row in ctx.strategy["requirements"]}
    rows = plan["matrix"]
    actual = {execution_key(row) for row in rows}
    require(len(actual) == len(rows), "duplicate execution key")
    equal_sets(expected, actual, "matrix operations and variants")
    for row in rows:
        if row["subject"] in ctx.groups["disable"]:
            same([row["op"], row["expected"]], ["eq", {"rejected": True, "effects": []}],
                 "disabled probe")


def frozen_cases(ctx, gate, plan):
    expected = {r["id"]: {k: r[k] for k in case_template()} for r in ctx.matrix}
    needed = {r["id"] for r in ctx.matrix if r["gate"] == gate}
    if gate in ("G09", "G10", "G11", "G12", "G14"):
        needed.update(expected)
    by_key = {execution_key(r): r["id"] for r in ctx.matrix}
    actual = {c["id"]: c for c in plan["cases"]}
    for key, case in actual.items():
        if key in expected or execution_key(case) in by_key:
            same(case, expected.get(key), f"changed frozen case {key}")
    require(needed <= actual.keys(), f"missing regression cases: {sorted(needed-actual.keys())}")


def check_contract(ctx, gate, plan):
    """Only the stage that introduces an external input incorporates it into the chain."""
    require(plan["scope"] == ctx.project["scope"], "scope differs from mandate")
    if gate == "G01":
        same(plan["version"], ctx.project["baseline"], "source baseline")
    if gate == "G02":
        inventory = outside(ctx, gate)
        validate_inventory(plan["operations"], inventory)
        return inventory
    if gate == "G04":
        strategy = outside(ctx, gate)
        validate_strategy(ctx, strategy)
        return strategy
    if gate == "G06":
        validate_matrix(ctx, plan)
        ctx.case_oracles = outside(ctx, "case_oracles")
        ordinary = {r["id"]: r for r in plan["matrix"]
                    if r["id"] not in ctx.cases and r["subject"] in ctx.contracts}
        fields(ctx.case_oracles, ordinary)
        from contract_runtime import validate_terminal
        for name, case in ordinary.items():
            oracle = ctx.case_oracles[name]
            fields(oracle, ("case_sha256", "outcome", "emission", "basis", "reviewer"))
            texts(oracle, "basis reviewer")
            same(oracle["case_sha256"], digest(case), "ordinary case binding")
            validate_terminal(ctx, case["subject"], oracle["outcome"], oracle["emission"])
        return ctx.case_oracles
    if "G08" <= gate <= "G14":
        frozen_cases(ctx, gate, plan)
    if gate in ENGINEERING:
        same(plan["commands"], ctx.strategy["commands"][gate], "native commands")
    if gate in LIMITS:
        same(plan["limits"], ctx.strategy["limits"][gate], "committed limits")
    if "G09" <= gate <= "G15":
        same(plan["environment"], ctx.project["environment"], "target environment")
    if gate == "G09":
        equal_sets(ctx.affected, ids(plan["affected"], "affected"), "affected operations")
    if gate in ("G08", "G09"):
        composition = plan["composition"]
        fields(composition, "source artifact configuration dependencies instances flags".split())
        for value in composition.values():
            hash_value(value)
        same(plan["version"], digest(composition), "candidate fingerprint")
        same(composition, outside(ctx, gate), "external composition")
        return composition
    if gate == "G10":
        require(bool(ctx.strategy["dependencies"]) == (plan["mode"] == "real-dependency"),
                "dependency inventory mismatch")
    if gate == "G11":
        require(all(LEVELS.index(plan["mode"]) >= LEVELS.index(level)
                    for level in ctx.strategy["comparison"].values()), "comparison level too low")
    if gate == "G15":
        return rollout_policy(ctx, plan)


def rollout_policy(ctx, plan):
    auth = outside(ctx, "G15")
    fields(auth, "approval starts expires bands".split())
    same(auth["approval"], read(safe_path(ctx.root, plan["authorization"])), "external authorization")
    require(timestamp(auth["starts"]) < instant(auth["expires"]), "empty authorization interval")
    bands = auth["bands"]
    require(type(bands) is list and len(bands) >= 2, "need checkpoint and final band")
    last = 0
    for band in bands:
        fields(band, "samples duration_seconds traffic_percent".split())
        require(count(band["samples"], 1) and number(band["duration_seconds"])
                and band["duration_seconds"] > 0 and number(band["traffic_percent"])
                and last < band["traffic_percent"] <= 100, "invalid rollout band")
        last = band["traffic_percent"]
    same(bands[0], plan["checkpoint"], "first band")
    same(bands[-1], {k: plan["limits"][k]["target"] for k in bands[0]}, "last band")
    ctx.ready_at = ctx.last_verified
    ctx.authorization = auth
    return auth


def instant(value):
    point = dt.datetime.fromisoformat(string(value).replace("Z", "+00:00"))
    require(point.utcoffset() is not None, "timezone required")
    return point


def check_time(ctx, gate, phase, record, proof):
    captured = timestamp(record["at"])
    verified = timestamp(record["verified_at"])
    require(verified >= captured, "review before observation")
    if ctx.last_verified and captured < ctx.last_verified:
        require(record["reuse"] is not None and gate != "G15", "out-of-order capture without reuse review")
    if record["reuse"] is not None:
        require(not "G08" <= gate <= "G15", "candidate observations must be fresh")
        review = record["reuse"]
        fields(review, "basis reviewer version inputs".split())
        texts(review, "reviewer")
        proof.add(review["basis"])
        same(review["version"], record["version"], "review version")
        same(review["inputs"], ctx.input_digest[gate], "review inputs")
    require(not ctx.last_verified or verified >= ctx.last_verified, "out-of-order verification")
    ctx.last_verified = verified


def raw_runs(ctx, gate, plan, record, proof):
    # Exported JSON maps each run to individual observations. A file may cover many cases.
    expected = {c["id"]: c for c in plan["cases"]}
    cache = {}

    def sample(rel, key):
        if rel not in cache:
            cache[rel] = read(proof.add(rel))
        return cache[rel][key]

    expected_files = {}
    for row in record["runs"]:
        expected_files.setdefault(row["evidence"], set()).add(row["id"])
    for rel, keys in expected_files.items():
        cache[rel] = read(proof.add(rel))
        equal_sets(keys, set(cache[rel]), "raw attempt IDs in " + rel)

    secondary = {}
    for row in record["runs"]:
        key = row["id"]
        raw = sample(row["evidence"], key)
        case = expected[key]
        required = "run_id version environment variant actual".split()
        if "G08" <= gate <= "G15":
            required.append("binding")
            same(raw["binding"], digest([ctx.project["revision"], record["version"], record["run_id"],
                                         key, case["input"], case["environment"], case["variant"]]),
                 "attempt binding")
            if key not in ctx.cases and case["subject"] in ctx.contracts:
                from contract_runtime import validate_terminal
                required += ["outcome", "emission"]
                validate_terminal(ctx, case["subject"], raw["outcome"], raw["emission"])
                require(key in ctx.case_oracles, "unfrozen ordinary case")
                for field in ("outcome", "emission"):
                    same(raw[field], ctx.case_oracles[key][field], "ordinary terminal " + field)
        if "G08" <= gate <= "G14" and key in ctx.cases:
            required += ["trace_id", "chain_sha256"]
            hash_value(raw["chain_sha256"])
            ctx.chain_links[(record["run_id"], key)] = raw["chain_sha256"]
            ctx.trace_links[(record["run_id"], key)] = string(raw["trace_id"])
            rule = ctx.rules[case["rule"]]
            from assurance import check_emission
            required += ["emission", "control"]
            meta = ctx.contracts[rule["subject"]]["fields"][rule["slot"]]
            if meta["security"] == "secret":
                required.append("logs")
                require(type(raw["logs"]) is list and raw["logs"] and all(string(line) for line in raw["logs"]), "missing redacted log sample")
            if rule["direction"] == "response":
                from api_contracts import verify_output
                required.append("output")
                verify_output(rule, raw["output"], ctx.examples[key]["input"], raw["actual"])
            check_emission(ctx, key, raw)
        if gate == "G10":
            required += ["mode", "instances"]
        if gate == "G11":
            required += ["level", "reference", "source"]
        if gate == "G12":
            required += ["journey", "consumer", "terminal", "readback", "forbidden_effects"]
        fields(raw, required)
        for k in ("run_id", "version"):
            same(raw[k], record[k], "raw " + k)
        for k in ("environment", "variant"):
            same(raw[k], case[k], "execution " + k)
        same(raw["actual"], row["actual"], "raw value")
        if gate == "G10":
            same(raw["mode"], plan["mode"], "dependency mode")
            required_deps = ctx.integration_scope["routes"][case["subject"]]
            fields(raw["instances"], required_deps)
            for component, instance in raw["instances"].items():
                fields(instance, ["id", "version", "receipt"])
                texts(instance, "id version")
                ref = ctx.integration_scope["dependencies"][component]
                for attr in ("id", "version"):
                    same(instance[attr], ref[attr], "frozen dependency " + attr)
                secondary.setdefault(instance["receipt"], set()).add(key)
                receipt = sample(instance["receipt"], key)[component]
                fields(cache[instance["receipt"]][key], required_deps)
                same(receipt, dict(id=instance["id"], version=instance["version"],
                                   run_id=record["run_id"], mode=plan["mode"]), "instance receipt")
        if gate == "G11":
            same(raw["level"], ctx.comparison_scope["levels"][case["subject"]], "comparison grade")
            secondary.setdefault(raw["source"], set()).add(key)
            reference = sample(raw["source"], key)
            same(reference, dict(level=raw["level"], input=case["input"],
                                 value=raw["reference"]), "independent reference")
        if gate == "G12":
            texts(raw, "journey consumer")
            from consumer import native_step
            native_step(ctx, key, raw)
            secondary.setdefault(raw["readback"], set()).add(key)
            result = sample(raw["readback"], key)
            same(result, dict(journey=raw["journey"], run_id=record["run_id"],
                              state="completed", value=raw["actual"], forbidden_effects=[]),
                 "terminal readback")
            passed(raw["terminal"] is True and raw["forbidden_effects"] == [], "terminal result missing")
    for rel, keys in secondary.items():
        equal_sets(keys, set(cache[rel]), "secondary attempt IDs in " + rel)


def native_results(plan, record, proof):
    for name, result in record["commands"].items():
        raw = read(proof.add(result["log"]))
        fields(raw, "command run_id version exit_code results".split())
        same(raw["command"], plan["commands"][name], "command")
        for key in ("version", "run_id"):
            same(raw[key], record[key], "native " + key)
        same(raw["exit_code"], result["exit_code"], "exit code")
        outcomes = raw["results"]
        require(type(outcomes) is dict and outcomes, "no native observations")
        for test, status in outcomes.items():
            string(test)
            passed(status == "PASS", f"native test {test} {status}")
        same(len(outcomes), result["executed"], "native export count")


def controls(detail, proof):
    fields(detail, (*CONTROLS, "positive"))
    for code, result in detail.items():
        fields(result, ("input", "expected", "actual", "log"))
        proof.add(result["input"])
        evidence = read(proof.add(result["log"]))[code]
        same(evidence, dict(input_sha256=proof.files[result["input"]], reason=result["actual"]),
             "counterexample evidence")
        wanted = "accepted" if code == "positive" else code
        same([result["expected"], result["actual"]], [wanted, wanted], "control reason " + code)


def quality_windows(detail, record, plan):
    fields(detail, ("complete", "stop", "windows", "units", "target_source"))
    string(detail["target_source"])
    same(detail["units"], {k: v["unit"] for k, v in plan["limits"].items()}, "metric units")
    windows = detail["windows"]
    require(isinstance(windows, list) and windows, "missing windows")
    total = 0
    worst = {}
    first = last = None
    for row in windows:
        fields(row, ("start", "end", "samples", "metrics"))
        start, end = timestamp(row["start"]), timestamp(row["end"])
        require(start < end and (last is None or start == last), "PARTIAL discontinuous window")
        first = first or start
        last = end
        require(count(row["samples"], 1), "empty observation window")
        total += row["samples"]
        fields(row["metrics"], plan["limits"].keys() - {"samples", "duration_seconds"})
        for key, value in row["metrics"].items():
            bound = plan["limits"][key]
            extreme = max if bound["op"] == "<=" else min
            worst[key] = extreme(worst.get(key, value), value)
            passed(compare(value, bound["op"], bound["target"]), "window breach " + key)
    require(detail["complete"] is True and detail["stop"] == "completed", "PARTIAL stopped run")
    actual = record["measurements"]
    same(worst, {k: actual[k] for k in worst}, "worst window metrics")
    require(last <= timestamp(record["at"]) and total == actual["samples"] and
            (last - first).total_seconds() == actual["duration_seconds"], "window totals mismatch")


def rollout_windows(ctx, phase, record, detail):
    auth = ctx.authorization
    bands = auth["bands"]
    if phase == "interim":
        bands = bands[:1]
        ctx.first_band = detail["bands"]
    else:
        same(detail["bands"][:1], ctx.first_band, "changed checkpoint")
    fields(detail, ["bands"])
    rows = detail["bands"]
    require(isinstance(rows, list) and len(rows) == len(bands), "incomplete rollout bands")
    last = max(timestamp(auth["starts"]), ctx.ready_at)
    for target, row in zip(bands, rows):
        fields(row, "start end eligible served decision breaches version".split())
        start, end = timestamp(row["start"]), timestamp(row["end"])
        require(last <= start < end <= min(timestamp(record["at"]), instant(auth["expires"])),
                "unauthorized or overlapping band")
        last = end
        require(count(row["eligible"], 1) and count(row["served"], 1), "invalid sample denominator")
        passed(row["version"] == record["version"] and row["decision"] == "continue"
               and row["breaches"] == [], "rollout halted")
        elapsed = (end-start).total_seconds()
        require(row["served"] >= target["samples"] and elapsed >= target["duration_seconds"]
                and row["served"] * 100 == target["traffic_percent"] * row["eligible"],
                "rollout band outside policy")
    measured = record["checkpoint" if phase == "interim" else "measurements"]
    require(elapsed == measured["duration_seconds"] and row["served"] == measured["samples"],
            "rollout totals mismatch")


def handoff(ctx, detail, proof):
    fields(detail, "kind files revision receiver verification".split())
    texts(detail, "revision receiver")
    pending = any(r["status"] not in ("PASS", "OUT_OF_SCOPE") for r in ctx.index().values())
    kind = "documents" if pending else ctx.project["package"]
    same(detail["kind"], kind, "delivery grade")
    fields(detail["files"], PACKAGES[kind])
    hashes = {}
    for name, path in detail["files"].items():
        proof.add(path)
        hashes[name] = proof.files[path]
    require(len(set(hashes.values())) == len(hashes), "duplicate package content")
    if kind != "documents":
        composition = ctx.plans["G09" if "G09" in ctx.plans else "G08"]["composition"]
        for key in ("source", "dependencies"):
            same(hashes[key], composition[key], "handoff " + key)
    if kind == "runnable" and "G09" not in ctx.plans:
        from pilot import KIT
        proof.add(KIT)
        same(hashes["startup"], proof.files[KIT], "pilot startup")
    if kind != "documents" and "G09" in ctx.plans:
        if "G14" in ctx.plans:
            from release import KIT
        elif "G13" in ctx.plans:
            from quality import KIT
        elif "G12" in ctx.plans:
            from consumer import KIT
        elif "G11" in ctx.plans:
            from comparison import KIT
        elif "G10" in ctx.plans:
            from integration import KIT
        else:
            from implementation import KIT
        proof.add(KIT)
        same(hashes["startup"], proof.files[KIT], "implementation startup")
    if kind == "release":
        from release_model import BASE
        runbook = BASE + "rollback-runbook.md"
        proof.add(runbook)
        same(hashes["restore"], proof.files[runbook], "G14 rollback runbook")
        same(hashes["artifact"], ctx.plans["G09"]["composition"]["artifact"], "release artifact")
    check = read(proof.add(detail["verification"]))
    fields(check, "hashes revision clean_copy checks".split())
    same(check["hashes"], hashes, "clean copy manifest")
    from deliveries import bundle
    try:
        contents = read(proof.add(detail["files"]["documents"]))
    except ValueError as error:
        raise ValueError("invalid document bundle") from error
    same(contents, bundle(ctx), "document contents")
    receipt = read(proof.add(check["checks"]["documents"]["log"]))
    same(receipt, dict(revision=detail["revision"], file=hashes["documents"],
                       contents=digest(contents), roles=sum(len(x) for x in contents["deliveries"].values()),
                       run_id=ctx.final_run), "clean document readback")
    same(check["revision"], detail["revision"], "delivery revision")
    require(check["clean_copy"] is True, "clean copy required")
    fields(check["checks"], PACKAGES[kind])
    for name, run in check["checks"].items():
        fields(run, "method exit_code observed log".split())
        texts(run, "method")
        require(count(run["exit_code"]) and run["exit_code"] == 0 and
                count(run["observed"], 1), "failed handoff check " + name)
        proof.add(run["log"])
    ctx.receiver = detail["receiver"]


def inspect_observation(ctx, gate, phase, plan, record, proof):
    check_time(ctx, gate, phase, record, proof)
    raw_runs(ctx, gate, plan, record, proof)
    if phase == "final" and gate in ENGINEERING:
        native_results(plan, record, proof)
    if "detail" in record:
        ctx.final_run = record["run_id"]
        detail = read(proof.add(record["detail"]))
        if gate == "G07":
            controls(detail, proof)
        elif gate == "G13":
            quality_windows(detail, record, plan)
        elif gate == "G15":
            rollout_windows(ctx, phase, record, detail)
        elif gate == "G16":
            handoff(ctx, detail, proof)


def failed_snapshot(ctx, gate, phase, state, stats):
    """Capture drafts and referenced evidence even when validation stopped early."""
    files = {}

    def visit(value):
        if type(value) is dict:
            for child in value.values():
                visit(child)
        elif type(value) is list:
            for child in value:
                visit(child)
        elif type(value) is str and value.startswith("evidence/"):
            capture(value)

    def capture(rel):
        if rel in files:
            return
        try:
            raw = safe_path(ctx.root, rel).read_bytes()
        except (OSError, ValueError) as exc:
            files[rel] = {"missing": type(exc).__name__}
            return
        files[rel] = hashlib.sha256(raw).hexdigest()
        try:
            content = json.loads(raw)
        except (ValueError, UnicodeError, RecursionError):
            return
        visit(content)

    from field_rules import INVENTORY, EXAMPLES, DOCUMENT, CONTROLS, trace_name
    from project_analysis import INDEX, MODEL, REPORT
    import design_model as design
    from api_contract import FILES
    import testing
    import pilot
    import implementation
    if gate in ("G10", "G11", "G12", "G13", "G14"):
        import integration
        import comparison
        import consumer
        import quality
        import release
        stage = {"G10": integration, "G11": comparison, "G12": consumer, "G13": quality, "G14": release}[gate]
        for name in stage.POLICIES:
            try:
                files["policy/" + name + ".json"] = digest(outside(ctx, name))
            except (ValueError, OSError, RecursionError) as exc:
                files["policy/" + name + ".json"] = {"missing": type(exc).__name__}
        for rel in stage.paths():
            capture(rel)
    if gate == "G09":
        for name in implementation.policy_names(ctx):
            try:
                files["policy/" + name + ".json"] = digest(outside(ctx, name))
            except (OSError, ValueError, RecursionError) as exc:
                files["policy/" + name + ".json"] = {"missing": type(exc).__name__}
        for rel in implementation.paths(ctx):
            capture(rel)
    if gate == "G08":
        for name in ("pilot-scope", "pilot-witness", "build-G08"):
            try:
                obj = outside(ctx, name)
                files["policy/" + name + ".json"] = digest(obj)
                visit(obj)
            except (OSError, ValueError, RecursionError) as exc:
                files["policy/" + name + ".json"] = {"missing": type(exc).__name__}
    for rel in {"G01": [INDEX], "G03": [INVENTORY, INDEX, MODEL, REPORT],
                "G04": [design.MODEL, design.TRACE, design.REPORT],
                "G05": [DOCUMENT, EXAMPLES, *FILES.values()], "G06": testing.FILES["G06"],
                "G07": [CONTROLS, "evidence/mutation-runs.json", *testing.FILES["G07"]],
                "G08": pilot.OUTPUTS}.get(gate, []):
        capture(rel)
    if "G08" <= gate <= "G14":
        for stage in ("interim", "final"):
            capture(trace_name(gate, stage))
    if "G08" <= gate <= "G15":
        for stage in ("interim", "final"):
            for path in (ctx.root / "evidence").glob(f"failed-{gate}-{stage}-*.json"):
                capture("evidence/" + path.name)
            name = f"witness-{gate}-{stage}"
            try:
                obj = outside(ctx, name)
                files["policy/" + name + ".json"] = digest(obj)
                visit(obj)
            except (OSError, ValueError, RecursionError) as exc:
                files["policy/" + name + ".json"] = {"missing": type(exc).__name__}
    if gate == "G06":
        try:
            files["policy/test-scope.json"] = digest(outside(ctx, "test-scope"))
        except (OSError, ValueError, RecursionError) as exc:
            files["policy/test-scope.json"] = {"missing": type(exc).__name__}
    if gate == "G05":
        try:
            files["policy/contract-scope.json"] = digest(outside(ctx, "contract-scope"))
        except (OSError, ValueError, RecursionError) as exc:
            files["policy/contract-scope.json"] = {"missing": type(exc).__name__}
    if gate in ("G03", "G05"):
        if gate == "G03":
            try:
                api = outside(ctx, "api")
                files["policy/api.json"] = digest(api)
                visit(api)
            except (OSError, ValueError, RecursionError) as exc:
                files["policy/api.json"] = {"missing": type(exc).__name__}
        extra = "review" if gate == "G03" else "judgments"
        try:
            obj = outside(ctx, extra)
            files["policy/" + extra + ".json"] = digest(obj)
            visit(obj)
        except (OSError, ValueError, RecursionError) as exc:
            files["policy/" + extra + ".json"] = {"missing": type(exc).__name__}
        name = "fields" if gate == "G03" else "oracles"
        try:
            spec = outside(ctx, name)
            files["policy/" + name + ".json"] = digest(spec)
            visit(spec)
        except (OSError, ValueError, RecursionError) as exc:
            files["policy/" + name + ".json"] = {"missing": type(exc).__name__}
    for part in ("plan", "interim", "final", "collect"):
        capture(f"{gate}/{part}.json")
        capture(f"{gate}/{part}.lock.json")
    return dict(status=state, phase=phase, stats=stats, files=files)


def trust_templates(project):
    through = project["through"]
    spec = {"mandate": project, "deferred": {}, "future": {}, "history": {}}
    from gate_policy import CARDS
    for gate, card in CARDS.items():
        if gate <= through or gate == "G16":
            spec["accept-" + gate] = {
                role: dict.fromkeys(("reviewer", "basis", "source_sha256", "content_sha256"), "")
                for role in card["roles"]}
    if through >= "G06":
        spec["case_oracles"] = {}
        spec["test-scope"] = {}
    if through >= "G02":
        spec["G02"] = dict(sources={}, operations={k: [] for k in
                                                ("enable", "disable", "later", "retain", "pending")})
    if through >= "G03":
        spec["fields"] = {}
        spec["api"] = {}
        spec["review"] = {}
    if through >= "G04":
        spec["G04"] = dict(
            graph=dict(components={}, changed=[], operations={}), requirements=[],
            comparison={}, dependencies=[],
            commands={g: {"tests": ""} for g in ENGINEERING if g <= through},
            limits={g: {k: dict(op=op or "", unit=UNITS.get(k, ""), target=None)
                        for k, op in limits.items()} for g, limits in LIMITS.items() if g <= through})
    if through >= "G05":
        spec["contract-scope"] = {}
        spec["oracles"] = {}
        spec["judgments"] = {}
    if through >= "G08":
        spec.update({"pilot-scope": {}, "pilot-witness": {}})
    if through >= "G09":
        spec["implementation-scope"] = {}
    if through >= "G10":
        import integration
        spec.update({k: {} for k in integration.POLICIES})
    if through >= "G11":
        import comparison
        spec.update({k: {} for k in comparison.POLICIES})
    if through >= "G12":
        import consumer
        spec.update({k: {} for k in consumer.POLICIES})
    if through >= "G13":
        import quality
        spec.update({k: {} for k in quality.POLICIES})
    if through >= "G14":
        import release
        spec.update({k: {} for k in release.POLICIES})
    for g in ("G08", "G09"):
        if g <= through:
            spec[g] = dict.fromkeys(("source", "artifact", "configuration",
                                     "dependencies", "instances", "flags"), "")
    if through == "G15":
        spec["G15"] = dict(approval={}, starts="", expires="", bands=[])
    from runtime_evidence import templates
    spec.update(templates(through, project["workspace"]))
    return spec

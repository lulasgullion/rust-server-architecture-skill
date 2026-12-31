"""Cross-stage checks over primary evidence. Used by collection and read-only audit."""
from collections import Counter
import re

from gate_checks import count, digest, fields, ids, read, require, safe_path, string, texts
from gate_contracts import outside, same
from gate_policy import GATES
from source_analysis import entries


NEEDS = {
    "G00": ("workspace", "independent-observer", "independent-reviewer"),
    "G02": ("runtime-registry", "consumer-inventory"),
    "G06": ("test-discovery", "native-adapter", "independent-readback"),
    "G08": ("clean-build", "isolated-runtime", "rollback"),
    "G10": ("dependencies", "historical-snapshot"),
    "G11": ("reference-observations",),
    "G12": ("caller-profiles",),
    "G13": ("legacy-artifact", "paired-success", "live-consumers", "load-budget"),
    "G14": ("recovery-window", "clean-receiver"),
}


def needs(through):
    return {item: gate for gate, items in NEEDS.items() if gate <= through for item in items}


def personal_needs(through):
    return {item: gate for item, gate in needs(through).items()
            if item not in ("independent-observer", "independent-reviewer")}


def builtin_adapter():
    from pathlib import Path
    return Path(__file__).resolve().with_name("workflow_adapter.py")


def template(project):
    if project.get("mode") == "personal":
        from workflow_evidence import sha
        return dict(adapter_sha256=sha(builtin_adapter()), timeout_seconds=3600, max_attempts=3,
                    max_elapsed_ms=86400000, max_evidence_bytes=10 * 1024**3)
    roles = ["collector", "reviewer"]
    if project["through"] == "G14":
        roles.append("receiver")
    return dict(adapter_sha256="", timeout_seconds=0, max_attempts=0,
                max_elapsed_ms=0, max_evidence_bytes=0,
                identities={k: dict(id="", public_key="") for k in roles},
                resources={k: dict(owner="", evidence="", sha256="") for k in needs(project["through"])})


def readiness(ctx):
    """Return all gaps together, including resources needed only by later phases."""
    config = outside(ctx, "automation")
    expected = template(ctx.project)
    fields(config, expected)
    gaps = {}
    for k in ("timeout_seconds", "max_attempts", "max_elapsed_ms", "max_evidence_bytes"):
        if not count(config[k], 1):
            gaps[k] = "positive integer required"
    if not re.fullmatch("[0-9a-f]{64}", str(config["adapter_sha256"])):
        gaps["adapter_sha256"] = "pin the authorized adapter"
    if ctx.mode == "personal":
        # No declarations of resources being available. Check the actual artifacts at each gate.
        required = personal_needs(ctx.project["through"])
        return dict(through=ctx.project["through"], required=required, gaps=gaps,
                    ready=not gaps, policy_sha256=digest(config))
    parties = config["identities"]
    fields(parties, expected["identities"])
    for k, identity in parties.items():
        fields(identity, expected["identities"][k])
        if not re.fullmatch("[0-9a-f]{64}", str(identity["public_key"])) or not identity["id"]:
            gaps[k] = "missing identity or Ed25519 public key"
    for attr in ("id", "public_key"):
        if len({p[attr] for p in parties.values()}) != len(parties):
            gaps[attr] = "independent identities required"
    fields(config["resources"], expected["resources"])
    for item, gate in needs(ctx.project["through"]).items():
        r = config["resources"][item]
        try:
            fields(r, expected["resources"][item])
            texts(r, "owner evidence sha256")
            require(r["evidence"].startswith("resources/"), "use resources/ in controlled policy")
            body = read(safe_path(ctx.trust, r["evidence"]))
            same(digest(body), r["sha256"], "resource digest")
            fields(body, ("project", "item", "owner", "source", "check", "result"))
            texts(body, "source check")
            same([body["project"], body["item"], body["owner"], body["result"]],
                 [digest(ctx.project), item, r["owner"], "available"], "unverified resource")
        except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
            gaps[item] = gate + ": " + str(exc)
    return dict(through=ctx.project["through"], required=needs(ctx.project["through"]),
                gaps=gaps, ready=not gaps, policy_sha256=digest(config))


def preflight(ctx, adapter=None, *, check_adapter=True):
    """Probe local tooling without executing project code or requiring completed stage models."""
    from assistants import instructions
    from workflow_evidence import sha
    report = readiness(ctx)
    gaps = report["gaps"]
    report["mode"] = ctx.mode
    if ctx.mode == "enterprise":
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            for identity in outside(ctx, "automation")["identities"].values():
                if identity["public_key"]:
                    Ed25519PublicKey.from_public_bytes(bytes.fromhex(identity["public_key"]))
        except (ImportError, ValueError, TypeError) as exc:
            gaps["cryptography"] = str(exc)
    else:
        report["verification"] = "local-replay"
        if check_adapter and adapter is None:
            adapter = builtin_adapter()
    if adapter is not None:
        try:
            same(sha(adapter.resolve(strict=True)), outside(ctx, "automation")["adapter_sha256"], "authorized adapter")
        except (OSError, ValueError) as exc:
            gaps["adapter"] = str(exc)
    report["skills"] = {}
    for gate in ctx.route:
        try:
            # The HTTP-specific helper becomes compulsory only after the G05 protocol is known.
            form = instructions(gate, http=False)
            report["skills"][gate] = {k:len(v["sections"]) for k,v in form.items()}
        except (ValueError, OSError, KeyError) as exc:
            gaps["skills-"+gate] = str(exc)
    report["ready"] = not gaps
    return report


def inventory(ctx, project, workspace_id=None):
    from source_analysis import scan
    from refactor import discover
    index = scan(ctx, project, workspace_id)
    stack, fingerprint, rust = discover(project)
    commands = {"Rust": ["cargo", "test", "--locked", "--", "--list"],
                "Go": ["go", "test", "-list", ".", "./..."],
                "Python": ["python", "-m", "unittest", "discover", "-v"],
                "Node.js": ["node", "--test"]}
    native = {k: v for k, v in commands.items() if k in stack.split("+")}
    ops = outside(ctx, "G02")["operations"]
    group = {op:dict(ids=[], basis="") for v in ops.values() for op in v}
    return dict(stack=stack, baseline=fingerprint, template=rust, files=len(index["files"]),
                native_argv=native, inventory=digest(index), entries=entries(index),
                control=dict(registrations=group, callers=group, unmatched=[],
                             skipped=dict.fromkeys(index["skipped"], ""),
                             dynamic={k:dict(basis="", operations=[]) for k in dynamic_signals(index)}))


def dynamic_signals(index):
    return sorted({p+"#L"+str(n) for p, record in index["files"].items()
                   for category in ("dynamic", "parse-error")
                   for n in record["signals"].get(category, [])})


def discovery(ctx, control):
    fields(control, ("registrations", "callers", "skipped", "dynamic", "unmatched"))
    index = read(safe_path(ctx.root, "evidence/analysis-sources.json"))
    plan = read(safe_path(ctx.root, "G02/plan.json"))
    enabled = set(plan["operations"]["enable"])
    all_ops = {k for group in plan["operations"].values() for k in group}
    # A dynamic route must be present in a native export even if it has no source candidate.
    for name in ("registrations", "callers"):
        group = control[name]
        fields(group, all_ops)
        for op, row in group.items():
            fields(row, ("ids", "basis"))
            string(row["basis"])
            observed = ids(row["ids"], name)
            require(op not in enabled or observed, "missing " + name + " for " + op)
    fields(control["skipped"], index["skipped"])
    candidates = set(entries(index))
    fields(control["dynamic"], dynamic_signals(index))
    for reason in control["skipped"].values():
        string(reason)
    for review in control["dynamic"].values():
        fields(review, ("basis", "operations"))
        string(review["basis"])
        require(ids(review["operations"], "dynamic operations") <= all_ops, "unmapped dynamic operation")
    # Full exports are independent of the adjudicated source map. Reject any unaccounted row.
    export = outside(ctx, "resources/native-inventory")
    fields(export, ("project", "source", "registrations", "callers"))
    same(export["project"], digest(ctx.project), "native inventory baseline")
    string(export["source"])
    for kind in ("registrations", "callers"):
        actual = export[kind]
        require(type(actual) is list, "native inventory list")
        for row in actual:
            fields(row, ("operation", "id"))
            texts(row, "operation id")
        expected = [(op, key) for op, v in control[kind].items() for key in v["ids"]]
        same(sorted((r["operation"],r["id"]) for r in actual), sorted(expected), "native "+kind)
    same(control["unmatched"], [], "unresolved native entry")
    return dict(inventory=digest(export), candidates=sorted(candidates), operations=sorted(all_ops),
                enabled=sorted(enabled), dynamic=sorted(control["dynamic"]), skipped=sorted(index["skipped"]))


def capacity(design, control, enabled):
    """List schedule in frozen order with exclusive lanes and explicit wave dependencies."""
    fields(control, ("capacity", "minutes", "deadline", "risk", "pilot", "observed_edges"))
    require(count(control["capacity"], 1) and count(control["deadline"], 1), "invalid execution capacity")
    tasks = design["tasks"]
    fields(control["minutes"], tasks)
    require(all(count(v, 1) for v in control["minutes"].values()), "invalid task duration")
    fields(control["observed_edges"], design["modules"])
    for name, actual in control["observed_edges"].items():
        require(ids(actual, "observed dependencies") <= set(design["modules"][name]["depends"]),
                "undeclared runtime dependency " + name)
    ends, paths, schedule = {}, {}, {}
    slots = [(0, [])] * min(len(tasks), control["capacity"])
    for wave in design["waves"]:
        parents = wave["depends"]
        start, prior = max([(ends[p], paths[p]) for p in parents] + [(0, [])])
        current = []
        for name in sorted(k for k, row in tasks.items() if row["wave"] == wave["id"]):
            lane = min(range(len(slots)), key=lambda i: slots[i][0])
            ready, history = slots[lane]
            begin = max(start, ready)
            finish = begin + control["minutes"][name]
            slots[lane] = (finish, (prior if start >= ready else history) + [name])
            current.append(slots[lane])
            schedule[name] = dict(lane=lane, start=begin, finish=finish)
        require(current, "empty wave")
        ends[wave["id"]], paths[wave["id"]] = max(current)
    completion = max(ends, key=ends.get)
    require(ends[completion] <= control["deadline"], "insufficient capacity for implementation deadline")
    fields(control["risk"], enabled)
    scores = {}
    for op, r in control["risk"].items():
        fields(r, ("impact", "likelihood", "features", "basis"))
        string(r["basis"])
        require(all(count(r[k], 1) and r[k] <= 5 for k in ("impact", "likelihood")), "risk scale 1..5")
        require(ids(r["features"], "risk features"), "missing risk features")
        scores[op] = r["impact"] * r["likelihood"]
    selected = ids(control["pilot"], "pilot operations")
    require(selected <= enabled, "unknown pilot operation")
    if enabled:
        high = {op for op, score in scores.items() if score >= 15 or score == max(scores.values())}
        features = lambda ops: {tag for op in ops for tag in control["risk"][op]["features"]}
        require(high & selected and features(high) <= features(selected), "pilot misses high risk features")
    return dict(tasks=schedule, critical_path=paths[completion], minutes=ends[completion], risk=scores,
                pilot=sorted(selected))


def strata(snapshot, control):
    fields(control, snapshot)
    totals = {}
    for table, rows in snapshot.items():
        observed = Counter(r["sample"] for r in rows.values())
        groups = control[table]
        fields(groups, observed)
        for sample, spec in groups.items():
            fields(spec, {"version","population","minimum","basis"} | (set(spec)&{"population_keys","critical_keys"}))
            texts(spec, "version basis")
            require(count(spec["minimum"], 1) and count(spec["population"], 1) and
                    spec["minimum"] <= observed[sample] <= spec["population"], "insufficient historical sample")
            chosen = {k for k,v in rows.items() if v["sample"]==sample}
            if spec["population"]>len(chosen) or "population_keys" in spec or "critical_keys" in spec:
                population = ids(spec.get("population_keys",[]),"sample population keys")
                critical = ids(spec.get("critical_keys",[]),"critical samples")
                require(len(population)==spec["population"] and critical and critical<=chosen<=population,
                        "missing historical population or critical sample")
                require(not (population & (set(rows)-chosen)), "historical sample crosses strata")
        totals[table] = dict(counts=dict(observed), population=sum(r["population"] for r in groups.values()),
                             strata={s:dict(version=v["version"],sampled=observed[s],total=v["population"],
                                 fraction=observed[s]/v["population"],critical=len(v.get("critical_keys",[])))
                                     for s,v in groups.items()})
    return totals


def assess(ctx, gate):
    def raw(path):
        return read(safe_path(ctx.root, path))
    def ev(name):
        return raw("evidence/"+name+".json")
    def policy(name):
        return outside(ctx, name)
    def controls(name):
        return policy("control-"+name)
    through = ctx.project["through"]
    result = {}
    if gate == "G00":
        result = readiness(ctx)
        require(result["ready"], "missing prerequisites: " + ", ".join(result["gaps"]))
    if gate == "G01":
        index = ev("analysis-sources")
        result = dict(files=len(index["files"]), entries=entries(index), skipped=index["skipped"])
    if gate == "G02":
        result = discovery(ctx, controls(gate))
    if gate == "G03":
        model = ev("analysis-model")
        discovered = controls("G02")
        for anchor, review in model["entry_review"].items():
            require(set(review["operations"]) <= discovered["registrations"].keys(), "unmapped source entry")
        result = dict(entries=len(model["entry_review"]), modules=sorted(model["modules"]))
    if gate == "G04":
        result = capacity(ev("refactoring-model"), controls(gate), set(policy("G02")["operations"]["enable"]))
    if gate == "G05":
        result = dict(http=(ctx.root/"evidence/openapi.json").is_file(),
                      operations=sorted(ev("api-model")["operations"]))
    if gate in ("G06", "G07"):
        result = dict(cases=sorted(ev("test-model")["cases"]), suite=digest(ev("tests/suite")))
    if gate == "G08":
        expected = controls("G04")["pilot"]
        actual = policy("pilot-scope")["operations"]
        require(set(expected) <= set(actual), "pilot omits committed risk scope")
        result = dict(pilot=sorted(actual))
    if gate == "G09":
        from implementation_model import prefix
        batches, prior = {}, set()
        for wave in ev("refactoring-model")["waves"]:
            reg = raw(prefix(wave["id"])+"regression.json")
            current = ids(reg["cases"], "batch cases")
            from acceptance_core import cumulative
            ledger = cumulative(prior,reg["cases"],current,"dropped cumulative tests")
            batches[wave["id"]] = dict(total=len(current), added=ledger["added"], cases=ledger["coverage"])
            prior = current
        require(set(ev("test-model")["cases"]) <= prior, "incomplete last batch")
        result = dict(batches=batches)
    if gate == "G10":
        result = strata(ev("integration-snapshot"), controls(gate))
    if gate == "G11":
        from gate_contracts import LEVELS
        cfg = policy("comparison-scope")
        levels = [cfg["shared"], *cfg["levels"].values()]
        result = dict(weakest=min(levels, key=LEVELS.index), shared=cfg["shared"],
                      by_level={v: sorted(k for k, level in cfg["levels"].items() if level == v) for v in LEVELS})
        if through >= "G13":
            require(set(policy("G02")["operations"]["enable"]) <= set(result["by_level"]["paired"]),
                    "paired evidence required for downstream load")
        if through >= "G14":
            require("static" not in levels, "static comparison blocks downstream readiness")
    if gate == "G12":
        cfg = policy("consumer-scope")
        require(through < "G13" or cfg["mode"] == "consumer", "live callers required for downstream quality")
        inventory = controls("G02")["callers"]
        for op in policy("G02")["operations"]["enable"]:
            found = {k for k, row in cfg["profiles"].items() if op in row["operations"]}
            same(sorted(found), sorted(inventory[op]["ids"]), "caller versions " + op)
        result = dict(mode=cfg["mode"], profiles=sorted(cfg["profiles"]))
    if gate == "G13":
        result = dict(traffic=policy("quality-scope")["traffic"], trends=ev("quality-runs/analyze_resource_leaks")["results"])
    if gate >= "G10":
        from integration_model import ACTIONS as a
        from comparison_runner import ACTIONS as b
        from consumer_runner import ACTIONS as c
        from quality_runner import ACTIONS as d
        from release_runner import ACTIONS as e
        result = dict(checks=result, cumulative_actions=sum(len(t) for t in (a,b,c,d,e)[:GATES.index(gate)-9])
                      + (len(a)+len(b)+len(c)+len(d) if gate=="G14" else 0))
    return result

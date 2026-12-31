"""Independent G13 targets, approved experiments and skill application records."""
import ast
import re
from assistants import instructions
import comparison_runner as comparison
import consumer_model as previous
import consumer_runner as client
from deliveries import meaningful
from gate_checks import count, digest, encode, fields, read, require, string
from gate_contracts import outside, same
import integration_model
import quality_runner as engine

BASE = "evidence/quality/"
RUNS = "evidence/quality-runs/"
MODEL = "evidence/quality-model.json"
SCRIPTS = "scripts/quality/"
POLICIES = ("quality-scope", "quality-witness")
REGRESSION = [*(a+".json" for a in client.ACTIONS), *("regression/"+k for k in previous.REGRESSION)]
SERVICE = ("p99_ms", "error_pct", "timeout_pct")
LABELS = ("authorization", "isolation", "restoration", "stop", "target_source", "deployment", "data_scale")


def template(ctx):
    def bounds(keys):
        return {k: dict(op="<=", target=None) for k in keys}
    return dict(dict.fromkeys(LABELS, ""), timeout=600, interval=1, driver="", reader="", metric="p99_ms",
                max_p99_delta_ms=None, ceilings=bounds((*SERVICE, *engine.RESOURCES)),
                retained=dict.fromkeys(engine.RESOURCES[1:], None),
                traffic={op: dict(weight=1, jobs=[], basis="") for op in sorted(ctx.enabled)},
                per_api={op: bounds(SERVICE) for op in sorted(ctx.enabled)},
                bands=[dict(name=n, seconds=None, repeats=None, parallel=None, min_rps=None) for n in engine.BANDS],
                scenarios={digest([op, kind])[:20]: dict(operation=op, kind=kind, input={}, results=[], commits=None,
                           snapshot={}, effects=[], deadline_ms=None, fault="", basis="")
                           for op in sorted(ctx.enabled) for kind in engine.SCENARIOS.values()})


def scope_check(ctx, s, limits):
    form = template(ctx)
    fields(s, form)
    for k in LABELS:
        meaningful(s[k])
    require(ctx.enabled and count(s["interval"], 1) and count(s["timeout"], 1), "quality runtime settings")
    default_metric = {"ms": "p99_ms", "req/s": "throughput", "%": "error_pct", "bytes": "memory_bytes",
                      "count": "connections"}[limits["quality_metric"]["unit"]]
    require(s["metric"] == default_metric and engine.num(s["max_p99_delta_ms"]), "quality metric")
    for key, item in limits.items():
        if key in ("duration_seconds", "samples"):
            continue
        measured = s["metric"] if key == "quality_metric" else key
        require(measured in engine.UNITS and item["unit"] == engine.UNITS[measured], "quality unit " + key)
        require(item["op"] == (">=" if measured == "throughput" else "<="), "quality limit direction")
    fields(s["traffic"], ctx.enabled)
    for op, row in s["traffic"].items():
        fields(row, form["traffic"][op])
        meaningful(row["basis"])
        require(count(row["weight"], 1) and row["weight"] <= 100, "traffic weight 1..100")
        require(type(row["jobs"]) is list and len(set(row["jobs"])) == len(row["jobs"]), "traffic jobs")
    volume = sum(row["weight"] for row in s["traffic"].values())
    fields(s["per_api"], ctx.enabled)
    for bounds, pattern in [(s["ceilings"], form["ceilings"]),
                            *((v, form["per_api"][op]) for op, v in s["per_api"].items())]:
        fields(bounds, pattern)
        for name, spec in bounds.items():
            fields(spec, pattern[name])
            require(spec["op"] == "<=" and engine.num(spec["target"]) and
                    (name not in ("error_pct", "timeout_pct") or spec["target"] <= 100), "invalid ceiling")
    fields(s["retained"], form["retained"])
    require(all(count(v) for v in s["retained"].values()), "residual limits")
    bands = s["bands"]
    require(type(bands) is list and len(bands) >= 6, "incomplete load bands")
    for b in bands:
        fields(b, form["bands"][0])
        require(all(count(b[k], 1) for k in ("seconds", "repeats", "parallel")) and
                b["seconds"] % s["interval"] == 0 and engine.num(b["min_rps"]) and b["min_rps"] > 0
                and b["repeats"]*volume >= max(b["parallel"], b["seconds"]*b["min_rps"]), "load budget")
    names = [b["name"] for b in bands]
    require(names[:2] == list(engine.BANDS[:2]) and names[-3:] == list(engine.BANDS[-3:]) and
            set(names[2:-3]) == {"load"}, "missing load phase")
    rates = [b["repeats"]/b["seconds"] for b in bands]
    require(rates[2:-2] == sorted(rates[2:-2]) and rates[-3] > rates[2] and rates[-1] < rates[-3],
            "invalid pressure progression")
    duration = sum(b["seconds"] for b in bands)
    require(bands[-2]["seconds"] >= 2*s["interval"], "insufficient endurance observations")
    require(s["timeout"] > duration >= limits["duration_seconds"]["target"] and
            sum(b["repeats"] for b in bands)*volume >= limits["samples"]["target"], "short quality plan")
    require(type(s["scenarios"]) is dict and s["scenarios"], "no experiments")
    covered = set()
    for key, job in s["scenarios"].items():
        string(key)
        fields(job, next(iter(form["scenarios"].values())))
        kind, op = job["kind"], job["operation"]
        require(kind in engine.SCENARIOS.values() and op in ctx.enabled, "unknown quality scenario")
        covered.add((op, kind))
        meaningful(job["basis"])
        require(type(job["input"]) is dict and job["input"] and type(job["effects"]) in (dict, list) and
                type(job["results"]) is list and job["results"] and count(job["commits"]) and
                count(job["deadline_ms"], 1) and type(job["fault"]) is str, "scenario oracle")
        integration_model.validate_rows(job["snapshot"], ctx.integration_scope["tables"], False)
        if job["commits"] == 0:
            same(job["snapshot"], ctx.snapshot, "unexpected data change without commit")
        if kind == "security":
            owners = {v["owner"] for tab in ctx.snapshot.values() for v in tab.values()}
            require("permission" not in job["input"] and (not owners or job["input"]["owner"] in owners)
                    and string(job["input"]["identity"]) and
                    string(job["input"]["owner"]) != job["input"]["identity"] and job["results"] == ["denied"]
                    and not job["commits"] and not job["effects"], "authorization oracle")
            same(job["snapshot"], ctx.snapshot, "write despite denial")
        if kind in ("concurrency", "idempotency"):
            require(len(job["results"]) >= 2, "single attempt")
        if kind == "idempotency":
            require(string(job["input"]["key"]) and job["commits"] <= 1, "duplicate irreversible effect")
        if kind == "fault":
            meaningful(job["fault"])
    same(sorted(covered), sorted((op, kind) for op in ctx.enabled for kind in engine.SCENARIOS.values()),
         "missing quality scenario")


def plan(ctx, record, proof, upstream):
    s = outside(ctx, POLICIES[0])
    same(record["version"], ctx.consumer_receipt["version"], "G12 candidate")
    same(record["environment"], ctx.consumer_scope["environment"]["environment"], "G12 environment")
    require(ctx.consumer_scope["mode"] == "consumer", "quality needs live consumer execution")
    scope_check(ctx, s, record["limits"])
    methods = instructions("G13", http=ctx.contract_http)
    assets, trees = {}, set()
    for attr, rel in (("driver", engine.DRIVER), ("reader", engine.READER)):
        file = proof.add(rel)
        same(s[attr], proof.files[rel], "quality program drift")
        assets[rel] = s[attr]
        try:
            tree = ast.parse(file.read_text("utf-8-sig"))
        except SyntaxError as exc:
            raise ValueError("invalid quality program") from exc
        require(any(isinstance(n, ast.Call) for n in ast.walk(tree)), "empty program")
        trees.add(ast.dump(tree))
    require(len(trees) == 2, "independent quality reader")
    ctx.quality_scope, ctx.quality_assets, ctx.quality_methods = s, assets, methods
    ctx.quality_inputs = dict(seals=dict(ctx.consumer_inputs["seals"], G12=ctx.report["G12"]["seal"]),
        version=record["version"], consumer=digest(ctx.consumer_receipt), methods=digest(methods),
        scope=digest(s), limits=record["limits"], cases=record["cases"])
    ctx.quality_config = config(ctx)
    return dict(policy=upstream, inputs=ctx.quality_inputs)


def config(ctx):
    upstream = previous.config(ctx)
    assets = {k: v for k, v in ctx.consumer_receipt["files"].items()
              if k in upstream["assets"] or k == client.CONFIG or k.startswith(previous.SCRIPTS)}
    assets.update(ctx.quality_assets)
    require(comparison.ARTIFACT in assets, "quality requires authorized legacy artifact")
    eligible = {}
    targets, groups = {}, {k: {} for k in ("modules", "operations", "fields", "journeys")}
    for k, j in sorted(ctx.consumer_jobs.items(), key=lambda p: (p[1]["input"]["binding"]["kind"] != "matrix", p[0])):
        op, b = j["operation"], j["input"]["binding"]
        groups["operations"].setdefault(op, []).append(k)
        for mod in b["modules"]:
            groups["modules"].setdefault(mod, []).append(k)
        if b["slot"]:
            groups["fields"].setdefault(encode([op, b["slot"]]), []).append(k)
        if (op in ctx.enabled and b["kind"] in ("matrix", "scenario") and not b["risk"] and
                ctx.consumer_oracles[k]["events"][-1]["kind"] == "completed" and j["journey"] == j["case"]):
            ref = "case/"+j["case"]
            if ctx.comparison_jobs[ref]["level"] == "paired":
                eligible.setdefault(op, {})[k] = dict(job=k, input=j["input"], candidate=j["expected"],
                                                     legacy=ctx.comparison_legacy[ref])
    fields(eligible, ctx.enabled)
    variants = {}
    for op, pool in eligible.items():
        row = ctx.quality_scope["traffic"][op]
        jobs = row["jobs"] or list(pool)
        require(set(jobs) <= pool.keys(), "unpaired or unsuccessful traffic job")
        if set(jobs)!=pool.keys():
            require(row["basis"].strip(),"document the authorized load sample "+op)
        require(len(jobs) <= min(b["repeats"] for b in ctx.quality_scope["bands"])*row["weight"],
                "insufficient samples for traffic jobs")
        variants[op] = [pool[k] for k in jobs]
        targets[op] = variants[op][0]
    groups["journeys"] = ctx.consumer_flows
    return dict(scope=ctx.quality_scope, assets=assets, version=ctx.quality_inputs["version"],
                versions=dict(legacy=ctx.comparison_scope["legacy_version"], candidate=ctx.quality_inputs["version"]),
                files=upstream["files"], environment=upstream["environment"], snapshot=ctx.snapshot,
                limits=ctx.quality_inputs["limits"], inputs=ctx.quality_inputs, legacy=comparison.ARTIFACT,
                regression=REGRESSION, groups=groups, targets=targets, variants=variants,
                steps={k: j["operation"] for k, j in ctx.consumer_jobs.items()})


ACTIONS = dict(baseline="run_baseline", latency="recalculate_metrics", load="run_load_test", stress="run_stress_test",
               capacity="assess_capacity", headroom="collect_resources", contention="run_concurrency",
               idempotent="verify_idempotency", permission="verify_permissions", isolation="run_security_acceptance",
               soak="run_endurance_test", cooldown="analyze_resource_leaks", budget="collect_resources",
               leak="analyze_resource_leaks", inject="inject_faults", recover="verify_recovery",
               schema="reconcile_data", transaction="verify_transactions", snapshot="prepare_snapshot",
               balance="reconcile_data", property="run_regression", seeds="run_regression",
               impact="run_retest", history="run_regression")


def model_template(ctx):
    methods = {}
    for name, spec in ctx.quality_methods.items():
        for k, section in spec["sections"].items():
            methods[k] = dict(skill=name, heading=section["heading"], method_sha256=digest([spec["files"], section]),
                              action=ACTIONS[k], job="", anchor="", observation="", finding="")
    return dict(inputs=ctx.quality_inputs, methods=methods, limitations="", defects={})


def review(ctx, model, capture):
    ref = model_template(ctx)
    fields(model, ref)
    same(model["inputs"], ref["inputs"], "quality inputs")
    fields(model["methods"], ACTIONS)
    meaningful(model["limitations"])
    verify_methods(ctx, model, ref, ctx.quality_results)
    require(type(model["defects"]) is dict, "defect history")
    for key, row in model["defects"].items():
        string(key)
        fields(row, "job evidence cause fix status retest".split())
        require(row["status"] == "closed", "open quality defect")
        meaningful(row["cause"])
        meaningful(row["fix"])
        job = row["job"]
        path = string(row["evidence"])
        require(path.startswith("evidence/quality-failures/") and path.endswith(".json"), "failure path")
        prior = read(capture(path))
        fields(prior, "job run_id input_sha256 environment response".split())
        same([job, digest(ctx.consumer_jobs[job]["input"]), ctx.quality_config["environment"]],
             [prior["job"], prior["input_sha256"], prior["environment"]], "quality failure binding")
        same(row["retest"], ctx.quality_results["run_retest"][job], "quality retest")
        require(string(prior["run_id"]) != ctx.quality_run and digest(prior["response"]) != row["retest"]["response"],
                "no prior failure")
    return model


def verify_methods(ctx, model, ref, results):
    fields(model["methods"], ref["methods"])
    seen = set()
    for name, base in ref["methods"].items():
        row = model["methods"][name]
        fields(row, base)
        for key in ("skill", "heading", "method_sha256", "action"):
            same(row[key], base[key], "applied skill " + name)
        job = ctx.consumer_jobs[row["job"]]
        require(job["operation"] in ctx.enabled, "inactive applied method")
        same(row["observation"], digest(results[row["action"]]), "unbound applied method")
        path, _, line = string(row["anchor"]).rpartition("#L")
        last = ctx.batches[-1]
        require(path in last.archive and set(last.scope["files"][path]).intersection(job["input"]["binding"]["tasks"])
                and re.fullmatch("[1-9][0-9]*", line), "applied source anchor")
        lines = last.archive[path].decode("utf-8-sig").splitlines()
        require(int(line) <= len(lines) and lines[int(line)-1].strip(), "applied source line")
        meaningful(row["finding"])
        require(row["finding"].strip() not in seen, "duplicate applied finding")
        seen.add(row["finding"].strip())

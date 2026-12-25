"""G12 independent consumer inventory, frozen journeys and method evidence."""
import ast
import re

from assistants import instructions
import comparison_model as previous
import comparison_runner as paired
import consumer_runner as engine
from deliveries import meaningful
from gate_checks import count, digest, encode, fields, read, require, safe_path, string, texts
from gate_contracts import outside, same
from implementation_model import prefix
import integration_model as integration


BASE = "evidence/consumer/"
MODEL = "evidence/consumer-model.json"
RUNS = "evidence/consumer-runs/"
SCRIPTS = "scripts/consumer/"
POLICIES = ("consumer-scope", "consumer-oracles", "consumer-witness")
KINDS = ("source", "artifact", "config")
REGRESSION = [*(k + ".json" for k in paired.ACTIONS), *("candidate/" + k + ".json" for k in integration.ACTIONS)]
EXPERIMENTS = {"timeout", "retry", "recovery", "concurrency", "idempotence"}


def template(ctx):
    profile = dict(consumer="", version="", identity="", role="", environment="", source="", artifact="", config="",
                   operations={op: dict(line=0, marker="") for op in ctx.contract_scope["operations"]})
    return dict(profiles={"client-v1": profile}, flows={}, mode="consumer", environment=ctx.comparison_scope["context"],
                authorization="", isolation="", limitations="", restoration="", timeout=600,
                driver=None, reader=None, history=None)


def profiles(ctx, scope, proof):
    fields(scope, template(ctx))
    for name in ("authorization", "isolation", "limitations", "restoration"):
        meaningful(scope[name])
    require(scope["mode"] in ("consumer", "equivalent-replay") and count(scope["timeout"], 1), "consumer mode")
    same(scope["environment"], ctx.comparison_scope["context"], "G11 runtime settings")
    clients = scope["profiles"]
    require(type(clients) is dict and clients, "missing consumer profiles")
    names, versions, assets, operations = set(), set(), {}, set()
    for key, row in clients.items():
        require(re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", key) and key.lower() not in names, "consumer ID")
        names.add(key.lower())
        fields(row, template(ctx)["profiles"]["client-v1"])
        texts(row, "consumer version identity role environment")
        variant = tuple(row[k] for k in ("consumer", "version", "identity", "role", "environment"))
        require(variant not in versions, "duplicate consumer variant")
        versions.add(variant)
        require(type(row["operations"]) is dict and row["operations"], "missing consumer calls")
        for op, site in row["operations"].items():
            fields(site, ("line", "marker"))
            string(site["marker"])
            operations.add(op)
        for kind in KINDS:
            path = engine.asset(key, kind)
            proof.add(path)
            same(row[kind], proof.files[path], "consumer " + kind)
            assets[path] = row[kind]
    require(operations == set(ctx.contract_scope["operations"]), "consumer operation coverage")
    for kind in KINDS:
        engine.hashes(ctx.root, scope, kind)
    engine.sources(ctx.root, scope)
    programs = set()
    for key, path in (("driver", engine.DRIVER), ("reader", engine.READER), ("history", engine.ARCHIVE)):
        if (scope["mode"] == "consumer") == (key == "history"):
            same(scope[key], None, "unexpected consumer asset " + key)
            continue
        file = proof.add(path)
        same(proof.files[path], scope[key], "consumer pin " + key)
        assets[path] = scope[key]
        if key != "history":
            try:
                tree = ast.parse(file.read_text("utf-8-sig"))
            except SyntaxError as exc:
                raise ValueError("invalid consumer adapter") from exc
            programs.add(ast.dump(tree))
            require(any(isinstance(node, ast.Call) for node in ast.walk(tree)), "empty consumer adapter")
    require(not scope["driver"] or len(programs) == 2, "need independent terminal reader")
    return assets


def work(ctx, scope):
    jobs, flows = {}, {}
    def add(profile, chain, cases):
        require(profile in scope["profiles"] and type(cases) is list and cases, "consumer journey")
        keys = []
        for ordinal, case in enumerate(cases):
            ref = "case/" + string(case)
            job = ctx.comparison_jobs[ref]
            op = job["operation"]
            require(op in scope["profiles"][profile]["operations"], "unbound consumer step")
            key = "J-" + digest([profile, chain, ordinal, case])[:24]
            require(key not in jobs, "duplicate journey step")
            keys.append(key)
            jobs[key] = dict(profile=profile, journey=chain, ordinal=ordinal, case=case, operation=op,
                             input=job["input"], expected=ctx.comparison_candidate[ref], criterion=job["criterion"])
        flows[encode([profile, chain])] = keys
    # Always include frozen cases. Custom multi-step paths are additional obligations.
    for profile, p in sorted(scope["profiles"].items()):
        for job in ctx.comparison_jobs.values():
            if job["source"] == "case" and job["operation"] in p["operations"]:
                add(profile, job["case"], [job["case"]])
    require(type(scope["flows"]) is dict, "invalid consumer flows")
    for name, row in scope["flows"].items():
        fields(row, ("profile", "cases"))
        require(string(name) not in ctx.test_model["cases"] and len(row["cases"]) >= 2, "ambiguous journey")
        add(row["profile"], name, row["cases"])
    require(jobs, "empty consumer jobs")
    return jobs, flows


def draft(jobs):
    return {k: {"request": j["input"]["data"], "async": False, "permission": "", "events": [],
                "effects": j["expected"].get("effects", []), "snapshot": {}, "window_ms": 0,
                "fault": "", "recovery": {}, "basis": "", "denial": None} for k, j in jobs.items()}


def validate_oracles(ctx, jobs, oracles, scope):
    fields(oracles, jobs)
    templates = draft(jobs)
    for key, j in jobs.items():
        o, b = oracles[key], j["input"]["binding"]
        fields(o, templates[key])
        meaningful(o["basis"])
        require(type(o["async"]) is bool and count(o["window_ms"], 1) and
                o["window_ms"] <= scope["environment"]["window_ms"], "observation window")
        require(o["permission"] in ("allowed", "denied"), "permission decision")
        require(type(o["events"]) is list and o["events"], "missing journey events")
        kinds = []
        for event in o["events"]:
            fields(event, ("kind", "value"))
            require(event["kind"] in engine.KINDS, "unknown journey event")
            kinds.append(event["kind"])
        require(kinds[-1] in ("completed", "rejected") and not {"completed", "rejected"}.intersection(kinds[:-1]),
                "premature terminal")
        if o["async"]:
            require(kinds[0] == "accepted" and "submitted" in kinds and
                    "ack" in kinds and kinds.index("submitted") < kinds.index("ack"), "async confirmation")
        else:
            require(not set(kinds).intersection({"accepted", "submitted", "message", "event", "callback", "ack"}),
                    "async steps marked synchronous")
        if "callback" in kinds:
            require("ack" in kinds[kinds.index("callback")+1:], "unconfirmed callback")
        if b["risk"] in EXPERIMENTS:
            require(o["fault"] == b["risk"] and
                    ("recovered" if b["risk"] == "recovery" else b["risk"]) in kinds, "missing risk exercise")
        require(type(o["fault"]) is str and type(o["recovery"]) is dict and
                bool(o["recovery"]) == bool(o["fault"].strip()), "fault recovery observation")
        if o["fault"]:
            require(o["recovery"].get("pending") == [] and o["recovery"].get("restored") is True,
                    "recovery incomplete")
        denial = o["denial"]
        if denial is not None:
            fields(denial, ("scenario", "response", "approval", "reviewer"))
            op = ctx.contract_scope["operations"][j["operation"]]["target"]
            scenario = op["scenarios"][denial["scenario"]]
            response = denial["response"]
            require(o["permission"] == "denied" and scenario["kind"] != "success" and
                    response.get("outcome") == scenario["outcome"] and response.get("code") == scenario["code"]
                    and not response.get("effects") and not o["effects"], "invalid permission denial")
            meaningful(denial["approval"])
            string(denial["reviewer"])
            j["expected"] = response
        if not denial and b["scenario"] == "success" and not b["risk"]:
            require(kinds[-1] == "completed" and o["permission"] == "allowed", "missing normal success")
        if b["scenario"] == "failure" or o["permission"] == "denied":
            require(kinds[-1] == "rejected", "missing rejection")
        if ctx.contract_scope["operations"][j["operation"]]["target"]["disabled"]:
            require(kinds[-1] == "rejected", "disabled consumer path")
        if "effects" in j["expected"]:
            same(o["effects"], j["expected"]["effects"], "G11 effects")
        require(isinstance(o["effects"], (list, dict)), "unobserved consumer effects")
        integration.validate_rows(o["snapshot"], ctx.integration_scope["tables"], False)


def plan(ctx, record, proof, previous_policy):
    s = outside(ctx, POLICIES[0])
    assets = profiles(ctx, s, proof)
    same(record["mode"], s["mode"], "consumer mode")
    same(record["version"], ctx.comparison_receipt["version"], "G11 candidate")
    same(record["environment"], s["environment"]["environment"], "consumer environment")
    methods = instructions("G12", http=ctx.contract_http)
    jobs, flows = work(ctx, s)
    oracles = outside(ctx, POLICIES[1])
    validate_oracles(ctx, jobs, oracles, s)
    for flow in flows.values():
        before = ctx.snapshot
        for key in flow:
            o = oracles[key]
            if o["denial"]:
                require(o["denial"]["reviewer"] != record["owner"], "self-approved permission")
                same(before, o["snapshot"], "unauthorized write")
            before = o["snapshot"]
    for op in ctx.enabled:
        require(any(j["operation"] == op and oracles[k]["permission"] == "allowed" and
                    oracles[k]["events"][-1]["kind"] == "completed" and
                    j["input"]["binding"]["kind"] in ("matrix", "scenario") for k, j in jobs.items()),
                "no successful consumer for " + op)
    ctx.consumer_methods = methods
    ctx.consumer_inputs = dict(seals=dict(ctx.comparison_inputs["seals"], G11=ctx.report["G11"]["seal"]),
        version=record["version"], comparison=digest(ctx.comparison_receipt), methods=digest(methods),
        scope=digest(s), oracles=digest(oracles), jobs=digest(jobs), flows=digest(flows))
    ctx.consumer_scope, ctx.consumer_assets = s, assets
    ctx.consumer_jobs, ctx.consumer_flows, ctx.consumer_oracles = jobs, flows, oracles
    if s["history"]:
        engine.history(config(ctx), read(proof.add(engine.ARCHIVE)), "")
    return dict(policy=previous_policy, inputs=ctx.consumer_inputs)


def config(ctx):
    s = ctx.consumer_scope
    assets = {p: h for p, h in ctx.comparison_receipt["files"].items()
              if p == paired.CONFIG or p.startswith(previous.SCRIPTS) or p in
              (paired.LEGACY, paired.ARTIFACT, paired.CONTEXT, paired.HISTORY)}
    assets.update(ctx.consumer_assets)
    candidate = prefix(ctx.batches[-1].wave["id"]) + "batch-launch.json"
    launch = read(safe_path(ctx.root, candidate))
    files = dict(launch["files"])
    files[launch["artifact"]] = launch["artifact_sha256"]
    return dict({k: s[k] for k in ("profiles", "environment", "mode", "timeout")},
                assets=assets, files=files, jobs=ctx.consumer_jobs, oracles=ctx.consumer_oracles,
                inputs=ctx.consumer_inputs, version=ctx.consumer_inputs["version"], reachable=sorted(ctx.enabled),
                snapshot=ctx.snapshot, flows=ctx.consumer_flows, regression=REGRESSION,
                archive_inputs=digest([s["profiles"], ctx.consumer_jobs, ctx.consumer_oracles, s["environment"]]))


def model_template(ctx):
    methods = {}
    for skill, spec in ctx.consumer_methods.items():
        for key, section in spec["sections"].items():
            methods[key] = dict(skill=skill, heading=section["heading"], method_sha256=digest([spec["files"], section]),
                                job="", consumer_line=0, anchor="", finding="")
    return dict(inputs=ctx.consumer_inputs, methods=methods, limitations="", defects={})


def choices(ctx, name):
    def applicable(k, j):
        b, o = j["input"]["binding"], ctx.consumer_oracles[k]
        return {
            "events": o["async"], "recovery": bool(o["fault"]), "recover": bool(o["fault"]),
            "inject": bool(o["fault"]), "rejection": o["events"][-1]["kind"] == "rejected",
            "journey": j["journey"] in ctx.consumer_scope["flows"], "wire": bool(b["slot"]),
            "contract": bool(b["slot"]), "usage": bool(b["slot"]),
            "snapshot": bool(o["snapshot"]), "balance": bool(o["snapshot"]),
            "property": "property/" + j["operation"] in ctx.comparison_jobs,
            "regression": bool(b["risk"]), "effects": bool(o["effects"]),
            "transition": bool(b["scenario"]), "history": b["kind"] == "matrix"
        }.get(name, b["kind"] in ("matrix", "scenario"))
    return [k for k, j in ctx.consumer_jobs.items() if applicable(k, j)] or [
        k for k, j in ctx.consumer_jobs.items() if j["input"]["binding"]["kind"] == "matrix"]


def review(ctx, model, capture):
    ref = model_template(ctx)
    fields(model, ref)
    same(model["inputs"], ref["inputs"], "consumer model inputs")
    fields(model["methods"], ref["methods"])
    meaningful(model["limitations"])
    findings = set()
    for key, base in ref["methods"].items():
        row = model["methods"][key]
        fields(row, base)
        for attr in ("skill", "heading", "method_sha256"):
            same(row[attr], base[attr], "changed consumer method")
        require(row["job"] in choices(ctx, key), "irrelevant method " + key)
        job = ctx.consumer_jobs[row["job"]]
        site = ctx.consumer_scope["profiles"][job["profile"]]["operations"][job["operation"]]
        same(row["consumer_line"], site["line"], "consumer source line")
        path, _, line = string(row["anchor"]).rpartition("#L")
        last = ctx.batches[-1]
        require(path in last.archive and set(last.scope["files"][path]).intersection(job["input"]["binding"]["tasks"])
                and re.fullmatch("[1-9][0-9]*", line), "consumer service anchor")
        lines = last.archive[path].decode("utf-8-sig").splitlines()
        require(int(line) <= len(lines) and lines[int(line)-1].strip(), "missing service source")
        meaningful(row["finding"])
        require(row["finding"].strip() not in findings, "duplicate consumer finding")
        findings.add(row["finding"].strip())
    require(type(model["defects"]) is dict, "invalid consumer defect register")
    for name, row in model["defects"].items():
        string(name)
        fields(row, "job run_id evidence cause fix retest status".split())
        for key in ("cause", "fix"):
            meaningful(row[key])
        require(row["status"] == "closed" and string(row["run_id"]) != ctx.consumer_run, "open consumer defect")
        job = row["job"]
        rel = string(row["evidence"])
        require(rel.startswith("evidence/consumer-failures/") and rel.endswith(".json"), "consumer failure path")
        failed = read(capture(rel))
        fields(failed, ("job", "run_id", "input_sha256", "response"))
        same([job, row["run_id"], digest(ctx.consumer_jobs[job]["input"])],
             [failed["job"], failed["run_id"], failed["input_sha256"]], "consumer failure identity")
        same(row["retest"], ctx.consumer_results["run_journeys"][job]["response"], "consumer retest")
        require(digest(failed["response"]) != digest(row["retest"]), "no prior consumer failure")
    return model

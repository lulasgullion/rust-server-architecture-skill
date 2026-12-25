"""Offline reconciliation of independently collected execution records."""

import re

from gate_checks import digest, fields, ids, passed, read, require, string, texts, timestamp
from gate_contracts import outside, same
from gate_policy import ENGINEERING
from native_evidence import check_plan, engine


def templates(through, workspace):
    if through < "G06":
        return {}
    spec = {"execution": dict(workspace=workspace, entries={}, positives={}, tests={}, checks={})}
    for gate in ("G08", "G09"):
        if gate <= through:
            spec["build-" + gate] = dict(workspace=workspace, version="", files={}, registry={}, runner="", entrypoint="")
    for n in range(8, min(15, int(through[1:])) + 1):
        for phase in ("interim", "final"):
            spec[f"witness-G{n:02}-{phase}"] = dict(observer="", file="", sha256="", attempts=[])
    return spec


def exact_code(value):
    require(type(value) in (str, int), "one exact outcome code required")
    code = string(str(value))
    # A single decimal number or a machine identifier. Never parse range/list notation.
    require(re.fullmatch(r"-?[0-9]+|[A-Za-z_][A-Za-z_0-9]*(?:[.:-][A-Za-z_0-9]+)*", code)
            and code.lower() not in ("any", "default", "unknown", "all", "other", "wildcard")
            and not re.search(r"(?i)(?:^|[._:-])[0-9][0-9x]x(?:$|[._:-])", code),
            "ambiguous outcome code")


def http_entry(route):
    protocol = "".join(route["protocol"].casefold().split())
    # Also recognize the transport from the HTTP request line. Unknown HTTP
    # versions must not silently turn into a non-HTTP operation.
    http = re.fullmatch(r"(?:https?(?:/v?(?:1(?:\.[01])?|[23](?:\.0)?))?|h2c?|h3)", protocol)
    verb = re.match(r"(?i)^\s*(?:GET|HEAD|OPTIONS|POST|PUT|PATCH|DELETE|CONNECT|TRACE)\s+", route["entry"])
    require(http or not (verb or "http" in protocol or protocol.startswith(("h2", "h3"))),
            "unknown or inconsistent HTTP protocol")
    return bool(http)


def http_success(route, code, outcome, emission):
    if not http_entry(route):
        return
    require(type(code) in (int, str) and re.fullmatch("2[0-9]{2}", str(code)),
            "HTTP success requires a concrete 2xx")
    meta = emission["metadata"]
    status = meta.get("status", outcome)
    same(str(code), str(status), "HTTP success oracle")
    if re.fullmatch(r"[0-9]{3}", str(outcome)):
        same(str(code), str(outcome), "conflicting HTTP outcome")


def specification(ctx, plan):
    spec = outside(ctx, "execution")
    fields(spec, ("workspace", "entries", "positives", "tests", "checks"))
    same(spec["workspace"], ctx.project["workspace"], "mandated workspace")
    fields(spec["entries"], ctx.enabled)
    for op, route in spec["entries"].items():
        fields(route, ("protocol", "entry", "handler"))
        texts(route, "protocol entry handler")
        http_entry(route)
        for key in ("protocol", "entry"):
            same(route[key], ctx.contracts[op][key], "contract " + key)
    targets = {r["id"]: r for r in plan["matrix"] if r["subject"] in ctx.enabled}
    required = {(r["subject"], r["environment"]) for r in targets.values()}
    successes = set()
    require(type(spec["positives"]) is dict, "expected positive case map")
    for key, goal in spec["positives"].items():
        require(key in targets and key in ctx.case_oracles and key not in ctx.cases,
                "success requires an ordinary enabled case")
        case = targets[key]
        require(case["op"] == "eq", "success requires exact result")
        if isinstance(case["expected"], dict):
            require(case["expected"].get("rejected") is not True, "rejection as success")
        fields(goal, ("code", "effects", "basis"))
        string(goal["basis"])
        exact_code(goal["code"])
        op = case["subject"]
        oracle = ctx.case_oracles[key]
        require(oracle["reviewer"] != plan["owner"], "independent success oracle")
        http_success(spec["entries"][op], goal["code"], oracle["outcome"], oracle["emission"])
        effects = goal["effects"]
        require(type(effects) is dict, "expected effect map")
        for name, change in effects.items():
            string(name)
            fields(change, ("before", "after"))
        successes.add((op, case["environment"]))
    require(successes == required, "missing positive operation/environment")
    check_plan(spec, ctx.strategy["commands"])
    ctx.execution = spec
    ctx.contract_hash = digest(ctx.contracts)
    ctx.test_hash = digest([plan["matrix"], ctx.case_oracles, spec, ctx.strategy["commands"]])
    return spec


def build(ctx, gate, plan, proof):
    spec = outside(ctx, "build-" + gate)
    fields(spec, ("workspace", "version", "files", "registry", "runner", "entrypoint"))
    same(spec["workspace"], ctx.execution["workspace"], "build workspace")
    same(spec["version"], plan["version"], "build identity")
    fields(spec["files"], plan["composition"])
    for key, path in spec["files"].items():
        proof.add(path)
        same(proof.files[path], plan["composition"][key], "build bytes " + key)
    string(spec["entrypoint"])
    proof.add(spec["runner"])
    required = ctx.enabled if gate == "G09" else ctx.enabled.intersection(
        c["subject"] for c in plan["cases"])
    if gate == "G08":
        require(not ctx.enabled or required, "pilot requires a live enabled operation")
    registry = spec["registry"]
    require(type(registry) is dict and required <= registry.keys() <= ctx.enabled, "build registry")
    for op, route in registry.items():
        same(route, ctx.execution["entries"][op], "compiled handler")
    ctx.build = spec
    ctx.fingerprint = dict(workspace=spec["workspace"], revision=ctx.project["revision"],
                           version=spec["version"], composition=plan["composition"],
                           runner=proof.files[spec["runner"]], contracts=ctx.contract_hash,
                           tests=ctx.test_hash)
    return spec


def plan_evidence(ctx, gate, plan, proof, external):
    if gate == "G06":
        return [external, specification(ctx, plan)]
    if gate in ("G08", "G09"):
        external = [external, build(ctx, gate, plan, proof)]
    if gate in ("G08", "G09", "G10", "G11", "G12", "G14", "G15"):
        names = {c["id"] for c in plan["cases"]}
        required = set(ctx.execution["positives"])
        if gate == "G08":
            chosen = {c["subject"] for c in plan["cases"]} & ctx.enabled
            expected = {r["subject"] for r in ctx.matrix if r["id"] in names & required}
            require(chosen == expected, "pilot positive case missing")
        elif gate == "G15":
            from gate_contracts import frozen_cases
            frozen_cases(ctx, gate, plan)
            chosen = {r["subject"] for r in ctx.matrix if r["id"] in names & required}
            require(chosen == ctx.enabled, "missing live positive observation")
        else:
            require(required <= names, "missing frozen success cases")
    return external


def unique_attempt(ctx, token):
    string(token)
    require(token not in ctx.execution_ids and token not in ctx.archive and
            token not in ctx.seen_runs, "reused invocation or attempt")
    ctx.execution_ids.add(token)


def check_field(ctx, key, hit, raw):
    case = ctx.cases[key]
    result = case["expected"]
    control = raw["control"]
    if not result["accepted"]:
        exact_code(result["code"])
    slot = ctx.rules[case["rule"]]["slot"]
    sample = ctx.examples[key]["input"]
    peers = {k: v for k, v in sample["context"].items() if k not in ("condition", "conflicts")}
    goal = dict(rule=case["rule"], slot=slot, code=result["code"],
                accepted=result["state"].get("rule_accepted", result["accepted"]),
                trace_id=raw["trace_id"], chain=raw["chain_sha256"],
                peers=digest(peers), changed=[slot] if control else [])
    same(hit, goal, "runtime field attribution")
    if control:
        same(hit["peers"], control["peers"], "runtime non-target fields")
        if not case["variant"].startswith("priority"):
            require(not sample["context"].get("conflicts"), "multiple field conflicts")


def successful_call(ctx, key, call, case, raw, proof, observer, run, gate):
    goal = ctx.execution["positives"][key]
    required = "id process raw_sha256 route dispatch code readback".split()
    fields(call, required + (["reference"] if gate == "G11" else []))
    same(call["route"], ctx.build["registry"][case["subject"]], "runtime route")
    passed(call["dispatch"] == "handled", "not dispatched to live handler")
    same(call["code"], goal["code"], "operation success code")
    http_success(call["route"], call["code"], raw["outcome"], raw["emission"])
    data = read(proof.add(call["readback"]))
    fields(data, ("reader", "run_id", "invocation", "terminal", "value", "effects", "outcome"))
    require(string(data["reader"]) not in (observer, ctx.plans["G06"]["owner"]),
            "independent terminal reader")
    same(data["run_id"], run, "terminal run")
    same(data["invocation"], call["id"], "terminal invocation")
    passed(data["terminal"] == "completed", "operation not completed")
    same(data["value"], raw["actual"], "operation readback")
    same(data["outcome"], ctx.case_oracles[key]["outcome"], "success terminal")
    same(data["effects"], goal["effects"], "observable side effects")
    if gate == "G11":
        original = read(proof.add(call["reference"]))
        require(string(original["reader"]) not in (observer, data["reader"], ctx.plans["G06"]["owner"]),
                "independent reference reader")
        same(original, dict(reader=original["reader"], baseline=ctx.project["baseline"],
             run_id=run, invocation=call["id"], input=case["input"], environment=case["environment"],
             variant=case["variant"], level=raw["level"], value=raw["reference"],
             outcome=data["outcome"], effects=data["effects"], emission=original["emission"]),
             "reference operation equivalence")
        ctx.comparison_originals[key] = original["emission"]



def native_inventory(ctx, gate, record, logs, proof):
    """Raw first-pass discovery and follow-ups must explain every final result."""
    required = ctx.execution["tests"][gate]
    fields(logs, required)
    receipts = {}
    for name, tests in required.items():
        raw = read(proof.add(record["commands"][name]["log"]))
        fields(raw["results"], tests)
        suite = logs[name]
        fields(suite, ("initial", "supplements", "report", "runner", "workspace", "engine"))
        for key in ("runner", "workspace"):
            same(suite[key], ctx.fingerprint[key], "native " + key)
        same(suite["report"], digest(raw), "native report binding")
        fields(suite["initial"], tests)
        pending = set()
        for test, status in suite["initial"].items():
            if status in ("IGNORED", "SKIPPED", "NOT_RUN"):
                pending.add(test)
            else:
                passed(status == "PASS", "native initial failure needs incident review")
        fields(suite["supplements"], pending)
        rules = ctx.execution["checks"][gate][name]
        images = engine(proof, suite["engine"], suite, name, record["run_id"],
                        record["version"], ctx.strategy["commands"][gate][name],
                        suite["initial"], rules)
        for test, pin in suite["supplements"].items():
            fields(pin, ("file", "sha256"))
            rerun = read(proof.add(pin["file"]))
            same(proof.files[pin["file"]], pin["sha256"], "supplemental log pin")
            require(rerun["id"] != record["run_id"], "reused parent run ID")
            unique_attempt(ctx, rerun["id"])
            fields(rerun, "id parent test status version command suite runner workspace engine".split())
            command = rules[test]["rerun"]
            same(rerun, dict(id=rerun["id"], parent=record["run_id"], test=test, status="PASS",
                             version=record["version"], command=command, suite=name, engine=rerun["engine"],
                             runner=ctx.fingerprint["runner"], workspace=ctx.fingerprint["workspace"]),
                 "ignored test rerun")
            loaded = engine(proof, rerun["engine"], suite, name, rerun["id"],
                            record["version"], command, {test: "PASS"}, rules)
            same(loaded[test], images[test], "rerun test image")
        receipts[name] = dict(discovered=len(tests), initially_ignored=sorted(pending),
                              rerun_passed=sorted(pending))
    return receipts


def incident(ctx, entry, before, proof, record, observer, owner):
    """A later green run alone never closes a failed or incomplete attempt."""
    fields(entry, "prior case status conditions observed cause fix reviewer evidence rerun".split())
    texts(entry, "prior case cause fix reviewer evidence")
    require(entry["reviewer"] not in (owner, observer, record["collector"]), "independent resolution")
    require(entry["cause"] != entry["fix"], "distinct cause and remedy")
    same(entry["rerun"], record["run_id"], "incident rerun")
    same(entry["conditions"], before, "regression conditions")
    require(timestamp(entry["observed"]) < timestamp(record["at"]), "attempt chronology")
    raw = read(proof.add(entry["evidence"]))
    fields(raw, "prior case status conditions observed actual diagnostic".split())
    for k in ("prior", "case", "status", "conditions", "observed"):
        same(raw[k], entry[k], "incident original " + k)
    string(raw["diagnostic"])
    require(entry["status"] in ("FAIL", "SKIPPED", "NOT_RUN", "BLOCKED", "PARTIAL", "STALE"),
            "invalid incident status")
    if entry["status"] == "FAIL":
        require(raw["actual"] is not None, "missing failure observation")


def reconcile_history(ctx, gate, phase, record, witness, proof, observer, cases):
    seen = set()
    earlier = {(run, cid): state for run, row in ctx.archive.items()
               for cid, state in row["cases"].items() if state != "PASS"}
    incidents = witness["incidents"]
    require(type(incidents) is list, "attempt ledger required")
    for item in incidents:
        key = (item["prior"], item["case"])
        require(key not in seen, "duplicate incident")
        seen.add(key)
        if item["prior"] in ctx.archive:
            same(item["status"], earlier[key], "archived attempt")
        else:
            require(item["prior"] not in ctx.seen_runs | ctx.execution_ids and item["prior"] != record["run_id"],
                    "prior attempt is current")
        cid = item["case"]
        if cid in cases:
            conditions = digest(cases[cid])
        else:
            suite, test = item["native"] if "native" in item else (None, None)
            require(phase == "final" and gate in ENGINEERING
                    and test in ctx.execution["tests"][gate][suite]
                    and cid == digest([suite, test]), "unmatched failed test")
            conditions = digest([suite, test, ctx.strategy["commands"][gate][suite], record["environment"]])
            item = {k: v for k, v in item.items() if k != "native"}
        incident(ctx, item, conditions, proof, record, observer, ctx.plans[gate]["owner"])
    ctx.execution_ids.update(run for run, _ in seen if run not in ctx.archive)
    if phase == "final" and gate == min("G14", ctx.project["through"]):
        require(earlier.keys() <= seen, "unresolved historical failures or skipped tests")
    return [dict(prior=r, case=c, rerun=record["run_id"]) for r, c in sorted(seen)]


def observe(ctx, gate, phase, record, proof):
    if not "G08" <= gate <= "G15":
        return None
    plan = ctx.plans[gate]
    pointer = outside(ctx, f"witness-{gate}-{phase}")
    fields(pointer, ("observer", "file", "sha256", "attempts"))
    observer = string(pointer["observer"])
    require(observer not in (plan["owner"], record["collector"]), "independent runtime observer")
    path = proof.add(pointer["file"])
    same(proof.files[pointer["file"]], pointer["sha256"], "external witness pin")
    witness = read(path)
    fields(witness, "run_id at before after processes calls native incidents".split())
    for key in ("at", "run_id"):
        same(witness[key], record[key], "witness " + key)
    for key in ("before", "after"):
        same(witness[key], ctx.fingerprint, "execution fingerprint " + key)
    processes = witness["processes"]
    require(type(processes) is dict and processes, "missing runtime process")
    for pid, process in processes.items():
        string(pid)
        fields(process, ("workspace", "image", "started", "entrypoint"))
        same(process["entrypoint"], ctx.build["entrypoint"], "launched entrypoint")
        same(process["workspace"], ctx.fingerprint["workspace"], "process workspace")
        same(process["image"], ctx.fingerprint["composition"]["artifact"], "loaded artifact")
        require(timestamp(process["started"]) <= timestamp(record["at"]), "process started after capture")
    if gate == "G11":
        ctx.comparison_originals = {}
    calls = witness["calls"]
    fields(calls, [r["id"] for r in record["runs"]])
    selected = {c["id"]: c for c in plan["cases"] if c["id"] in calls}
    completed = set()
    logs = {}
    for row in record["runs"]:
        key = row["id"]
        call = calls[key]
        unique_attempt(ctx, call["id"])
        require(call["id"] != record["run_id"] and call["process"] in processes, "unbound process")
        rel = row["evidence"]
        if rel not in logs:
            logs[rel] = read(proof.add(rel))
        raw = logs[rel][key]
        same(call["raw_sha256"], digest(raw), "runtime case result")
        if key in ctx.execution["positives"]:
            successful_call(ctx, key, call, selected[key], raw, proof, observer, record["run_id"], gate)
            completed.add(key)
        elif key in ctx.cases:
            fields(call, ("id", "process", "raw_sha256", "hit"))
            check_field(ctx, key, call["hit"], raw)
        else:
            fields(call, ("id", "process", "raw_sha256"))
    same(sorted(processes), sorted({call["process"] for call in calls.values()}), "unused process")
    if gate in ENGINEERING and phase == "final":
        native = native_inventory(ctx, gate, record, witness["native"], proof)
    else:
        same(witness["native"], {}, "unexpected native reports")
        native = {}
    reconcile_failures(ctx, gate, phase, record, witness, proof)
    attempts = ids(pointer["attempts"], "external execution ledger")
    require(attempts and pointer["attempts"][-1] == record["run_id"]
            and attempts == {record["run_id"]} | {r["prior"] for r in witness["incidents"]},
            "omitted attempt or mismatched ledger")
    resolved = reconcile_history(ctx, gate, phase, record, witness, proof, observer, selected)
    return dict(pointer=pointer, completed=sorted(completed), native=native, resolved=resolved)


def coverage(ctx):
    """Credit only sealed stages. No projection from documentation or a previous build."""
    def done(gate):
        return ctx.report.get(gate, {}).get("status") == "PASS"

    if not done("G02"):
        return {"status": "UNKNOWN"}
    enabled = ctx.enabled
    positive = getattr(ctx, "execution", {}).get("positives", {})
    obligations = {op: set() for op in enabled}
    if done("G06"):
        for case in ctx.matrix:
            if case["id"] in positive:
                obligations[case["subject"]].add(case["id"])

    def covered(gate):
        if not done(gate):
            return set()
        complete = set(ctx.runtime[gate]["final"]["completed"])
        return {op for op, keys in obligations.items() if keys and keys <= complete}

    def layer(observed):
        return dict(required=len(enabled), verified=len(observed), ids=sorted(observed),
                    missing=sorted(enabled - observed))

    documentation = enabled & set(ctx.contracts) if done("G05") else set()
    implemented = enabled & set(ctx.build["registry"]) if done("G09") else set()
    reachable = implemented & covered("G09") & covered("G12")
    success = reachable & covered("G14")
    equivalent = success & covered("G11")
    if done("G11"):
        equivalent -= {k for k, v in ctx.comparison_scope["levels"].items() if v == "static"}
    return dict(status="VERIFIED" if done("G14") and equivalent == enabled else "INCOMPLETE",
                dispositions=ctx.groups, documented=layer(documentation), implemented=layer(implemented),
                reachable=layer(reachable), successful=layer(success), equivalent=layer(equivalent),
                executions=ctx.runtime)



def retain_failure(ctx, gate, phase, record, stats):
    """Preserve observed failures on an attempted first seal, never on read-only audit."""
    if not ("G08" <= gate <= "G15" and phase in ("interim", "final")):
        return
    from gate_checks import encode
    folder = ctx.root / "evidence"
    require(folder.resolve() == folder, "linked failure directory")
    if (ctx.root / gate / (phase + ".lock.json")).exists():
        return
    run = record.get("run_id")
    if not run:
        return
    # The sealed plan is authoritative even when validation stopped before
    # stats existed. Interim observations intentionally cover a subset.
    from gate_checks import safe_path
    submitted = record.get("runs")
    observed = {r["id"]: r for r in submitted if isinstance(r, dict)
                and isinstance(r.get("id"), str)} if isinstance(submitted, list) else {}
    rows = {}
    for case in ctx.plans[gate]["cases"]:
        key = case["id"]
        if phase != "final" and observed and key not in observed:
            continue
        row = observed.get(key, {})
        status = stats.get("results", {}).get(key, row.get("status", "NOT_RUN"))
        if status != "PASS":
            if status not in ("FAIL", "SKIPPED", "BLOCKED", "PARTIAL", "STALE", "NOT_RUN"):
                status = "BLOCKED"
            if status == "FAIL" and row.get("actual") is None:
                status = "BLOCKED"
            rows[key] = dict(status=status, actual=row.get("actual"))
    if phase == "final" and gate in ENGINEERING:
        commands = record.get("commands")
        for name, expected in ctx.execution["tests"][gate].items():
            cmd = commands.get(name) if isinstance(commands, dict) else None
            cmd = cmd if isinstance(cmd, dict) else {}
            try:
                log = read(safe_path(ctx.root, cmd.get("log")))
                results = log.get("results")
            except (OSError, ValueError, TypeError, RecursionError):
                results = None
            results = results if isinstance(results, dict) else {}
            for test in expected:
                status = results.get(test, "NOT_RUN")
                key = digest([name, test])
                if status == "PASS":
                    if cmd.get("exit_code") != 0:
                        rows[key] = dict(status="BLOCKED", actual=cmd.get("exit_code"))
                    continue
                state = "SKIPPED" if status == "IGNORED" else status
                if state not in ("FAIL", "SKIPPED", "NOT_RUN", "BLOCKED", "PARTIAL", "STALE"):
                    state = "BLOCKED"
                rows[key] = dict(status=state, actual=results.get(test))
    # A rejected witness with nominally green rows still represents a failed
    # attempt (e.g. missing assertion receipts or a wrong child selector).
    if not rows:
        for case in ctx.plans[gate]["cases"]:
            key = case["id"]
            if key in observed:
                rows[key] = dict(status="BLOCKED", actual=observed[key].get("actual"))
    if rows:
        entry = dict(run_id=run, version=record.get("version"), at=record.get("at"), failures=rows,
                     record_sha256=digest(record))
        path = folder / f"failed-{gate}-{phase}-{digest(entry)}.json"
        if not path.exists():
            with path.open("x", encoding="utf8") as out:
                out.write(encode(entry))


def reconcile_failures(ctx, gate, phase, record, witness, proof):
    prefix = f"failed-{gate}-{phase}-"
    entries = {(i["prior"], i["case"]): i for i in witness["incidents"]}
    for path in (ctx.root / "evidence").glob(prefix + "*.json"):
        saved = read(proof.add("evidence/" + path.name))
        same(path.name, prefix + digest(saved) + ".json", "corrupt failure journal")
        require(saved["run_id"] != record["run_id"], "failed run cannot be reused")
        for key, issue in saved["failures"].items():
            pair = (saved["run_id"], key)
            require(pair in entries, "missing failure resolution")
            item = entries[pair]
            old = read(proof.add(item["evidence"]))
            same([old["actual"], item["status"], item["observed"]],
                 [issue["actual"], issue["status"], saved["at"]], "prior failure readback")

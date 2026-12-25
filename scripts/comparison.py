"""G11 offline verification, generation and portable handoff. Never invokes a target."""
from copy import copy
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import comparison_model as m
import comparison_report as report
import comparison_runner as engine
import integration
import integration_model as im
import pilot
import pilot_model
from gate_checks import Evidence, digest, fields, read, require, safe_path, string, timestamp
from gate_contracts import outside, same
from suite_runner import sha
from testing import content

POLICIES = m.POLICIES
plan_evidence = m.plan
REPORT = m.BASE + "comparison-report.md"
KIT = "evidence/comparison-kit.zip"


def paths():
    yield from (KIT, m.MODEL, engine.CONTEXT, engine.LEGACY, engine.ARTIFACT, engine.HISTORY, engine.CONFIG)
    yield from (m.BASE + name for name in report.FILES)
    yield from (m.RUNS + k + ".json" for k in engine.ACTIONS)
    yield from (m.RUNS + "candidate/" + k + ".json" for k in im.ACTIONS)
    yield from (m.SCRIPTS + k + ".py" for k in (*engine.ACTIONS, "run_all"))


def scripts(ctx):
    plan = content(m.config(ctx))
    runner = Path(__file__).with_name("comparison_runner.py").read_text(encoding="utf8")
    files = {engine.CONFIG: plan, m.SCRIPTS + "run_all.py": runner.replace("__COMPARISON_SHA256__", sha(plan)).encode()}
    for action in engine.ACTIONS:
        files[m.SCRIPTS + action + ".py"] = (
            'import run_all\n\nif __name__ == "__main__":\n'
            f'    raise SystemExit(run_all.main("{action}"))\n').encode()
    return files


def chronology(log, name, record, pin, cursor, until):
    fields(log, "action run_id version plan started ended results".split())
    for k, v in dict(action=name, version=record["version"], run_id=record["run_id"], plan=pin).items():
        same(log[k], v, "comparison " + name + " " + k)
    start, end = timestamp(log["started"]), timestamp(log["ended"])
    require(cursor <= start <= end <= until, "comparison chronology " + name)
    return end


def candidate(ctx, proof, record, campaign, bounds):
    start, end = timestamp(bounds["started"]), timestamp(bounds["ended"])
    actual = {}
    for action in im.ACTIONS:
        log = campaign[action]
        start = chronology(log, action, record, ctx.integration_receipt["files"][im.CONFIG], start, end)
        if action != "run_regression":
            expected = {k: r["expected"] for k, r in ctx.integration_cases.items() if r["action"] == action}
            same(log["results"], expected, "G10 replay " + action)
            actual.update(log["results"])
    fields(actual, ctx.integration_cases)
    results = campaign["run_regression"]["results"]
    fields(results, ("cases", "suite", "properties"))
    last = copy(ctx.batches[-1])
    last.pilot = dict(last.pilot, operations=last.regression_ops)
    run = dict(results, version=record["version"], action="test", source=last.pilot_inputs["source"],
               run_id=record["run_id"])
    pilot.execution(last, proof, run, record)
    fields(run["cases"], ctx.test_model["cases"])
    for v in ctx.batches:
        require(v.run["cases"].keys() <= run["cases"].keys(), "missing batch history")


def evidence(ctx, proof, record, observer, *, replay=None):
    pins = {}
    def capture(name):
        path = proof.add(name)
        pins[name] = proof.files[name]
        return path
    for rel, data in scripts(ctx).items():
        require(safe_path(ctx.root, rel).read_bytes() == data, "comparison script or plan drift " + rel)
        pins[rel] = proof.files[rel] = sha(data)
    cfg = m.config(ctx)
    for rel, key in ((engine.CONTEXT, "context_reader"), (engine.LEGACY, "legacy_adapter"), (engine.ARTIFACT, "legacy_artifact"), (engine.HISTORY, "history")):
        if cfg[key]:
            capture(rel)
            same(pins[rel], cfg[key], "comparison input drift")
    same(record["version"], cfg["version"], "G11 candidate")
    run_id = ctx.comparison_run = string(record["run_id"])
    require(run_id not in ctx.batch_runs and run_id != ctx.integration_receipt["run_id"], "reused comparison run")
    folder = m.RUNS if replay is None else replay["folder"]
    cursor = timestamp(read(safe_path(ctx.root, "G11/interim.json"))["at"] if replay is None else replay["started"])
    logs, results, legacy = {}, {}, {}
    campaign = {name: read(capture(folder + "candidate/" + name + ".json")) for name in im.ACTIONS}
    for name in engine.ACTIONS:
        log = logs[name] = read(capture(folder + name + ".json"))
        cursor = chronology(log, name, record, pins[engine.CONFIG], cursor, timestamp(record["at"]))
        val = log["results"]
        if name in ("run_legacy", "replay_history"):
            live = name == "run_legacy"
            if not live and cfg["history"]:
                same(val, read(capture(engine.HISTORY)), "archive substitution")
            old = engine.legacy_rows(cfg, run_id, val, live)
            if old:
                require(string(val["reader"]) not in (observer, record["collector"], ctx.plans["G11"]["owner"]),
                        "independent legacy reader")
            legacy.update(old)
        elif name in engine.LIVE:
            expected = engine.environment(cfg, name) if engine.selection(cfg, True) else {}
            same(val, expected, "legacy environment or recovery " + name)
        else:
            if name == "run_candidate":
                candidate(ctx, proof, record, campaign, log)
            same(val, engine.derive(cfg, run_id, name, results, campaign), "comparison replay " + name)
        results[name] = val
    current = engine.fresh_values(cfg, campaign)
    fields(legacy, ctx.comparison_jobs)
    diffs = results["normalize_results"]
    require(not results["run_regression"]["unapproved"], "unapproved or unresolved comparison differences")
    for row in record["runs"]:
        k = row["id"]
        raw = read(proof.add(row["evidence"]))[k]
        same(raw["level"], cfg["jobs"]["case/" + k]["level"], "native comparison level")
        old, new = legacy["case/" + k], current["case/" + k]
        same(raw["reference"], old["result"], "native legacy reference")
        same(raw["actual"], new["result"], "native candidate")
        if "emission" in raw:
            same(raw["emission"], new["emission"], "native candidate response")
            if k in getattr(ctx, "comparison_originals", {}):
                same(ctx.comparison_originals[k], old["emission"], "native legacy response")
    ctx.comparison_model = m.review(ctx, read(capture(m.MODEL)), diffs, legacy, current, capture)
    ctx.comparison_legacy, ctx.comparison_candidate = legacy, current
    ctx.comparison_results, ctx.comparison_campaign = results, campaign
    ctx.comparison_receipt = dict(observer=observer, run_id=run_id, version=record["version"],
                                  inputs=digest(ctx.comparison_inputs), files=pins)
    ctx.comparison_trace = report.trace(ctx)
    ctx.comparison_metrics = report.evaluate(ctx)
    return ctx.comparison_receipt


def final_evidence(ctx, proof, record, runtime):
    receipt = evidence(ctx, proof, record, runtime["pointer"]["observer"])
    same(outside(ctx, "comparison-witness"), receipt, "independent comparison witness")
    return dict(runtime, comparison=digest(receipt), coverage=ctx.comparison_metrics)


def render(ctx):
    docs = report.outputs(ctx)
    fields(docs, report.FILES)
    files = {m.BASE + name: content(item) for name, item in docs.items()}
    with ZipFile(BytesIO(safe_path(ctx.root, integration.KIT).read_bytes())) as z:
        kit = {p: z.read(p) for p in z.namelist()}
    kit["G10.md"] = kit.pop("README.md")
    kit.update(files)
    for rel in ctx.comparison_receipt["files"]:
        kit[rel] = safe_path(ctx.root, rel).read_bytes()
    kit["README.md"] = content(report.readme(ctx))
    files[KIT] = pilot_model.archive(kit)
    return files


def facts(root):
    files = {rel: sha(safe_path(root, rel).read_bytes()) if (root / rel).exists() else None
             for rel in [KIT, *(m.BASE + f for f in report.FILES)]}
    return dict(files=files, fingerprint=digest(files))


def verify(ctx, proof):
    files = render(ctx)
    for rel, data in files.items():
        require(proof.add(rel).read_bytes() == data, "comparison delivery differs " + rel)
    ctx.comparison_report = files[REPORT].decode()
    ctx.comparison_acceptance = read(proof.add(m.BASE + "compatibility-verdict.json"))


def artifacts(ctx, action):
    ctx.run()
    require("G11" in ctx.route and "G10" in ctx.delivered, "seal G10 collect first")
    ctx.comparison_status = {}
    if action == "scope":
        return {"comparison-scope.template.json": m.template(ctx)}
    sealed = ctx.report["G11"].get("sealed")
    require(sealed, "seal G11 plan first")
    if action == "prepare":
        return {**scripts(ctx), "comparison-model.template.json": m.model_template(ctx)}
    if action == "check":
        require(sealed in ("interim", "final", "collect"), "seal G11 interim first")
        record = read(safe_path(ctx.root, "G11/final.json"))
        receipt = evidence(ctx, Evidence(ctx.root), record, outside(ctx, "witness-G11-final")["observer"])
        ctx.comparison_status.update(receipt=receipt, coverage=ctx.comparison_metrics)
        return {}
    require(sealed in ("final", "collect"), "seal G11 final first")
    return render(ctx)

"""G13 offline evidence audit, sealed quality reports and handoff."""
from copy import copy
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import consumer
import comparison
import quality_model as m
import quality_report as report
import quality_runner as engine
import pilot_model
from gate_checks import Evidence, digest, fields, read, require, safe_path, string, timestamp
from gate_contracts import outside, same
from suite_runner import sha
from testing import content

POLICIES = m.POLICIES
plan_evidence = m.plan
REPORT = m.BASE + "quality-acceptance-report.md"
KIT = "evidence/quality-kit.zip"


def paths():
    yield from (KIT, m.MODEL, engine.DRIVER, engine.READER, engine.CONFIG)
    yield from (m.BASE + name for name in report.FILES)
    yield from (m.RUNS + k + ".json" for k in engine.ACTIONS)
    yield from (m.RUNS + "regression/" + name for name in m.REGRESSION)
    yield from (m.SCRIPTS + k + ".py" for k in (*engine.ACTIONS, "run_all"))


def scripts(ctx):
    plan = content(ctx.quality_config)
    runner = Path(__file__).with_name("quality_runner.py").read_text(encoding="utf8")
    files = {engine.CONFIG: plan, m.SCRIPTS + "run_all.py": runner.replace("__QUALITY_SHA256__", sha(plan)).encode()}
    for action in engine.ACTIONS:
        files[m.SCRIPTS + action + ".py"] = (
            'import run_all\n\nif __name__ == "__main__":\n'
            f'    raise SystemExit(run_all.main("{action}"))\n').encode()
    return files


def evidence(ctx, proof, record, observer, *, nested=None):
    pins = {}
    def capture(rel):
        if rel.startswith("scripts/"):
            path = safe_path(ctx.root, rel)
            proof.files[rel] = sha(path.read_bytes())
        else:
            path = proof.add(rel)
        pins[rel] = proof.files[rel]
        return path
    for rel, data in scripts(ctx).items():
        require(capture(rel).read_bytes() == data, "quality script or plan drift " + rel)
    cfg = ctx.quality_config
    for rel, fingerprint in cfg["assets"].items():
        capture(rel)
        same(pins[rel], fingerprint, "quality asset drift " + rel)
    same(record["version"], cfg["version"], "G13 candidate version")
    run = ctx.quality_run = string(record["run_id"])
    require(run not in (ctx.integration_receipt["run_id"], ctx.comparison_run, ctx.consumer_run)
            and run not in ctx.batch_runs, "reused quality run")
    base = nested["folder"] if nested else m.RUNS
    cursor = timestamp(nested["started"] if nested else read(safe_path(ctx.root, "G13/interim.json"))["at"])
    results, logs = {}, {}
    folder = base + "regression/"
    for name in engine.ACTIONS:
        log = read(capture(base + name + ".json"))
        cursor = comparison.chronology(log, name, record, pins[engine.CONFIG], cursor, timestamp(record["at"]))
        val = log["results"]
        if name in engine.LIVE:
            engine.validate(cfg, run, name, val, results)
            if name in ("run_baseline", "run_load_test"):
                start = timestamp(val["origin"])
                elapsed = sum(b["seconds"] for b in cfg["scope"]["bands"])
                require(timestamp(log["started"]) <= start and (cursor-start).total_seconds() >= elapsed,
                        "load outside action")
            if name in engine.SCENARIOS:
                duration = round((cursor-timestamp(log["started"])).total_seconds()*1000000)
                require(all(max(v["recovery_ms"]*1000, max(p[1] for p in v["intervals"])) <= duration
                            for v in val.values()), "quality attempt outside action")
            if name in ("verify_recovery", "reconcile_data"):
                require(val["reader"] not in (observer, record["collector"], ctx.plans["G13"]["owner"]),
                        "independent quality readback")
        else:
            if name == "run_regression":
                logs = {p: read(capture(folder + p)) for p in m.REGRESSION}
                replay = copy(ctx)
                consumer.evidence(replay, proof, dict(record, runs=[], reachable=sorted(ctx.enabled), at=log["ended"]),
                                  observer, nested=dict(folder=folder, started=log["started"]))
                ctx.quality_regression = replay
            same(val, engine.derive(cfg, run, name, results, logs), "quality replay " + name)
        results[name] = val
    measured = results["recalculate_metrics"]
    if nested:
        ctx.quality_results = results
        return measured
    same(measured["measurements"], record["measurements"], "quality measurements")
    same(measured["detail"], read(capture(record["detail"])), "quality window evidence")
    ctx.quality_results = results
    ctx.quality_model = m.review(ctx, read(capture(m.MODEL)), capture)
    ctx.quality_receipt = dict(observer=observer, run_id=run, version=record["version"],
                                inputs=digest(ctx.quality_inputs), files=pins)
    ctx.quality_trace = report.trace(ctx)
    ctx.quality_metrics = report.evaluate(ctx)
    return ctx.quality_receipt


def final_evidence(ctx, proof, record, runtime):
    receipt = evidence(ctx, proof, record, runtime["pointer"]["observer"])
    same(outside(ctx, "quality-witness"), receipt, "independent quality witness")
    return dict(runtime, quality=digest(receipt), coverage=ctx.quality_metrics)


def render(ctx):
    docs = report.outputs(ctx)
    fields(docs, report.FILES)
    files = {m.BASE + name: content(item) for name, item in docs.items()}
    with ZipFile(BytesIO(safe_path(ctx.root, consumer.KIT).read_bytes())) as z:
        kit = {p: z.read(p) for p in z.namelist()}
    kit["G12.md"] = kit.pop("README.md")
    kit.update(files)
    for rel in ctx.quality_receipt["files"]:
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
        require(proof.add(rel).read_bytes() == data, "quality delivery differs " + rel)
    ctx.quality_report = files[REPORT].decode()
    ctx.quality_acceptance = read(proof.add(m.BASE + "quality-acceptance.json"))


def artifacts(ctx, action):
    ctx.run()
    require("G13" in ctx.route and "G12" in ctx.delivered, "seal G12 collect first")
    ctx.quality_status = {}
    if action == "scope":
        return {"quality-scope.template.json": m.template(ctx)}
    sealed = ctx.report["G13"].get("sealed")
    require(sealed, "seal G13 plan first")
    if action == "prepare":
        return {**scripts(ctx), "quality-model.template.json": m.model_template(ctx)}
    if action == "check":
        require(sealed in ("interim", "final", "collect"), "seal G13 interim first")
        record = read(safe_path(ctx.root, "G13/final.json"))
        receipt = evidence(ctx, Evidence(ctx.root), record, outside(ctx, "witness-G13-final")["observer"])
        ctx.quality_status.update(receipt=receipt, coverage=ctx.quality_metrics)
        return {}
    require(sealed in ("final", "collect"), "seal G13 final first")
    return render(ctx)

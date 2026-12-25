"""Release rehearsal evidence verification and reproducible G14 handoff."""
from copy import copy
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import comparison
import quality
import quality_runner
import release_model as m
import release_report as report
import release_runner as engine
import pilot_model
from gate_checks import Evidence, digest, fields, read, require, safe_path, string, timestamp
from gate_contracts import outside, same
from suite_runner import sha
from testing import content

POLICIES = m.POLICIES
plan_evidence = m.plan
REPORT = m.BASE + "release-readiness-report.md"
KIT = "evidence/release-kit.zip"


def paths():
    yield from (KIT, m.MODEL, engine.DRIVER, engine.READER, engine.CONFIG)
    yield from (m.BASE + name for name in report.FILES)
    yield from (m.RUNS + k + ".json" for k in engine.ACTIONS)
    yield from (m.RUNS + phase + "/" + name for phase in engine.REPLAYS.values() for name in m.REGRESSION)
    yield from (m.SCRIPTS + k + ".py" for k in (*engine.ACTIONS, "run_all"))


def scripts(ctx):
    plan = content(ctx.release_config)
    runner = Path(engine.__file__).read_text(encoding="utf8")
    # Embed only the pure validation and canonical I/O helpers, so the kit runs with -I.
    shared = Path(quality_runner.__file__).read_text(encoding="utf8")
    helpers = shared[shared.index("def check("):shared.index("def latency(")]
    runner = runner[:runner.index("from quality_runner")] + (
        "from datetime import datetime, timezone\nimport hashlib\nimport math\n\n\n" + helpers + runner[runner.index("DRIVER ="):])
    files = {engine.CONFIG: plan, m.SCRIPTS + "run_all.py": runner.replace("__RELEASE_SHA256__", sha(plan)).encode()}
    for action in engine.ACTIONS:
        files[m.SCRIPTS + action + ".py"] = (
            'import runpy\nfrom pathlib import Path\n\nif __name__ == "__main__":\n'
            '    runner = runpy.run_path(str(Path(__file__).with_name("run_all.py")))\n'
            f'    raise SystemExit(runner["main"]("{action}"))\n').encode()
    return files


def evidence(ctx, proof, record, observer):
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
        require(capture(rel).read_bytes() == data, "release script or plan drift "+rel)
    cfg = ctx.release_config
    for rel, fingerprint in cfg["assets"].items():
        capture(rel)
        same(pins[rel], fingerprint, "release asset drift "+rel)
    same(record["version"], cfg["version"], "G14 candidate")
    run = ctx.release_run = string(record["run_id"])
    require(not {run, run+"-before", run+"-after"}.intersection(
            {ctx.integration_receipt["run_id"], ctx.comparison_run, ctx.consumer_run, ctx.quality_run, *ctx.batch_runs}),
            "reused release run")
    cursor = timestamp(read(safe_path(ctx.root, "G14/interim.json"))["at"])
    results = replay_actions(ctx, proof, record, observer, capture, cursor, m.RUNS, pins[engine.CONFIG])
    same(results["calculate_recovery_metrics"]["measurements"], record["measurements"], "release measurements")
    ctx.release_record = record
    ctx.release_results = results
    ctx.release_model = m.review(ctx, read(capture(m.MODEL)))
    ctx.release_receipt = dict(observer=observer, run_id=run, version=record["version"],
                               inputs=digest(ctx.release_inputs), files=pins)
    ctx.release_trace = report.trace(ctx)
    ctx.release_metrics = report.evaluate(ctx)
    return ctx.release_receipt


def replay_actions(ctx, proof, record, observer, capture, cursor, base, pin):
    """Apply the same nested replay and evidence checks on the independent receiver."""
    cfg, run = ctx.release_config, record["run_id"]
    results, logs = {}, {}
    ctx.release_replays = {}
    for name in engine.ACTIONS:
        log = read(capture(base + name + ".json"))
        cursor = comparison.chronology(log, name, record, pin, cursor, timestamp(record["at"]))
        value = log["results"]
        if name in engine.REPLAYS:
            phase = engine.REPLAYS[name]
            folder = base + phase + "/"
            logs = {p: read(capture(folder + p)) for p in m.REGRESSION}
            replay = copy(ctx)
            quality.evidence(replay, proof, dict(record, run_id=run+"-"+phase, at=log["ended"]),
                             observer, nested=dict(folder=folder, started=log["started"]))
            ctx.release_replays[phase] = replay
        if name in engine.DERIVED:
            same(value, engine.derive(cfg, run, name, results, logs), "release replay "+name)
        else:
            engine.validate(cfg, run, name, value, results, log["started"], log["ended"])
            if name in engine.READS:
                require(string(value["reader"]) not in (observer, record["collector"], ctx.plans["G14"]["owner"],
                        cfg["scope"]["rollback_owner"]), "independent release readback")
        results[name] = value
    return results


def final_evidence(ctx, proof, record, runtime):
    receipt = evidence(ctx, proof, record, runtime["pointer"]["observer"])
    same(outside(ctx, "release-witness"), receipt, "independent release witness")
    return dict(runtime, release=digest(receipt), coverage=ctx.release_metrics)


def render(ctx):
    docs = report.outputs(ctx)
    fields(docs, report.FILES)
    files = {m.BASE + name: content(item) for name, item in docs.items()}
    with ZipFile(BytesIO(safe_path(ctx.root, quality.KIT).read_bytes())) as z:
        kit = {p: z.read(p) for p in z.namelist()}
    kit["G13.md"] = kit.pop("README.md")
    kit.update(files)
    for rel in ctx.release_receipt["files"]:
        kit[rel] = safe_path(ctx.root, rel).read_bytes()
    for paths in docs["release-readiness.json"]["materials"].values():
        for rel in paths:
            require(rel in kit, "missing preparation material " + rel)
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
        require(proof.add(rel).read_bytes() == data, "release delivery differs " + rel)
    ctx.release_kit = dict(path=KIT, sha256=proof.files[KIT])
    ctx.release_report = files[REPORT].decode()
    ctx.release_acceptance = read(proof.add(m.BASE + "release-readiness.json"))


def artifacts(ctx, action):
    ctx.run()
    require("G14" in ctx.route and "G13" in ctx.delivered, "seal G13 collect first")
    ctx.release_status = {}
    if action == "scope":
        return {"release-scope.template.json": m.template(ctx)}
    sealed = ctx.report["G14"].get("sealed")
    require(sealed, "seal G14 plan first")
    if action == "prepare":
        return {**scripts(ctx), "release-model.template.json": m.model_template(ctx)}
    if action == "check":
        require(sealed in ("interim", "final", "collect"), "seal G14 interim first")
        record = read(safe_path(ctx.root, "G14/final.json"))
        receipt = evidence(ctx, Evidence(ctx.root), record, outside(ctx, "witness-G14-final")["observer"])
        ctx.release_status.update(receipt=receipt, coverage=ctx.release_metrics)
        return {}
    require(sealed in ("final", "collect"), "seal G14 final first")
    return render(ctx)

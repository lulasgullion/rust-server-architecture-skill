"""G12 offline evidence audit, sealed consumer reports and handoff."""
from copy import copy
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import comparison
import consumer_model as m
import consumer_report as report
import consumer_runner as engine
import pilot_model
from gate_checks import Evidence, digest, fields, read, require, safe_path, string, timestamp
from gate_contracts import outside, same
from suite_runner import sha
from testing import content

POLICIES = m.POLICIES
plan_evidence = m.plan
REPORT = m.BASE + "consumer-integration-report.md"
KIT = "evidence/consumer-kit.zip"


def paths():
    yield from (KIT, m.MODEL, engine.DRIVER, engine.READER, engine.ARCHIVE, engine.CONFIG)
    yield from (m.BASE + name for name in report.FILES)
    yield from (m.RUNS + k + ".json" for k in engine.ACTIONS)
    yield from (m.RUNS + "regression/" + name for name in m.REGRESSION)
    yield from (m.SCRIPTS + k + ".py" for k in (*engine.ACTIONS, "run_all"))


def native_step(ctx, case, raw):
    require(raw["journey"] == case, "incorrect consumer journey")
    key = "J-" + digest([raw["consumer"], case, 0, case])[:24]
    require(key in ctx.consumer_jobs, "unknown consumer or journey")
    return key


def scripts(ctx):
    plan = content(m.config(ctx))
    runner = Path(__file__).with_name("consumer_runner.py").read_text(encoding="utf8")
    files = {engine.CONFIG: plan, m.SCRIPTS + "run_all.py": runner.replace("__CONSUMER_SHA256__", sha(plan)).encode()}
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
        require(capture(rel).read_bytes() == data, "consumer script or plan drift " + rel)
    cfg = m.config(ctx)
    for rel, fingerprint in cfg["assets"].items():
        capture(rel)
        same(pins[rel], fingerprint, "consumer asset drift " + rel)
    same(record["version"], cfg["version"], "G12 candidate version")
    run = ctx.consumer_run = string(record["run_id"])
    require(run not in (ctx.integration_receipt["run_id"], ctx.comparison_run) and run not in ctx.batch_runs,
            "reused consumer run")
    observed, archive = run, None
    if cfg["mode"] == "equivalent-replay":
        archive = read(capture(engine.ARCHIVE))
        observed = engine.history(cfg, archive, run)
    base = nested["folder"] if nested else m.RUNS
    cursor = timestamp(nested["started"] if nested else read(safe_path(ctx.root, "G12/interim.json"))["at"])
    results, regression = {}, {}
    folder = base + "regression/"
    for name in engine.ACTIONS:
        log = read(capture(base + name + ".json"))
        cursor = comparison.chronology(log, name, record, pins[engine.CONFIG], cursor, timestamp(record["at"]))
        val = log["results"]
        if name in engine.LIVE:
            if archive:
                same(val, archive["results"][name], "substituted consumer archive")
            engine.validate(cfg, observed, name, val)
            if name == "verify_terminal_states":
                engine.link_readbacks(results["run_journeys"], val["rows"])
        else:
            if name == "run_regression":
                # Reuse G11's verifier on the nested raw run, without overwriting its sealed state.
                replay = copy(ctx)
                regression = {p: read(capture(folder + p)) for p in m.REGRESSION}
                comparison.evidence(replay, proof, dict(record, runs=[], at=log["ended"]), observer,
                                    replay=dict(folder=folder, started=log["started"]))
                ctx.consumer_regression = replay.comparison_results
                for key, j in cfg["jobs"].items():
                    if cfg["oracles"][key]["denial"]:
                        continue
                    same(results["run_journeys"][key]["response"], replay.comparison_candidate["case/" + j["case"]],
                         "consumer and cumulative regression disagree")
            same(val, engine.derive(ctx.root, cfg, name, results, regression), "consumer replay " + name)
        results[name] = val
    reader = results["verify_terminal_states"]["reader"]
    require(reader not in (observer, record["collector"], ctx.plans["G12"]["owner"], *cfg["profiles"]),
            "independent terminal reader")
    for row in record["runs"]:
        case = row["id"]
        raw = read(proof.add(row["evidence"]))[case]
        key = native_step(ctx, case, raw)
        observed = results["verify_terminal_states"]["rows"][key]["response"]
        same(raw["actual"], observed["result"], "consumer native terminal")
        if "emission" in raw:
            same(raw["emission"], observed["emission"], "consumer native emission")
    same(sorted(record["reachable"]), cfg["reachable"], "consumer actual reachability")
    ctx.consumer_results = results
    ctx.consumer_model = m.review(ctx, read(capture(m.MODEL)), capture)
    ctx.consumer_receipt = dict(observer=observer, run_id=run, version=record["version"],
                                inputs=digest(ctx.consumer_inputs), files=pins)
    ctx.consumer_trace = report.trace(ctx)
    ctx.consumer_metrics = report.evaluate(ctx)
    return ctx.consumer_receipt


def final_evidence(ctx, proof, record, runtime):
    receipt = evidence(ctx, proof, record, runtime["pointer"]["observer"])
    same(outside(ctx, "consumer-witness"), receipt, "independent consumer witness")
    return dict(runtime, consumer=digest(receipt), coverage=ctx.consumer_metrics)


def render(ctx):
    docs = report.outputs(ctx)
    fields(docs, report.FILES)
    files = {m.BASE + name: content(item) for name, item in docs.items()}
    with ZipFile(BytesIO(safe_path(ctx.root, comparison.KIT).read_bytes())) as z:
        kit = {p: z.read(p) for p in z.namelist()}
    kit["G11.md"] = kit.pop("README.md")
    kit.update(files)
    for rel in ctx.consumer_receipt["files"]:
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
        require(proof.add(rel).read_bytes() == data, "consumer delivery differs " + rel)
    ctx.consumer_report = files[REPORT].decode()
    ctx.consumer_acceptance = read(proof.add(m.BASE + "consumer-acceptance.json"))


def artifacts(ctx, action):
    ctx.run()
    require("G12" in ctx.route and "G11" in ctx.delivered, "seal G11 collect first")
    ctx.consumer_status = {}
    if action == "scope":
        return {"consumer-scope.template.json": m.template(ctx)}
    if action == "cases":
        s = outside(ctx, POLICIES[0])
        m.profiles(ctx, s, Evidence(ctx.root))
        jobs, flows = m.work(ctx, s)
        ctx.consumer_status.update(jobs=jobs, flows=flows)
        return {"consumer-oracles.template.json": m.draft(jobs)}
    sealed = ctx.report["G12"].get("sealed")
    require(sealed, "seal G12 plan first")
    if action == "prepare":
        return {**scripts(ctx), "consumer-model.template.json": m.model_template(ctx)}
    if action == "check":
        require(sealed in ("interim", "final", "collect"), "seal G12 interim first")
        record = read(safe_path(ctx.root, "G12/final.json"))
        receipt = evidence(ctx, Evidence(ctx.root), record, outside(ctx, "witness-G12-final")["observer"])
        ctx.consumer_status.update(receipt=receipt, coverage=ctx.consumer_metrics)
        return {}
    require(sealed in ("final", "collect"), "seal G12 final first")
    return render(ctx)

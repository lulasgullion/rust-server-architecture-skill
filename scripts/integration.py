"""G10 offline replay and delivery. Only explicitly launched scripts run target code."""
from copy import copy
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from gate_checks import Evidence, digest, fields, read, require, safe_path, timestamp
from gate_contracts import outside, same
import implementation
import integration_model as m
import integration_report as report
import pilot
import pilot_model
from suite_runner import sha
from testing import content

POLICIES = m.POLICIES
plan_evidence = m.plan
REPORT = m.BASE + "integration-report.md"
KIT = "evidence/integration-kit.zip"


def paths():
    yield from (KIT, m.MODEL, m.ADAPTER, m.SNAPSHOT, m.CONFIG)
    yield from (m.BASE + name for name in report.FILES)
    yield from (m.RUNS + k + ".json" for k in m.ACTIONS)
    yield from (m.SCRIPTS + k + ".py" for k in (*m.ACTIONS, "run_all"))


def scripts(ctx):
    plan = content(m.config(ctx))
    runner = Path(__file__).with_name("integration_runner.py").read_text(encoding="utf8")
    files = {m.CONFIG: plan, m.SCRIPTS + "run_all.py": runner.replace("__PLAN_SHA256__", sha(plan)).encode()}
    for action in m.ACTIONS:
        wrapper = ('import run_all\n\nif __name__ == "__main__":\n'
                   f'    raise SystemExit(run_all.main("{action}"))\n')
        files[m.SCRIPTS + action + ".py"] = wrapper.encode()
    return files


def evidence(ctx, proof, record, observer):
    pins = {}
    for rel, data in scripts(ctx).items():
        require(safe_path(ctx.root, rel).read_bytes() == data, "G10 script or configuration drift " + rel)
        pins[rel] = proof.files[rel] = sha(data)
    for rel in (m.ADAPTER, m.SNAPSHOT, m.MODEL):
        proof.add(rel)
        pins[rel] = proof.files[rel]
    for rel, key in ((m.ADAPTER, "adapter_sha256"), (m.SNAPSHOT, "snapshot_sha256")):
        same(pins[rel], ctx.integration_scope[key], key)
    logs, observed = {}, {}
    cursor = timestamp(read(safe_path(ctx.root, "G10/interim.json"))["at"])
    require(record["run_id"] not in ctx.batch_runs, "reused G09 trial")
    same(record["version"], ctx.integration_inputs["version"], "integration version")
    for name in m.ACTIONS:
        rel = m.RUNS + name + ".json"
        raw = read(proof.add(rel))
        pins[rel] = proof.files[rel]
        logs[name] = raw
        fields(raw, "action run_id version plan started ended results".split())
        for key, value in dict(action=name, run_id=record["run_id"], version=record["version"], plan=pins[m.CONFIG]).items():
            same(raw[key], value, "G10 " + name + " " + key)
        start, end = timestamp(raw["started"]), timestamp(raw["ended"])
        require(cursor <= start <= end <= timestamp(record["at"]), "G10 action chronology " + name)
        cursor = end
        if name != "run_regression":
            expected = {k: r for k, r in ctx.integration_cases.items() if r["action"] == name}
            fields(raw["results"], expected)
            observed.update(raw["results"])
    fields(observed, ctx.integration_cases)
    ctx.integration_model = m.validate_model(ctx, read(proof.add(m.MODEL)), observed)
    ctx.integration_logs = logs
    ctx.integration_observed = observed
    ctx.integration_final = record
    view = copy(ctx.batches[-1])
    view.pilot = dict(view.pilot, operations=view.regression_ops)
    regression = logs["run_regression"]["results"]
    fields(regression, ("cases", "suite", "properties"))
    run = dict(regression, version=record["version"], action="test", source=view.pilot_inputs["source"],
               run_id=record["run_id"])
    pilot.execution(view, proof, run, record)
    fields(run["cases"], ctx.test_model["cases"])
    for v in ctx.batches:
        require(v.run["cases"].keys() <= run["cases"].keys(), "unexecuted prior batch")
    ctx.integration_receipt = dict(observer=observer, run_id=record["run_id"], version=record["version"],
                                   inputs=digest(ctx.integration_inputs), files=pins)
    ctx.integration_metrics = report.evaluate(ctx)
    return ctx.integration_receipt


def final_evidence(ctx, proof, record, runtime):
    receipt = evidence(ctx, proof, record, runtime["pointer"]["observer"])
    same(outside(ctx, "integration-witness"), receipt, "independent G10 witness")
    return dict(runtime, integration=digest(receipt), coverage=ctx.integration_metrics)


def render(ctx):
    docs = report.outputs(ctx)
    fields(docs, report.FILES)
    files = {m.BASE + name: content(item) for name, item in docs.items()}
    with ZipFile(BytesIO(safe_path(ctx.root, implementation.KIT).read_bytes())) as z:
        kit = {p: z.read(p) for p in z.namelist()}
    kit["G09.md"] = kit.pop("README.md")
    kit.update(files)
    for rel in ctx.integration_receipt["files"]:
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
        require(proof.add(rel).read_bytes() == data, "integration delivery differs " + rel)
    ctx.integration_report = files[REPORT].decode()
    ctx.integration_acceptance = read(proof.add(m.BASE + "integration-acceptance.json"))


def artifacts(ctx, action):
    ctx.run()
    require("G10" in ctx.route and "G09" in ctx.delivered, "seal G09 collect first")
    ctx.integration_status = {}
    if action == "scope":
        return {"integration-scope.template.json": m.template(ctx)}
    proof = Evidence(ctx.root)
    if action == "cases":
        return {"integration-oracles.template.json": m.probes(m.scope(ctx, proof), ctx.snapshot)}
    sealed = ctx.report["G10"].get("sealed")
    require(sealed, "seal G10 plan first")
    if action == "prepare":
        return {**scripts(ctx), "integration-model.template.json": m.model_template(ctx)}
    if action == "check":
        require(sealed in ("interim", "final", "collect"), "seal G10 interim first")
        record = read(safe_path(ctx.root, "G10/final.json"))
        same(record["version"], ctx.integration_inputs["version"], "G10 candidate")
        observer = outside(ctx, "witness-G10-final")["observer"]
        receipt = evidence(ctx, proof, record, observer)
        ctx.integration_status.update(receipt=receipt, coverage=ctx.integration_metrics)
        return {}
    require(sealed in ("final", "collect"), "seal G10 final first")
    return render(ctx)

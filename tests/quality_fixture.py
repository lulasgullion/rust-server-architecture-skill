"""Small deterministic evidence set for gate mutation tests only."""
from pathlib import Path
import consumer_fixture
from gate_checks import Evidence, digest
import quality
import quality_model as m
import quality_runner as e


def configure(root):
    from test_refactor import Audit, authority, save
    ctx = Audit(root)
    ctx.run()
    s = m.template(ctx)
    for op, row in s["traffic"].items():
        job = next(k for k, j in sorted(ctx.consumer_jobs.items())
                   if j["operation"] == op and j["input"]["binding"]["kind"] == "matrix"
                   and not j["input"]["binding"]["risk"] and j["journey"] == j["case"]
                   and ctx.consumer_oracles[k]["events"][-1]["kind"] == "completed")
        row.update(jobs=[job], basis="single successful fixture matrix call")
    for key in m.LABELS:
        s[key] = "local worker " + key
    for attr, rel in (("driver", e.DRIVER), ("reader", e.READER)):
        data = Path(__file__).with_name("quality_" + attr + ".py").read_bytes()
        (root/rel).write_bytes(data)
        s[attr] = e.sha(data)
    for bounds in [s["ceilings"], *s["per_api"].values()]:
        for k, item in bounds.items():
            item.update(target=100 if k.endswith("_pct") else 100000000)
    s.update(max_p99_delta_ms=100, retained=dict.fromkeys(s["retained"], 0))
    for b, seconds, repeats in zip(s["bands"], [1, 1, 2, 1, 3, 2], [1, 1, 1, 3, 3, 1]):
        b.update(seconds=seconds, repeats=repeats, min_rps=0.25, parallel=1)
    for j in s["scenarios"].values():
        n = 2 if j["kind"] in ("concurrency", "idempotency") else 1
        j.update(input=dict(key="worker case"), basis="worker read only", results=[7]*n,
                 commits=0, deadline_ms=5000, snapshot=ctx.snapshot)
        if j["kind"] == "security":
            j.update(input=dict(identity="tester", owner="worker"), results=["denied"])
        if j["kind"] == "fault":
            j.update(fault="restart worker")
    save(authority(root)/"quality-scope.json", s)


def load(cfg, run, start, side):
    from test_refactor import iso
    windows = []
    for i, b in enumerate(cfg["scope"]["bands"]):
        rows = [dict(id=digest([run, side, i, j]), operation=op, input_sha256=digest(cfg["targets"][op]["input"]),
                     start_us=j*b["seconds"]*1000000//b["repeats"], elapsed_us=10000, status="ok", response=cfg["targets"][op][side])
                for j, op in enumerate(e.schedule(cfg, b))]
        resources = [dict(dict.fromkeys(e.RESOURCES, 1), offset=n) for n in range(b["seconds"]+1)]
        windows.append(dict(name=b["name"], samples=rows, resources=resources))
    return dict(side=side, run_id=run, origin=iso(start), complete=True, stop="completed", windows=windows,
                version=cfg["versions"][side], snapshot=digest(cfg["snapshot"]), environment=cfg["environment"])


def capture(root, record, nested=None, start_time=1306):
    from test_refactor import Audit, authority, save, iso
    ctx = nested or Audit(root)
    if not nested:
        ctx.run()
    cfg = ctx.quality_config
    run = record["run_id"]
    logs = consumer_fixture.capture(root, record, nested=ctx, when=start_time+24)
    folder = root/m.RUNS
    collected = {"regression/"+k: v for k,v in logs.items()}
    for name, obj in (() if nested else logs.items()):
        p = folder/"regression"/name
        p.parent.mkdir(exist_ok=True, parents=True)
        save(p, obj)
    for name, data in (() if nested else quality.scripts(ctx).items()):
        (root/name).write_bytes(data)
    plan = e.sha((root/e.CONFIG).read_bytes())
    jobs = cfg["scope"]["scenarios"]
    snapshot = cfg["snapshot"]
    observed = dict(prepare_environment=dict(ready=True, isolated=True, version=cfg["version"]),
                    verify_environment=cfg["environment"], prepare_snapshot=snapshot,
                    run_baseline=load(cfg, run, start_time, "legacy"), run_load_test=load(cfg, run, start_time+10, "candidate"),
                    cleanup=dict(remaining=[], writes=[], outbound=[], restored=snapshot))
    for name, kind in e.SCENARIOS.items():
        observed[name] = {k: dict(id=digest([run, k]), input_sha256=digest(j["input"]), results=j["results"],
                                  intervals=([[0, 3], [2, 4]] if kind == "concurrency" else
                                             [[i, i+1] for i in range(len(j["results"]))]),
                                  overlap_us=int(kind == "concurrency"), injected=j["fault"], recovery_ms=1)
                          for k, j in jobs.items() if j["kind"] == kind}
    for name in ("verify_recovery", "reconcile_data"):
        rows = {k: dict(id=digest([run, k]), before=snapshot, snapshot=snapshot, commits=0, effects=[], unexpected=[])
                for k in jobs}
        if name == "verify_recovery":
            rows = {k: dict(id=digest([run, k]), restored=True, pending=[], residual=[])
                    for k in e.experiments(cfg, "fault")}
        observed[name] = dict(reader="audit readback", run_id=run, rows=rows)
    prior = {}
    t = start_time
    for name in e.ACTIONS:
        val = observed[name] if name in observed else e.derive(cfg, run, name, prior, logs)
        prior[name] = val
        start = t
        if name in ("run_load_test", "run_baseline"):
            t += 10
        if name == "run_regression":
            t = start_time+25
        if name in e.SCENARIOS:
            t += 0.01
        value = dict(action=name, run_id=run, plan=plan, version=cfg["version"],
             started=iso(start), ended=iso(t), results=val)
        if nested:
            collected[name+".json"] = value
        else:
            save(folder/(name+".json"), value)
    if nested:
        return collected
    save(root/record["detail"], prior["recalculate_metrics"]["detail"])
    model = m.model_template(ctx)
    model["limitations"] = "synthetic worker"
    key = next(iter(cfg["targets"].values()))["job"]
    task = ctx.consumer_jobs[key]["input"]["binding"]["tasks"][0]
    for k, item in model["methods"].items():
        item.update(job=key, anchor=ctx.design["tasks"][task]["file"]+"#L1", finding="worker checked " + k,
                    observation=digest(prior[item["action"]]))
    save(root/m.MODEL, model)
    receipt = quality.evidence(ctx, Evidence(root), record, "independent monitor")
    save(authority(root)/"quality-witness.json", receipt)

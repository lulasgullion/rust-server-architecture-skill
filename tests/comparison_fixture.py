"""Only synthetic G11 evidence for offline workflow tests."""
from pathlib import Path

import comparison as comp
import comparison_runner as engine
import comparison_model as m
import integration_model as im
from gate_checks import digest, read
from suite_runner import sha


def configure(root):
    from test_refactor import Audit, authority, save
    ctx = Audit(root)
    ctx.run()
    s = m.template(ctx)
    s.update(legacy_version="worker-old", authorization="isolated worker", restoration="reload clean copy",
             isolation="separate test workers", limitations="synthetic worker only",
             levels=dict.fromkeys(s["levels"], "paired"))
    s["context"].update(timezone="UTC", clock="fixed", identity="tester", permissions="worker role",
                        flags="local only", faults="isolated trial", window_ms=5000)
    (root / engine.CONTEXT).write_text(
        "import json, sys\nr=json.load(sys.stdin)\nr.pop('action')\nr['context']=" +
        repr(s["context"]) + "\nprint(json.dumps(r))\n", encoding="utf8")
    s.update(context_reader=sha((root / engine.CONTEXT).read_bytes()))
    (root / engine.LEGACY).write_bytes(Path(__file__).with_name("comparison_adapter.py").read_bytes())
    save(root / engine.ARTIFACT, dict(worker="def handle():\n    return 7\n",
                                     tests=(root / "evidence/tests/native_adapter.py").read_text("utf8"),
                                     checks=(root / im.ADAPTER).read_text("utf8")))
    s.update(legacy_adapter=sha((root / engine.LEGACY).read_bytes()),
             legacy_artifact=sha((root / engine.ARTIFACT).read_bytes()))
    save(authority(root)/"comparison-scope.json", s)


def fill_model(ctx):
    model = m.model_template(ctx)
    model.update(limitations="synthetic example only")
    for key, row in model["methods"].items():
        job = m.choices(ctx, row["skill"])[0]
        case = ctx.comparison_jobs[job]["case"]
        task = ctx.test_model["cases"][case]["binding"]["tasks"][0]
        row.update(job=job, case=case, anchor=ctx.design["tasks"][task]["file"]+"#L1",
                   finding="compared worker observations for " + key)
    return model


def capture(root, record):
    from test_refactor import Audit, authority, iso, save
    ctx = Audit(root)
    ctx.run()
    files, cfg = comp.scripts(ctx), m.config(ctx)
    for p, raw in files.items():
        (root / p).write_bytes(raw)
    save(root / m.MODEL, fill_model(ctx))
    pins = {p: sha((root / p).read_bytes()) for p in [*files, engine.CONTEXT, engine.LEGACY, engine.ARTIFACT, m.MODEL]}
    (root / m.RUNS / "candidate").mkdir(parents=True, exist_ok=True)
    common = dict(run_id=record["run_id"], version=record["version"])
    campaign, results = {}, {}
    for name in im.ACTIONS:
        path = m.RUNS + "candidate/" + name + ".json"
        campaign[name] = dict(ctx.integration_logs[name], **common, started=iso(1115), ended=iso(1115))
        save(root / path, campaign[name])
        pins[path] = sha((root / path).read_bytes())
    values = engine.fresh_values(cfg, campaign)
    for i, name in enumerate(engine.ACTIONS):
        rel = m.RUNS + name + ".json"
        if name == "run_legacy":
            value = dict(reader="legacy-worker", run_id=record["run_id"], baseline=cfg["baseline"],
                         version=cfg["legacy_version"], context=cfg["context"],
                         rows={k: dict(input_sha256=digest(j["input"]), level=j["level"], value=values[k])
                               for k, j in cfg["jobs"].items()})
        elif name in engine.LIVE:
            value = engine.environment(cfg, name)
        elif name == "replay_history":
            value = {}
        else:
            value = engine.derive(cfg, record["run_id"], name, results, campaign)
        results[name] = value
        save(root / rel, dict(common, action=name, plan=pins[engine.CONFIG], started=iso(1110+i), ended=iso(1111+i),
                              results=value))
        pins[rel] = sha((root / rel).read_bytes())
    save(authority(root) / "comparison-witness.json", dict(common, observer="independent monitor",
         inputs=digest(ctx.comparison_inputs), files=pins))

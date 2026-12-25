"""Synthetic G12 documents and nested comparison logs for the gate tests."""
from pathlib import Path

import comparison_model as previous
import comparison_runner as paired
import consumer
import consumer_model as m
import consumer_runner as engine
from gate_checks import digest, read
import integration_model as im
from suite_runner import sha


def configure(root):
    from test_refactor import Audit, authority, save
    ctx = Audit(root)
    ctx.run()
    scope = m.template(ctx)
    row = scope["profiles"].pop("client-v1")
    scope["profiles"]["client-v2"] = row
    profile = dict(consumer="worker client", version="v2", role="worker", identity="tester", environment="isolated")
    row.update(profile)
    for site in row["operations"].values():
        site.update(line=2, marker="job = json.load")
    adapter = Path(__file__).with_name("consumer_adapter.py").read_bytes()
    for key, rel in (("driver", engine.DRIVER), ("reader", engine.READER)):
        (root / rel).write_bytes(adapter if key == "driver" else Path(__file__).with_name("consumer_reader.py").read_bytes())
        scope[key] = sha((root / rel).read_bytes())
    (root / "evidence/consumers/client-v2").mkdir()
    for kind in m.KINDS:
        path = root / engine.asset("client-v2", kind)
        if kind == "config":
            save(path, dict(profile=profile, context=scope["environment"]))
        else:
            path.write_bytes((root / "evidence/tests/native_adapter.py").read_bytes())
        row[kind] = sha(path.read_bytes())
    scope.update(authorization="isolated worker only", isolation="disposable local project",
                 limitations="no external dispatch", restoration="read worker snapshot",
                 flows={"repeat-worker": dict(profile="client-v2", cases=["C1", "C3"])})
    jobs, _ = m.work(ctx, scope)
    oracles = m.draft(jobs)
    for key, item in oracles.items():
        j = jobs[key]
        rejected = j["operation"] == "delete.v1" or j["input"]["binding"]["scenario"] == "failure"
        item.update(permission="denied" if rejected else "allowed", window_ms=5000,
                    snapshot=ctx.snapshot, basis="inspect independent worker",
                    events=[dict(kind="rejected" if rejected else "completed", value="worker outcome")])
    save(authority(root)/"consumer-scope.json", scope)
    save(authority(root)/"consumer-oracles.json", oracles)


def model(ctx):
    data = m.model_template(ctx)
    data.update(limitations="offline worker sample")
    for name, row in data["methods"].items():
        k = m.choices(ctx, name)[0]
        job = ctx.consumer_jobs[k]
        task = job["input"]["binding"]["tasks"][0]
        row.update(job=k, consumer_line=2, anchor=ctx.design["tasks"][task]["file"]+"#L1",
                   finding="verified worker operation using " + name)
    return data


def regression(ctx, run, when=1232):
    from test_refactor import iso
    root = ctx.root
    campaign, results, logs = {}, {}, {}
    for name in im.ACTIONS:
        log = read(root / previous.RUNS / "candidate" / (name + ".json"))
        log.update(run_id=run, started=iso(when), ended=iso(when))
        logs["candidate/" + name + ".json"] = campaign[name] = log
    for name in paired.ACTIONS:
        log = read(root / previous.RUNS / (name + ".json"))
        log.update(run_id=run, started=iso(when), ended=iso(when))
        if name == "run_legacy":
            log["results"]["run_id"] = run
        if name == "run_candidate":
            log["results"] = paired.derive(previous.config(ctx), run, name, results, campaign)
        results[name] = log["results"]
        logs[name + ".json"] = log
    return logs


def capture(root, record, nested=None, when=1330):
    from test_refactor import Audit, authority, iso, save
    ctx = nested or Audit(root)
    if not nested:
        ctx.run()
    cfg = m.config(ctx)
    run = record["run_id"]
    pins = dict(cfg["assets"])
    def write(p, obj):
        path = root / p
        path.parent.mkdir(exist_ok=True, parents=True)
        save(path, obj)
        pins[p] = sha(path.read_bytes())
    for p, raw in consumer.scripts(ctx).items():
        if not nested:
            (root / p).write_bytes(raw)
        pins[p] = sha(raw)
    if not nested:
        write(m.MODEL, model(ctx))
    output = {}
    logs = regression(ctx, run, when if nested else 1232)
    for name, data in logs.items():
        if not nested:
            write(m.RUNS + "regression/" + name, data)
        else:
            data.update(started=iso(when), ended=iso(when))
            output["regression/" + name] = data
    rows, reads = {}, {}
    order = [(chain, keys, i, key) for chain, keys in cfg["flows"].items() for i, key in enumerate(keys)]
    for sequence, (chain, keys, i, k) in enumerate(order):
        j = ctx.consumer_jobs[k]
        p = cfg["profiles"][j["profile"]]
        o = ctx.consumer_oracles[k]
        common = dict(correlation=engine.correlation(run, k), request=o["request"], response=j["expected"],
                      events=o["events"], identity=p["identity"], profile=j["profile"], permission=o["permission"],
                      sequence=sequence, flow=engine.correlation(run, chain), ordinal=i,
                      previous=engine.correlation(run, keys[i-1]) if i else None)
        rows[k] = dict(common, elapsed_ms=10, input_sha256=digest(j["input"]), artifact=p["artifact"],
                       config=p["config"], workarounds=[])
        reads[k] = dict(common, before=ctx.snapshot, effects=o["effects"], snapshot=o["snapshot"], state="completed", forbidden_effects=[])
    live = dict(prepare_environment=dict(ready=True, isolated=True, version=cfg["version"]),
                verify_environment=cfg["environment"], prepare_snapshot=cfg["snapshot"], run_journeys=rows,
                run_consumers=dict(profiles=engine.inventory(cfg), reachable=cfg["reachable"], proxies=[]),
                verify_terminal_states=dict(reader="worker observer", run_id=run, rows=reads), inject_faults={},
                cleanup=dict(remaining=[], writes=[], outbound=[], restored=cfg["snapshot"],
                             artifacts=engine.hashes(root, cfg, "artifact"), configurations=engine.hashes(root, cfg, "config")))
    results = {}
    for i, name in enumerate(engine.ACTIONS):
        value = live[name] if name in live else engine.derive(root, cfg, name, results, logs)
        results[name] = value
        entry = dict(action=name, run_id=run, version=cfg["version"], plan=pins[engine.CONFIG],
                     started=iso(1210+i), ended=iso(1211+i), results=value)
        if nested:
            entry.update(started=iso(when), ended=iso(when))
            output[name+".json"] = entry
        else:
            write(m.RUNS + name+".json", entry)
    if nested:
        return output
    save(authority(root) / "consumer-witness.json", dict(run_id=run, version=cfg["version"],
         observer="independent monitor", inputs=digest(ctx.consumer_inputs), files=pins))

"""Synthetic G09 receipts, used only by offline policy tests."""
import pilot_model
import implementation as impl
import implementation_model as m
from gate_checks import Evidence, digest
from suite_runner import sha
from pilot_fixture import fill_model


def configure(root, plan):
    from test_refactor import Audit, authority, save, iso
    ctx = Audit(root)
    ctx.run()
    scopes = m.scope_template(ctx)
    for wave, scope in scopes.items():
        scope["composition"] = {k: plan["composition"][k] for k in scope["composition"]}
        scope["changes"] = {t["file"]: "M" for t in ctx.design["tasks"].values() if t["wave"] == wave}
    save(authority(root)/"implementation-scope.json", scopes)
    impl.setup(ctx)
    source = dict(ctx.pilot_files)
    proof = Evidence(root)
    for i, wave in enumerate(ctx.design["waves"]):
        name = wave["id"]
        base = root / m.prefix(name)
        base.mkdir(exist_ok=True)
        scope = scopes[name]
        for p in scope["changes"]:
            source[p] = source[p].replace(b"return 7", b"return 6 + 1")
        for kind in m.SNAPSHOTS:
            (base / (kind + ".bin")).write_bytes((kind + "G09").encode())
        data = pilot_model.archive(source)
        (base / m.SOURCE).write_bytes(data)
        save(base / "origin.json", dict(kind="snapshot", revision="", blobs={}))
        artifact = source[scope["artifact"]]
        (base / m.ARTIFACT).write_bytes(artifact)
        view = m.view_for(ctx, wave, scope, ctx.batches, proof)
        draft = m.draft(view)
        for p in (m.RUNNER, m.CONFIG):
            (base / p).write_bytes(draft[p])
        model = draft["model.template.json"]
        fill_model(view, model)
        task = view.current[0]
        row = model["tasks"][task]
        for item in model["capabilities"].values():
            item.update(case=row["case"], anchor=row["anchor"])
        for item in model["methods"].values():
            item.update(task=task, case=row["case"], anchor=row["anchor"], finding=name + " " + item["finding"])
        save(base/"model.json", model)
        start = 850 + 20*i
        record = draft["observation.template.json"]
        record.update(observer="checkpoint-reader", run_id="batch-"+name, at=iso(start+10),
                      review="reviewed boundary of " + name, reuse="keep pilot runner")
        for op, steps in record["calls"].items():
            case = next(k for k, b in view.pilot["cases"].items() if b["operation"] == op and b["kind"] == "scenario")
            site = ctx.design["tasks"][view.pilot["cases"][case]["tasks"][0]]["file"]+"#L1"
            record["permissions"][op].update(anchor=site, case=case, verification="worker role permitted")
            for row in record["flows"][op]:
                row.update(anchor=site, case=case)
            for row in steps:
                row.update(anchor=model["modules"][row["module"]]["anchor"],
                           case=model["modules"][row["module"]]["case"])
        save(base/"observation.json", record)
        common = dict(run_id=record["run_id"], version=record["version"], source=sha(data))
        history = draft["history.template.json"]
        results = {k: dict(observed=ctx.test_model["cases"][k]["oracle"]["values"], reason="accepted", cleanup=True)
                   for k in view.pilot["cases"]}
        for t, item in history.items():
            test = item["case"] = model["tasks"][t]["case"]
            for j, trial in enumerate(item["trials"]):
                trial.update(at=iso(start+j), run_id=name+t+trial["stage"], source=digest(j) if j<2 else sha(data),
                             observed=results[test]["observed"] if j else dict(result=None))
        save(base/"history.json", history)
        checks = draft["checks.template.json"]
        checks.update(limitations="isolated worker test only")
        checks["rollback"].update(point="previous release", trigger="incorrect output",
                                  steps=["restore image", "read state"], before=dict(n=0),
                                  changed=dict(n=1), restored=dict(n=0))
        for k, rel in checks["actions"].items():
            save(root / rel, dict(common, action=k, artifact=sha(artifact), command=scope["commands"][k],
                                  exit_code=int(k=="reject-config"), stdout=k+" log", stderr=""))
        for j, (k, rel) in enumerate(checks["readbacks"].items()):
            save(root / rel, dict(phase=k, observer=record["observer"], at=iso(start+4+j), run_id=record["run_id"],
                                  version=record["version"], state=checks["rollback"][k]))
        save(base/"checks.json", checks)
        save(base/"execution.json", dict(common, action="test", cases=results, suite=ctx.test_replay["suite"],
             properties={op: ctx.test_replay["properties"][op] for op in view.regression_ops}))
        view = impl.inspect(ctx, wave, proof, preview=True)
        save(authority(root)/("batch-"+name+".json"), view.receipt)
        for p, raw in impl.report.batch_files(view).items():
            (base/p).write_bytes(raw)
        ctx.batches.append(view)
    plan["composition"] = view.composition
    (root/"evidence/G09-source.bin").write_bytes(data)
    (root/"evidence/G09-artifact.bin").write_bytes(artifact)

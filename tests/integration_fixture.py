"""Synthetic data only. No real observer, database or network required."""
from pathlib import Path
import integration
import integration_model as m
from gate_checks import digest, read
from suite_runner import sha


def configure(root):
    from test_refactor import Audit, authority, save
    ctx = Audit(root)
    ctx.run()
    scope = m.template(ctx)
    scope["dependencies"]["store"].update(kind="database", id="store-1", version="v2", modules=["task"],
                                         config=dict(encoding="utf8"))
    table = dict(dependency="store", columns=dict(value=dict(type="integer", nullable=False, default=0)),
                 constraints=dict(nonnegative="value >= 0"), relations={}, indexes=dict(idx="value"),
                 migration=True, basis="test version compatibility")
    snapshot = dict(values_table={"row-1": dict(owner="worker", sample="legacy", values=dict(value=7))})
    scope.update(settings=dict(encoding="utf8"), authorization="isolated dataset", isolation="local replica",
                 restoration="replay baseline", redaction="synthetic rows", limitations="no live records",
                 tables=dict(values_table=table), after=snapshot)
    for slots in scope["mapping"].values():
        for item in slots.values():
            item.update(basis="verified transient input")
    (root / m.ADAPTER).write_bytes(Path(__file__).with_name("integration_adapter.py").read_bytes())
    save(root / m.SNAPSHOT, snapshot)
    scope.update(adapter_sha256=sha((root / m.ADAPTER).read_bytes()), snapshot_sha256=sha((root / m.SNAPSHOT).read_bytes()))
    save(authority(root) / "integration-scope.json", scope)
    cases = m.probes(scope, snapshot)
    for row in cases.values():
        row.update(criterion="read back " + row["check"])
        if row["expected"] is None:
            row.update(expected=dict(result=7, query=row["check"]))
        if row["check"] in ("route", "module"):
            row.update(expected=dict(id="store-1", version="v2", mode="isolated", calls=1, result=7))
        if row["action"] == "inject_faults":
            ok = row["check"] != "reject"
            row.update(expected=dict(fault=row["check"], accepted=ok, unknown=ok, commits=int(ok)))
        if row["action"] == "verify_recovery":
            row.update(expected=dict(resolved=True, pending=[], commits=int(row["check"] != "reject")))
    save(authority(root) / "integration-oracles.json", cases)


def capture(root, record):
    from test_refactor import Audit, authority, save, iso
    ctx = Audit(root)
    ctx.run()
    files = integration.scripts(ctx)
    for p, data in files.items():
        (root / p).write_bytes(data)
    model = m.model_template(ctx)
    model.update(limitations="synthetic worker only")
    ref = dict(case="C1", anchor="src/task/main.py#L1")
    for key, item in model["checks"].items():
        item.update(**ref, verification="read row " + key)
    mapping = dict(zip("dependency database middleware external data fault property api regression".split(),
                       "instance table settings settings after reject old-new route restored".split()))
    for key, item in model["methods"].items():
        name = mapping[item["skill"].split("-")[0]]
        probe = next(k for k, r in ctx.integration_cases.items() if r["check"] == name)
        item.update(**ref, probe=probe, finding="verified worker " + key)
    save(root / m.MODEL, model)
    pins = {p: sha((root / p).read_bytes()) for p in [*files, m.MODEL, m.SNAPSHOT, m.ADAPTER]}
    (root / m.RUNS).mkdir(exist_ok=True)
    common = dict(run_id=record["run_id"], version=record["version"])
    for i, name in enumerate(m.ACTIONS):
        rel = m.RUNS + name + ".json"
        results = {k: r["expected"] for k, r in ctx.integration_cases.items() if r["action"] == name}
        if name == "run_regression":
            results = {k: ctx.batches[-1].run[k] for k in ("cases", "suite", "properties")}
        save(root / rel, dict(common, action=name, plan=pins[m.CONFIG], started=iso(1010+i), ended=iso(1011+i),
                              results=results))
        pins[rel] = sha((root / rel).read_bytes())
    save(authority(root) / "integration-witness.json", dict(common, observer="independent monitor",
         inputs=digest(ctx.integration_inputs), files=pins))

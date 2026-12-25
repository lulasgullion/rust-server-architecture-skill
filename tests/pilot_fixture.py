"""Synthetic G08 evidence for offline checker tests only."""
import pilot
import pilot_model as m
from gate_checks import digest, read
from suite_runner import sha


def configure(root, plan):
    from test_refactor import Audit, authority, save
    ctx = Audit(root)
    ctx.run()
    scope = m.scope_template(ctx, plan)
    for op, item in scope["operations"].items():
        for k in item:
            item[k] = k + " reviewed for " + op
    for key in scope["commands"]:
        scope["commands"][key] = ["{python}", "src/task/main.py", key]
    scope["artifact"] = "src/task/main.py"
    scope["rejected"]["diagnostic"] = "reject-config log"
    scope["baseline"].update(command="check baseline", result="original result measured", log="evidence/G01-input.txt")
    save(authority(root) / "pilot-scope.json", scope)
    worker = b"""def handle():
    return 7

if __name__ == "__main__":
    from pathlib import Path
    import sys
    action = sys.argv[1]
    state = Path(".state")
    if action == "reject-config":
        sys.exit("reject-config log")
    if action == "start":
        state.write_text("0")
    if action == "check":
        assert state.read_text() == "0"
        state.write_text("1")
    if action == "stop":
        assert state.read_text() == "1"
    if action == "rollback":
        state.write_text("0")
    print(action + " log")
"""
    src = {n: worker for n in scope["files"]}
    data = m.archive(src)
    (root / m.SOURCE).write_bytes(data)
    plan["composition"]["source"] = sha(data)
    plan["composition"]["artifact"] = sha(src[scope["artifact"]])
    (root / "evidence/G08-artifact.bin").write_bytes(src[scope["artifact"]])


def fill_model(ctx, model):
    cases = ctx.pilot["cases"]
    def choose(test):
        return next(k for k, v in cases.items() if test(v))
    def describe(row, key, case, task=None):
        t = task or cases[case]["tasks"][0]
        row.update(implementation="worker implements " + key, acceptance="verified output for " + key,
                   anchor=ctx.design["tasks"][t]["file"]+"#L1", case=case)
    for task, row in model["tasks"].items():
        name = choose(lambda b: b["kind"] == "task" and task in b["tasks"])
        describe(row, task, name, task)
        module = ctx.design["tasks"][task]["module"]
        target = ctx.design["tasks"][task]["file"]
        describe(model["files"][target], target, name, task)
        model["files"][target]["symbol"] = "handle"
        r = model["modules"][module]
        describe(r, module, name, task)
        r.update(reuse="reuse worker module", limits="only isolated workers")
    for op, block in model["operations"].items():
        describe(block["detail"], op, choose(lambda b: b["operation"] == op))
        for part, attr in (("fields", "slot"), ("scenarios", "scenario")):
            for k, item in block[part].items():
                describe(item, k, choose(lambda b: b["operation"] == op and b[attr] == k))
    name = next(iter(cases))
    task = cases[name]["tasks"][0]
    anchor = ctx.design["tasks"][task]["file"]+"#L1"
    for key, item in model["methods"].items():
        item.update(task=task, case=name, anchor=anchor, finding="verified worker " + key)
    for key, item in model["capabilities"].items():
        item.update(applicable=True, basis="worker review " + key, verification="worker check " + key,
                    case=name, anchor=anchor)


def capture(root, record):
    from test_refactor import Audit, authority, save, iso
    ctx = Audit(root)
    ctx.run()
    draft = pilot.artifacts(Audit(root), "prepare")
    for name in (m.LAUNCH, m.RUNNER):
        (root / name).write_bytes(draft[name])
    model = draft["pilot.template.json"]
    fill_model(ctx, model)
    save(root / m.MODEL, model)
    common = dict(version=record["version"], run_id=record["run_id"], source=ctx.pilot_inputs["source"])
    history = draft["pilot-history.template.json"]
    results = {k: dict(observed=ctx.test_model["cases"][k]["oracle"]["values"], reason="accepted", cleanup=True)
               for k in ctx.pilot["cases"]}
    for task, item in history.items():
        name = item["case"] = model["tasks"][task]["case"]
        for i, step in enumerate(item["trials"]):
            step.update(at=iso(790+i), run_id=task+step["stage"],
                        source=digest(i) if i<2 else common["source"],
                        observed=results[name]["observed"] if i else dict(result=None))
    save(root / m.HISTORY, history)
    checks = draft["pilot-checks.template.json"]
    checks.update(limitations="isolated workers only")
    checks["rollback"].update(point="worker previous revision", trigger="incorrect output",
                               steps=["restore image","read state"], before=dict(n=0), changed=dict(n=1),
                               restored=dict(n=0))
    for key, rel in checks["actions"].items():
        save(root / rel, dict(common, action=key, artifact=ctx.plans["G08"]["composition"]["artifact"], command=ctx.pilot_scope["commands"][key],
                              exit_code=int(key=="reject-config"), stdout=key+" log", stderr=""))
    save(root / m.CHECKS, checks)
    save(root / m.RUN, dict(common, action="test", cases=results, suite=ctx.test_replay["suite"],
                            properties={k: ctx.test_replay["properties"][k] for k in ctx.pilot["operations"]}))
    observer = read(authority(root)/"witness-G08-final.json")["observer"]
    for i, (k, rel) in enumerate(checks["readbacks"].items()):
        save(root/rel, dict(phase=k, observer=observer, at=iso(830+i), run_id=record["run_id"],
                           version=record["version"], state=checks["rollback"][k]))
    save(authority(root)/"pilot-witness.json", dict(observer=observer, version=record["version"],
        run_id=record["run_id"], files={k: sha((root / k).read_bytes()) for k in
            [m.MODEL, m.HISTORY, m.CHECKS, m.RUN, *checks["actions"].values(), *checks["readbacks"].values()]}))

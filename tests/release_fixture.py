"""Simulated G14 evidence for offline mutation tests only."""
from gate_checks import Evidence, digest
import quality_fixture
import release
import release_model as m
import release_runner as e


def configure(root):
    from test_refactor import Audit, authority, save
    ctx = Audit(root)
    ctx.run()
    s = m.template(ctx)
    for k in m.LABELS:
        s[k] = "isolated worker "+k
    s.update(instances={"worker": "local worker"}, budget={k: 10 for k in e_resources(ctx)},
             tasks={"task": dict(before=0, after=1)}, messages={"stream": dict(before=1, after=2)})
    for k, rel in (("driver", e.DRIVER), ("reader", e.READER)):
        data = f"raise SystemExit('unit fixture {k}')\n".encode()
        s[k] = e.sha(data)
        (root/rel).write_bytes(data)
    for steps in (s["cutover"], s["rollback"]):
        for row in steps:
            row.update(seconds=5, operator="operator worker", expected=dict(verified=row["id"]),
                       command="execute "+row["id"], precondition="worker ready", failure="stop the worker")
    for k, row in s["faults"].items():
        row.update(action="inject "+k, expected="isolated "+k)
    for row in s["inflight"].values():
        row.update(owner="candidate")
    for k, row in s["migrations"].items():
        row.update(action="read "+k, reversible=True)
    s["exclusions"] = {k: dict(reviewer="external reader", basis="no applicable "+k) for k in m.OPTIONAL if not s[k]}
    save(authority(root)/"release-scope.json", s)


def e_resources(ctx):
    return ctx.quality_scope["ceilings"].keys() - set(m.previous.SERVICE)


def capture(root, record, received=None):
    from test_refactor import Audit, authority, save, iso
    ctx = received or Audit(root)
    if not received:
        ctx.run()
    cfg = ctx.release_config
    s, run = cfg["scope"], record["run_id"]
    folder = root/("evidence/receiver" if received else m.RUNS)
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in release.scripts(ctx).items():
        (root/name).write_bytes(data)
    plan = e.sha((root/e.CONFIG).read_bytes())
    def times(phase, base):
        return [dict(id=digest([run, phase, step["id"]]), started=iso(base+i/4), ended=iso(base+(i+1)/4),
                     observations=step["expected"], **{k:step[k] for k in ("command", "operator", "writer", "percent")})
                for i,step in enumerate(s[phase])]
    def owners(group):
        return {k: dict(owner="legacy", cursor=j["after"]) for k,j in s[group].items()}
    book = {k: dict(key=digest([run,k]), operation=j["operation"], owner=j["owner"], attempts=2, commits=1,
                    effects=j["effects"], accepted=iso(1433), committed=iso(1434)) for k,j in s["inflight"].items()}
    observed = dict(prepare_environment=dict(isolated=True, version=cfg["version"], outbound=[]),
        verify_environment=cfg["environment"], verify_dependencies=cfg["dependencies"],
        verify_configuration={k:cfg["manifest"][k] for k in ("configuration","flags","instances")},
        deploy_candidate=dict(worker=dict(target="local worker", started=True, artifact=cfg["manifest"]["artifact"])),
        verify_health=dict(worker=dict(live=True, ready=True)),
        verify_security=dict(worker=dict(authorized=True, denied=True, changes=[])),
        verify_resources=dict(worker=s["budget"]),
        verify_observability=dict(worker=dict(log=digest([run,"worker"]), before=0, after=1,
                                              alert=iso(1406), resolved=iso(1407))),
        verify_coexistence={k:e.probes(cfg,k) for k in ("legacy","candidate")},
        prepare_snapshot=dict(at=iso(1433), rows=ctx.snapshot), rehearse_cutover=times("cutover",1433),
        rehearse_rollback=times("rollback",1435),
        verify_traffic={x["id"]:{op:dict(candidate=x["percent"],legacy=100-x["percent"]) for op in ctx.enabled}
                        for x in s["cutover"]},
        verify_database_cutover=dict(before=ctx.snapshot, after=s["migrated"], migrations=s["migrations"],
                                      writer="candidate"),
        reconcile_inflight=book,
        inject_cutover_faults=dict(triggered=iso(1435), trigger=s["trigger"], faults={
            k:dict(id=digest([run,k]), at=iso(1434+i/10), observed=s["faults"][k]["expected"], writer="candidate",
                   commits=1, pending=[]) for i,k in enumerate(e.FAULTS)}),
        verify_restoration=dict(checkpoint=iso(1434), checkpoint_sha256=digest(book), healthy=iso(1437), writer="legacy", alternatives={},
                                responses=e.probes(cfg,"legacy"), tasks=owners("tasks"), messages=owners("messages")),
        reconcile_data=dict(committed={k:{a:v[a] for a in ("key","owner","commits","effects")} for k,v in book.items()},
                            rows=s["restored"], unexpected=[]),
        cleanup=dict(remaining=[], writes=[], outbound=[], restored=ctx.snapshot),
        build_candidate=[dict(run_id=digest([run,i]), version=cfg["version"], source=cfg["manifest"]["source"],
                              action="build", command=cfg["build"], exit_code=0, stdout="", stderr="",
                              artifact=cfg["manifest"]["artifact"]) for i in range(2)])
    for group in ("message","task"):
        observed["verify_"+group+"_handover"] = {k:dict(**v, owners=["legacy","none","candidate"], executions=1)
                                                  for k,v in s[group+"s"].items()}
    prior, logs, t = {}, {}, 1406
    for name in e.ACTIONS:
        start = t
        if name in e.REPLAYS:
            phase = e.REPLAYS[name]
            logs = quality_fixture.capture(root, dict(record, run_id=run+"-"+phase), nested=ctx, start_time=t)
            for path,row in logs.items():
                (folder/phase/path).parent.mkdir(parents=True, exist_ok=True)
                save(folder/phase/path,row)
            t += 26
        t = dict(verify_observability=1407,rehearse_cutover=1434,inject_cutover_faults=1435,
                 rehearse_rollback=1436,verify_restoration=1437).get(name,t)
        value = observed[name] if name in observed else e.derive(cfg,run,name,prior,logs)
        if name in e.READS:
            value = dict(run_id=run,reader="isolated ledger reader",data=value)
        if name == "reconcile_inflight":
            value.update(checkpoint=iso(1434), checkpoint_sha256=digest(book))
        prior[name] = value
        save(folder/(name+".json"), dict(action=name, run_id=run, version=cfg["version"], plan=plan,
                                         started=iso(start), ended=iso(t), results=value))
    if received:
        save(folder/"receipt.data",dict(receiver="third-party", kit="", run_id=run, version=cfg["version"],
             started=iso(1405), ended=iso(1470), build=dict(observed["build_candidate"][0],run_id=run+"-build")))
        return
    model = m.model_template(ctx)
    model["limitations"] = "local synthetic evidence"
    job = next(iter(cfg["targets"].values()))["job"]
    task = ctx.consumer_jobs[job]["input"]["binding"]["tasks"][0]
    for k, row in model["methods"].items():
        row.update(job=job, anchor=ctx.design["tasks"][task]["file"]+"#L1", finding="worker observed "+k,
                   observation=digest(prior[row["action"]]))
    save(root/m.MODEL,model)
    receipt = release.evidence(ctx, Evidence(root), record, "independent monitor")
    save(authority(root)/"release-witness.json",receipt)
    from unittest.mock import patch
    with patch("test_refactor.iso", lambda seconds: iso(seconds+200)):
        capture(root, dict(record, run_id="receiver-run"), ctx)

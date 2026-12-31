"""Independent incremental builds. Never reconstruct an earlier batch from today's worktree."""
from collections import Counter
from pathlib import Path
import re
from types import SimpleNamespace
import tempfile

import delivery_build as rust
import delivery_runtime as live
import engineering
import requirements as rq
from gate_checks import digest, fields, read, require, safe_path


def schedule(data,plan):
    items = plan["interfaces"]
    groups = {}
    for key,item in items.items():
        n = data["functional-requirements"][key]["batch"]
        groups.setdefault(n,[]).append(key)
        if "red" in item:
            fields(item["red"],["status","code"])
            require(item["red"]["status"] in (400,401,403,404,405,409,422,501) and
                    item["red"]["code"]!="OK","D05 invalid red oracle")
    shared = set(plan["shared_files"])
    budget = plan.get("batches",{"1":sorted(shared)} if len(groups)==1 else {})
    fields(budget,[str(n) for n in groups])
    rows = {}
    used = set()
    for n in sorted(groups):
        features = sorted(groups[n])
        key = str(n)
        paths = budget[key]
        require(isinstance(paths,list) and len(paths)==len(set(paths)) and set(paths)<=shared,"D01 batch files "+key)
        used.update(paths)
        files = set(paths).union(*(items[k]["anchors"] for k in features))
        rows[key] = dict(features=features,files=sorted(files),shared=sorted(paths),
                         tasks={k:dict(acceptance=data["functional-requirements"][k]["acceptance"],
                                       recovery=data["functional-requirements"][k]["recovery"],
                                       tests=items[k]["tests"],anchors=items[k]["anchors"]) for k in features})
    require(used==shared,"D01 shared files must belong to batches")
    return rows


def red_suite(suite,group,plan):
    probes = dict(live.HEALTH)
    for key in group["features"]:
        oracle = plan["interfaces"][key].get("red",dict(status=404,code="NOT_FOUND"))
        for cid,row in suite.items():
            if row.get("feature")==key and row["status"]<300:
                oracle = dict(oracle,code=None) if row["method"]=="HEAD" else oracle
                probes[cid+"-red"] = live.probe(row["method"],row["path"],body=row["body"],
                    headers=row.get("headers",{}),empty=row["method"]=="HEAD",**oracle)
    return probes


def validate_delta(ctx,state,group,files,tests=None):
    paths = {k for k in set(files)|set(state.files) if files.get(k)!=state.files.get(k)}
    require(paths==set(group["files"]),"I08 batch delta "+str(sorted(paths^set(group["files"]))))
    changed = set(group["features"])
    for fid in changed:
        for path,token in ctx.plan["interfaces"][fid]["anchors"].items():
            require(token.encode() not in state.files.get(path,b""),"I06 pre-existing task anchor "+fid+" "+path)
    active = changed|state.active
    scope = dict(interfaces={k:ctx.plan["interfaces"][k] for k in sorted(active)},
                 shared_files=sorted(state.shared|set(group["shared"])))
    result = rust.implementation(ctx.data,scope,ctx.original,files,tests)
    if tests is not None:
        require(state.tests<=set(tests),"I07 previous native tests disappeared")
        require(not state.tests.intersection(t for k in changed for t in scope["interfaces"][k]["tests"]),
                "I07 previous test reused for a new task")
    return result


def capture(ctx,state,group,red,suite):
    files = rust.export(ctx.project)
    validate_delta(ctx,state,group,files)
    before = live.execute(state.exe,red)
    live.lifecycle(before,state.exe,red)
    build,exe = rust.build(files,ctx.app)
    validate_delta(ctx,state,group,files,rust.verify(build,exe,files,ctx.app))
    observer = safe_path(ctx.project,"acceptance/observer.py") if any(v.get("observe") for v in suite.values()) else None
    run = live.execute(exe,suite,observer)
    require(rust.export(ctx.project)==files,"I01 source changed while running")
    return dict(build=build,red=before,runtime=run),files,exe


def replay(ctx,state,key,group,red,suite,raw,files,exe):
    fields(raw,["build","red","runtime"])
    tests = rust.verify(raw["build"],exe,files,ctx.app)
    baseline = safe_path(ctx.root,"engineering/logs/a-verify.stdout").read_text("utf8")
    original = Counter(re.findall(r"^test (\S+) \.\.\. ok\r?$",baseline,re.M))
    require(original and not (original-Counter(tests)),"I04 missing original native tests")
    if state.raw:
        previous = state.raw["build"]["logs"]["verify"]["stdout"]
        inventory = Counter(re.findall(r"^test (\S+) \.\.\. ok\r?$",previous,re.M))
        require(not (inventory-Counter(tests)),"I07 lost prior native tests")
    changes = validate_delta(ctx,state,group,files,tests)
    prior,_ = live.lifecycle(raw["red"],state.exe,red)
    after,_ = live.lifecycle(raw["runtime"],exe,suite)
    observed = [r["id"] for k in ("red","runtime") for r in (raw[k],raw[k]["restart"])]
    require(len(set(observed))==4 and state.ids.isdisjoint(observed) and state.cases<=set(after),
            "I10 missing prior regression or replayed run")
    require(all(after[k[:-4]]["status"]<300<=v["status"] for k,v in prior.items() if k.endswith("-red")),
            "I09 no transition to successful behavior")
    state.ids.update(observed)
    from acceptance_core import cumulative
    regression = cumulative(state.cases,after,suite,"I10")
    report = dict(regression=regression,batch=key,parent=state.parent,plan=group,prior=sorted(state.cases),cases=sorted(after),
                  run_ids=observed,changes=changes,red=prior,green=after,source=rust.hashes(files),
                  restore=dict(source=digest(rust.hashes(state.files)),binary=rq.sha(state.exe)),
                  before=rq.sha(state.exe),after=rq.sha(exe))
    from delivery_methods import jobs
    report["methods"] = jobs("5",dict(changes=changes,before=prior,observations=after,
        regression=regression,batches={key:group}),ctx,raw,suite)
    return {"source.zip":rust.archive(files),"application.bin":exe,"raw.json":rq.dump(raw),
            "verification.json":rq.dump(report)},report


def walk(ctx,action="check",signing=None,upto=None):
    groups = schedule(ctx.data,ctx.plan)
    state = SimpleNamespace(files=ctx.original,exe=ctx.initial,active=set(),shared=set(),parent=ctx.parent,
                            cases=set(live.HEALTH),tests=set(),ids=set(ctx.ids),rows={},pending=None,raw=None,before={})
    folder = ctx.root/"batches"
    history = ctx.root/"batch-history"
    for path,suffix in ((folder,""),(history,".json")):
        require(path.resolve()==path,"I01 linked batch record")
        if path.exists():
            names = {p.name for p in path.iterdir()}
            require(names=={k+suffix for k in list(groups)[:len(names)]},"I10 batch gap or unexpected history")
    for key,group in groups.items():
        if upto is not None and int(key)>upto:
            break
        from delivery_revision import bind
        state.parent = bind(ctx.root,"5-B"+key,state.parent)
        dest = folder/key
        saved = history/(key+".json")
        require(dest.resolve()==dest and saved.resolve()==saved,"I01 linked batch")
        done = saved.is_file()
        require(not done or dest.is_dir(),"I10 missing batch "+key)
        suite = {k:v for k,v in ctx.suite.items() if v.get("feature","F1") in state.active|set(group["features"])|{"F1"}}
        red = red_suite(suite,group,ctx.plan)
        created = not dest.exists()
        if created:
            require(not signing,"I10 no pending batch candidate")
            require(action!="check","I10 incomplete batches "+key)
            if action!="run" or rust.export(ctx.project)==state.files:
                state.pending = dict(action="implement",batch=key,work=group,prior=sorted(state.cases))
                return state
            raw,files,exe = capture(ctx,state,group,red,suite)
        else:
            raw = read(safe_path(dest,"raw.json"))
            files = rust.unpack(safe_path(dest,"source.zip").read_bytes())
            exe = safe_path(dest,"application.bin").read_bytes()
        packet,report = replay(ctx,state,key,group,red,suite,raw,files,exe)
        statement = rq.statement(ctx.mandate,packet)["baseline_sha256"]
        row = dict(batch=key,parent=state.parent,statement=statement,manifest=rust.hashes(packet))
        if created:
            folder.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=ctx.root,prefix="batch") as tmp:
                rust.native.materialize(Path(tmp),packet)
                Path(tmp).rename(dest)
        engineering.compare(dest,packet)
        if not done:
            if signing:
                require(str(signing.batch)==key,"I10 wrong batch signature")
                rq.authorize(ctx.root,ctx.mandate,packet,ctx.policy,ctx.pin,signing,stage="5-B"+key)
                state.pending = dict(signed=signing.role,batch=key)
                return state
            missing = any(not (ctx.root/f"stage-5-B{key}-{role}.signature.json").is_file()
                          for role in ("collector","reviewer"))
            if action=="status" or ctx.mandate["mode"]=="enterprise" and (created or missing):
                state.pending = dict(action="sign" if ctx.mandate["mode"]=="enterprise" else "run",
                                     batch=key,statement=statement,report=str(dest/"verification.json"))
                return state
            require(action=="run","I10 missing independent receipt "+key)
            require(rust.export(ctx.project)==files,"I08 unsigned candidate changed")
        rq.authorize(ctx.root,ctx.mandate,packet,ctx.policy,ctx.pin,stage="5-B"+key)
        if done:
            require(read(safe_path(history,key+".json"))==row,"I10 altered batch receipt "+key)
        else:
            history.mkdir(exist_ok=True)
            rq.write(saved,row)
        state.before.update({k:v for k,v in report["red"].items() if k.endswith("-red")})
        state.rows[key] = dict(receipt=row,run_ids=report["run_ids"],restore=report["restore"],
                               cases=report["cases"],prior=report["prior"],features=group["features"],
                               files=group["files"],binary=report["after"])
        state.files,state.exe,state.raw,state.parent = files,exe,raw,digest(row)
        state.cases,state.tests = set(suite),set(report["changes"]["tests"])
        state.active.update(group["features"])
        state.shared.update(group["shared"])
    require(not signing,"I10 no pending batch")
    return state

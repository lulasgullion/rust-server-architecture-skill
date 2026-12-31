"""Preserve the accepted prefix, bind changed work to a new receipt chain."""
from pathlib import Path
import re
import shutil
import tempfile

from gate_checks import digest,fields,read,require,safe_path,string
import requirements as rq


def bind(root,stage,parent):
    path = root/("revision-"+stage+".json")
    if not path.exists():
        return parent
    row = read(safe_path(root,path.name))
    fields(row,["from_step","reason","prior","affected","previous","evidence"])
    require(row["from_step"]==stage and string(row["reason"]) and row["prior"]==parent and row["affected"],
            "N18 invalid revision boundary")
    return digest(row)


def fork(ctx,a,pending):
    import delivery_batches
    stage = a.stage
    require(stage in ctx.order and (pending is None or int(stage)<=int(pending)),"N18 unverified prefix")
    target = a.output.resolve()
    rq.separate(ctx.root,target)
    rq.separate(ctx.project,target)
    require(not target.exists() and string(a.reason),"N18 provide new record directory and cause")
    require(not a.batch or stage=="5","I10 batch revisions only at stage five")
    preceding = ctx.order[:ctx.order.index(stage)]
    step = stage
    parent = digest(ctx.proof[preceding[-1]]) if preceding else digest(read(ctx.root/"initialization.json"))
    keep = 0
    groups = ctx.past.get("4",{}).get("schedule",{})
    if stage=="5":
        require(str(a.batch) in groups,"I10 select the earliest affected batch")
        keep = a.batch-1
        step += "-B"+str(a.batch)
        ctx.parent,ctx.ids = parent,set()
        state = delivery_batches.walk(ctx,upto=keep)
        parent = state.parent
    elif "5" in preceding:
        keep = len(groups)
    changed = sorted({f for k,g in groups.items() if stage!="5" or int(k)>keep for f in g["features"]})
    affected = dict(stages=list(ctx.order[len(preceding):]),features=changed,
                    cases=sorted(k for k,v in ctx.suite.items() if not changed or v.get("feature") in changed))
    root = ctx.root
    selected = ["mandate.json","brief.txt","analysis.json","baseline","engineering","initialization.json"]
    if stage>="4" and (root/"delivery-plan.json").is_file():
        selected.append("delivery-plan.json")
    if (root/"engineering-events").exists():
        selected.append("engineering-events")
    for s in preceding:
        selected.extend(["stage-"+s,"history/"+s+".json"])
        if (root/("delivery-events-"+s)).exists():
            selected.append("delivery-events-"+s)
        if (root/("failures-"+s)).exists():
            selected.append("failures-"+s)
    prefixes = ["","engineering-"]+["stage-"+s+"-" for s in preceding]
    for n in range(1,keep+1):
        selected.extend(["batches/"+str(n),"batch-history/"+str(n)+".json"])
        prefixes.append("stage-5-B"+str(n)+"-")
    if ctx.mandate["mode"]=="enterprise":
        selected.extend(prefix+role+".signature.json" for prefix in prefixes for role in ("collector","reviewer"))
    for path in root.glob("revision-*.json"):
        match = re.fullmatch(r"revision-([3-7])(?:-B(\d+))?\.json",path.name)
        require(match,"N18 unexpected revision")
        if match[1] in preceding or match[1]=="5" and int(match[2] or 0)<=keep:
            selected.append(path.name)
    # Preserve failure history in the original record. Pin the state being superseded.
    prior_files = {}
    for path in root.rglob("*"):
        require(path.resolve()==path and not path.is_symlink(),"N18 linked revision content")
        if path.is_file():
            prior_files[path.relative_to(root).as_posix()] = rq.sha(path.read_bytes())
    row = dict(from_step=step,reason=a.reason,prior=parent,previous=str(root),affected=affected,
               evidence=digest(prior_files))
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix="rev") as tmp:
        for name in selected:
            src,dst = root/name,Path(tmp)/name
            dst.parent.mkdir(parents=True,exist_ok=True)
            if src.is_dir():
                shutil.copytree(src,dst)
            else:
                shutil.copy2(src,dst)
        rq.write(Path(tmp)/("revision-"+step+".json"),row)
        Path(tmp).rename(target)
    return dict(directory=str(target),retained=list(preceding),batches=keep,revision=row)

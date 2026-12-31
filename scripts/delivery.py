"""Orchestrate the startup, contract, implementation, integration and handoff gates."""
import argparse
import json
import re
from pathlib import Path
import sys
import tempfile

if __name__=="__main__" or __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parent))

import delivery_contract as contracts
import delivery_batches as batches
import delivery_handoff as handoff
import delivery_model as model
import delivery_revision as revision
import delivery_report as report
import engineering
import requirements as rq
from gate_checks import digest, read, require, safe_path


def events(root,mandate,s,action=None,reason=""):
    journal = "delivery-events-"+s
    incidents = root/("failures-"+s)
    require(incidents.resolve()==incidents,"E22 linked failure evidence")
    expected = {}
    for path in sorted((root/journal).glob("*.json")):
        row = read(safe_path(root/journal,path.name))
        if row["action"]=="failure" and row["reason"].startswith("evidence "):
            expected[path.name] = row["reason"].split(" ",2)[1]
    if incidents.exists():
        require({p.name for p in incidents.iterdir()}==set(expected),"E22 unexpected failure evidence")
    for name,sha in expected.items():
        require(rq.sha(safe_path(incidents,name).read_bytes())==sha,"E22 altered failure evidence "+name)
    return engineering.events(root,mandate,action,reason,folder_name=journal)


def failed(ctx,s,error,raw=None):
    records = events(ctx.root,ctx.mandate,s)
    folder = ctx.root/("failures-"+s)
    folder.mkdir(exist_ok=True)
    path = folder/f"{len(records)+1:06}.json"
    reason = str(error)
    match = re.search(r"\b[NESDIVH][0-9]{2}\b",reason)
    partial = dict(stage=s,gate=match[0] if match else None,parent=ctx.parent,error=reason[:1500],
                   error_type=type(error).__name__,accepted_batches=sorted(
                       p.stem for p in (ctx.root/"batch-history").glob("*.json")),
                   inputs=digest(ctx.data),raw=raw)
    body = rq.dump(partial)
    rq.write(path,body)
    engineering.events(ctx.root,ctx.mandate,"failure","evidence "+rq.sha(body)+" "+reason[:400],
                       folder_name="delivery-events-"+s)


def phase_dir(root,s):
    path = root/("stage-"+s)
    require(path.resolve()==path,"linked stage folder")
    return path


def start(root,m,b,policy,pin,*,archived=False):
    receipt = read(safe_path(root,"initialization.json"))
    source = root/"engineering/candidate" if archived else Path(m["destination"])
    rq.verify_files(source/rq.DOCS,b)
    evolving = m["scope"]=="service" and ((root/"history/4.json").is_file() or
        any((root/("revision-"+s+".json")).is_file() for s in "34"))
    result = engineering.verify(root,m,b,policy,pin,evolving=evolving,archived=archived)
    require(result["installed"],"E25 installation missing")
    ctx = model.context(root,m,b)
    ctx.archived = archived
    ctx.parent = digest(receipt)
    ctx.proof = {}
    ctx.stage2 = result
    ctx.policy,ctx.pin = policy,pin
    return ctx


def receipt(ctx,s,files):
    statement = rq.statement(ctx.mandate,files)["baseline_sha256"]
    return dict(stage=s,parent=ctx.parent,statement=statement,manifest={k:rq.sha(v) for k,v in files.items()})


def build(ctx,s):
    root = ctx.root
    dest = phase_dir(root,s)
    require(not dest.exists(),"stage already built")
    journal = events(root,ctx.mandate,s)
    raw = None
    try:
        raw,extra = model.capture(ctx,s)
        results = model.apply(ctx,s,raw,extra)
        files = report.packet(ctx,s,raw,results,ctx.parent,extra,journal)
        if s=="7":
            handoff.verify(ctx,files)
        with tempfile.TemporaryDirectory(prefix="p",dir=root) as tmp:
            staged = Path(tmp)
            for path,body in files.items():
                rq.write(staged/path,body)
            engineering.compare(staged,files)
            staged.rename(dest)
    except rq.ERRORS as exc:
        failed(ctx,s,exc,raw)
        raise
    return receipt(ctx,s,files)


def check(ctx,s,signing=None,preview=False):
    folder = phase_dir(ctx.root,s)
    raw = read(safe_path(folder,"raw.json"))
    journal = events(ctx.root,ctx.mandate,s)
    extra = {}
    if s in "57":
        extra = {k:safe_path(folder,k).read_bytes() for k in ("application.bin","source.zip")}
    if s=="4":
        require(raw["plan"]==read(safe_path(ctx.root,"delivery-plan.json")),"D01 design changed")
    results = model.apply(ctx,s,raw,extra)
    files = report.packet(ctx,s,raw,results,ctx.parent,extra,journal)
    if s=="7":
        handoff.verify(ctx,files,folder)
    for name,expected in files.items():
        actual = safe_path(folder,name).read_bytes()
        if actual==expected:
            continue
        gate = {"report.md":"E05","by_case.json":"N18","obligations.json":"N18","openapi.json":"D07",
                "archive-proof.json":"H03","project.zip":"H08"}.get(name,"stage "+s)
        if name=="verification.json":
            claimed = json.loads(actual).get("checks",{})
            gate = next((k for k,v in json.loads(expected)["checks"].items() if claimed.get(k)!=v),gate)
        raise ValueError(gate+" changed evidence "+name)
    engineering.compare(folder,files)
    if not preview:
        rq.authorize(ctx.root,ctx.mandate,files,ctx.policy,ctx.pin,signing,stage=s)
    return receipt(ctx,s,files)


def accepted(ctx):
    folder = ctx.root/"history"
    require(folder.resolve()==folder,"N18 linked history")
    saved = {x.name for x in folder.iterdir()} if folder.exists() else set()
    require(saved<={s+".json" for s in ctx.order},"N18 unexpected phase")
    pending = None
    for s in ctx.order:
        if pending is None and s!="5" and (ctx.root/("revision-"+s+".json")).exists():
            ctx.parent = revision.bind(ctx.root,s,ctx.parent)
        if s+".json" not in saved:
            if pending is None:
                pending = s
            elif phase_dir(ctx.root,s).exists():
                raise ValueError("N18 out-of-order candidate")
            continue
        require(pending is None,"N18 missing predecessor")
        row = check(ctx,s)
        require(read(safe_path(folder,s+".json"))==row,"N18 changed stage receipt "+s)
        ctx.parent = digest(row)
        ctx.proof[s] = row
    return pending


def accept(ctx,s,proof=None):
    # Reread raw inputs and signatures before the append-only receipt.
    row = check(ctx,s)
    if proof is not None:
        require(proof.resolve()==phase_dir(ctx.root,s)/"obligations.json","N18 use the verified stage packet")
    folder = ctx.root/"history"
    folder.mkdir(exist_ok=True)
    rq.write(folder/(s+".json"),row)
    return row


from seven_worker import within_command


@within_command
def execute(a):
    if a.action=="assist":
        return {s:model.assist(s) for s in (a.stage or "34567")}
    root = a.directory.resolve(strict=True)
    m,b = rq.check(root,a.mode,a.policy,a.config_pin)
    require(not (a.stage and a.through),"choose --through or --stage")
    limit = (a.stage or a.through or "7") if a.action=="check" else a.through
    while True:
        ctx = start(root,m,b,a.policy,a.config_pin,archived=a.action in ("revise","restore"))
        s = accepted(ctx)
        if a.action=="revise":
            return revision.fork(ctx,a,s)
        require(limit is None or limit in ctx.order,"stage outside scope")
        result = dict(mode=m["mode"],scope=m["scope"],accepted=list(ctx.proof),next_stage=s,
                      complete=s is None,release_authorized=False)
        if not s:
            result["archive"] = str(phase_dir(root,"7")/"project.zip")
        if a.action=="restore":
            require(a.batch is not None and a.batch>=0 and (a.batch==0 or "4" in ctx.proof),"I10 invalid checkpoint")
            if a.batch:
                require(str(a.batch) in ctx.past["4"]["schedule"],"I10 unknown batch")
                ctx.parent = digest(ctx.proof["4"])
                ctx.ids = set()
                files = batches.walk(ctx,upto=a.batch).files
            else:
                files = ctx.original
            target = a.output.resolve()
            rq.separate(root,target)
            rq.separate(ctx.project,target)
            require(not target.exists(),"I10 restore to an unused directory")
            target.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                model.rust.native.materialize(Path(tmp),files)
                require(model.rust.export(Path(tmp))==files,"I10 restore drift")
                Path(tmp).rename(target)
            return dict(restored=str(target),batch=a.batch,source=digest(model.rust.hashes(files)))
        if a.action in ("check","status"):
            require(not limit or limit in ctx.proof,"N18 required stage missing "+str(limit))
            if s and phase_dir(root,s).exists():
                result["candidate"] = check(ctx,s,preview=True)["statement"]
            if s=="5" and not phase_dir(root,s).exists():
                state = batches.walk(ctx,"status")
                result.update(batches=list(state.rows),pending=state.pending)
            return result
        if a.action=="run" and (s is None or limit in ctx.proof):
            return result
        require(s and (not a.stage or a.stage==s),"wrong stage or already accepted")
        folder = phase_dir(root,s)
        if a.action=="recover":
            require(not folder.exists(),"sealed stage requires a fresh revision")
            if s=="4":
                model.design(ctx,read(safe_path(root,"delivery-plan.json")))
            fix = dict(parent=ctx.parent,recheck=s,reason=getattr(a,"reason",None) or "重新核对上游和本阶段输入")
            if s in "4567":
                fix["source"] = digest(model.rust.hashes(model.rust.export(ctx.project)))
            if s=="5":
                fix["retained_batches"] = list(batches.walk(ctx,"status").rows)
            from acceptance_core import restoration
            history = sorted((root/("delivery-events-"+s)).glob("*.json"))
            require(history and len(history)%2==1,"E22 no outstanding incident")
            incident = read(safe_path(root/("failures-"+s),history[-1].name))
            require(incident["parent"]==ctx.parent and incident["inputs"]==digest(ctx.data),
                    "E22 recovery source or parent drift")
            fix["verification"] = restoration(incident,incident["error"],fix["reason"],
                                               "rechecked prerequisites for stage "+s,digest(fix))
            journal = events(root,m,s,"recover",json.dumps(fix,ensure_ascii=False,sort_keys=True))
            return dict(stage=s,retry="run",previous=journal[-2])
        if a.action=="sign":
            require(m["mode"]=="enterprise","signing requires enterprise mode")
            if getattr(a,"batch",None) is not None:
                require(s=="5","I10 batch signatures belong to stage five")
                return batches.walk(ctx,"status",signing=a).pending
            check(ctx,s,signing=a)
            return dict(signed=a.role,stage=s)
        if s=="4" and not (root/"delivery-plan.json").exists():
            rq.write(root/"delivery-plan.json",contracts.draft(ctx.data))
            return dict(result,action="complete-contract",file=str(root/"delivery-plan.json"))
        if not folder.exists():
            if s=="5":
                events(root,m,s)
                try:
                    state = batches.walk(ctx,"run")
                except rq.ERRORS as exc:
                    if not (m["mode"]=="enterprise" and "signature" in str(exc)):
                        failed(ctx,s,exc)
                    raise
                if state.pending:
                    return dict(result,**state.pending,file=str(root/"delivery-plan.json"))
            row = build(ctx,s)
            if a.action=="build" or m["mode"]=="enterprise":
                return dict(result,action="sign" if m["mode"]=="enterprise" else "run",
                            statement=row["statement"],report=str(folder/"report.md"))
            continue
        if m["mode"]=="enterprise" and any(not (root/f"stage-{s}-{role}.signature.json").is_file()
                for role in ("collector","reviewer")):
            return dict(result,action="sign",statement=check(ctx,s,preview=True)["statement"],
                        report=str(folder/"report.md"))
        if a.action=="build":
            return dict(result,statement=check(ctx,s,preview=True)["statement"])
        accept(ctx,s)
        if a.stage:
            limit = s


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action",required=True)
    for k in ("assist","run","build","check","status","sign","recover","restore","revise"):
        sub = commands.add_parser(k)
        sub.add_argument("--stage",choices=list("34567"),required=k in ("sign","revise"))
        if k=="assist":
            continue
        sub.add_argument("directory",type=Path)
        rq.options(sub)
        sub.set_defaults(through=None)
        if k in ("run","check"):
            sub.add_argument("--through",choices=list("34567"))
        if k in ("sign","restore","revise"):
            sub.add_argument("--batch",type=int,required=k=="restore")
        if k in ("revise","recover"):
            sub.add_argument("--reason",required=k=="revise")
        if k in ("restore","revise"):
            sub.add_argument("--output",required=True,type=Path)
        if k=="sign":
            sub.add_argument("--key",required=True,type=Path)
            sub.add_argument("--role",required=True,choices=["collector","reviewer"])
            sub.add_argument("--statement",required=True)
    args = cli.parse_args()
    try:
        response = execute(args)
        sys.stdout.buffer.write(rq.dump(response))
        if response.get("action") in ("complete-contract","implement","sign") and args.action=="run":
            return 1
        return 0
    except rq.ERRORS as exc:
        cli.exit(2,"delivery: "+str(exc)+"\n")


if __name__=="__main__":
    raise SystemExit(main())

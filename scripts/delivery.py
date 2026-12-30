"""Orchestrate the startup, contract, implementation, integration and handoff gates."""
import argparse
from pathlib import Path
import sys
import tempfile

if __name__=="__main__" or __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parent))

import delivery_contract as contracts
import delivery_model as model
import delivery_report as report
import engineering
import requirements as rq
from gate_checks import digest, read, require, safe_path


def events(root,mandate,s,action=None,reason=""):
    return engineering.events(root,mandate,action,reason,folder_name="delivery-events-"+s)


def phase_dir(root,s):
    path = root/("stage-"+s)
    require(path.resolve()==path,"linked stage folder")
    return path


def start(root,m,b,policy,pin):
    receipt = read(safe_path(root,"initialization.json"))
    rq.verify_files(Path(m["destination"])/rq.DOCS,b)
    evolving = (root/"history/4.json").is_file() and m["scope"]=="service"
    result = engineering.verify(root,m,b,policy,pin,evolving=evolving)
    require(result["installed"],"E25 installation missing")
    ctx = model.context(root,m,b)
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
    try:
        raw,extra = model.capture(ctx,s)
        results = model.apply(ctx,s,raw,extra)
        files = report.packet(ctx,s,raw,results,ctx.parent,extra,journal)
        with tempfile.TemporaryDirectory(prefix="p",dir=root) as tmp:
            staged = Path(tmp)
            for path,body in files.items():
                rq.write(staged/path,body)
            engineering.compare(staged,files)
            staged.rename(dest)
    except rq.ERRORS as exc:
        events(root,ctx.mandate,s,"failure","stage "+s+" "+str(exc)[:400])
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


def execute(a):
    if a.action=="assist":
        return {s:model.assist(s) for s in (a.stage or "34567")}
    root = a.directory.resolve(strict=True)
    m,b = rq.check(root,a.mode,a.policy,a.config_pin)
    require(not (a.stage and a.through),"choose --through or --stage")
    limit = (a.stage or a.through or "7") if a.action=="check" else a.through
    while True:
        ctx = start(root,m,b,a.policy,a.config_pin)
        s = accepted(ctx)
        require(limit is None or limit in ctx.order,"stage outside scope")
        result = dict(mode=m["mode"],scope=m["scope"],accepted=list(ctx.proof),next_stage=s,
                      complete=s is None,release_authorized=False)
        if not s:
            result["archive"] = str(phase_dir(root,"7")/"project.zip")
        if a.action in ("check","status"):
            require(not limit or limit in ctx.proof,"N18 required stage missing "+str(limit))
            if s and phase_dir(root,s).exists():
                result["candidate"] = check(ctx,s,preview=True)["statement"]
            return result
        if a.action=="run" and (s is None or limit in ctx.proof):
            return result
        require(s and (not a.stage or a.stage==s),"wrong stage or already accepted")
        folder = phase_dir(root,s)
        if a.action=="recover":
            require(not folder.exists(),"sealed stage requires a fresh revision")
            if s=="4":
                model.design(ctx,read(safe_path(root,"delivery-plan.json")))
            journal = events(root,m,s,"recover","upstream verified, retry all checks")
            return dict(stage=s,retry="run",previous=journal[-2])
        if a.action=="sign":
            require(m["mode"]=="enterprise","signing requires enterprise mode")
            check(ctx,s,signing=a)
            return dict(signed=a.role,stage=s)
        if s=="4" and not (root/"delivery-plan.json").exists():
            rq.write(root/"delivery-plan.json",contracts.draft(ctx.data))
            return dict(result,action="complete-contract",file=str(root/"delivery-plan.json"))
        if not folder.exists():
            if s=="5" and model.rust.export(ctx.project)==ctx.original:
                return dict(result,action="implement",file=str(root/"delivery-plan.json"))
            row = build(ctx,s)
            if a.action=="build" or m["mode"]=="enterprise":
                return dict(result,action="sign" if m["mode"]=="enterprise" else "run",
                            statement=row["statement"],report=str(folder/"report.md"))
            continue
        if a.action=="build":
            return dict(result,statement=check(ctx,s,preview=True)["statement"])
        accept(ctx,s)
        if a.stage:
            limit = s


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action",required=True)
    for k in ("assist","run","build","check","status","sign","recover"):
        sub = commands.add_parser(k)
        sub.add_argument("--stage",choices=list("34567"),required=k=="sign")
        if k=="assist":
            continue
        sub.add_argument("directory",type=Path)
        rq.options(sub)
        sub.set_defaults(through=None)
        if k in ("run","check"):
            sub.add_argument("--through",choices=list("34567"))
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

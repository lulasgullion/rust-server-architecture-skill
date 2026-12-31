"""Stage two of new service delivery. Verify the candidate before publishing it."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

if __name__ == "__main__" or __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import engineering_build as native
import engineering_methods as methods
import engineering_report as report
import new_project
import requirements as rq
from gate_checks import digest, fields, read, require, safe_path

DOCS = "docs/02-engineering/"
NAMES = ("project-profile requirements-baseline engineering-scope toolchain-manifest template-manifest "
         "workspace-manifest crate-inventory dependency-inventory feature-matrix directory-manifest "
         "source-file-manifest architecture-model architecture-rules component-inventory configuration-schema "
         "environment-matrix lifecycle-model http-foundation error-catalog observability-plan infrastructure-plan "
         "skill-execution traceability-matrix recovery-plan verification-report").split()


def compare(folder, files, *, evolving=False, installed=False):
    require(folder.resolve()==folder and folder.is_dir(), "E05 missing or linked project")
    actual = set()
    dirs = {p.as_posix() for k in files for p in Path(k).parents}
    def walk(directory):
        for path in directory.iterdir():
            rel = path.relative_to(folder).as_posix()
            if installed and rel in (".git","target"):
                continue
            require(path.resolve()==path,"E05 linked entry "+rel)
            if path.is_dir():
                require(rel in dirs, "E11 unexpected directory "+rel)
                walk(path)
            else:
                actual.add(rel)
    if evolving:
        require((folder/DOCS).resolve()==folder/DOCS, "E25 linked engineering folder")
        walk(folder/"docs/02-engineering")
        files = {k:v for k,v in files.items() if k.startswith(DOCS)}
    else:
        walk(folder)
    require(actual==set(files),"E05 unexpected or missing files "+str(sorted(actual.symmetric_difference(files))[:3]))
    for rel, body in files.items():
        code = "E25" if rel.startswith(DOCS) else "E05"
        if rel==DOCS+"skill-execution.json":
            code = "E23"
        if rel==DOCS+"traceability-matrix.json":
            code = "E24"
        path = safe_path(folder,rel)
        require(path.read_bytes()==body, code+" changed "+rel)
        if rel.startswith("scripts/") and sys.platform!="win32":
            require(path.stat().st_mode & 0o111, "E20 not executable "+rel)


def events(root, mandate, action=None, reason="", folder_name="engineering-events"):
    folder = root/folder_name
    require(folder.resolve()==folder,"E22 linked journal")
    rows = []
    parent = digest(mandate)
    if folder.exists():
        for i, path in enumerate(sorted(folder.iterdir()),1):
            require(path.name==f"{i:06}.json","E22 history gap")
            row = read(safe_path(folder,path.name))
            fields(row,("action","parent","reason"))
            require(row["parent"]==parent and row["action"]==("failure" if i%2 else "recover") and
                    row["reason"],"E22 bad recovery chain")
            rows.append(row)
            parent = digest(row)
    pending = len(rows)%2==1
    if action:
        require(pending==(action=="recover"), "E22 recovery state mismatch")
        folder.mkdir(exist_ok=True)
        row = dict(action=action,parent=parent,reason=reason)
        rq.write(folder/f"{len(rows)+1:06}.json",row)
        rows.append(row)
    else:
        require(not pending,"E22 unresolved failure, run engineering.py recover after correction")
    return rows


def render(mandate, baseline, src, pin, logs, journal):
    evidence, meta = native.replay(logs,mandate["name"],src)
    ctx = SimpleNamespace(mandate=mandate,app=mandate["name"],pin=pin,src=src,
        data={k[:-5]:json.loads(v) for k,v in baseline.items() if k.endswith(".json")},
        events=journal,bound=rq.statement(mandate,baseline),meta=meta,evidence=evidence,out={})
    methods.run(ctx)
    from seven_worker import replay
    payload = {k:v for k,v in vars(ctx).items() if k not in ("src","out")}
    replay("2",dict(payload,src={k:v.hex() for k,v in src.items()}),ctx.out)
    data = ctx.out
    fields(data,NAMES[:-1])
    charts = report.diagrams(data)
    checks = report.checks(data)
    body = report.render(data,charts,checks)
    require(len(charts)==8 and len(set(charts.values()))==8 and body.count("\n## ")==25
            and body.count("\x60\x60\x60mermaid")==8 and len(checks)==25,"E25 report incomplete")
    files = {k+".json":rq.dump(v) for k,v in data.items()}
    files.update({"diagrams/"+k+".mmd":v.encode() for k,v in charts.items()})
    files["engineering-report.md"] = body.encode()
    from seven_proofs import engineering as verify_gates
    verify_gates(data,mandate,files,checks)
    files["verification-report.json"] = rq.dump(dict(version=1,mode=mandate["mode"],checks=checks,
        requirements=ctx.bound,technical_only=True,release_authorized=False,live_service_verified=False,
        signatures_required=mandate["mode"]=="enterprise",files={k:rq.sha(v) for k,v in files.items()},
        evidence=native.snapshot(logs),source=evidence["runs"]["a"]["source"]))
    require(len(files)==34,"E25 delivery count")
    return {**src,**{DOCS+k:v for k,v in files.items()}}


def prepare(root, mandate, baseline):
    target = root/"engineering"
    require(not target.exists() and not (root/"initialization.json").exists(), "E02 use a new revision")
    journal = events(root,mandate)
    try:
        methods.instructions()
        src,pin = new_project.sources(mandate["name"],baseline)
        if sys.platform=="win32":
            for folder in (target/"candidate",Path(mandate["destination"])):
                longest = max(len(str(folder/path)) for path in [*src,DOCS+"verification-report.json"])
                require(longest < 260, "E02 use shorter project and requirements paths on Windows")
        with tempfile.TemporaryDirectory(dir=root,prefix="e") as tmp:
            stage = Path(tmp)
            native.collect(stage/"logs",mandate["name"],src)
            files = render(mandate,baseline,src,pin,stage/"logs",journal)
            native.materialize(stage/"candidate",files)
            compare(stage/"candidate",files)
            seal = rq.statement(mandate,files)["baseline_sha256"]
            rq.write(stage/"seal.json",dict(statement=seal,history=digest(journal),count=len(journal)))
            stage.rename(target)
        return dict(statement=seal,technical_pass=True,installed=False,
                    report=str(target/"candidate"/DOCS/"engineering-report.md"),
                    next_action="sign" if mandate["mode"]=="enterprise" else "new_project.py")
    except rq.ERRORS as exc:
        events(root,mandate,"failure","build "+str(exc)[:500])
        raise


def verify(root, mandate, baseline, policy=None, config_pin=None, signing=None, *, evolving=False, archived=False):
    folder = root/"engineering"
    require(folder.is_dir() and folder.resolve()==folder,"E25 run engineering.py build first")
    require({x.name for x in folder.iterdir()}=={"candidate","logs","seal.json"} and
            (folder/"logs").resolve()==folder/"logs","E25 unexpected packet contents")
    journal = events(root,mandate)
    seal = read(safe_path(folder,"seal.json"))
    fields(seal,("statement","count","history"))
    count = seal["count"]
    require(isinstance(count,int) and 0<=count<=len(journal) and count%2==0 and
            digest(journal[:count])==seal["history"],"E22 altered recovery history")
    src,pin = new_project.sources(mandate["name"],baseline)
    files = render(mandate,baseline,src,pin,folder/"logs",journal[:count])
    compare(folder/"candidate",files)
    bound = rq.statement(mandate,files)["baseline_sha256"]
    require(seal["statement"]==bound,"E25 changed candidate")
    rq.authorize(root,mandate,files,policy,config_pin,signing,engineering=True)
    installed = (root/"initialization.json").exists()
    if installed:
        receipt = read(safe_path(root,"initialization.json"))
        from requirement_trace import workspace_files
        require(set(receipt)=={"workspace","engineering","baseline"} and
                receipt["workspace"]==workspace_files(folder/"candidate",mandate["name"]),
                "E25 installation manifest receipt")
        require(receipt["engineering"]==dict(statement=bound,history=digest(journal)) and
                receipt["baseline"]==rq.statement(mandate,baseline)["baseline_sha256"],"E25 installation receipt")
        if not archived:
            compare(Path(mandate["destination"]),files,evolving=evolving,installed=True)
    return dict(statement=bound,installed=installed,files=files,history=digest(journal),
                matrix=json.loads(files[DOCS+"traceability-matrix.json"]))


def install(root, mandate, baseline, policy, config_pin):
    require(not (root/"initialization.json").exists(),"E02 already initialized")
    if not (root/"engineering").exists():
        require(mandate["mode"]=="personal", "E25 enterprise requires engineering.py build and both signatures")
        prepare(root,mandate,baseline)
    current, inputs = rq.check(root,mandate["mode"],policy,config_pin)
    require(current==mandate and inputs==baseline,"E01 changed requirements")
    result = verify(root, mandate, baseline, policy,config_pin)
    seal = dict(statement=result["statement"],history=result["history"])
    try:
        new_project.publish(root,mandate,baseline,result["files"],seal)
    except rq.ERRORS as exc:
        events(root,mandate,"failure","publish "+str(exc)[:500])
        raise


def execute(args):
    if args.action=="assist":
        return methods.instructions()
    root = args.directory.resolve(strict=True)
    mandate, baseline = rq.check(root,args.mode,args.policy,args.config_pin)
    if args.action=="build":
        return prepare(root,mandate,baseline)
    if args.action=="recover":
        require(not (root/"initialization.json").exists(),"E22 already installed")
        new_project.check_target(Path(mandate["destination"]),mandate["name"])
        new_project.sources(mandate["name"],baseline)
        methods.instructions()
        journal = events(root,mandate,"recover","N01–N20、模板、方法与目标目录已复验")
        retry = "new_project.py" if (root/"engineering").exists() else "engineering.py build"
        return dict(recovered=True,previous=journal[-2],retry=retry)
    signing = args if args.action=="sign" else None
    result = verify(root,mandate,baseline,args.policy,args.config_pin,signing)
    status = dict(statement=result["statement"], installed=result["installed"], release_authorized=False)
    if signing:
        return dict(status,signed=args.role)
    if args.action=="reproduce":
        src,_ = new_project.sources(mandate["name"],baseline)
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp).resolve()/"logs"
            native.collect(logs,mandate["name"],src)
            proof,_ = native.replay(logs,mandate["name"],src)
            binary = proof["runs"]["a"]["binary"]
            original = json.loads(result["files"][DOCS+"toolchain-manifest.json"])
            require(original["runs"]["a"]["binary"]==binary,"E21 different from original build")
            status.update(reproduced=binary)
    return dict(status,accepted=True,gates=list(report.GATES))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action",required=True)
    sub.add_parser("assist")
    for action in ("build","check","sign","recover","reproduce"):
        cmd = sub.add_parser(action)
        cmd.add_argument("directory",type=Path)
        rq.options(cmd)
        if action=="sign":
            cmd.add_argument("--role",choices=("collector","reviewer"),required=True)
            cmd.add_argument("--statement",required=True)
            cmd.add_argument("--key",type=Path,required=True)
    try:
        sys.stdout.buffer.write(rq.dump(execute(cli.parse_args())))
    except rq.ERRORS as exc:
        cli.exit(2,"engineering: "+str(exc)+"\n")


if __name__=="__main__":
    main()

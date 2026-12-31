"""Resume a new service from the first unaccepted step, including planning and installation."""
import argparse
from pathlib import Path
import sys
from types import SimpleNamespace

if __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parent))

import delivery
import engineering
import new_project
import requirements as rq
from gate_checks import digest, read, require, safe_path


def needs_review(root,m,prefix):
    return m["mode"]=="enterprise" and any(not (root/(prefix+role+".signature.json")).exists()
                                          for role in ("collector","reviewer"))


def run(a):
    root = a.directory.resolve()
    if not (root/"mandate.json").exists():
        require(a.project and a.name,"N01 first run requires --project and --name")
        rq.prepare(root,a.project,a.name,"service" if a.brief else "skeleton",a.brief,
                   a.mode or "personal",a.owner or "Codex",a.revision or "1")
    m = read(safe_path(root,"mandate.json"))
    rq.check_mandate(root,m,a.mode)
    for key in ("name","owner","revision"):
        require(not getattr(a,key) or getattr(a,key)==m[key],"N01 changed "+key)
    require(not a.project or a.project.resolve()==Path(m["destination"]),"N01 changed destination")
    if a.brief:
        require(rq.sources(a.brief.read_text("utf-8-sig"))==m["sources"],"N03 changed brief")
    require(m["scope"]=="service" or a.through not in "456","stage outside skeleton scope")
    if m["mode"]=="personal":
        require(not a.policy and not a.config_pin,"N01 personal cannot consume enterprise policy")
    result = dict(mode=m["mode"],scope=m["scope"],release_authorized=False,mandate_sha256=digest(m))
    if not (root/"baseline").exists():
        if m["scope"]=="service" and read(root/"analysis.json")==rq.model.draft(m):
            return dict(result,action="complete-requirements",next_stage="1",file=str(root/"analysis.json"),
                        skills=list(rq.methods.instructions()))
        rq.build(root,m["mode"])
    if needs_review(root,m,""):
        _,files = rq.bundle(root,m["mode"])
        rq.verify_files(root/"baseline",files)
        return dict(result,action="sign",next_stage="1",statement=rq.statement(m,files)["baseline_sha256"])
    m,files = rq.check(root,m["mode"],a.policy,a.config_pin)
    if a.through=="1":
        return dict(result,accepted=["1"])
    if not (root/"initialization.json").exists():
        if not (root/"engineering").exists():
            engineering.prepare(root,m,files)
        if needs_review(root,m,"engineering-"):
            return dict(result,action="sign",next_stage="2",statement=read(root/"engineering/seal.json")["statement"])
        new_project.generate(Path(m["destination"]),m["name"],record=root,mode=m["mode"],
                             policy=a.policy,config_pin=a.config_pin)
    if a.through=="2":
        engineering.verify(root,m,files,a.policy,a.config_pin,evolving=(root/"history/4.json").is_file())
        return dict(result,accepted=["1","2"])
    answer = delivery.execute(SimpleNamespace(directory=root,action="run",mode=m["mode"],stage=None,
                                              policy=a.policy,config_pin=a.config_pin,through=a.through))
    answer["accepted"] = ["1","2",*answer["accepted"]]
    if answer["complete"]:
        from requirement_trace import history
        trace = history(root,m,files,policy=a.policy,config_pin=a.config_pin)
        require(all(v["evidence"] for v in trace["obligations"].values()),"N18 end-to-end trace incomplete")
        answer.update(evidence=trace["digest"],cases=len(trace["cases"]),batches=len(trace["by_batch"]),
                      checks=len(trace["checks"]),skills=len(trace["by_skill"]),
                      tasks=sum(map(len,trace["by_skill"].values())))
    return answer


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory",type=Path)
    cli.add_argument("--name")
    cli.add_argument("--project",type=Path)
    cli.add_argument("--brief",type=Path)
    cli.add_argument("--owner")
    cli.add_argument("--revision")
    cli.add_argument("--through",choices=list("1234567"),default="7")
    rq.options(cli)
    try:
        result = run(cli.parse_args())
        sys.stdout.buffer.write(rq.dump(result))
        return int(bool(result.get("action")))
    except rq.ERRORS as exc:
        cli.exit(2,"new_service: "+str(exc)+"\n")


if __name__=="__main__":
    raise SystemExit(main())

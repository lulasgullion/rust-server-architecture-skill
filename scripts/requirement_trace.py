"""Replay append-only downstream links without asserting that planning proves execution."""
import json
from pathlib import Path

from gate_checks import digest, read, require, safe_path
from requirements import DOCS, sha, statement, verify_files, write


def workspace_files(project, name):
    result = {}
    for rel in ("Cargo.lock", "architecture.toml", "Cargo.toml", "apps/"+name+"/Cargo.toml"):
        data = safe_path(project,rel).read_bytes()
        require(data.strip(), "N18 empty workspace file "+rel)
        result[rel] = sha(data)
    return result


def initialized(root, project, mandate, files, engineering):
    verify_files(project/DOCS,files)
    bound = statement(mandate,files)
    write(root/"initialization.json",dict(baseline=bound["baseline_sha256"], engineering=engineering,
                                        workspace=workspace_files(project,mandate["name"])))


def history(root, mandate, files, link=None, policy=None, config_pin=None):
    project = Path(mandate["destination"])
    matrix = json.loads(files["traceability-matrix.json"])
    states = matrix["stages"]
    parent = statement(mandate,files)["baseline_sha256"]
    linked, inverse = {}, {}
    observations,by_batch,methods,checks = {},{},{},{}
    receipts = {}
    def index(stage,jobs,gates):
        from acceptance_core import record
        if stage=="1":
            from requirement_skills import METHODS
            receipts[stage] = record(mandate["mode"],stage,jobs,METHODS,digest(gates),digest(mandate),[],{})
        elif stage=="2":
            from engineering_methods import METHODS
            receipts[stage] = record(mandate["mode"],stage,jobs,METHODS,digest(gates),
                                     parent,json.loads(ctx.stage2["files"][prefix+"recovery-plan.json"])["events"],{})
        else:
            receipts[stage] = json.loads(ctx.checks[stage]["verification.json"])["acceptance"]
        for name,item in jobs.items():
            methods.setdefault(name,{})[stage] = item["task"]
        for gate,item in gates.items():
            require(gate not in checks and item["result"]=="PASS" and item["sources"],"N18 gate evidence "+gate)
            checks[gate] = dict(stage=stage,run=item["run_id"],receipt=item["receipt"],sources=item["sources"])
    index("1",json.loads(files["skill-execution.json"]),json.loads(files["verification-report.json"])["checks"])
    directory = root/"history"
    require(directory.resolve()==directory,"N18 linked history")
    for item in states.values():
        if item["status"]!="not-applicable":
            item["status"]="pending"
    if (root/"initialization.json").exists():
        import delivery
        verify_files(project/DOCS,files)
        receipt = read(safe_path(root,"initialization.json"))
        require(receipt["baseline"]==parent,"N18 changed baseline")
        if not (directory/"4.json").exists():
            require(workspace_files(project,mandate["name"])==receipt["workspace"],"N18 changed workspace manifests")
        ctx = delivery.start(root,mandate,files,policy,config_pin)
        pending = delivery.accepted(ctx)
        if link:
            require(link.stage==pending,"N18 stage out of order or already accepted")
            require(link.evidence.resolve()==delivery.phase_dir(root,pending)/"obligations.json",
                    "N18 only the verified stage packet can be linked")
            row = delivery.accept(ctx,pending,link.evidence)
            ctx.proof[pending] = row
            ctx.parent = digest(row)
        matrix = ctx.matrix
        states["2"].update(status="linked",basis="N01–N20 与 E01–E25 已验收",engineering=ctx.stage2["statement"])
        prefix = "docs/02-engineering/"
        index("2",json.loads(ctx.stage2["files"][prefix+"skill-execution.json"]),
              json.loads(ctx.stage2["files"][prefix+"verification-report.json"])["checks"])
        linked["P2-WORKSPACE"] = dict(file=DOCS.as_posix(),sha256=parent,files=receipt["workspace"],
                                     engineering=ctx.stage2["matrix"])
        inverse[DOCS.as_posix()] = ["P2-WORKSPACE"]
        inverse.update({rel:["P2-WORKSPACE"] for rel in ctx.stage2["files"]})
        for stage,row in ctx.proof.items():
            states[stage].update(status="linked",basis=f"history/{stage}.json",digest=digest(row))
            results = ctx.past[stage]
            index(stage,results["skill-execution"],json.loads(ctx.checks[stage]["verification.json"])["checks"])
            for cid,observed in results.get("observations",{}).items():
                observations.setdefault(cid,{})[stage] = dict(run=results["lifecycle"]["id"],
                    file=f"stage-{stage}/raw.json",pointer="/runtime/calls/"+cid,
                    sha256=row["manifest"]["raw.json"],request_id=observed["request_id"])
            obligations = [k for k,v in matrix["reverse"].items() if v["stage"]==stage]
            for rel,pin in row["manifest"].items():
                path = f"stage-{stage}/"+rel
                inverse[path] = obligations
            for key in obligations:
                linked[key] = dict(file=f"stage-{stage}/obligations.json",anchor=key,
                                   sha256=row["manifest"]["obligations.json"],statement=row["statement"])
            if stage=="5":
                for task,item in ctx.past[stage]["changes"]["implementation"].items():
                    for path in item["files"]:
                        inverse.setdefault(path,[]).append("P5-"+task)
                for batch,b in ctx.past[stage]["batches"].items():
                    by_batch[batch] = dict(tasks=["P5-"+f for f in b["features"]],paths=b["files"],
                        receipt=digest(b["receipt"]),replayed=b["cases"],prior=b["prior"],runs=b["run_ids"])
                    for path in b["files"]:
                        tasks = ["P5-"+f for f in b["features"]]
                        old = inverse.setdefault(path,[])
                        old.extend(k for k in tasks if k not in old)
                    for path in b["receipt"]["manifest"]:
                        inverse[f"batches/{batch}/"+path] = ["P5-"+f for f in b["features"]]
        parent = ctx.parent
    else:
        require(not link and not directory.exists() and not any(root.glob("stage-*")),
                "N18 installation missing")
    if states["7"]["status"]=="linked":
        full = mandate["scope"]=="service"
        require(len(checks)==(94 if full else 64) and sum(map(len,methods.values()))==(41 if full else 26),
                "N18 incomplete gate or method coverage")
        require(set(observations)==set(matrix["forward"]) and all(("7" in v and
                (not full or {"5","6"}<=set(v))) for v in observations.values()),"N18 missing case runs")
    return dict(acceptance=receipts,observations=observations,by_batch=by_batch,by_skill=methods,checks=checks,
                stages=states,by_subject=matrix["by_subject"],cases=matrix["forward"],
                obligations={k:dict(v,evidence=linked.get(k)) for k,v in matrix["reverse"].items()},
                by_file=inverse,digest=parent)

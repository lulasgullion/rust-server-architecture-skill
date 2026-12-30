"""Replay append-only downstream links without asserting that planning proves execution."""
import json
from pathlib import Path

from gate_checks import digest, fields, read, require, safe_path, string
from requirements import DOCS, dump, sha, statement, verify_files, write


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
    directory = root/"history"
    require(directory.resolve() == directory, "N18 linked history")
    if (project/DOCS).exists() or (root/"initialization.json").exists():
        verify_files(project/DOCS, files)
        receipt = read(safe_path(root,"initialization.json"))
        fields(receipt, ("baseline","workspace","engineering"))
        require(receipt["baseline"] == parent, "N18 wrong installation")
        current = workspace_files(project,mandate["name"])
        fields(receipt["workspace"],current)
        # Initial manifests may evolve during implementation. Pin their revision with stage 5.
        changed = current != receipt["workspace"]
        updating = link and link.stage == "5"
        require(not changed or updating or (directory/"5.json").exists(), "N18 changed workspace manifests")
        from engineering import verify
        result = verify(root, mandate, files, policy, config_pin, evolving=bool(updating or (directory/"5.json").exists()))
        states["2"].update(status="linked", basis="N01–N20 与 E01–E25 已验收", engineering=result["statement"])
        linked["P2-WORKSPACE"] = dict(file=DOCS.as_posix(), sha256=parent, files=receipt["workspace"])
        inverse[DOCS.as_posix()] = ["P2-WORKSPACE"]
        inverse.update({rel:["P2-WORKSPACE"] for rel in result["files"]})
        linked["P2-WORKSPACE"]["engineering"] = result["matrix"]
        parent = digest(receipt)
    pending = states["2"]["status"] != "linked"
    require(not link or link.stage in states, "N18 unknown stage")
    if pending:
        states["2"]["status"] = "pending"
    require(not link or link.stage != "2", "N18 stage 2 is observed at initialization")
    save_link = None
    for stage, item in states.items():
        if stage == "2":
            continue
        name = "history/"+stage+".json"
        incoming = link and link.stage == stage
        if item["status"] == "not-applicable":
            require(not incoming and not (root/name).exists(), "N18 not applicable")
            continue
        if incoming:
            require(not (root/name).exists(), "N18 stage already linked")
            payload = dict(stage=stage, parent=parent, evidence=read(link.evidence))
            if stage == "5" and not pending:
                payload["workspace"] = current
        elif (root/name).exists():
            payload = read(safe_path(root,name))
        else:
            item.update(status="pending")
            pending = True
            continue
        require(not pending, "N18 upstream evidence missing")
        expected = ["stage","parent","evidence"]
        if stage == "5":
            expected.append("workspace")
            require(payload.get("workspace") == current, "N18 stale implementation manifests")
            item["workspace"] = current
        fields(payload, expected)
        require(payload["stage"] == stage and payload["parent"] == parent, "N18 stale upstream")
        evidence = payload["evidence"]
        fields(evidence, [k for k,v in matrix["reverse"].items() if v["stage"] == stage])
        for key, proof in evidence.items():
            fields(proof, ("file","sha256","anchor"))
            rel = string(proof["file"])
            artifact = safe_path(root,rel)
            require(rel.startswith("evidence/"), "N18 use independent archived artifacts")
            content = artifact.read_bytes()
            require(sha(content) == proof["sha256"] and string(proof["anchor"]).encode() in content,
                    "N18 changed evidence or missing anchor "+key)
            linked[key] = proof
            inverse.setdefault(rel,[]).append(key)
        if incoming:
            save_link = (root/name,payload)
        parent = digest(payload)
        item.update(status="linked", basis=name, digest=parent)
    if save_link:
        directory.mkdir(exist_ok=True)
        write(*save_link)
    return dict(stages=states, by_subject=matrix["by_subject"], cases=matrix["forward"],
                obligations={k:dict(v, evidence=linked.get(k)) for k,v in matrix["reverse"].items()},
                by_file=inverse, digest=parent)

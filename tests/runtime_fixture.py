"""Synthetic exports for the offline test suite only."""

import hashlib

from gate_checks import digest, read
from gate_policy import ENGINEERING


def prepare(root, gate, plan):
    from test_refactor import authority, save, OP
    policy = authority(root)
    if gate == "G06":
        api = read(policy / "api.json")[OP]
        entry = dict(protocol=api["protocol"], entry=api["entry"], handler="listener.process")
        tests = {g: {"tests": ["integration"]} for g in read(policy / "G04.json")["commands"]}
        goals = {k: dict(code="delivered", effects={"store": dict(before=6, after=7)},
                         basis="terminal output") for k in read(policy / "case_oracles.json")}
        save(policy / "execution.json", dict(workspace=read(root / "project.json")["workspace"], tests=tests,
             entries={OP: entry}, positives=goals,
             checks={g: {"tests": {"integration": dict(rerun="go test -run ^integration$ ./...",
                                                        required=["peer"])}} for g in tests}))
    if gate in ("G08", "G09"):
        spec = read(policy / "execution.json")
        files = {}
        for kind in (*plan["composition"], "runner"):
            if gate == "G08" and kind == "source":
                files[kind] = "evidence/pilot-source.zip"
                continue
            rel = f"evidence/{gate}-{kind}.bin"
            if gate != "G08" or kind != "artifact":
                (root / rel).write_bytes((kind + gate).encode())
            files[kind] = rel
        save(policy / f"build-{gate}.json", dict(workspace=spec["workspace"], version=plan["version"],
             files=files, registry=spec["entries"], entrypoint="dispatcher", runner=files.pop("runner")))


def engine(root, run, version, suite, status="PASS", command="go test ./...", image=None):
    from test_refactor import export
    image = image or digest("native test binary")
    ran = status == "PASS"
    checks = {}
    if ran:
        check = dict(run_id=run, suite="tests", test="integration", image=image, check="peer", status="PASS")
        checks["peer"] = export(root, f"evidence/{run}-assertion.json", check)
    event = dict(before=image, loaded=image if ran else None, after=image, started=ran, finished=ran,
                 status=status, checks=checks)
    data = dict(run_id=run, version=version, suite="tests", command=command, selected=["integration"],
                events={"integration": event}, runner=suite["runner"], workspace=suite["workspace"])
    return export(root, f"evidence/{run}-engine.json", data)


def capture(root, gate, phase, record):
    if not "G08" <= gate <= "G15":
        return
    from test_refactor import authority, save, export, iso, OP
    policy = authority(root)
    spec = read(policy / "execution.json")
    matrix = read(root / "G06/plan.json")["matrix"]
    rules = read(root / "evidence/field-inventory.json")
    samples = read(root / "evidence/field-examples.json")
    commands = read(policy / "G04.json")["commands"]
    tests = digest([matrix, read(policy / "case_oracles.json"), spec, commands])
    g = "G08" if gate == "G08" else "G09"
    build = read(policy / f"build-{g}.json")
    runner = hashlib.sha256((root / build["runner"]).read_bytes()).hexdigest()
    fingerprint = dict(workspace=spec["workspace"], version=record["version"],
                       revision=read(root / "project.json")["revision"],
                       contracts=digest(read(policy / "api.json")), runner=runner,
                       composition=read(policy / (g + ".json")), tests=tests)
    proc = dict(workspace=spec["workspace"], started=iso(0), entrypoint="dispatcher",
                image=fingerprint["composition"]["artifact"])
    run = record["run_id"]
    data = dict(run_id=run, at=record["at"], before=fingerprint, after=fingerprint,
                processes={"42": proc}, calls={}, native={}, incidents=[])
    rows = {x["id"]: x for x in matrix}
    raw = read(root / record["runs"][0]["evidence"])
    for row in record["runs"]:
        key = row["id"]
        call = dict(id=run + "/" + key, process="42", raw_sha256=digest(raw[key]))
        if key in spec["positives"]:
            goal = spec["positives"][key]
            rel = f"evidence/{run}-{key}-terminal.json"
            call.update(route=spec["entries"][OP], dispatch="handled", code=goal["code"], readback=rel)
            save(root / rel, dict(reader="independent store reader", run_id=run, invocation=call["id"],
                 terminal="completed", outcome="done", value=raw[key]["actual"], effects=goal["effects"]))
            if gate == "G11":
                case = rows[key]
                call["reference"] = f"evidence/{run}-{key}-original.json"
                save(root / call["reference"], dict(reader="legacy reader", run_id=run,
                    baseline=read(root / "project.json")["baseline"], invocation=call["id"],
                    input=case["input"], environment=case["environment"], variant=case["variant"],
                    level=raw[key]["level"], value=raw[key]["reference"], outcome="done",
                    effects=goal["effects"], emission=raw[key]["emission"]))
        elif key in samples and "trace_id" in raw[key]:
            result = row["actual"]
            rule = rows[key]["rule"]
            slot = rules[rule]["slot"]
            peers = {k: v for k, v in samples[key]["input"]["context"].items() if k not in ("condition", "conflicts")}
            call["hit"] = dict(rule=rule, slot=slot, accepted=result["accepted"], code=result["code"],
                               peers=digest(peers), trace_id=raw[key]["trace_id"],
                               chain=raw[key]["chain_sha256"], changed=[] if result["accepted"] else [slot])
        data["calls"][key] = call
    if gate in ENGINEERING and phase == "final":
        report = read(root / record["commands"]["tests"]["log"])
        data["native"]["tests"] = dict(initial={"integration": "PASS"}, supplements={},
                                      report=digest(report), runner=runner, workspace=spec["workspace"])
        suite = data["native"]["tests"]
        suite["engine"] = engine(root, run, record["version"], suite)
    save(policy / f"witness-{run}.json", dict(observer="independent monitor", attempts=[run],
         **export(root, f"evidence/witness-{run}.json", data)))

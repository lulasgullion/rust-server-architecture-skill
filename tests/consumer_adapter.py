"""Local synchronous worker. Only for the synthetic consumer replay test."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def sha(value):
    return hashlib.sha256(value).hexdigest()


def pin(data):
    return sha(json.dumps(data, ensure_ascii=False, sort_keys=True).encode())


def worker(req):
    name = req["action"]
    run = req["run_id"]
    client = req["clients"]["client-v2"]
    config = json.loads(Path(client["config"]).read_bytes())
    artifact = sha(Path(client["artifact"]).read_bytes())
    settings = sha(Path(client["config"]).read_bytes())
    profile = dict(config["profile"], config=settings, artifact=artifact)
    if name == "prepare_environment":
        return dict(ready=True, isolated=True, version=req["version"])
    if name == "verify_environment":
        return config["context"]
    if name == "prepare_snapshot":
        return req["snapshot"]
    if name == "run_consumers":
        return dict(profiles={"client-v2": profile}, proxies=[], reachable=["process.event.v2"])
    if name == "inject_faults":
        return {}
    if name == "cleanup":
        Path("worker-ledger.json").unlink(missing_ok=True)
        return dict(restored=req["snapshot"], remaining=[], writes=[], outbound=[],
                    artifacts={"client-v2": artifact}, configurations={"client-v2": settings})
    rows, ledger = {}, {}
    order = [(chain, keys, i, key) for chain, keys in req["flows"].items() for i, key in enumerate(keys)]
    for sequence, (chain, keys, i, k) in enumerate(order):
        j = req["jobs"][k]
        data = j["input"]
        payload = dict(action="case", input=data["data"], case=data)
        result = subprocess.check_output([sys.executable, "-I", "-B", client["artifact"]],
                       input=json.dumps(payload).encode(), env=dict(os.environ, PILOT_PROJECT=req["project"]))
        value = json.loads(result)["observed"]
        rejected = j["operation"] == "delete.v1" or data["binding"]["scenario"] == "failure"
        events = [dict(kind="rejected" if rejected else "completed", value="worker outcome")]
        row = rows[k] = dict(correlation=j["correlation"], request=data["data"], response=value,
                             identity=profile["identity"], profile=j["profile"], events=events)
        row.update(sequence=sequence, flow=pin([run, chain]), ordinal=i,
                   previous=pin([run, keys[i-1]]) if i else None, permission="denied" if rejected else "allowed")
        ledger[k] = dict(run=run, before=req["snapshot"], after=req["snapshot"], delivery=dict(row))
        row.update(elapsed_ms=10, input_sha256=pin(data), artifact=artifact, config=settings, workarounds=[])
    Path("worker-ledger.json").write_text(json.dumps(ledger), encoding="utf8")
    return rows


print(json.dumps(worker(json.load(sys.stdin))))

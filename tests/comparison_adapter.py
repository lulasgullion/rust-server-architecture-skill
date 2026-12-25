"""Test-only legacy worker for an isolated G11 sample."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def pin(item):
    return hashlib.sha256(json.dumps(item, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def invoke(script, payload):
    return json.loads(subprocess.check_output([sys.executable, "-I", "-B", script], input=json.dumps(payload).encode()))


def execute(req):
    artifact = Path(req["artifact"]).read_bytes()
    snapshot = req["snapshot"]
    action = req["action"]
    if action == "prepare_environment":
        return dict(ready=bool(artifact), isolated=not list(Path.cwd().iterdir()))
    if action == "verify_environment":
        return req["context"]
    if action in ("prepare_snapshot", "restore_snapshot"):
        return snapshot
    if action == "verify_baseline":
        return dict(version=req["version"], baseline=req["baseline"], artifact=hashlib.sha256(artifact).hexdigest())
    if action == "cleanup":
        return dict(remaining=[p.name for p in Path.cwd().iterdir()], outbound=[], unexpected_writes=[])
    rows = {}
    with tempfile.TemporaryDirectory(dir=".") as tmp:
        base = Path(tmp).resolve()
        os.environ["PILOT_PROJECT"] = str(base)
        os.chdir(base)
        try:
            files = json.loads(artifact)
            for name in ("src/core/main.py", "src/task/main.py"):
                Path(name).parent.mkdir(parents=True)
                Path(name).write_text(files["worker"], encoding="utf8")
            for name in ("checks", "tests"):
                Path(name + ".py").write_text(files[name], encoding="utf8")
            for k, j in req["jobs"].items():
                data = j["input"]
                if j["source"] == "case":
                    value = invoke("tests.py", dict(action="case", input=data["data"], case=data))["observed"]
                elif j["source"] == "property":
                    value = [dict(input=x, trial=i, observed=invoke("tests.py", dict(action="property", input=x)))
                             for i, x in enumerate(data["samples"])]
                else:
                    value = invoke("checks.py", dict(action=j["action"], probes={k: data}, snapshot=snapshot))[k]
                rows[k] = dict(input_sha256=pin(data), level=j["level"], value=value)
        finally:
            os.chdir(base.parent)
    return dict(reader="legacy-worker", run_id=req["run_id"], baseline=req["baseline"],
                version=req["version"], context=req["context"], rows=rows)


print(json.dumps(execute(json.load(sys.stdin))))

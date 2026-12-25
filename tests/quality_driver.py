"""Synthetic test protocol for the isolated worker fixture only."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import runpy
import sys
import time


def pin(x):
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def main(req):
    action, run, before = req["action"], req["run_id"], req["snapshot"]
    db = Path("results.json")
    if action == "prepare_environment":
        return dict(ready=True, isolated=True, version=req["version"])
    if action == "verify_environment":
        return req["environment"]
    if action == "prepare_snapshot":
        return before
    if action == "cleanup":
        db.unlink(missing_ok=True)
        Path("recovery.json").unlink(missing_ok=True)
        return dict(remaining=[], writes=[], outbound=[], restored=before)
    worker = runpy.run_path(str(Path(req["project"])/"src/core/main.py"))["handle"]
    if action in ("run_baseline", "run_load_test"):
        side = "legacy" if action == "run_baseline" else "candidate"
        if side == "legacy":
            Path("legacy.py").write_text(json.loads(Path(req["legacy"]).read_bytes())["worker"])
            worker = runpy.run_path("legacy.py")["handle"]
            Path("legacy.py").unlink()
        start = datetime.now(timezone.utc).isoformat()
        windows = []
        for i, band in enumerate(req["bands"]):
            rows = []
            for j, op in enumerate(sorted(req["targets"])*band["repeats"]):
                value = worker()
                result = dict(result=value, outcome="done", emission=dict(document={}, metadata={}),
                              code="delivered", effects=dict(store=dict(before=value-1, after=value)))
                rows.append(dict(id=pin([run, side, i, j]), operation=op, input_sha256=pin(req["targets"][op]),
                                 start_us=j*band["seconds"]*1000000//band["repeats"], elapsed_us=10000, status="ok", response=result))
            points = [dict(offset=t, cpu_pct=1, handles=1, tasks=1, queue=1, memory_bytes=1, connections=1)
                      for t in range(band["seconds"]+1)]
            windows.append(dict(name=band["name"], samples=rows, resources=points))
            time.sleep(band["seconds"])
        return dict(side=side, run_id=run, origin=start, complete=True, stop="completed", windows=windows,
                    version=req["versions"][side], snapshot=pin(before), environment=req["environment"])
    ledger = json.loads(db.read_bytes()) if db.exists() else {}
    rows = {}
    for k, v in req["jobs"].items():
        result = [worker() for _ in range(2 if v["kind"] in ("concurrency", "idempotency") else 1)]
        ledger[k] = dict(id=pin([run, k]), before=before, snapshot=before, commits=0, effects=[], unexpected=[])
        if v["kind"] == "security":
            result = ["denied"]
        rows[k] = dict(id=pin([run, k]), input_sha256=pin(v["input"]), results=result,
                       intervals=([[0, 3], [2, 4]] if v["kind"] == "concurrency" else
                                  [[i, i+1] for i in range(len(result))]),
                       overlap_us=int(v["kind"] == "concurrency"),
                       injected=v["fault"], recovery_ms=1)
        if v["fault"]:
            Path("recovery.json").write_text(json.dumps({k: dict(id=pin([run, k]), restored=True,
                                                                pending=[], residual=[])}))
    db.write_text(json.dumps(ledger))
    return rows


print(json.dumps(main(json.load(sys.stdin))))

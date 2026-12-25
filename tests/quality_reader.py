"""Isolated worker test ledger reader."""
import json
import sys
from pathlib import Path

req = json.load(sys.stdin)
file = "recovery.json" if req["action"] == "verify_recovery" else "results.json"
print(json.dumps(dict(run_id=req["run_id"], reader="audit readback", rows=json.loads(Path(file).read_bytes()))))

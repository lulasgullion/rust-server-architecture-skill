"""Read-only consumer ledger for the synthetic worker. Never invokes the writer."""
import json
from pathlib import Path
import sys

request = json.load(sys.stdin)
records = json.loads(Path("worker-ledger.json").read_bytes())
rows = {}
for k, observation in records.items():
    if observation["run"] != request["run_id"]:
        raise ValueError("stale worker ledger")
    rows[k] = dict(observation["delivery"], before=observation["before"],
                   snapshot=observation["after"], effects=observation["delivery"]["response"].get("effects", []),
                   state="completed", forbidden_effects=[])
print(json.dumps(dict(reader="worker observer", run_id=request["run_id"], rows=rows)))

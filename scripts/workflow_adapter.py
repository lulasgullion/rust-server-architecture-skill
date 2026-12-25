"""Reference adapter for independently exported native results. Does not execute record content."""
from pathlib import Path
import json
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate_checks import digest, read, safe_path
from workflow_evidence import sha


def capture(root, gate, phase, challenge, instructions):
    path = safe_path(root, gate+"/"+phase+".json")
    row = read(path)
    if phase == "plan":
        files = [row["inputs"]]
    elif phase == "collect":
        files = {v["file"] for v in row["deliveries"].values()}
    else:
        files = [row["evidence"]]
    return dict(challenge=challenge, record=sha(path), instructions=digest(instructions),
                observations={p: sha(safe_path(root, p)) for p in sorted(files)})


if __name__ == "__main__":
    request = json.load(sys.stdin)
    print(json.dumps(capture(Path(request["root"]), request["gate"], request["phase"],
                             request["challenge"], request["instructions"])))

"""Run the pinned method implementations outside the orchestrator and compare replay."""
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))

from gate_checks import digest, encode, require, unique


def replay(stage, payload, expected):
    result = subprocess.run([sys.executable,"-I","-B","-X","utf8",str(Path(__file__).resolve()),stage],
                            input=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode(),
                            capture_output=True,timeout=120)
    require(result.returncode==0, "method execution failed "+stage+" "+result.stderr.decode("utf8","replace")[-600:])
    require(digest(json.loads(result.stdout,object_pairs_hook=unique))==digest(expected),
            "divergent method outputs "+stage)


if __name__ == "__main__":
    stage = sys.argv[1]
    payload = json.loads(sys.stdin.buffer.read(),object_pairs_hook=unique)
    if stage=="2":
        import engineering_methods
        c = SimpleNamespace(**payload,out={})
        c.src = {k:bytes.fromhex(v) for k,v in c.src.items()}
        engineering_methods.run(c)
        result = c.out
    else:
        from delivery_methods import execute
        result = execute(stage,**payload)
    sys.stdout.buffer.write(encode(result).encode())

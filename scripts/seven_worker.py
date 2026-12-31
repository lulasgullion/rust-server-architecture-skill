"""Run the pinned method implementations outside the orchestrator and compare replay."""
import json
from contextvars import ContextVar
from functools import wraps
import hashlib
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))

from gate_checks import digest, encode, require, unique


_verified = ContextVar("verified_workers",default=None)


def within_command(fn):
    """Never reuse evidence between commands, snapshots, policies or methods."""
    @wraps(fn)
    def run(*args,**kwargs):
        token = _verified.set(set())
        try:
            return fn(*args,**kwargs)
        finally:
            _verified.reset(token)
    return run


def replay(stage, payload, expected):
    cache = _verified.get()
    if cache is not None:
        scripts = Path(__file__).resolve().parent
        modules = {f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in scripts.glob("*.py")}
        key = digest([stage,modules,payload,expected])
        if key in cache:
            return
    result = subprocess.run([sys.executable,"-I","-B","-X","utf8",str(Path(__file__).resolve()),stage],
                            input=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode(),
                            capture_output=True,timeout=120)
    require(result.returncode==0, "method execution failed "+stage+" "+result.stderr.decode("utf8","replace")[-600:])
    require(digest(json.loads(result.stdout,object_pairs_hook=unique))==digest(expected),
            "divergent method outputs "+stage)
    if cache is not None:
        cache.add(key)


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

"""Execute loopback acceptance probes in a private process and verify their raw responses."""
import http.client
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))

from gate_checks import digest, encode, fields, require, string, unique
from requirements import dump, sha


def probe(method,path,status,code,data=None,body=None,**extra):
    return dict(method=method,path=path,status=status,code=code,data=data,body=body,**extra)


HEALTH = {
    "C1":probe("GET","/health",200,"OK",{"status":"ok"}),
    "C2":probe("POST","/health",405,"METHOD_NOT_ALLOWED"),
    "C404":probe("POST","/v1/probe",404,"NOT_FOUND"),
}


def observe(script, payload):
    result = subprocess.run([sys.executable,"-I","-X","utf8","-B",str(script)],cwd=script.parent,input=dump(payload),
                            capture_output=True,timeout=60)
    require(result.returncode==0,"V04 independent observation failed "+script.name)
    return json.loads(result.stdout,object_pairs_hook=unique)


def request(port,case):
    conn = http.client.HTTPConnection("127.0.0.1",port,timeout=10)
    headers = {"Content-Type":"application/json"}
    for key,var in case.get("headers",{}).items():
        require(var in os.environ and os.environ[var],"V02 missing test environment variable "+var)
        headers[key] = os.environ[var]
    body = case["body"]
    start = time.perf_counter_ns()
    try:
        conn.request(case["method"],case["path"],None if body is None else encode(body).encode(),headers)
        response = conn.getresponse()
        content = response.read(2**20+1)
        require(len(content)<=2**20, "V03 response exceeds 1 MiB")
        names = ("Content-Type","Cache-Control","X-Request-Id","Allow")
        return dict(status=response.status,headers={k:response.getheader(k) for k in names},
                    body=content.decode(),elapsed_ns=time.perf_counter_ns()-start)
    finally:
        conn.close()


def shutdown(proc):
    if os.name=="nt":
        # The worker and this service are the only two clients of our hidden console.
        import ctypes
        kernel = ctypes.WinDLL("kernel32")
        clients = (ctypes.c_uint32*3)()
        n = kernel.GetConsoleProcessList(clients,3)
        require(n==2 and set(clients[:n])=={os.getpid(),proc.pid},"S08 expected a private console")
        signal.signal(signal.SIGINT,lambda *_:None)
        require(kernel.GenerateConsoleCtrlEvent(0,0),"S08 Ctrl+C not delivered")
    else:
        proc.send_signal(signal.SIGINT)
    return proc.wait(timeout=12)


def worker(exe, suite, observer):
    env = dict(os.environ,SERVICE_BIND_ADDR="127.0.0.1:0")
    def rejects(value):
        cp = subprocess.run([exe],env=dict(env,SERVICE_BIND_ADDR=value),capture_output=True,timeout=10)
        require(cp.returncode!=0 and cp.stderr,"S02 invalid configuration accepted")
        return dict(status=cp.returncode,diagnostic=cp.stderr.decode("utf8","replace")[:500])
    result = dict(id=uuid.uuid4().hex,binary=sha(exe.read_bytes()),invalid=rejects("invalid-address"),calls={})
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen([exe],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=err)
        try:
            lines = []
            def drain():
                for line in proc.stdout:
                    if not lines:
                        lines.append(line.decode().strip())
            thread = threading.Thread(target=drain,daemon=True)
            thread.start()
            deadline = time.monotonic()+15
            while not lines and proc.poll() is None and time.monotonic()<deadline:
                time.sleep(.02)
            require(lines and re.fullmatch(r"Listening on 127\.0\.0\.1:\d+",lines[0]),"S01 isolated startup failed")
            port = int(lines[0].split(":")[-1])
            result.update(listener=lines[0],pid=proc.pid,conflict=rejects(f"127.0.0.1:{port}"))
            for cid,case in suite.items():
                payload = dict(run=result["id"],case=cid,port=port)
                external = case.get("observe")
                try:
                    before = observe(observer,dict(payload,action="before")) if external else None
                    raw = request(port,case)
                    after = observe(observer,dict(payload,action="after",response=raw)) if external else None
                finally:
                    clean = observe(observer,dict(payload,action="cleanup")) if external else None
                result["calls"][cid] = dict(request=digest(case),response=raw,before=before,after=after,cleanup=clean)
            require(proc.poll() is None,"S08 exited before shutdown")
            result["exit"] = shutdown(proc)
            thread.join(2)
            with socket.socket() as sock:
                sock.settimeout(2)
                result["closed"] = sock.connect_ex(("127.0.0.1",port))!=0
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            proc.stdout.close()
    return result


def execute(binary, suite, observer=None):
    with tempfile.TemporaryDirectory(prefix="run-") as tmp:
        exe = Path(tmp)/("service.exe" if os.name=="nt" else "service")
        exe.write_bytes(binary)
        exe.chmod(0o700)
        opts = {}
        if os.name=="nt":
            start = subprocess.STARTUPINFO()
            start.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            start.wShowWindow = 0
            opts.update(creationflags=subprocess.CREATE_NEW_CONSOLE,startupinfo=start)
        call = subprocess.run([sys.executable,"-I","-X","utf8","-B",str(Path(__file__).resolve()),str(exe)],
            input=dump(dict(suite=suite,observer=str(observer) if observer else None)),cwd=tmp,
            capture_output=True,timeout=90+len(suite)*200,**opts)
        require(call.returncode==0,"S01 service observation failed "+call.stderr.decode("utf8","replace")[-650:])
        return json.loads(call.stdout,object_pairs_hook=unique)


def validate(run,binary,suite):
    require(run["binary"]==sha(binary) and re.fullmatch("[0-9a-f]{32}",run["id"]) and run["pid"]>0 and
            re.fullmatch(r"Listening on 127\.0\.0\.1:\d+",run["listener"]),"S01 startup binding")
    for key in ("invalid","conflict"):
        require(run[key]["status"]!=0 and string(run[key]["diagnostic"]),"S02 missing rejection "+key)
    require(run["exit"]==0 and run["closed"] is True,"S08 graceful shutdown or port release failed")
    fields(run["calls"],suite)
    ids,observations = set(),{}
    for cid,expected in suite.items():
        call = run["calls"][cid]
        raw = call["response"]
        headers = raw["headers"]
        require(call["request"]==digest(expected) and raw["status"]==expected["status"] and
                0<raw["elapsed_ns"]<=10**10,"S03 wrong status or deadline "+cid)
        body = json.loads(raw["body"], object_pairs_hook=unique)
        fields(body,["code","message","request_id"]+(["data"] if expected["status"]<300 else []))
        require(string(body["message"]) and body["code"]==expected["code"] and
                encode(body.get("data"))==encode(expected["data"]),"S04 response mismatch "+cid)
        require(len(body["message"])<=160 and not re.search(
            r"(?i)(traceback|backtrace|panicked at|password=|secret=|\.rs:\d+|[\r\n])",body["message"]),
            "S04 internal diagnostic "+cid)
        rid = body["request_id"]
        require(rid==headers["X-Request-Id"] and str(uuid.UUID(rid))==rid and uuid.UUID(rid).version==4 and
                rid not in ids,"S05 invalid or reused request ID "+cid)
        ids.add(rid)
        require(headers["Cache-Control"]=="no-store" and
                headers["Content-Type"].split(";")[0]=="application/json","S06 response protocol "+cid)
        if cid=="C2":
            require("GET" in re.split(r",\s*",headers["Allow"] or ""),"S07 missing Allow GET")
        if expected.get("observe"):
            before,after,cleanup = (call[k] for k in ("before","after","cleanup"))
            for k,obs in (("before",before),("after",after),("cleanup",cleanup)):
                require(obs["action"]==k and obs["run"]==run["id"] and obs["case"]==cid and
                        obs["instance"]==before["instance"] and string(obs["instance"]) and
                        obs["isolated"] is True and obs["state"] is not None,"V04 observation binding "+cid)
                fields(obs["dependencies"],expected["dependencies"])
                for dep,item in obs["dependencies"].items():
                    require(item["real"] is True and string(item["version"]) and string(item["identity"]) and
                            item["identity"]==before["dependencies"][dep]["identity"] and
                        item["version"]==before["dependencies"][dep]["version"],"V05 dependency "+dep)
            require(after["request_id"]==rid and after["effects"]==expected["effects"] and
                    after["verified"] is True and cleanup["state"]==before["state"] and
                    (after["state"]!=before["state"])==bool(expected["effects"]),"V06 changed effects "+cid)
        observations[cid] = dict(status=raw["status"],code=body["code"],request_id=rid,elapsed_ns=raw["elapsed_ns"])
    return observations


if __name__=="__main__":
    data = json.load(sys.stdin.buffer,object_pairs_hook=unique)
    path = Path(data["observer"]) if data["observer"] else None
    sys.stdout.buffer.write(dump(worker(Path(sys.argv[1]),data["suite"],path)))

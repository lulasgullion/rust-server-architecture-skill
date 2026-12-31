"""Bounded loopback sampling and independently verifiable state witnesses."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import uuid

from gate_checks import digest, fields, require, unique


def descriptors(data, plan):
    needs = {d for f in data["functional-requirements"].values()
             for d in (f["dependencies"] or (["state"] if f["effects"] else []))}
    choices = plan.get("witnesses",{})
    fields(choices,needs)
    for name,entry in choices.items():
        fields(entry,["kind","env","target"])
        require(entry["kind"] in ("sqlite","http","file") and re.fullmatch(r"TEST_[A-Z0-9_]+",entry["env"]),
                "D01 require isolated witness "+name)
        target = entry["target"]
        require((entry["kind"]=="sqlite" and re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*",target)) or
                (entry["kind"]=="http" and re.fullmatch(r"/[a-zA-Z0-9_/-]*",target)) or
                (entry["kind"]=="file" and target==""),"D01 invalid witness target "+name)
    return choices


def snapshot(spec,location=None):
    kind,key,target = (spec[k] for k in ("kind","env","target"))
    value = location or os.environ.get(key)
    require(value,"V04 missing isolated witness "+key)
    if kind=="http":
        require(value.isdecimal() and 0<int(value)<65536,"V05 loopback witness port")
        conn = http.client.HTTPConnection("127.0.0.1",int(value),timeout=5)
        try:
            conn.request("GET",target)
            response = conn.getresponse()
            raw = response.read(1048577)
            require(response.status==200 and 0<len(raw)<=1048576,"V05 independent GET failed")
            version = response.getheader("Server")
            require(version,"V05 version missing")
            instance = digest([kind,value,target,version])
        finally:
            conn.close()
    else:
        path = Path(value)
        require(path.is_absolute() and path.resolve()==path and path.is_file(),"V05 isolated file expected")
        instance = digest([kind,str(path),target])
        if kind=="file":
            require(path.stat().st_size<=2**24,"V05 file witness too large")
            raw = path.read_bytes()
            version = "bytes-v1"
        else:
            db = sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=3)
            try:
                db.execute("pragma query_only=ON")
                require(db.execute("pragma quick_check").fetchone()==("ok",),"V05 failed SQLite consistency check")
                require(db.execute("SELECT type FROM sqlite_master WHERE name=?",(target,)).fetchone()==("table",),
                        "V05 missing SQLite table")
                rows = db.execute('SELECT * FROM "' + target + '"').fetchmany(10001)
                require(len(rows)<=10000,"V05 isolate the test table")
                schema = db.execute("SELECT type,name,sql FROM sqlite_master WHERE tbl_name=? ORDER BY type,name",
                                    (target,)).fetchall()
                raw = repr((schema,sorted(repr(row) for row in rows))).encode()
                version = sqlite3.sqlite_version
            finally:
                db.close()
    return dict(kind=kind,identity=instance,version=version,sha256=hashlib.sha256(raw).hexdigest(),size=len(raw))


def check_witness(call,case,identities):
    expected = case["witnesses"]
    fields(call["independent"],["before","after","cleanup"])
    for part in call["independent"].values():
        fields(part,expected)
        for dep,row in part.items():
            fields(row,["identity","version","kind","sha256","size"])
            require(row["kind"]==expected[dep]["kind"] and row["version"] and
                    re.fullmatch("[a-f0-9]{64}",row["identity"]) and re.fullmatch("[a-f0-9]{64}",row["sha256"])
                    and row["size"]>=0 and identities.setdefault(dep,(row["identity"],row["version"]))==
                    (row["identity"],row["version"]),"V05 inconsistent independent witness "+dep)
    a,b,c = (call["independent"][k] for k in ("before","after","cleanup"))
    changed = {d for d in a if a[d]["sha256"]!=b[d]["sha256"]}
    require(a==c and changed==set(case["writes"]),"V06 independent effect or cleanup differs")


def profile(plan):
    custom = plan.get("load_profile",{})
    require(isinstance(custom,dict) and set(custom)<={"sustain_seconds","requests_per_client","p99_ms","hot_case"},
            "V07 unknown load target")
    seconds = custom.get("sustain_seconds",0)
    quota = custom.get("requests_per_client",24)
    limit = custom.get("p99_ms",10000)
    require(type(seconds) is int and 0<=seconds<=3600 and type(quota) is int and 1<=quota<=5000 and
            type(limit) in (int,float) and 0<limit<=10000 and quota>seconds,
            "V07 invalid soak duration, quota or tail threshold")
    return seconds,quota,limit,custom.get("hot_case")


def window(load,n):
    targets = load["targets"]
    if n==1:
        targets = [*targets,*[load["hot"]]*len(targets)]
    count = max(load["per_client"],len(targets),load["quota"] if n==2 else 0)
    return targets,count


def workload(suite,plan):
    concurrency = plan.get("concurrency",1)
    require(1<=concurrency<=64,"V07 isolated runner supports 1..64 concurrent clients")
    # Only explicitly selected disposable fixtures can be replayed under load.
    targets = [cid for cid,v in suite.items() if v["status"]<300 and
               (v.get("isolated_load") or not v.get("observe") and not v.get("effects"))]
    if "peak_rps" in plan:
        features = {v["feature"] for v in suite.values() if v.get("feature")}
        targets = [cid for cid in targets if suite[cid].get("feature")]
        require(features and {suite[cid]["feature"] for cid in targets}==features,
                "V07 missing safe load targets")
    require(targets,"V07 no safe load targets")
    seconds,quota,limit,hot = profile(plan)
    rate = max(plan.get("instance_rps",0),plan.get("peak_rps",0)*100/
               (plan.get("instances",1)*(100-plan.get("reserve_percent",0))))
    require(not seconds or concurrency*max(quota,len(targets),math.ceil(24/concurrency),4)>seconds*rate,
            "V07 impossible sustained throughput at requested quota")
    require(hot is None or hot in targets,"V07 unknown hot target")
    require(max(len(targets)*2,quota)*concurrency<=150000,"V07 bounded client budget exceeded")
    return dict(clients=concurrency,targets=sorted(targets),rounds=3,hot=hot or min(targets),
                sustain_seconds=seconds,quota=quota,p99_ms=limit,
                per_client=max(4,math.ceil(24/concurrency),len(targets)))


def exercise(port,suite,plan,request,run,observe,observer):
    isolated = {k:v for k,v in suite.items() if v.get("isolated_load")}
    if not isolated:
        return dict(windows=collect(port,suite,plan,request))
    base = dict(run=run,port=port,cases=sorted(isolated))
    specs = {d:item for v in isolated.values() for d,item in v["witnesses"].items()}
    def readback():
        return {k:snapshot(v) for k,v in specs.items()}
    independent = {}
    try:
        observe(observer,dict(base,action="load_before"))
        independent["before"] = readback()
        windows = collect(port,suite,plan,request)
        independent["after"] = readback()
        ids = [item["response"]["headers"]["X-Request-Id"] for row in windows for item in row["samples"]
               if item["case"] in isolated]
        receipt = observe(observer,dict(base,action="load_after",request_ids=ids))
    finally:
        observe(observer,dict(base,action="load_cleanup"))
        independent["cleanup"] = readback()
    return dict(windows=windows,load_witness=dict(independent=independent,receipt=receipt))


def check_load_witness(run,suite):
    isolated = {k:v for k,v in suite.items() if v.get("isolated_load")}
    if not isolated:
        require("load_witness" not in run,"V07 unexpected load record")
        return
    record = run["load_witness"]
    check_witness(record,dict(witnesses={d:v for row in isolated.values() for d,v in row["witnesses"].items()},
                              writes=sorted({k for v in isolated.values() for k in v["writes"]})))
    ids = [item["response"]["headers"]["X-Request-Id"] for row in run["windows"] for item in row["samples"]
           if item["case"] in isolated]
    require(record["receipt"]==dict(run=run["id"],cases=sorted(isolated),verified=True,request_ids=ids),
            "V07 missing batch readback")


def collect(port,suite,plan,request):
    load = workload(suite,plan)
    rounds = []
    clients = load["clients"]
    targets = load["targets"]
    with ThreadPoolExecutor(max_workers=clients) as pool:
        for n in range(load["rounds"]):
            targets,count = window(load,n)
            start = time.perf_counter_ns()
            ready = threading.Barrier(clients,timeout=15)
            def series(i):
                ready.wait()
                items = []
                for j in range(count):
                    if n==2 and load["sustain_seconds"]:
                        deadline = start+int(load["sustain_seconds"]*1e9*j/(count-1))
                        time.sleep(max(0,(deadline-time.perf_counter_ns())/1e9))
                    cid = targets[(i+j+n)%len(targets)]
                    t = time.perf_counter_ns()-start
                    raw = request(port,suite[cid])
                    items.append(dict(client=i,case=cid,at=t,response=raw))
                return items
            samples = sum(pool.map(series,range(clients)),[])
            rounds.append(dict(duration_ns=time.perf_counter_ns()-start,samples=samples))
    return rounds


def percentile(values,p):
    require(values and all(type(v) in (int,float) and math.isfinite(v) for v in values),"V07 invalid samples")
    return sorted(values)[math.ceil(p*len(values)/100)-1]


def analyze(suite,plan,rounds,ids):
    load = workload(suite,plan)
    require(len(rounds)==load["rounds"],"V07 missing load rounds")
    records,latencies = [],{}
    targets = load["targets"]
    for n,row in enumerate(rounds):
        targets,count = window(load,n)
        elapsed = row["duration_ns"]
        require(type(elapsed) is int and elapsed>0,"V07 invalid window")
        times = [0]*load["clients"]
        intervals = []
        require(len(row["samples"])==count*len(times),"V07 short load run")
        for k,item in enumerate(row["samples"]):
            i,j = divmod(k,count)
            cid = targets[(i+j+n)%len(targets)]
            require(item["case"]==cid and item["client"]==i and item["at"]>=times[i],"V07 load order")
            if n==2 and load["sustain_seconds"]:
                scheduled = int(load["sustain_seconds"]*1e9*j/(count-1))
                require(scheduled<=item["at"]<=scheduled+10**9,"V07 unsustained window")
            case,raw = suite[cid],item["response"]
            times[i] = item["at"]+raw["elapsed_ns"]
            require(0<raw["elapsed_ns"]<=10**10 and times[i]<=elapsed and raw["status"]==case["status"],
                    "V07 sample status or time "+cid)
            intervals.extend([(item["at"],1),(times[i],-1)])
            rid = raw["headers"]["X-Request-Id"]
            require(rid not in ids and uuid.UUID(rid).version==4 and raw["headers"]["Cache-Control"]=="no-store",
                    "V07 sample identity "+cid)
            if not case.get("empty"):
                body = json.loads(raw["body"],object_pairs_hook=unique)
                from delivery_runtime import match_data
                fields(body,["code","message","request_id","data"])
                require(body["request_id"]==rid and body["code"]==case["code"] and match_data(case,body["data"]) and
                        raw["headers"]["Content-Type"].split(";")[0]=="application/json",
                        "V07 sample content "+cid)
            else:
                require(not raw["body"],"V07 unexpected body")
            ids.add(rid)
            latencies.setdefault(cid,[]).append(raw["elapsed_ns"])
        rate = len(row["samples"])*10**9/elapsed
        require(rate>=plan.get("instance_rps",0) and rate*plan.get("instances",1)*(100-plan.get("reserve_percent",0))
                >=100*plan.get("peak_rps",0),"V07 measured capacity below plan")
        tail = percentile([v["response"]["elapsed_ns"] for v in row["samples"]],99)
        require(tail<=load["p99_ms"]*10**6,"V07 window tail exceeded")
        active = peak = 0
        for _,delta in sorted(intervals):
            active += delta
            peak = max(peak,active)
        records.append(dict(observed_parallel=peak,profile=("steady","hot","sustained")[n],count=len(row["samples"]),
                            rps=rate,duration_ns=elapsed,p99_ns=tail))
    require(set(latencies)==set(load["targets"]) and all(percentile(v,99)<=load["p99_ms"]*10**6
             for v in latencies.values()),"V07 missing case or tail latency exceeded")
    return dict(load=load,windows=records,by_case={k:dict(p95_ns=percentile(v,95),p99_ns=percentile(v,99),
                max_ns=max(v),count=len(v)) for k,v in latencies.items()})

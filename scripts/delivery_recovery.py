"""Run destructive drills only through project-owned isolated recovery adapters."""
from gate_checks import digest, fields, require, safe_path, string
import delivery_runtime as live
import delivery_samples as samples
from contextlib import closing
from pathlib import Path
from requirements import sha
import os
import shutil
import sqlite3
import tempfile
import time

STEPS = ("backup","apply","restore","legacy")


def targets(plan,suite):
    specs = plan.get("witnesses",{})
    migrations = {p for p in plan["shared_files"] if p.startswith("migrations/")}
    migrations.update(p for f in plan["interfaces"].values() for p in f["anchors"] if p.startswith("migrations/"))
    operations = plan.get("operations",{})
    writes = {k for row in suite.values() for k in row.get("writes",[])}
    if not (migrations or writes):
        return {}
    if not specs:
        raise ValueError("H07 migrations require an independent witness")
    fields(operations,["backup","restore","readiness","migrations","drill"])
    for key in ("backup","restore","readiness"):
        string(operations[key])
    fields(operations["migrations"],migrations)
    for instruction in operations["migrations"].values():
        string(instruction)
    drill = operations["drill"]
    fields(drill,["targets","timeout_s"])
    if not migrations:
        specs = {k:specs[k] for k in writes}
    chosen = drill["targets"]
    require(isinstance(chosen,list) and set(chosen)==set(specs) and len(chosen)==len(specs)
            and chosen and {"acceptance/recovery.py","acceptance/legacy.py"}<=set(plan["shared_files"]),
            "H07 recovery requires independently observable isolated targets and adapter")
    require(type(drill["timeout_s"]) is int and 1<=drill["timeout_s"]<=60,"H07 invalid recovery timeout")
    return specs


def check_targets(initial,calls,specs):
    actual = {k:v for c in calls.values() for k,v in c.get("independent",{}).get("cleanup",{}).items() if k in specs}
    require(initial==actual,"H07 drill target differs from verified dependency")


def check_receipt(plan,record,specs,action):
    row = record["steps"][action]
    run = record["run"]
    receipt = row["receipt"]
    fields(receipt,["action","run","isolated","observed","backup","migrations"])
    require(receipt["action"]==action and receipt["run"]==run and receipt["isolated"] is True and
            (receipt["backup"]=={k:v["image"] for k,v in record["images"].items()} if action!="legacy" else receipt["backup"] is None) and
            receipt["migrations"]==sorted(plan["operations"]["migrations"]),"H07 recovery receipt "+action)
    fields(row["states"],specs)
    require(receipt["observed"]=={k:v["sha256"] for k,v in row["states"].items()},
            "H07 adapter readback drift "+action)


def capture(plan,project,run,suite,calls):
    specs = targets(plan,suite)
    if not specs:
        return {}
    adapter = safe_path(project,"acceptance/recovery.py")
    legacy = safe_path(project,"acceptance/legacy.py")
    require(legacy.read_bytes()!=adapter.read_bytes(),"H07 independent legacy reader required")
    def read():
        return {key:samples.snapshot(spec) for key,spec in specs.items()}
    record = dict(run=run,initial=read(),steps={})
    check_targets(record["initial"],calls,specs)
    limit = plan["operations"]["drill"]["timeout_s"]
    with tempfile.TemporaryDirectory(prefix="recovery-") as tmp:
        directory = Path(tmp).resolve()
        images = {}
        for index,(key,spec) in enumerate(sorted(specs.items())):
            image = directory/f"backup-{index}"
            images[key] = str(image)
            if spec["kind"]=="http":
                continue
            source = Path(os.environ[spec["env"]])
            if spec["kind"]=="file":
                shutil.copyfile(source,image)
            else:
                with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as db:
                    with closing(sqlite3.connect(image)) as copy:
                        db.backup(copy)
        def inspect():
            result = {}
            for key,path in images.items():
                image = safe_path(directory,Path(path).name)
                require(image.is_file(),"H07 absent backup")
                spec = specs[key]
                observed = (sha(image.read_bytes()) if spec["kind"]=="http" else
                            samples.snapshot(spec,str(image))["sha256"])
                require(observed==record["initial"][key]["sha256"],"H07 inconsistent backup "+key)
                result[key] = dict(content=observed,image=sha(image.read_bytes()),size=image.stat().st_size)
            return result
        def step(action):
            start = time.perf_counter_ns()
            payload = dict(run=run,action=action,targets=sorted(specs),operations=plan["operations"])
            if action!="legacy":
                payload["images"] = images
            receipt = live.observe(legacy if action=="legacy" else adapter,payload,timeout=limit)
            record["steps"][action] = dict(start=start,receipt=receipt,states=read(),end=time.perf_counter_ns())
        armed = False
        try:
            step("backup")
            require(record["steps"]["backup"]["states"]==record["initial"],"H07 backup changed baseline")
            record["images"] = inspect()
            check_receipt(plan,record,specs,"backup")
            backup = record["steps"]["backup"]
            require(0<backup["end"]-backup["start"]<=limit*10**9,"H10 backup timeout")
            armed = True
            step("apply")
        finally:
            if armed or read()!=record["initial"]:
                step("restore")
                require(record["steps"]["restore"]["states"]==record["initial"],"H07 cleanup failed")
        require(inspect()==record["images"],"H07 modified backup")
        try:
            step("legacy")
        finally:
            if read()!=record["initial"]:
                step("restore")
                require(read()==record["initial"],"H10 legacy reader cleanup failed")
                raise ValueError("H10 legacy reader modified restored data")
    return record


def verify(plan,record,run,calls,suite):
    specs = targets(plan,suite)
    if not specs:
        require(record=={},"H07 unexpected drill")
        return dict(applicable=False,reason="no external state or migrations")
    fields(record,["run","initial","steps","images"])
    fields(record["steps"],STEPS)
    initial = record["initial"]
    fields(initial,specs)
    require(record["run"]==run,"H07 stale recovery proof")
    check_targets(initial,calls,specs)
    fields(record["images"],specs)
    for k,img in record["images"].items():
        require(img["content"]==initial[k]["sha256"] and len(img["image"])==64 and img["size"]>=0,
                "H07 missing backup data "+k)
        if specs[k]["kind"]!="sqlite":
            require(img["image"]==img["content"],"H07 inconsistent file image")
    elapsed = {}
    end = 0
    for action in STEPS:
        row = record["steps"][action]
        check_receipt(plan,record,specs,action)
        elapsed[action] = row["end"]-row["start"]
        require(end<=row["start"] and 0<elapsed[action]<=plan["operations"]["drill"]["timeout_s"]*10**9,
                "H07 recovery time "+action)
        end = row["end"]
        if action=="apply":
            for k,v in row["states"].items():
                require(v["identity"]==initial[k]["identity"] and v["kind"]==initial[k]["kind"] and
                        v["version"]==initial[k]["version"] and v["sha256"]!=initial[k]["sha256"],
                        "H07 unchanged recovery exercise "+k)
        else:
            require(row["states"]==initial,"H07 data not restored "+action)
    return dict(applicable=True,run=run,elapsed_ns=elapsed,targets=initial,proof=digest(record))

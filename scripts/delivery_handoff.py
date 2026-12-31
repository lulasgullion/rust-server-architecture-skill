"""Rebuild the actual, complete handoff archive and rehearse the recovery baseline."""
from pathlib import Path
import tempfile

import delivery_build as rust
import delivery_runtime as live
import delivery_recovery as recovery
from delivery_model import load_plan,measure,quality
from gate_checks import digest, fields, read, require, safe_path
from requirements import dump, sha


def verify(ctx,packet,folder=None):
    blob = packet["project.zip"] if folder is None else safe_path(folder,"project.zip").read_bytes()
    require(blob==packet["project.zip"],"H08 installed archive drift")
    tree = rust.unpack(blob)
    require(dump(rust.hashes(tree))==packet["delivery-manifest.json"] and
            all(tree.get(p)==v for p,v in ctx.files.items()),"H02 archive differs")
    if folder is None:
        with tempfile.TemporaryDirectory(prefix="handoff-") as tmp:
            unpacked = Path(tmp).resolve()
            rust.native.materialize(unpacked,tree)
            require(rust.export(unpacked)==tree,"H03 extraction drift")
            build,exe = rust.build(rust.export(unpacked),ctx.app)
            require(exe==ctx.binary,"H04 extracted project is not reproducible")
            observer = safe_path(unpacked,"acceptance/observer.py") if any(
                v.get("observe") for v in ctx.suite.values()) else None
            run = live.execute(exe,ctx.suite,observer,load_plan(ctx))
            metrics = dict(runtime=run)
            measure(ctx,unpacked,metrics)
            metrics.pop("runtime")
            drill = recovery.capture(ctx.plan,unpacked,run["id"],ctx.suite,run["calls"]) if ctx.plan else {}
            require(rust.export(unpacked)==tree,"H03 extracted project was modified")
            old = safe_path(ctx.root,"engineering/logs/a.bin").read_bytes()
            rollback = live.execute(old,live.HEALTH)
            record = dict(metrics=metrics,drill=drill,build=build,runtime=run,rollback=rollback,archive=sha(blob))
    else:
        record = read(safe_path(folder,"archive-proof.json"))
    fields(record,["metrics","drill","build","runtime","rollback","archive"])
    drill = recovery.verify(ctx.plan or {"interfaces":{},"shared_files":[]},record["drill"],
                            record["runtime"]["id"],record["runtime"]["calls"],ctx.suite)
    require(record["archive"]==sha(blob),"H03 unbound archive proof")
    tests = rust.verify(record["build"],ctx.binary,tree,ctx.app)
    require(set(tests)==set(ctx.past["7"]["tests"]),"H05 archive test inventory mismatch")
    observed,_ = live.lifecycle(record["runtime"],ctx.binary,ctx.suite,load_plan(ctx))
    require(set(record["metrics"])<={"measure","trials"},"H06 unexpected metrics")
    budgets = quality(ctx,dict(record["metrics"],runtime=record["runtime"]),observed)
    live.lifecycle(record["rollback"],ctx.initial,live.HEALTH)
    ids = {item["id"] for key in ("runtime","rollback") for item in (record[key],record[key]["restart"])}
    require(len(ids)==4 and ctx.ids.isdisjoint(ids),"H06 reused archive or rollback run")
    packet["archive-proof.json"] = dump(record)
    packet["archive-verification.json"] = dump(dict(archive=sha(blob),manifest=digest(rust.hashes(tree)),
        drill=drill,quality=budgets,tests=sorted(tests),cases=sorted(ctx.suite),binary=sha(ctx.binary),restored=sha(ctx.initial),
        independent_runs=sorted(ids),proof=sha(packet["archive-proof.json"]),production=False))

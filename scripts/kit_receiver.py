"""Rebuild and re-run the exact G14 handoff in an empty temporary directory."""
from copy import copy
from datetime import datetime, timezone
from pathlib import Path
import secrets
import sys
import tempfile
from zipfile import ZipFile

from gate_checks import digest, fields, read, require, safe_path, string, timestamp
from gate_contracts import outside, same
import release
import release_model
import release_runner as engine
import workflow_process
from workflow_evidence import sha, verify_signature


BASE = "evidence/receiver/"
RECEIPT = BASE + "receipt.data"


def inspect(ctx, proof, parties):
    receipt = read(proof.add(RECEIPT))
    fields(receipt, "receiver kit run_id version started ended build".split())
    receiver, run = string(receipt["receiver"]), string(receipt["run_id"])
    same([receiver, receipt["kit"], receipt["version"]],
         [parties["receiver"]["id"], ctx.release_kit["sha256"], ctx.release_config["version"]], "receiver scope")
    require(receiver not in (ctx.plans["G14"]["owner"], ctx.release_receipt["observer"],
                              ctx.release_config["scope"]["rollback_owner"]), "receiver must be independent")
    used = {ctx.release_run, ctx.release_run+"-before", ctx.release_run+"-after", *ctx.seen_runs,
            *ctx.batch_runs, *ctx.execution_ids}
    require(not {run, run+"-before", run+"-after"}.intersection(used), "reused receiver run")
    start = timestamp(receipt["started"])
    require(timestamp(ctx.release_record["verified_at"]) <= start <= timestamp(receipt["ended"]),
            "receiver must rerun after original review")
    cfg, raw = ctx.release_config, receipt["build"]
    fields(raw, "run_id version source action command exit_code stdout stderr artifact".split())
    require(type(raw["stdout"]) is str and type(raw["stderr"]) is str, "receiver build log")
    same(dict(raw, stdout="", stderr=""), dict(run_id=run+"-build", version=cfg["version"],
         source=cfg["manifest"]["source"], action="build", command=cfg["build"], exit_code=0,
         stdout="", stderr="", artifact=cfg["manifest"]["artifact"]), "receiver clean build")
    record = dict(ctx.release_record, run_id=run, at=receipt["ended"], collector=receiver)
    results = release.replay_actions(copy(ctx), proof, record, receiver, proof.add, start, BASE,
                                     sha(safe_path(ctx.root, engine.CONFIG)))
    return dict(receipt=digest(receipt), project=digest(ctx.project), kit=receipt["kit"],
                receiver=receiver, run_id=run, results=digest(results),
                files=digest({k:v for k,v in proof.files.items() if k.startswith(BASE)}))


def verify(ctx, proof, parties):
    statement = inspect(ctx, proof, parties)
    if ctx.mode == "personal":
        return statement
    attested = outside(ctx, "signature-G14-receiver")
    fields(attested, ("statement", "signature"))
    same(attested["statement"], digest(statement), "stale receiver signature")
    verify_signature(parties["receiver"], ["receive", statement], attested["signature"])
    return statement


def receive(ctx, pin, parties):
    """Only called on explicit isolated execution. Never reuse the sender's working tree."""
    from refactor import write
    kit = safe_path(ctx.root, release.KIT)
    same(pin, ctx.release_kit["sha256"], "approved kit")
    run = secrets.token_hex(16)
    cfg = ctx.release_config
    started = datetime.now(timezone.utc).isoformat()
    dest = ctx.root / BASE
    require(not dest.exists() and dest.resolve() == dest, "fresh receiver directory required")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        staged = root/"kit.zip"
        staged.write_bytes(kit.read_bytes())
        same(sha(staged), pin, "transferred kit")
        with ZipFile(staged) as archive:
            for name in archive.namelist():
                require(not any(c in name for c in "\\:") and all(p not in ("", ".", "..") for p in name.split("/"))
                        and root in (root/name).resolve().parents, "unsafe archive path")
            archive.extractall(root)
        src, log, out = root/"src", root/"build.json", root/"logs"
        py = [sys.executable, "-I", "-B", "-X", "utf8"]
        batch = root / cfg["base"] / "run_batch.py"
        def execute(*args):
            result = workflow_process.run([*py, *args], root, outside(ctx, "automation")["timeout_seconds"])
            result.check_returncode()
        execute(batch, "unpack", "--project", src)
        execute(batch, "build", "--project", src, "--run-id", run+"-build", "--output", log)
        same(sha(safe_path(src, cfg["artifact"])), cfg["manifest"]["artifact"], "receiver artifact")
        execute(root/"scripts/release/run_all.py", "--project", src, "--run-id", run,
                "--output", out, "--authorize-isolated")
        dest.mkdir()
        files = [k+".json" for k in engine.ACTIONS]
        files.extend(p+"/"+k for p in engine.REPLAYS.values() for k in release_model.REGRESSION)
        for rel in files:
            data = safe_path(out, rel).read_bytes()
            (dest/rel).parent.mkdir(parents=True, exist_ok=True)
            with (dest/rel).open("xb") as handle:
                handle.write(data)
        write(ctx.root/RECEIPT, dict(receiver=parties["receiver"]["id"], kit=pin, run_id=run,
              version=cfg["version"], started=started, ended=datetime.now(timezone.utc).isoformat(), build=read(log)))
    return dict(run_id=run, kit=pin, files=len(files))

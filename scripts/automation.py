"""Explicit, pinned automation for the refactor workflow. Reading reports never starts adapters."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

from gate_checks import Evidence, digest, encode, read, require, unique
from gate_contracts import outside, same
from gate_policy import PHASES, TASKS
from refactor import Audit, ERRORS, write
import skill_worker
import workflow_controls as controls
import workflow_evidence as ev
import workflow_process


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def exclusive(ctx):
    """OS lock is released even after a crash. The unfinished attempt still requires review."""
    lock = ctx.trust/"workflow.lock"
    require(lock.resolve() == lock, "linked workflow lock")
    with lock.open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def append(ctx, gate, events, row):
    path = ctx.root/ev.event_path(gate, len(events))
    require(path.resolve() == path, "linked event path")
    path.parent.mkdir(exist_ok=True, parents=True)
    mirror = ctx.trust/ev.checkpoint(gate, len(events))
    require(mirror.resolve() == mirror, "linked external checkpoint")
    mirror.parent.mkdir(exist_ok=True, parents=True)
    write(path, row)
    write(mirror, dict(event=digest(row)))
    events.append(row)


def sign(ctx, args, identity, body):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    require(args.key, "explicit separate signing key required")
    path = args.key.resolve(strict=True)
    require(all(p not in path.parents for p in (ctx.root, ctx.trust, args.project)), "store keys outside inputs")
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(path.read_text("ascii").strip()))
    signature = key.sign(encode(body).encode()).hex()
    ev.verify_signature(identity, body, signature)
    return signature


def approve(ctx, gate, args, cfg):
    role = args.role
    require(role, "select a signer")
    parties = ev.identities(ctx, gate, cfg)
    if role == "receiver":
        import kit_receiver
        require(gate == "G14" and ctx.release_kit, "approved G14 handoff required")
        statement = kit_receiver.inspect(ctx, Evidence(ctx.root), parties)
        body = ["receive", statement]
    else:
        statement = ctx.proposal
        require(statement and statement["gate"] == gate, "no validated statement")
        previous = None
        if role == "reviewer":
            first = outside(ctx, "signature-"+gate+"-collector")
            same(first["statement"], digest(statement), "collector approval")
            previous = first["signature"]
            ev.verify_signature(parties["collector"], ev.signed_payload("collector", statement,
                                parties["collector"]), previous)
        body = ev.signed_payload(role, statement, parties[role], previous)
    same(args.statement, digest(statement), "review the current statement digest before signing")
    signature = sign(ctx, args, parties[role], body)
    write(ctx.trust/f"signature-{gate}-{role}.json", dict(statement=digest(statement), signature=signature))
    return dict(gate=gate, signed=role, statement=digest(statement))


def execute(path, request, timeout):
    with tempfile.TemporaryDirectory() as scratch:
        return workflow_process.run([sys.executable, "-I", "-B", "-X", "utf8", path], scratch,
                                    timeout, encode(request).encode())


def decode(raw):
    result = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    encode(result)
    return result


def attempt(ctx, args, gate, phase, cfg, events, specs):
    require(args.authorize_isolated and args.adapter, "explicit --adapter and --authorize-isolated required")
    adapter = args.adapter.resolve(strict=True)
    same(ev.sha(adapter), cfg["adapter_sha256"], "authorized adapter")
    body = ev.challenge_body(ctx, gate, phase, events, cfg, secrets.token_hex(16))
    begin = dict(body, started=now())
    append(ctx, gate, events, begin)
    challenge = digest(begin)
    request = dict(root=str(ctx.root), policy=str(ctx.trust), project=str(args.project),
                   gate=gate, phase=phase, challenge=challenge, instructions=specs)
    stderr, code = b"", 1
    try:
        proc = execute(adapter, request, cfg["timeout_seconds"])
        stderr, code = proc.stderr, proc.returncode
        require(not code, "adapter exited "+str(code))
        same(ev.sha(adapter), cfg["adapter_sha256"], "changed adapter")
        reply = decode(proc.stdout)
        ev.command_result(ctx, gate, phase, challenge, reply, specs)
        if phase != "collect":
            Audit(ctx.root, ctx.trust).run((gate, phase), project=args.project, workspace_id=args.workspace_id)
        else:
            worker = Path(skill_worker.__file__).resolve()
            proc = execute(worker, request, cfg["timeout_seconds"])
            stderr += proc.stderr
            require(not proc.returncode, "helper application failed")
            runs = decode(proc.stdout)
            same(runs, skill_worker.evaluate(ctx.root, ctx.trust, gate, challenge, specs), "helper output")
            # Re-evaluate the native deliveries after the adapter exports them.
            review = Audit(ctx.root, ctx.trust)
            report = review.run()
            error = report["gates"][gate].get("error", "")
            require(review.checked_receipt == gate, error or "unvalidated delivery")
            ev.identities(review, gate, cfg)
            controls.assess(review, gate)
            if gate == "G14":
                import kit_receiver
                kit_receiver.verify(review, Evidence(ctx.root), cfg["identities"])
            write(ctx.root/ev.base(gate)/"methods.data", runs)
    except (*ERRORS, subprocess.SubprocessError) as exc:
        append(ctx, gate, events, dict(challenge=challenge, ended=now(), exit_code=code or 1,
               stderr_sha256=hashlib.sha256(stderr or getattr(exc, "stderr", b"") or b"").hexdigest(),
               reply=None, error=str(exc) or type(exc).__name__))
        raise ValueError(f"{gate}/{phase} failed, review before resume: {exc}") from exc
    append(ctx, gate, events, dict(challenge=challenge, ended=now(), exit_code=0,
           stderr_sha256=hashlib.sha256(stderr).hexdigest(), reply=reply, error=None))


def recover(ctx, gate, cfg, events, state, args):
    require(state["pending"] and args.recovery, "pending failure and recovery JSON required")
    require(state["attempts"] < cfg["max_attempts"], "retry limit exceeded, create new revision")
    note = read(args.recovery)
    challenge = digest(state["pending"])
    same(args.statement, challenge, "recovery attempt")
    signed = sign(ctx, args, cfg["identities"]["reviewer"], ["resume", challenge, note])
    event = dict(challenge=challenge, recovery=note, signature=signed)
    ev.journal(ctx, gate, cfg, [*events, event])
    append(ctx, gate, events, event)
    return dict(gate=gate, recovered=challenge, next_action="run")


def current(ctx):
    result = ctx.run()
    gate = next((g for g in ctx.route if result["gates"][g]["status"] != "PASS"), None)
    return result, gate


def progress(ctx, result, gate, state):
    proposal = ctx.proposal
    info = dict(gate=gate, highest=result["highest"], complete=result["complete"],
                release_authorized=False, execution=result["execution"])
    if gate:
        row = result["gates"][gate]
        info.update(phase=row.get("phase"), error=row.get("error"), journal=state)
        if state["pending"]:
            info.update(recovery_required=digest(state["pending"]))
        if proposal and proposal["gate"] == gate:
            info.update(statement=digest(proposal), proposal=proposal)
            for role in ("collector", "reviewer"):
                name = f"signature-{gate}-{role}.json"
                if not (ctx.trust/name).exists() and name in row.get("error", ""):
                    info.update(awaiting_signature=role, accepted=False)
                    info.pop("error", None)
                    break
        if gate == "G14" and getattr(ctx, "release_kit", None):
            import kit_receiver
            info.update(kit=ctx.release_kit)
            if (ctx.root/kit_receiver.RECEIPT).exists():
                body = kit_receiver.inspect(ctx, Evidence(ctx.root), outside(ctx,"automation")["identities"])
                info.update(receiver_statement=digest(body))
                if not (ctx.trust/"signature-G14-receiver.json").exists():
                    info.update(awaiting_signature="receiver", accepted=False)
    return info


def run(ctx, args, cfg):
    while True:
        result, gate = current(ctx)
        if not gate:
            require(args.action in ("status", "run"), "no unsealed gate")
            return progress(ctx, result, None, None)
        row = result["gates"][gate]
        events = ev.load_events(ctx, gate)
        specs = skill_worker.methods(ctx.root, ctx.trust, gate)
        state = ev.journal(ctx, gate, cfg, events, specs)
        if args.action == "status":
            return progress(ctx, result, gate, state)
        require(row["status"] != "STALE", "sealed evidence changed, use a new revision")
        if args.action == "resume":
            return recover(ctx, gate, cfg, events, state, args)
        require(not state["pending"], "interrupted or failed attempt, review status then resume")
        if args.action == "receive":
            import kit_receiver
            require(gate == "G14" and getattr(ctx, "release_kit", None) and args.authorize_isolated,
                    "require a verified G14 kit and --authorize-isolated")
            require(state["completed"] == list(PHASES[:-1]) and "receiver" not in state,
                    "receiver requires three completed steps")
            require(state["attempts"] < cfg["max_attempts"], "receiver retry limit")
            same(args.kit_pin, ctx.release_kit["sha256"], "approved kit")
            begin = dict(ev.challenge_body(ctx, gate, "collect", events, cfg, secrets.token_hex(16)), started=now())
            append(ctx, gate, events, begin)
            try:
                outcome = kit_receiver.receive(ctx, args.kit_pin, cfg["identities"])
                kit_receiver.inspect(ctx, Evidence(ctx.root), cfg["identities"])
            except (*ERRORS, subprocess.SubprocessError) as exc:
                append(ctx, gate, events, dict(challenge=digest(begin), ended=now(),
                       exit_code=getattr(exc, "returncode", 1) or 1, reply=None,
                       stderr_sha256=hashlib.sha256(getattr(exc, "stderr", b"") or b"").hexdigest(),
                       error=str(exc) or type(exc).__name__))
                raise
            append(ctx, gate, events, dict(challenge=digest(begin), ended=now(),
                   received=ev.sha(ctx.root/kit_receiver.RECEIPT)))
            return outcome
        if args.action == "sign":
            return approve(ctx, gate, args, cfg)
        if len(state["completed"]) == len(PHASES):
            if not all((ctx.trust/f"signature-{gate}-{role}.json").exists() for role in ("collector", "reviewer")):
                return progress(ctx, result, gate, state)
            ctx = Audit(ctx.root, ctx.trust)
            ctx.run((gate, "collect"), project=args.project, workspace_id=args.workspace_id)
        else:
            phase = PHASES[len(state["completed"])]
            if gate == "G14" and phase == "collect" and not (ctx.trust/"signature-G14-receiver.json").exists():
                return progress(ctx, result, gate, state)
            require(state["attempts"] < cfg["max_attempts"], "retry limit reached")
            used = sum(v["elapsed_ms"] for v in ctx.automation.values()) + state["elapsed_ms"]
            require(used < cfg["max_elapsed_ms"], "workflow time budget exceeded")
            attempt(ctx, args, gate, phase, cfg, events, specs)
        ctx = Audit(ctx.root, ctx.trust)
        if args.step:
            if len(state["completed"]) == len(PHASES):
                return dict(gate=gate, sealed="collect", accepted=True, next_action="status")
            if phase == "collect":
                return dict(gate=gate, captured=phase, accepted=False, next_action="status")
            return dict(gate=gate, sealed=phase, accepted=False, next_action="status")


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("action", choices=("preflight", "status", "run", "resume", "sign", "receive", "discover"))
    parser.add_argument("--task", choices=TASKS, default="full")
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--workspace-id")
    parser.add_argument("--adapter", type=Path)
    parser.add_argument("--authorize-isolated", action="store_true")
    parser.add_argument("--step", action="store_true", help="stop at the next checkpoint")
    parser.add_argument("--role", choices=("collector", "reviewer", "receiver"))
    parser.add_argument("--key", type=Path)
    parser.add_argument("--statement")
    parser.add_argument("--kit-pin")
    parser.add_argument("--config-pin")
    parser.add_argument("--recovery", type=Path)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
    try:
        ctx = Audit(args.directory, args.policy, TASKS[args.task])
        cfg = outside(ctx, "automation")
        args.project = args.project.resolve(strict=True)
        if args.action == "preflight":
            output = controls.preflight(ctx, args.adapter)
        elif args.action == "discover":
            output = controls.inventory(ctx, args.project, args.workspace_id)
        elif args.action == "status":
            output = run(ctx, args, cfg)
        else:
            same(args.config_pin, digest(cfg), "expected --config-pin from trusted policy")
            same(args.workspace_id or digest(str(args.project)), ctx.project["workspace"], "workflow workspace")
            readiness = controls.preflight(ctx, args.adapter if args.action == "run" else None)
            require(readiness["ready"], "missing prerequisites: "+encode(readiness["gaps"]))
            with exclusive(ctx):
                output = run(ctx, args, cfg)
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return int(not output.get("ready", True) or (args.action == "run" and not output.get("complete", True)))
    except (*ERRORS, ImportError, subprocess.SubprocessError) as exc:
        print("workflow: "+str(exc), file=sys.stderr)
        return 2

"""Verify execution records and detached collector / reviewer approvals without running tools."""
import hashlib
import re

from gate_checks import count, digest, encode, fields, read, require, safe_path, string, texts, timestamp
from gate_contracts import outside, same
from gate_policy import PHASES
import skill_worker
import acceptance_core as core
import workflow_controls as controls


def base(gate):
    return "evidence/automation/" + gate + "/"


def event_path(gate, index):
    return base(gate) + ("%05d.json" % index)


def checkpoint(gate, index):
    return f"attempts/{gate}/{index:05d}.json"


def load_events(ctx, gate, proof=None):
    folder = ctx.root / base(gate)
    archive = ctx.trust/"attempts"/gate
    require(folder.resolve() == folder and archive.resolve() == archive, "linked attempt directory")
    paths = sorted(p.name for p in folder.glob("*.json"))
    same(paths, sorted(p.name for p in archive.glob("*.json")), "missing attempt checkpoint")
    results = []
    for i, path in enumerate(paths):
        rel = event_path(gate, i)
        require(rel.endswith("/"+path), "missing attempt or unexpected event")
        row = read(proof.add(rel) if proof else safe_path(ctx.root, rel))
        same(read(safe_path(ctx.trust, checkpoint(gate, i))), dict(event=digest(row)), "altered attempt")
        results.append(row)
    return results


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def context(ctx, gate, phase, cfg):
    return digest([ctx.project, gate, phase, cfg])


def result_pin(ctx, gate, phase):
    return sha(safe_path(ctx.root, gate+"/"+phase+".json"))


def command_result(ctx, gate, phase, challenge, reply, specs):
    fields(reply, ("challenge", "record", "instructions", "observations"))
    same(reply["instructions"], digest(specs), "adapter instructions")
    same(reply["challenge"], challenge, "adapter challenge")
    same(reply["record"], result_pin(ctx, gate, phase), "adapter output "+gate+"/"+phase)
    rows = reply["observations"]
    require(type(rows) is dict and rows, "no native evidence")
    for rel, pin in rows.items():
        require(rel.startswith("evidence/") and not rel.startswith("evidence/automation/"), "native evidence path")
        same(sha(safe_path(ctx.root, rel)), pin, "native evidence "+rel)
    record = read(safe_path(ctx.root, gate+"/"+phase+".json"))
    if phase == "plan":
        expected = {record["inputs"]}
    elif phase == "collect":
        expected = {v["file"] for v in record["deliveries"].values()}
    else:
        expected = {record["evidence"]}
    require(expected <= rows.keys(), "adapter did not observe gate evidence")


def verify_signature(identity, message, signature):
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError as exc:
        raise ValueError("install cryptography for Ed25519 verification") from exc
    try:
        require(re.fullmatch("[0-9a-f]{128}", string(signature)), "invalid signature encoding")
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(identity["public_key"])).verify(
            bytes.fromhex(signature), encode(message).encode())
    except (InvalidSignature, TypeError, ValueError) as exc:
        raise ValueError("invalid detached signature for "+identity["id"]) from exc


def challenge_body(ctx, gate, phase, events, cfg, nonce):
    return dict(scope=context(ctx, gate, phase, cfg), previous=digest(events[-1]) if events else None,
                phase=phase, nonce=nonce)


def journal(ctx, gate, cfg, events, specs=None):
    """Verify attempt order, retry authorizations and final output of every completed phase."""
    specs = specs or skill_worker.methods(ctx.root, ctx.trust, gate)
    state = dict(completed=[], pending=None, elapsed_ms=0, failures=0, recovered=0)
    token_set, counter, previous_end = set(), 0, None
    for i, item in enumerate(events):
        require(len(state["completed"]) < len(PHASES), "extra phase")
        phase = PHASES[len(state["completed"])]
        pending = state["pending"]
        if not pending:
            fields(item, ("scope", "previous", "phase", "nonce", "started"))
            nonce = item["nonce"]
            require(re.fullmatch("[0-9a-f]{32}", string(nonce)) and nonce not in token_set, "reused nonce")
            token_set.add(nonce)
            start = timestamp(item["started"])
            require(previous_end is None or start >= previous_end, "overlapping attempts")
            same(item, dict(challenge_body(ctx, gate, phase, events[:i], cfg, nonce), started=item["started"]),
                 "attempt input")
            counter += 1
            require(counter <= cfg["max_attempts"], "retry limit")
            state["pending"] = item
            continue
        require(item["challenge"] == digest(pending), "stale attempt")
        if item.get("recovery"):
            signed = ctx.mode == "enterprise"
            fields(item, ("challenge", "recovery", "signature" if signed else "review"))
            note = item["recovery"]
            fields(note, ("cause", "repair", "restored", "evidence", "sha256", "at"))
            texts(note, "cause repair restored evidence")
            require(note["evidence"].startswith("resources/"), "recovery record outside policy")
            same(note["sha256"], sha(safe_path(ctx.trust, note["evidence"])), "recovery evidence")
            receipt = core.restoration(pending,note["cause"],note["repair"],note["restored"],note["sha256"])
            state.setdefault("recoveries",[]).append(receipt)
            payload = ["resume", item["challenge"], note]
            if signed:
                verify_signature(cfg["identities"]["reviewer"], payload, item["signature"])
            else:
                same(item["review"], digest(payload), "changed recovery review")
            previous_end = timestamp(note["at"])
            require(previous_end >= timestamp(pending.get("ended", pending.get("started"))), "early recovery")
            if "started" in pending:
                state["elapsed_ms"] += round((previous_end-timestamp(pending["started"])).total_seconds()*1000)
            state["pending"] = None
            state["recovered"] += 1
            continue
        if "received" in item:
            from kit_receiver import RECEIPT
            fields(item, ("challenge", "ended", "received"))
            require(gate == "G14" and phase == "collect" and "started" in pending and "receiver" not in state,
                    "unexpected receiver checkpoint")
            same(item["received"], sha(safe_path(ctx.root, RECEIPT)), "changed receiver record")
            receipt = read(safe_path(ctx.root, RECEIPT))
            start, previous_end = timestamp(pending["started"]), timestamp(item["ended"])
            require(start <= timestamp(receipt["started"]) <= timestamp(receipt["ended"]) <= previous_end,
                    "receiver outside attempt")
            state["elapsed_ms"] += round((previous_end-start).total_seconds()*1000)
            state["receiver"] = item["received"]
            state["pending"], counter = None, 0
            continue
        fields(item, ("challenge", "ended", "exit_code", "stderr_sha256", "reply", "error"))
        require("started" in pending, "unreviewed failure")
        previous_end = timestamp(item["ended"])
        elapsed = (previous_end-timestamp(pending["started"])).total_seconds()
        require(elapsed >= 0 and type(item["exit_code"]) is int and
                re.fullmatch("[0-9a-f]{64}", item["stderr_sha256"]), "invalid execution result")
        state["elapsed_ms"] += round(elapsed*1000)
        if item["exit_code"] != 0:
            require(item["reply"] is None, "failed attempt claimed output")
            string(item["error"])
            state["failures"] += 1
            state["pending"] = item
        else:
            require(item["error"] is None, "hidden error")
            command_result(ctx, gate, phase, item["challenge"], item["reply"], specs)
            state["completed"].append(phase)
            counter = 0
            state["pending"] = None
    state["attempts"] = counter
    return state


def statement(ctx, gate, cfg, events, state, runs, facts, primary, roles):
    prior = read(safe_path(ctx.root, gate+"/final.lock.json"))
    receipt = core.record(ctx.mode,gate,runs,skill_worker.methods(ctx.root,ctx.trust,gate),
                          primary,digest(prior),state.get("recoveries",[]),facts)
    return dict(version=1, acceptance=receipt, project=digest(ctx.project), gate=gate, final=digest(prior), policy=digest(cfg),
                collection=result_pin(ctx, gate, "collect"), accept=digest(roles),
                primary=primary, applications=digest(runs), history=digest(events),
                measurements=state, controls=facts)


def signed_payload(role, statement, identity, previous=None):
    return ["rust-server-architecture/receipt/1", role, identity, statement, previous]


def identities(ctx, gate, cfg):
    if ctx.mode == "personal":
        # Labels describe separate software checks, not independent people or trusted credentials.
        return {"receiver": {"id": "local:clean-replay"}}
    p = cfg["identities"]
    owner = read(safe_path(ctx.root, gate+"/plan.json"))["owner"]
    final = read(safe_path(ctx.root, gate+"/final.json"))
    require(len({owner, string(p["collector"]["id"]), string(p["reviewer"]["id"])}) == 3,
            "separate owner, collector and reviewer required")
    same(final["collector"], p["collector"]["id"], "collector identity")
    for row in outside(ctx, "accept-"+gate).values():
        same(row["reviewer"], p["reviewer"]["id"], "reviewer identity")
    return p


def verify(ctx, gate, proof, approved):
    cfg = outside(ctx, "automation")
    parties = identities(ctx, gate, cfg)
    primary = digest(proof.files)
    events = load_events(ctx, gate, proof)
    specs = skill_worker.methods(ctx.root, ctx.trust, gate)
    state = journal(ctx, gate, cfg, events, specs)
    same(state["completed"], list(PHASES), "missing execution phases "+gate)
    application = read(proof.add(base(gate)+"methods.data"))
    same(application, skill_worker.evaluate(ctx.root, ctx.trust, gate, events[-1]["challenge"], specs),
         "helper execution "+gate)
    facts = controls.assess(ctx, gate)
    if gate in ("G02", "G04", "G10"):
        facts["control_sha256"] = digest(outside(ctx, "control-"+gate))
    if gate == "G14":
        from kit_receiver import verify as receiver
        if ctx.mode == "personal":
            require("receiver" in state, "missing clean receiver checkpoint")
        facts["receiver"] = receiver(ctx, proof, parties)
    paths = set(proof.files) | set(ctx.report[gate].get("files", {}))
    paths.update(rel for item in events if item.get("reply") for rel in item["reply"]["observations"])
    used = sum((ctx.root/rel).stat().st_size for rel in paths)
    state.update(bytes=used, helpers=len(application), methods=sum(len(v["sections"]) for v in application.values()))
    previous = list(ctx.automation.values())
    state["total_ms"] = state["elapsed_ms"] + sum(r["elapsed_ms"] for r in previous)
    state["total_bytes"] = used + sum(r["bytes"] for r in previous)
    require(state["total_ms"] <= cfg["max_elapsed_ms"] and state["total_bytes"] <= cfg["max_evidence_bytes"],
            "workflow execution budget exceeded")
    message = statement(ctx, gate, cfg, events, state, application, facts, primary, approved)
    if ctx.mode == "personal":
        ctx.automation[gate] = dict(state, facts=facts, statement=digest(message),
                                    verification="local-replay", roles=approved)
        return dict(statement=digest(message), verification="local-replay")
    ctx.proposal = message
    signature = None
    for role in ("collector", "reviewer"):
        data = outside(ctx, "signature-"+gate+"-"+role)
        fields(data, ("statement", "signature"))
        same(data["statement"], digest(message), "stale signed statement")
        payload = signed_payload(role, message, parties[role], signature)
        verify_signature(parties[role], payload, data["signature"])
        signature = data["signature"]
    ctx.automation[gate] = dict(state, facts=facts, statement=digest(message))
    return dict(statement=digest(message), signatures=signature)

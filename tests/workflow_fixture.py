"""Synthetic identities, external prerequisites and signed offline regression examples."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import secrets

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from gate_checks import digest, encode, read
from gate_policy import PHASES
import skill_worker
import workflow_adapter
import workflow_controls as controls
import workflow_evidence as evidence


KEYS = {r: Ed25519PrivateKey.generate() for r in ("collector", "reviewer", "receiver")}


def configure(ctx, adapter=None):
    from test_refactor import save
    spec = controls.template(ctx.project)
    spec.update(adapter_sha256=evidence.sha(adapter or Path(workflow_adapter.__file__)), timeout_seconds=180,
                max_attempts=3, max_elapsed_ms=3600000, max_evidence_bytes=2000000000)
    for role in spec["identities"]:
        name = dict(collector="fixture-runner", reviewer="second-reader", receiver="third-party")[role]
        key = KEYS[role].public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        spec["identities"][role].update(id=name, public_key=key)
    (ctx.trust/"resources").mkdir(exist_ok=True)
    for k, row in spec["resources"].items():
        body = dict(project=digest(ctx.project), item=k, owner="fixture-owner", source="fixture "+k,
                    check="inspect test setup", result="available")
        row.update(owner=body["owner"], evidence="resources/"+k+".json", sha256=digest(body))
        save(ctx.trust/row["evidence"], body)
    save(ctx.trust/"automation.json", spec)


def prepare(root, gate):
    from test_refactor import Audit, save
    ctx = Audit(root)
    if gate == "G00" and ctx.mode == "enterprise":
        configure(ctx)
    cfg = read(ctx.trust/"automation.json")
    if gate in ("G02", "G04"):
        ops = read(ctx.trust/"G02.json")["operations"]
        if gate == "G02":
            index = read(root/"evidence/analysis-sources.json")
            group = {op:dict(ids=["client-v2"], basis="fixture discovery") for v in ops.values() for op in v}
            native = [dict(operation=k, id="client-v2") for k in group]
            save(ctx.trust/"resources/native-inventory.json",
                 dict(project=digest(ctx.project), source="fixture inventory", registrations=native, callers=native))
            control = dict(registrations=group, callers=group, skipped=dict.fromkeys(index["skipped"], "reviewed"),
                           dynamic={}, unmatched=[])
        else:
            design = read(root/"evidence/refactoring-model.json")
            control = dict(capacity=1, minutes=dict.fromkeys(design["tasks"], 10), deadline=1000,
                           risk={op:dict(impact=4, likelihood=5, features=["queue"], basis="fixture risk")
                                 for op in ops["enable"]}, pilot=ops["enable"],
                           observed_edges={k:m["depends"] for k,m in design["modules"].items()})
        save(ctx.trust/("control-"+gate+".json"), control)
    if gate == "G10":
        rows = read(root/"evidence/integration-snapshot.json")
        save(ctx.trust/"control-G10.json",
             {t:{s:dict(version="v1", population=n, minimum=n, basis="fixture census")
                 for s,n in Counter(r["sample"] for r in table.values()).items()} for t,table in rows.items()})
    if ctx.mode == "personal":
        return  # Exercise the actual CLI worker and journal in personal tests.
    folder = root/evidence.base(gate)
    folder.mkdir(parents=True, exist_ok=True)
    events = []
    def append(row):
        from automation import append as record_event
        record_event(ctx, gate, events, row)
    spec = skill_worker.methods(root, ctx.trust, gate)
    for phase in PHASES:
        begin = dict(evidence.challenge_body(ctx, gate, phase, events, cfg, secrets.token_hex(16)),
                     started=datetime.now(timezone.utc).isoformat())
        append(begin)
        challenge = digest(begin)
        reply = workflow_adapter.capture(root, gate, phase, challenge, spec)
        append(dict(challenge=challenge, ended=datetime.now(timezone.utc).isoformat(), exit_code=0,
                    stderr_sha256=digest("fixture"), reply=reply, error=None))
    save(folder/"methods.data", skill_worker.evaluate(root, ctx.trust, gate, challenge))
    if gate == "G14":
        from gate_checks import Evidence
        import kit_receiver
        data = read(root/kit_receiver.RECEIPT)
        data["kit"] = evidence.sha(root/"evidence/release-kit.zip")
        save(root/kit_receiver.RECEIPT, data)
        draft = Audit(root)
        draft.run()
        statement = kit_receiver.inspect(draft, Evidence(root), cfg["identities"])
        signature = KEYS["receiver"].sign(encode(["receive", statement]).encode()).hex()
        save(ctx.trust/"signature-G14-receiver.json", dict(statement=digest(statement), signature=signature))
    result = ctx.run()
    message = ctx.proposal
    if not message or message["gate"] != gate:
        raise AssertionError([(g, v.get("error")) for g,v in result["gates"].items() if v.get("error")])
    previous = None
    for role in ("collector", "reviewer"):
        key = KEYS[role]
        body = evidence.signed_payload(role, message, cfg["identities"][role], previous)
        previous = key.sign(encode(body).encode()).hex()
        save(ctx.trust/f"signature-{gate}-{role}.json", dict(statement=digest(message), signature=previous))

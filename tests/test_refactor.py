"""Synthetic gate records. Never use these as project acceptance evidence."""

import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import runtime_fixture
from gate_checks import Evidence, digest, read, validate_receipt
from gate_contracts import PACKAGES, UNITS
from gate_policy import CARDS, CONTROLS, COVERAGE, ENGINEERING, GATES, LIMITS, PHASES, ROLES, ZERO
from refactor import Audit, authority, initialize, route

OP = "process.event.v2"
DISABLED = "delete.v1"
CASES = [
    dict(id="C1", subject=OP, input="event-22", rule="result", environment="worker-a",
         variant="normal", op="eq", expected=7),
    dict(id="C2", subject=DISABLED, input="event-18", rule="removed", environment="worker-b",
         variant="anonymous", op="eq", expected={"rejected": True, "effects": []}),
    dict(id="C3", subject=OP, input="event-22", rule="result", environment="worker-b",
         variant="normal", op="eq", expected=7),
]


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def iso(seconds):
    return (dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(seconds=seconds)).isoformat()


def content_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def export(root, rel, data):
    save(root / rel, data)
    return dict(file=rel, sha256=hashlib.sha256((root / rel).read_bytes()).hexdigest())


def api(root):
    from api_contracts import FIELD_TEXT, OP_TEXT
    from field_rules import artifacts
    policy = artifacts(Audit(root), "discover")["api.template.json"]
    for op, item in policy.items():
        item.update({k: "fixture-" + k for k in OP_TEXT.split()})
        item["outcomes"] = {"done": "completed"}
        for side in item["absent"]:
            rel = f"evidence/absent-{side}.json"
            item["absent"][side] = rel
            save(root / rel, dict(subject=op, direction=side, reason="scheduled job", anchor="events:2"))
        for field in item["fields"].values():
            field.update({k: "fixture-" + k for k in FIELD_TEXT.split()})
            for key in field["checks"]:
                field["checks"][key] = key in ("present", "true-value", "false-value", "empty", "spaces",
                                              "single-space", "fullwidth-space", "tab", "newline",
                                              "leading-space", "trailing-space", "unicode-text")
    save(authority(root) / "api.json", policy)
    from field_sources import inventory
    from api_contracts import group_fields, parameter
    from gate_checks import Evidence, digest
    raw = read(authority(root) / "fields.json")
    inv = inventory(raw, read(authority(root) / "G02.json")["operations"], Evidence(root))
    groups = group_fields(inv)
    reviews = {}
    for op, item in policy.items():
        rows = {}
        for slot, meta in item["fields"].items():
            group = groups[slot]
            rows[slot] = {k: meta[k] for k in "direction outcome location path types profiles unit".split()}
            rows[slot].update(environments=next(iter(group.values()))["source"]["environments"],
                              constraints={k: parameter(v) for k, v in group.items()},
                              aliases=[], anchor="worker:1")
        doc = dict(subject=op, registration="dispatcher:1", binding="worker:1",
                   serialization="encoder:2", outcomes=list(item["outcomes"]),
                   fields=rows, absent=list(item["absent"]))
        reviews[op] = dict(reviewer="test reviewer", contract=digest(item),
                           export=export(root, "evidence/native.json", doc))
    save(authority(root) / "review.json", reviews)


def prepare_plan(root, gate, obj):
    policy = authority(root)
    for k, v in obj.items():
        if v == "":
            obj[k] = "fixture-" + k
    obj["inputs"] = f"evidence/{gate}-input.txt"
    (root / obj["inputs"]).write_text(f"{gate} event-22")
    obj["cases"] = CASES[:1]
    if gate == "G01":
        from source_analysis import scan, INDEX
        src = root.parent / ("source-" + root.name)
        src.mkdir(exist_ok=True)
        (src / "handler.py").write_text("from core import handle\n@router.get('/probe')\ndef dispatch():\n    return handle()\n")
        (src / "core.py").write_text("def handle():\n    return 7\n")
        ctx = Audit(root)
        save(root / INDEX, scan(ctx, src, ctx.project["workspace"]))
    if gate == "G08" and CASES[0]["rule"].startswith("field-"):
        obj["cases"] += [next(c for c in CASES if c["id"] == "C1")]
    if gate == "G02":
        obj["operations"].update(enable=[OP], disable=[DISABLED])
        save(policy / "G02.json", dict(sources={"dispatcher": [OP, DISABLED]}, operations=obj["operations"]))
    if gate == "G03" and not read(policy / "fields.json"):
        from field_rules import artifacts
        rel = "evidence/empty-operation.json"
        save(root / rel, dict(subject=OP, inputs=[], schema=dict(
            type="object", properties={}, additionalProperties=False)))
        save(policy / "fields.json", {OP: [dict(kind="none", location="scheduler", file=rel,
             sha256=hashlib.sha256((root / rel).read_bytes()).hexdigest(),
             environments=["worker-a", "worker-b"], semantics="fixed dispatch without parameters")]})
        api(root)
        for path, data in artifacts(Audit(root), "extract").items():
            save(root / path, data)
    if gate == "G05" and not (root / "evidence/field-api.md").exists():
        from field_rules import artifacts
        save(root / "evidence/field-examples.json", {})
        doc = "evidence/field-api.md"
        (root / doc).write_text(artifacts(Audit(root), "render")[doc], encoding="utf-8")
    if gate == "G05":
        make_contract_scope(root)
    if gate == "G04":
        spec = read(policy / "G04.json")
        graph = dict(components={"core": [], "task": ["core"]}, changed=["core"],
                     operations={OP: ["task", "core"], DISABLED: ["core"]})
        spec.update(graph=graph, comparison={OP: "paired", DISABLED: "replay"},
                    dependencies=["store"], requirements=[
                        {k: c[k] for k in ("subject", "rule", "environment", "variant")} for c in CASES])
        for commands in spec["commands"].values():
            commands["tests"] = "go test ./..."
        for metrics in spec["limits"].values():
            for key, m in metrics.items():
                m.update(op=m["op"] or "<=", unit=UNITS.get(key, "ms"), target=10)
        save(policy / "G04.json", spec)
    if gate == "G06":
        make_testing_scope(root)
        obj["matrix"] = [dict(c, gate="G09") for c in CASES]
        has_model = "response" not in read(policy / "api.json")[OP]["absent"]
        save(policy / "case_oracles.json", {c["id"]: dict(case_sha256=digest(c), outcome="done",
             emission=dict(document={"value": True} if has_model else {}, metadata={}),
             basis="producer:2", reviewer="peer") for c in obj["matrix"] if c["subject"] == OP
             and not c["rule"].startswith("field-")})
    if gate == "G09":
        obj["affected"] = [OP, DISABLED]
    if gate in ("G08", "G09"):
        obj["composition"] = {k: content_hash(k + gate) for k in obj["composition"]}
        if gate == "G08":
            import pilot_fixture
            pilot_fixture.configure(root, obj)
        else:
            import implementation_fixture
            implementation_fixture.configure(root, obj)
        obj["version"] = digest(obj["composition"])
        save(policy / (gate + ".json"), obj["composition"])
    if "G10" <= gate <= "G15":
        obj["version"] = digest(read(policy / "G09.json"))
    if gate == "G10":
        import integration_fixture
        integration_fixture.configure(root)
    if gate == "G11":
        import comparison_fixture
        comparison_fixture.configure(root)
    if gate == "G14":
        import release_fixture
        release_fixture.configure(root)
    if gate == "G13":
        import quality_fixture
        quality_fixture.configure(root)
    if gate == "G12":
        import consumer_fixture
        consumer_fixture.configure(root)
    if gate in ("G09", "G10", "G11", "G12", "G14"):
        obj["cases"] = CASES
    if gate in ENGINEERING:
        obj["commands"] = read(policy / "G04.json")["commands"][gate]
    if gate in LIMITS:
        obj["limits"] = read(policy / "G04.json")["limits"][gate]
    if gate == "G15":
        obj["checkpoint"] = dict.fromkeys(obj["checkpoint"], 5)
        obj["authorization"] = "evidence/auth.json"
        approval = dict(approved=True, authority="fixture-owner", reference="ticket",
                        scope=obj["scope"], version=obj["version"],
                        environment=obj["environment"], traffic_percent=10)
        save(root / obj["authorization"], approval)
        save(policy / "G15.json", dict(approval=approval, starts=iso(0), expires=iso(5000),
                                     bands=[obj["checkpoint"], dict.fromkeys(obj["checkpoint"], 10)]))


def receipt(root, gate, obj):
    obj.update(receiver="operator", reproduce="compare clean copy", next_action="read resume")
    if gate == "G16":
        obj["open_items"] = [dict(id=g, owner="fixture", impact="blocked", resume="check inputs",
                                 blocking=True, gate=g, obligations=[g], due="before resuming")
                             for g, row in read(root / gate / "final.json")["recovered"].items()
                             if row["status"] not in ("PASS", "OUT_OF_SCOPE")]
        obj["blockers"] = [issue["id"] for issue in obj["open_items"]]
    approve(root, gate, obj)


def approve(root, gate, obj):
    plan = read(root / gate / "plan.json")
    report = f"evidence/{gate}-deliveries.json"
    from deliveries import facts, derived
    from gate_checks import digest
    plans = {g: read(root / g / "plan.json") for g in GATES if g <= gate and (root / g / "plan.json").exists()}
    values = facts(root, gate, obj, read(root / "project.json"), plans,
                   lambda n: read(authority(root) / (n + ".json")))
    entries, approvals, sources = {}, {}, {}
    source = f"evidence/{gate}-review.json"
    for role in obj["deliveries"]:
        obj["deliveries"][role] = {"file": report, "anchor": role}
        entries[role] = dict(gate=gate, scope=plan["scope"], version=plan["version"],
                             cases=[c["id"] for c in plan["cases"]], source=source, content={})
        manual = {}
        for key, kind in ROLES[role]["checks"].items():
            if kind.startswith("@"):
                value = derived(values, kind)
            else:
                text = f"{role} measured {key}"
                value = {"text": text, "hash": digest(text), "boolean": True, "number": 1,
                         "rows": [dict(id=key, finding=text, basis=f"worker output {role}")],
                         "list": [], "zero": []}.get(kind)
                if kind.startswith("#"):
                    value = [dict(id=name, finding=text + " " + name, basis="reference " + name)
                             for name in sorted(derived(values, kind))]
                if role == "protected-manifest" and key == "after":
                    value = manual["before"]
                manual[key] = value
            entries[role]["content"][key] = value
        sources[role] = dict(run_id=values["final"]["run_id"], anchor="verification " + role, observations=manual)
    if gate == "G03":
        from project_analysis import hashes
        save(root / report, entries)
        save(root / "G03/collect.json", obj)
        make_analysis(root)
        entries["project-analysis"]["content"].update(hashes(root, plans["G02"]["operations"]))
    if gate == "G04":
        from refactoring_plan import artifacts, facts as design_facts, REPORT, TRACE, ROLE
        save(root / report, entries)
        save(root / "G04/collect.json", obj)
        files = artifacts(Audit(root), "render")
        save(root / TRACE, files[TRACE])
        (root / REPORT).write_bytes(files[REPORT].encode("utf8"))
        result = design_facts(root)
        for name in ("trace_sha256", "report_sha256"):
            entries[ROLE]["content"][name] = result[name]
    if gate == "G05":
        from api_contract import artifacts, facts as api_facts
        for rel, content in artifacts(Audit(root), "render").items():
            if type(content) is str:
                (root / rel).write_bytes(content.encode("utf8"))
            else:
                save(root / rel, content)
        entries["api-contract"]["content"].update(api_facts(root))
        decisions = read(authority(root) / "contract-scope.json")["approvals"]
        rows = [dict(id=k, finding=v["reason"], basis=v["approval"]) for k, v in decisions.items()]
        entries["compatibility-diff"]["content"]["difference"] = rows
        sources["compatibility-diff"]["observations"]["difference"] = rows
    if gate in ("G06", "G07"):
        from testing import artifacts, facts as test_facts
        action, role = ("build", "test-suite") if gate == "G06" else ("render", "test-design")
        for rel, data in artifacts(Audit(root), action).items():
            (root / rel).write_bytes(data)
        entries[role]["content"].update(test_facts(root, gate))
    if gate == "G08":
        import pilot
        for rel, data in pilot.artifacts(Audit(root), "render").items():
            (root / rel).write_bytes(data)
        entries["pilot-report"]["content"].update(pilot.facts(root))
    if gate == "G09":
        import implementation
        for rel, data in implementation.artifacts(Audit(root), "render").items():
            (root / rel).write_bytes(data)
        entries["implementation-report"]["content"].update(implementation.facts(root))
    if gate == "G10":
        import integration
        for rel, data in integration.artifacts(Audit(root), "render").items():
            (root / rel).write_bytes(data)
        entries["integration-report"]["content"].update(integration.facts(root))
    if gate == "G11":
        import comparison
        for rel, data in comparison.artifacts(Audit(root), "render").items():
            (root / rel).write_bytes(data)
        entries["comparison-report"]["content"].update(comparison.facts(root))
    if gate == "G12":
        import consumer
        for rel, data in consumer.artifacts(Audit(root), "render").items():
            (root / rel).write_bytes(data)
        entries["consumer-report"]["content"].update(consumer.facts(root))
    if gate == "G13":
        import quality
        for rel, data in quality.artifacts(Audit(root), "render").items():
            (root / rel).write_bytes(data)
        entries["quality-report"]["content"].update(quality.facts(root))
    if gate == "G14":
        import release
        for rel, data in release.artifacts(Audit(root), "render").items():
            (root / rel).write_bytes(data)
        entries["release-report"]["content"].update(release.facts(root))
    src = export(root, source, sources)
    for role, item in entries.items():
        approvals[role] = dict(reviewer="second-reader", basis="compared records for " + role,
                               source_sha256=src["sha256"], content_sha256=digest(item))
    save(authority(root) / ("accept-" + gate + ".json"), approvals)
    save(root / report, entries)


def make_analysis(root):
    from project_analysis import MODEL, REPORT, artifacts
    model = artifacts(Audit(root), "prepare")["analysis.template.json"]
    for topic, method in model["methods"].items():
        method.update(finding=f"Checked {topic} against the registered handler", anchor="handler.py#L3")
    model["modules"] = {
        "adapter": dict(unit="worker", responsibility="dispatch request", anchor="handler.py#L3", depends=["core"]),
        "core": dict(unit="library", responsibility="return value", anchor="core.py#L1", depends=[]),
    }
    for item in model["entry_review"].values():
        item.update(operations=[OP], basis="registered probe endpoint")
    for item in model["operations"].values():
        item.update(caller="test client", normal="return result", rejection="invalid event",
                    failure="retry transport", effects="read only",
                    steps=[dict(module="adapter", action="dispatch", anchor="handler.py#L4"),
                           dict(module="core", action="handle", anchor="core.py#L1")],
                    data=[dict(origin="@caller", target="adapter", value="request", anchor="handler.py#L2"),
                          dict(origin="core", target="@caller", value="result", anchor="core.py#L2")])
    save(root / MODEL, model)
    ctx = Audit(root)
    src = root.parent / ("source-" + root.name)
    doc = artifacts(ctx, "render", src, ctx.project["workspace"])[REPORT]
    (root / REPORT).write_bytes(doc.encode("utf8"))


def detail(root, gate, phase, obj, log):
    if gate == "G07":
        log = "evidence/G07-controls.json"
        save(root / log, {k: dict(input_sha256=content_hash("G07 event-22"),
                                  reason="accepted" if k == "positive" else k)
                          for k in (*CONTROLS, "positive")})
        return {k: dict(input="evidence/G07-input.txt", log=log, expected=v, actual=v)
                for k, v in [(x, x) for x in CONTROLS] + [("positive", "accepted")]}
    if gate == "G13":
        return dict(complete=True, stop="completed", target_source="service goal",
                    units={k: UNITS.get(k, "ms") for k in obj["measurements"]},
                    windows=[dict(start=iso(t), end=iso(t+5), samples=5, metrics={"quality_metric": 10})
                             for t in (1300, 1305)])
    if gate == "G15":
        rows = [dict(start=iso(t), end=iso(t+n), eligible=100, served=n, decision="continue",
                     version=obj["version"], breaches=[]) for t, n in [(1500, 5), (1510, 10)]]
        return dict(bands=rows[:1] if phase == "interim" else rows)
    pending = any(r["status"] not in ("PASS", "OUT_OF_SCOPE") for r in obj["recovered"].values())
    kind = "documents" if pending else read(root / "project.json")["package"]
    files = {name: "evidence/package-" + name for name in PACKAGES[kind]}
    result = dict(kind=kind, files=files, revision="build-1", receiver="operator",
                  verification="evidence/replica.json")
    hashes = {}
    for name, rel in files.items():
        (root / rel).write_bytes((name + "G09").encode())
        hashes[name] = content_hash(name + "G09")
    from deliveries import bundle
    from gate_checks import digest
    audit = Audit(root)
    audit.run()
    pkg = bundle(audit)
    if kind == "runnable" and "G09" not in audit.plans:
        from pilot_model import SOURCE
        from pilot import KIT
        for name, rel in [("source", SOURCE), ("dependencies", "evidence/G08-dependencies.bin"), ("startup", KIT)]:
            files[name] = rel
            hashes[name] = hashlib.sha256((root / rel).read_bytes()).hexdigest()
    if kind != "documents" and "G09" in audit.plans:
        if "G14" in audit.plans:
            from release import KIT
        elif "G13" in audit.plans:
            from quality import KIT
        elif "G12" in audit.plans:
            from consumer import KIT
        elif "G11" in audit.plans:
            from comparison import KIT
        elif "G10" in audit.plans:
            from integration import KIT
        else:
            from implementation import KIT
        for name in ("source", "startup", "artifact"):
            if name in files:
                files[name] = KIT if name == "startup" else f"evidence/G09-{name}.bin"
                hashes[name] = hashlib.sha256((root / files[name]).read_bytes()).hexdigest()
    if kind == "release":
        files["restore"] = "evidence/release/rollback-runbook.md"
        hashes["restore"] = hashlib.sha256((root/files["restore"]).read_bytes()).hexdigest()
    hashes["documents"] = export(root, files["documents"], pkg)["sha256"]
    checks = {k: dict(method="native verification", exit_code=0, observed=1, log=log) for k in files}
    checks["documents"]["log"] = "evidence/clean-readback.json"
    save(root / checks["documents"]["log"], dict(revision="build-1", file=hashes["documents"],
         contents=digest(pkg), roles=sum(len(v) for v in pkg["deliveries"].values()), run_id=obj["run_id"]))
    save(root / result["verification"], dict(
        hashes=hashes, clean_copy=True, revision="build-1", checks=checks))
    return result


def observation(root, gate, phase, obj):
    final = phase == "final"
    log = f"evidence/{gate}-{phase}.txt"
    when = iso(int(gate[1:])*100 + ((70 if gate == "G14" else 40) if final else 5))
    obj.update(run_id=f"{gate}-{phase}", collector="fixture-runner", at=when, verified_at=when)
    obj["counts"] = dict.fromkeys(obj["counts"], 0)
    plan = read(root / gate / "plan.json")
    emitted = {}
    sources = {}
    source_path = f"evidence/{gate}-{phase}-source.json"
    if not final:
        obj["runs"] = obj["runs"][:1]
    for row, case in zip(obj["runs"], plan["cases"]):
        row.update(status="PASS", actual=case["expected"], evidence=log)
        raw = dict(run_id=obj["run_id"], version=obj["version"], actual=row["actual"],
                   environment=case["environment"], variant=case["variant"])
        if "G08" <= gate <= "G15":
            raw["binding"] = digest([read(root / "project.json")["revision"], obj["version"], obj["run_id"],
                                     case["id"], case["input"], case["environment"], case["variant"]])
            if case["subject"] == OP and not case["rule"].startswith("field-"):
                has_model = "response" not in read(authority(root) / "api.json")[OP]["absent"]
                raw.update(outcome="done", emission=dict(document={"value": True} if has_model else {}, metadata={}))
        if gate == "G10":
            raw.update(mode=plan["mode"], instances={})
        if gate == "G10" and case["subject"] == OP:
            raw.update(mode=plan["mode"], instances={
                "store": dict(id="store-1", version="v2", receipt=source_path)})
            sources[case["id"]] = {"store": dict(id="store-1", version="v2", run_id=obj["run_id"],
                                                  mode=plan["mode"])}
        if gate == "G11":
            raw.update(level=plan["mode"], source=source_path, reference=row["actual"])
            sources[case["id"]] = dict(input=case["input"], level=plan["mode"], value=row["actual"])
        if gate == "G12":
            raw.update(consumer="client-v2", journey=case["id"], terminal=True,
                       readback=source_path, forbidden_effects=[])
            sources[case["id"]] = dict(journey=case["id"], run_id=obj["run_id"], state="completed",
                                       value=row["actual"], forbidden_effects=[])
        emitted[case["id"]] = raw
    if sources:
        save(root / source_path, sources)
    save(root / log, emitted)
    if not final:
        if gate == "G15":
            obj["checkpoint"] = dict.fromkeys(obj["checkpoint"], 5)
        obj["counterexample"] = "wrong result"
    else:
        obj["independent_method"] = "read ledger"
        if gate in LIMITS:
            obj["measurements"] = dict.fromkeys(obj["measurements"], 10)
            if gate == "G13":
                obj["measurements"]["quality_metric"] = 10.0
            if gate == "G14":
                obj["measurements"].update(recovery_seconds=2.0, rpo_seconds=1.0, lost_units=0)
        if gate in ENGINEERING:
            native = f"evidence/{gate}-native.json"
            obj["commands"]["tests"].update(exit_code=0, executed=1, failed=0, ignored=0, log=native)
            save(root / native, dict(command="go test ./...", exit_code=0, run_id=obj["run_id"],
                                    version=obj["version"], results={"integration": "PASS"}))
        if gate in COVERAGE:
            obj["reachable"] = [OP]
        if "G02" <= gate <= "G06":
            obj["mapped_operations"] = [OP, DISABLED]
        if gate == "G07":
            obj["rejected"] = list(CONTROLS)
    if "detail" in obj:
        obj["detail"] = f"evidence/{gate}-{phase}-detail.json"
        save(root / obj["detail"], detail(root, gate, phase, obj, log))
    obj["evidence"] = f"evidence/{gate}-{phase}.json"
    measured = {key: obj[key] for key in ("run_id", "environment", "version", "counts", "mode",
                "measurements", "checkpoint", "mapped_operations", "reachable", "rejected") if key in obj}
    measured["values"] = {k: v["actual"] for k, v in emitted.items()}
    if gate in ENGINEERING and final:
        measured["commands"] = {"tests": dict(command="go test ./...", exit_code=0,
                                               executed=1, failed=0, ignored=0)}
    save(root / obj["evidence"], measured)


def make_design(root):
    from refactoring_plan import artifacts, MODEL
    from design_model import forms
    model = artifacts(Audit(root), "prepare")["refactoring.template.json"]
    for topic, note in model["methods"].items():
        note.update(anchor="handler.py#L3", finding=f"Check {topic} at worker boundary", task="dispatch")
    for module, wave, task, op_ids in [("core", "library", "compute", [OP, DISABLED]),
                                        ("task", "worker", "dispatch", [OP])]:
        target = model["modules"][module]
        for field in target:
            if target[field] == "":
                target[field] = f"{field} for {module}"
        target.update(unit="worker", wave=wave, path="src/" + module)
        model["waves"].append(dict(forms()["wave"], id=wave, owner="team", goal="deliver " + module,
            operations=[op_ids[-1]], depends=[] if module == "core" else ["library"],
            entry="baseline verified", resources="isolated runner", risk="incorrect output",
            acceptance="observe frozen results", trigger="changed output",
            rollback="switch back to the previous build", restored="repeat baseline cases"))
        model["tasks"][task] = dict(forms()["task"], module=module, wave=wave, owner="team",
            operations=op_ids, file=f"src/{module}/main.py", work="implement " + module,
            verify="run worker tests", expected="expected result for " + module,
            trigger="unexpected response", rollback="restore original code", restored="check prior response")
    model["migration"]["core"].update(tasks=["compute"], rationale="preserve result")
    model["migration"]["adapter"].update(tasks=["dispatch", "compute"], rationale="split route handling")
    for op, row in model["operations"].items():
        action = "dispatch" if op == OP else "compute"
        module = model["tasks"][action]["module"]
        row["rules"] = dict.fromkeys(row["rules"], action)
        row.update(compatibility="retain expected responses", origins={"adapter": [action], "core": ["compute"]},
                   steps=[dict(module=module, action="process event")],
                   data=[dict(origin="@caller", target=module, value="test event")])
        if op == OP:
            row["steps"].append(dict(module="core", action="compute result"))
    save(root / MODEL, model)


def make_contract_scope(root):
    from api_contract import artifacts
    from contract_model import BEHAVIOR, changes, scenario
    scope = artifacts(Audit(root), "scope")["contract-scope.template.json"]
    for op, entry in scope["operations"].items():
        entry.update(anchor="handler.py#L3", basis="isolated dispatch trace")
        for side in ("baseline", "target"):
            t = entry[side]
            t.update({k: "worker policy for " + k for k in BEHAVIOR.split()})
            if op == DISABLED:
                t.update(protocol="worker", entry="former dispatch", summary="former operation",
                         authentication="scheduler", permissions="local only", idempotency="read only",
                         effects="no writes", absent={"request": "empty event", "response": "no payload"},
                         outcomes={"done": "dispatch decision"})
                if side == "baseline":
                    t["scenarios"]["success"] = scenario("success", "done")
            else:
                t["dependencies"]["store"] = dict(exchange="lookup state", failure="abort dispatch")
            for key, s in t["scenarios"].items():
                s.update(outcome="done", condition="worker " + key, code=key, priority="dispatch first",
                         before="idle", after="idle", rules=["result" if op == OP else "removed"])
    scope["approvals"] = changes(scope)
    for approval in scope["approvals"].values():
        approval.update(task="compute", reason="retire previous dispatch", consumers=["worker"],
                        approval="review#42", expiry="until next revision")
    save(authority(root) / "contract-scope.json", scope)


def make_contract(root):
    from api_contract import artifacts, MODEL
    model = artifacts(Audit(root), "prepare")["contract.template.json"]
    for topic, note in model["methods"].items():
        note.update(operation=OP, anchor="handler.py#L3", finding="Verified contract section " + topic)
    for op, entry in model["operations"].items():
        for k, example in entry["examples"].items():
            example.update(anchor="handler.py#L3", task="dispatch" if op == OP else "compute",
                           evidence="worker captured " + k)
            if entry["target"]["fields"]:
                example.update(request={"value": "ok"}, response={"value": k == "success"})
    save(root / MODEL, model)


def make_testing_scope(root):
    from testing import artifacts
    from testing_model import ADAPTER
    scope = artifacts(Audit(root), "scope")["test-scope.template.json"]
    wire = b"""import json, os, sys
job = json.load(sys.stdin)
x = job["input"]
if job["action"] == "property":
    text = json.dumps(x)
    print(json.dumps(dict(encoded=text, decoded=json.loads(text))))
else:
    b = job["case"]["binding"]
    if b["kind"] == "matrix" and b["operation"] == "delete.v1":
        result = dict(result=dict(rejected=True, effects=[]))
    elif b["kind"] == "matrix" and os.environ.get("PILOT_PROJECT"):
        import runpy
        from pathlib import Path
        base = Path(os.environ["PILOT_PROJECT"])
        value = runpy.run_path(str(base/"src/core/main.py"))["handle"]()
        result = dict(result=value, outcome="done", emission=dict(document={}, metadata={}),
                      code="delivered", effects=dict(store=dict(before=value-1, after=value)))
    elif b["kind"] in ("scenario", "risk"):
        result = dict(response={}, code=x["condition"].split()[-1], outcome="done", status="",
                      after=x["before"], effects=[], violations=[])
        if b["risk"]:
            result["risk"] = dict(writes=0)
    else:
        result = dict(result=len(x))
    print(json.dumps(dict(observed=result, cleanup=True)))
"""
    (root / ADAPTER).write_bytes(wire)
    scope["adapter_sha256"] = hashlib.sha256(wire).hexdigest()
    for op, risks in scope["risks"].items():
        for k, risk in risks.items():
            risk.update(anchor="handler.py#L3", basis="worker review for " + k,
                        scenarios=["failure"] if k in ("compatibility", "dependency") else [])
            if risk["scenarios"]:
                risk.update(trigger="repeat worker " + k, observed={"writes": 0})
    for op, p in scope["properties"].items():
        p.update(kind="roundtrip", subject="worker event encoding", domain="text", min=0, max=5,
                 count=2, seed=43, regressions=["ab"], deadline=30, anchor="handler.py#L3",
                 basis="retain event content " + op)
    for task in scope["tasks"].values():
        task.update(input="abc", expected=3, basis="worker message length")
    save(authority(root) / "test-scope.json", scope)


def make_testing(root, gate, obj):
    import testing
    from testing_model import MODEL, REVIEW, REPLAY
    first = gate == "G06"
    draft = testing.artifacts(Audit(root), "prepare" if first else "review")
    model = next(iter(draft.values()))
    for k, item in model["methods"].items():
        item.update(case="C1", anchor="handler.py#L3", finding="worker method review " + k)
    for name, row in model["cases"].items():
        if first:
            row.update(title="worker " + name, setup="reset fixture", level="integration",
                       identity="test runner", observe="read isolated result", cleanup="drop worker data",
                       steps=["dispatch test event", "check final result"], deadline=30,
                       acceptance="match worker result " + name, basis="worker test design " + name)
        else:
            row.update(anchor="handler.py#L3", basis="worker source " + name, finding="reviewed " + name)
    save(root / (MODEL if first else REVIEW), model)
    if not first:
        subprocess.run([sys.executable, "-B", root / testing.SCRIPT, "verify", "--run-id", obj["run_id"],
                        "--version", obj["version"], "--output", root / REPLAY], check=True)


def fill(root, gate, phase):
    path = root / gate / (phase + ".json")
    obj = read(path)
    if (gate, phase) == ("G04", "final"):
        make_design(root)
    if (gate, phase) == ("G05", "final"):
        make_contract(root)
    if phase == "plan":
        prepare_plan(root, gate, obj)
        runtime_fixture.prepare(root, gate, obj)
    elif phase == "collect":
        receipt(root, gate, obj)
    else:
        observation(root, gate, phase, obj)
        if gate in ("G06", "G07") and phase == "final":
            make_testing(root, gate, obj)
        runtime_fixture.capture(root, gate, phase, obj)
        if gate == "G08" and phase == "final":
            import pilot_fixture
            pilot_fixture.capture(root, obj)
        if gate == "G10" and phase == "final":
            import integration_fixture
            integration_fixture.capture(root, obj)
        if gate == "G11" and phase == "final":
            import comparison_fixture
            comparison_fixture.capture(root, obj)
        if gate == "G14" and phase == "final":
            import release_fixture
            release_fixture.capture(root, obj)
        if gate == "G13" and phase == "final":
            import quality_fixture
            quality_fixture.capture(root, obj)
        if gate == "G12" and phase == "final":
            import consumer_fixture
            consumer_fixture.capture(root, obj)
    save(path, obj)


def seal(root, gate, phase):
    ctx = Audit(root)
    return ctx.run((gate, phase), project=root.parent / ("source-" + root.name),
                   workspace_id=ctx.project["workspace"])


def complete(root, gates):
    for gate in gates:
        for phase in PHASES:
            fill(root, gate, phase)
            seal(root, gate, phase)


class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.root = Path(cls.work.name) / "record"
        initialize(cls.root, "G15", "scope-v1", "Python MQ", "Go worker")
        complete(cls.root, GATES)

    def mutate(self, gate, phase, change, error=None):
        path = self.root / gate / (phase + ".json")
        saved = path.read_bytes()
        try:
            obj = read(path)
            change(obj)
            save(path, obj)
            with self.assertRaisesRegex(ValueError, error or "."):
                seal(self.root, gate, phase)
        finally:
            path.write_bytes(saved)

    def edited_file(self, gate, phase, rel, change, message):
        path = self.root / rel
        before = path.read_bytes()
        try:
            data = read(path)
            change(data)
            save(path, data)
            with self.assertRaisesRegex(ValueError, message):
                seal(self.root, gate, phase)
        finally:
            path.write_bytes(before)

    def test_f02_final_regression_is_derived(self):
        self.mutate("G14", "plan", lambda p: p["cases"].pop(), "missing regression")
        self.mutate("G14", "plan", lambda p: p["cases"][0].update(expected=8), "frozen case")
        self.mutate("G09", "plan", lambda p: p["cases"][0].update(id="new"), "frozen case")

    def test_f03_field_deletion_and_marker_only(self):
        from unittest.mock import patch
        from gate_checks import validate_receipt
        for gate in GATES:
            receipt_data = read(self.root / gate / "collect.json")
            content = read(self.root / f"evidence/{gate}-deliveries.json")
            proof = Evidence(self.root)
            with patch("gate_checks.read", return_value=content):
                for role, item in content.items():
                    for key in list(item["content"]):
                        with self.subTest(role=role, key=key):
                            value = item["content"].pop(key)
                            with self.assertRaisesRegex(ValueError, key):
                                validate_receipt(gate, receipt_data, proof)
                            item["content"][key] = value
                    original = item["content"]
                    item["content"] = dict.fromkeys(original, "x")
                    with self.assertRaisesRegex(ValueError, "missing content"):
                        validate_receipt(gate, receipt_data, proof)
                    item["content"] = original
        self.edited_file("G00", "collect", "evidence/G00-deliveries.json",
                         lambda d: d["scope"].update(cases=["absent"]), "reference")

    def test_f04_observations_not_just_claims(self):
        self.edited_file("G07", "final", "evidence/G07-controls.json",
                         lambda d: d["duplicate"].update(reason="missing"), "counterexample")
        self.edited_file("G08", "final", "evidence/G08-native.json",
                         lambda d: d.update(results={}), "native observations")
        self.edited_file("G10", "final", "evidence/G10-final.txt",
                         lambda d: d["C1"].update(mode="simulation"), "dependency mode")
        self.edited_file("G12", "final", "evidence/G12-final-source.json",
                         lambda d: d["C1"].update(state="accepted"), "terminal readback")

    def test_f05_original_limits_and_partial_window(self):
        self.mutate("G13", "plan", lambda p: p["limits"]["duration_seconds"].update(target=1),
                    "committed limits")
        self.edited_file("G13", "final", "evidence/G13-final-detail.json",
                         lambda d: d.update(complete=False), "PARTIAL")
        self.edited_file("G13", "final", "evidence/G13-final-detail.json",
                         lambda d: d["windows"][1].update(start=iso(1306)), "discontinuous")
        self.edited_file("G13", "final", "evidence/G13-final-detail.json",
                         lambda d: d["windows"][1].update(samples=4), "window totals")

    def test_f07_disabled_probes_and_f08_multiple_environments(self):
        self.mutate("G06", "plan", lambda p: p["matrix"].pop(1), "missing")
        self.mutate("G06", "plan", lambda p: p["matrix"][1].update(expected=True), "disabled probe")
        self.mutate("G06", "plan", lambda p: p["matrix"][2].update(environment="worker-a"),
                    "duplicate execution")
        self.mutate("G09", "plan", lambda p: p["cases"].pop(), "missing regression")
        self.assertEqual(Audit(self.root).run()["gates"]["G09"]["final"]["passed"], 3)

    def test_f09_temporal_order_and_f10_level(self):
        self.mutate("G05", "interim", lambda r: r.update(at=iso(1)), "out-of-order")
        self.mutate("G11", "plan", lambda p: p.update(mode="replay"), "level too low")
        self.edited_file("G11", "final", "evidence/G11-final-source.json",
                         lambda d: d["C1"].update(value=4), "independent reference")

    def test_f11_rollout_bands(self):
        self.edited_file("G15", "final", "evidence/G15-final-detail.json",
                         lambda d: d["bands"].pop(), "incomplete rollout")
        self.edited_file("G15", "final", "evidence/G15-final-detail.json",
                         lambda d: d["bands"][1].update(eligible=200), "outside policy")
        self.edited_file("G15", "final", "evidence/G15-final-detail.json",
                         lambda d: d["bands"][1].update(end=iso(1510)), "overlapping")

    def test_f12_graph_and_f13_composition(self):
        from gate_contracts import scope_graph
        graph = dict(components={"base": [], "shared": ["base"], "service": ["shared"]},
                     changed=["base"], operations={"remote": ["service"]})
        self.assertEqual(scope_graph({"retain": ["remote"]}, graph), {"remote"})
        graph["operations"].clear()
        with self.assertRaises(ValueError):
            scope_graph({"retain": ["remote"]}, graph)
        self.mutate("G09", "plan", lambda p: p["affected"].pop(), "affected operations")
        self.mutate("G09", "plan", lambda p: p["composition"].update(flags="1"*64), "fingerprint")

    def test_derived_preview_and_stable_handoff(self):
        from deliveries import bundle, preview
        audit = Audit(self.root)
        proposed = preview(audit, "G02")
        self.assertEqual(proposed["operations"]["operation"], audit.groups)
        self.assertEqual({r["id"] for r in proposed["operations"]["owner"]}, {OP, DISABLED})
        self.assertIsNone(proposed["operations"]["owner"][0]["finding"])
        path = read(self.root / "evidence/G16-final-detail.json")["files"]["documents"]
        handoff = bundle(audit)
        self.assertEqual(handoff, read(self.root / path))
        self.assertEqual(handoff["operation_coverage"], Audit(self.root).run()["operation_coverage"])

    def test_alternating_filler_and_wrong_semantic_content(self):
        def fill_all(data):
            for item in data.values():
                for i, key in enumerate(item["content"]):
                    item["content"][key] = ("xx", "yy")[i % 2]
        self.edited_file("G16", "collect", "evidence/G16-deliveries.json", fill_all, "missing content")
        self.edited_file("G16", "collect", "evidence/G16-deliveries.json",
                         lambda d: d["open-items"]["content"].update(items=[{"id": "unverified"}]),
                         "open-items.items")
        self.edited_file("G02", "collect", "evidence/G02-deliveries.json",
                         lambda d: d["operations"]["content"]["owner"].pop(), "missing coverage")
        self.edited_file("G00", "collect", "evidence/G00-deliveries.json",
                         lambda d: d["scope"]["content"].update(disposition="unrelated decision"),
                         "independent facts")

    def test_corrupt_documents_with_updated_manifest(self):
        detail = read(self.root / "evidence/G16-final-detail.json")
        doc = self.root / detail["files"]["documents"]
        verify = self.root / detail["verification"]
        data, saved = doc.read_bytes(), verify.read_bytes()
        try:
            doc.write_bytes(b"X")
            manifest = read(verify)
            manifest["hashes"]["documents"] = content_hash("X")
            save(verify, manifest)
            with self.assertRaisesRegex(ValueError, "document"):
                Audit(self.root).run(("G16", "final"))
        finally:
            doc.write_bytes(data)
            verify.write_bytes(saved)

    def test_f14_delivery_grade(self):
        self.edited_file("G16", "final", "evidence/G16-final-detail.json",
                         lambda d: d.update(kind="documents"), "delivery grade")
        self.edited_file("G16", "final", "evidence/replica.json",
                         lambda d: d.update(clean_copy=False), "clean copy")

    def test_full_workflow_and_inventory(self):
        report = Audit(self.root).run()
        self.assertTrue(report["complete"], report)
        self.assertEqual(len(report["gates"]), 17)
        self.assertEqual(sum(len(c["roles"]) for c in CARDS.values()), 87)
        self.assertEqual(report["highest"], "G15")
        self.assertEqual(report["gates"]["G12"]["final"]["passed"], 3)
        self.assertEqual(report["gates"]["G16"]["status"], "PASS")

    def test_every_gate_rejects_defects_and_missing_receipt(self):
        for gate in GATES:
            for i, phase in enumerate(("interim", "final")):
                with self.subTest(gate=gate, phase=phase):
                    key = ZERO[gate][i].split()[0]
                    self.mutate(gate, phase, lambda o: o["counts"].update({key: 1}), key)
            with self.subTest(gate=gate, phase="collect"):
                self.mutate(gate, "collect", lambda o: o["deliveries"].popitem(), "fields")

    def test_all_87_deliverables_are_required(self):
        for gate in GATES:
            for role in CARDS[gate]["roles"]:
                with self.subTest(gate=gate, role=role):
                    receipt = read(self.root / gate / "collect.json")
                    del receipt["deliveries"][role]
                    with self.assertRaisesRegex(ValueError, role):
                        validate_receipt(gate, receipt, Evidence(self.root))

    def test_wrong_values_are_not_passes(self):
        for v in (None, 8, True, "7"):
            self.mutate("G00", "final", lambda o: o["runs"][0].update(actual=v), "FAIL")
        for status in ("FAIL", "PARTIAL", "BLOCKED", "NOT_RUN", "STALE", "SKIPPED", "N/A"):
            self.mutate("G00", "final", lambda o: o["runs"][0].update(status=status), "status|cases")

    def test_duplicate_and_extra_run(self):
        self.mutate("G00", "final", lambda o: o["runs"].append(o["runs"][0]), "duplicate")
        self.mutate("G00", "final", lambda o: o["runs"][0].update(id="unknown"), "unplanned")
        self.mutate("G00", "plan", lambda o: o.update(cases=[]), "empty required")
        self.mutate("G00", "plan", lambda o: o["exclusions"].update(C1="fake"), "conflicting")

    def test_independent_review_and_order(self):
        self.mutate("G01", "final", lambda o: o.update(independent_method="fixture-method"), "independent")
        self.mutate("G02", "final", lambda o: o.update(at="2000-01-01T10:00:00Z"), "order")
        self.mutate("G05", "final", lambda o: o.update(run_id="G04-final"), "duplicate run")

    def test_identity_and_frozen_matrix(self):
        self.mutate("G02", "plan", lambda o: o["operations"].update(retain=["delete.v1"]), "duplicate")
        self.mutate("G05", "final", lambda o: o.update(mapped_operations=["other"]), "missing")
        self.mutate("G06", "plan", lambda o: o.update(matrix=[]), "matrix")
        self.mutate("G07", "final", lambda o: o.update(rejected=["missing"]), "controls")
        self.mutate("G09", "plan", lambda o: o["cases"][0].update(expected=8), "frozen")
        self.mutate("G12", "final", lambda o: o.update(reachable=["delete.v1"]), "P-A.*A-P.*A&D")

    def test_engineering_mode_and_thresholds(self):
        for k, v in (("exit_code", 1), ("executed", 0), ("ignored", 2), ("failed", 1)):
            self.mutate("G08", "final", lambda o: o["commands"]["tests"].update({k: v}), k)
        self.mutate("G08", "final", lambda o: o["commands"]["tests"].update(executed=99), "export")
        self.mutate("G10", "final", lambda o: o.update(mode="mock"), "mode")
        self.mutate("G10", "plan", lambda o: o.update(mode="no-dependency"), "basis")
        self.mutate("G13", "final", lambda o: o["measurements"].update(duration_seconds=9), "threshold")
        self.mutate("G14", "final", lambda o: o["measurements"].update(lost_units=11), "threshold")
        self.mutate("G14", "plan", lambda o: o.update(version="replacement"), "STALE")
        self.mutate("G15", "interim", lambda o: o["checkpoint"].update(samples=1), "shortfall")
        self.mutate("G15", "final", lambda o: o["measurements"].update(traffic_percent=20), "traffic")
        self.mutate("G15", "plan", lambda o: o.update(environment="other"), "authorization")
        self.mutate("G16", "final", lambda o: o.update(recovered={}), "recovery")

    def test_receipts_and_paths(self):
        self.mutate("G00", "collect", lambda o: o.update(blockers=["open"]), "blockers")
        self.mutate("G00", "collect", lambda o: o["deliveries"]["scope"].update(anchor="absent"), "anchor")
        for path in ("../secret", "evidence/../project.json", "evidence/C:temp", "/tmp/fixture"):
            self.mutate("G00", "final", lambda o: o.update(evidence=path), "path|relative")

    def test_frozen_files_and_plan_cannot_drift(self):
        self.mutate("G00", "plan", lambda o: o.update(owner="changed"), "STALE")
        path = self.root / "evidence/G01-final.txt"
        before = path.read_bytes()
        try:
            for content in (b"", b"replaced"):
                path.write_bytes(content)
                report = Audit(self.root).run()
                self.assertFalse(report["complete"])
                self.assertEqual(report["gates"]["G01"]["status"], "STALE")
                self.assertEqual(report["gates"]["G02"]["status"], "BLOCKED")
        finally:
            path.write_bytes(before)

    def test_export_and_raw_log_must_match(self):
        self.mutate("G00", "final", lambda o: o.update(run_id="other"), "export mismatch")
        self.mutate("G00", "final", lambda o: o["runs"][0].update(evidence="evidence/absent"), "STALE")

    def test_movable_and_pinned(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "copy"
            shutil.copytree(self.root, dest)
            pin = Audit(self.root).run()["digest"]
            for expected, code in ((pin, 0), ("tampered", 1)):
                result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "refactor.py"),
                                         "report", str(dest), "--task", "rollout",
                                         "--policy", str(authority(self.root)), "--pin", expected], capture_output=True)
                self.assertEqual(result.returncode, code, result.stderr or [v.get("error") for v in json.loads(result.stdout)["gates"].values()])
                self.assertEqual(json.loads(result.stdout)["complete"], code == 0)


class ShortRun(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name) / "record"
        initialize(self.root, "G03", "scope-v1", "Node HTTP", "C# RPC")

    def test_f01_default_invocation_and_caller_scope(self):
        cli = [sys.executable, "-B", str(SCRIPTS / "refactor.py")]
        full = self.root.parent / "full"
        result = subprocess.run(cli + ["start", str(full)], capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["route"], list(route("G14")))
        complete(self.root, route("G03"))
        wrong = subprocess.run(cli + ["report", str(self.root)], capture_output=True)
        self.assertNotEqual(wrong.returncode, 0)
        self.assertIn(b"endpoint mismatch", wrong.stderr)
        proper = subprocess.run(cli + ["report", str(self.root), "--task", "analysis"], capture_output=True)
        self.assertEqual(proper.returncode, 0)
        self.assertFalse(json.loads(proper.stdout)["ready_for_release"])
        with self.assertRaisesRegex(ValueError, "outside"):
            Audit(self.root, self.root / "evidence")

    def test_f06_failure_snapshot_changes(self):
        for phase in PHASES[:3]:
            fill(self.root, "G00", phase)
            if phase != "final":
                Audit(self.root).run(("G00", phase))
        path = self.root / "G00/final.json"
        obj = read(path)
        obj["runs"][0].update(actual=9, status="FAIL")
        save(path, obj)
        complete(self.root, ["G16"])
        before = Audit(self.root).run()
        self.assertFalse(before["complete"])
        self.assertEqual(before["gates"]["G16"]["status"], "PASS")
        for file in (path, self.root / "evidence/G00-final.txt"):
            original = file.read_bytes()
            file.write_bytes(original + b" ")
            after = Audit(self.root).run()
            self.assertNotEqual(before["digest"], after["digest"])
            self.assertEqual(after["gates"]["G16"]["status"], "STALE")
            file.write_bytes(original)
        obj["runs"][0].update(actual=999)
        save(path, obj)
        self.assertNotEqual(before["digest"], Audit(self.root).run()["digest"])

    def test_record_format_and_case_oracles(self):
        self.assertFalse((authority(self.root) / "case_oracles.json").exists())
        full = self.root.parent / "full"
        initialize(full, "G14", "scope", "source", "target")
        self.assertEqual(read(authority(full) / "case_oracles.json"), {})
        self.assertEqual(Audit(full).run()["operation_coverage"], {"status": "UNKNOWN"})
        project = read(full / "project.json")
        self.assertEqual(project["version"], "13")
        for old in ("1.9.1", "2", "3", "4", "5", "6", "7", "8", "9", "10"):
            project["version"] = old
            save(full / "project.json", project)
            save(authority(full) / "mandate.json", project)
            with self.assertRaisesRegex(ValueError, "unsupported record version"):
                Audit(full)

    def test_standalone_project_inference_and_templates(self):
        from refactor import discover
        project = self.root.parent / "other"
        project.mkdir()
        (project / "go.mod").write_text("module sample")
        (project / "pyproject.toml").write_text("[project]")
        source, baseline, rust = discover(project)
        self.assertEqual(source, "Go+Python")
        self.assertFalse(rust)
        (project / "go.mod").write_text("module changed")
        self.assertNotEqual(discover(project)[1], baseline)
        fill(self.root, "G00", "plan")
        Audit(self.root).run(("G00", "plan"))
        template = read(self.root / "G00/deliveries.template.json")
        self.assertEqual(set(template), set(CARDS["G00"]["roles"]))
        self.assertFalse(Audit(self.root).run()["complete"])

    def test_external_mandate_cannot_be_replaced_inside_record(self):
        project = read(self.root / "project.json")
        project["scope"] = "alternative"
        save(self.root / "project.json", project)
        with self.assertRaisesRegex(ValueError, "mandate"):
            Audit(self.root)

    def test_previous_attempt_cannot_supply_current_evidence(self):
        prior = dict(revision="old", version="older", cases={"C1": "PASS"}, seal=digest("prior"))
        save(authority(self.root) / "history.json", {"G00-interim": prior})
        fill(self.root, "G00", "plan")
        Audit(self.root).run(("G00", "plan"))
        fill(self.root, "G00", "interim")
        with self.assertRaisesRegex(ValueError, "archived"):
            Audit(self.root).run(("G00", "interim"))

    def test_early_stop(self):
        complete(self.root, route("G03"))
        result = Audit(self.root).run()
        self.assertTrue(result["complete"])
        self.assertEqual(result["highest"], "G03")
        self.assertEqual(result["gates"]["G15"]["status"], "OUT_OF_SCOPE")

    def test_blocked_recovery(self):
        with self.assertRaisesRegex(ValueError, "upstream"):
            Audit(self.root).run(("G01", "plan"))
        complete(self.root, ["G16"])
        result = Audit(self.root).run()
        self.assertEqual(result["gates"]["G16"]["status"], "PASS")
        self.assertFalse(result["complete"])

    def test_missing_case_stays_in_denominator(self):
        for phase in PHASES[:3]:
            fill(self.root, "G00", phase)
            if phase == "plan":
                path = self.root / "G00/plan.json"
                plan = read(path)
                plan["cases"].append(dict(plan["cases"][0], id="C2"))
                save(path, plan)
            if phase != "final":
                Audit(self.root).run(("G00", phase))
        final = self.root / "G00/final.json"
        record = read(final)
        record["runs"].pop()
        save(final, record)
        stats = Audit(self.root).run()["gates"]["G00"]["final"]
        self.assertEqual(stats["required"], 2)
        self.assertEqual(stats["passed"], 1)
        self.assertEqual(stats["results"]["C2"], "NOT_RUN")

    def test_rust_profile_requires_workspace_verify(self):
        from gate_checks import validate_plan
        from gate_policy import plan_template
        obj = plan_template("G08")
        for key, value in obj.items():
            if value == "":
                obj[key] = "fixture"
        obj["inputs"] = "evidence/input.txt"
        (self.root / obj["inputs"]).write_text("cargo metadata")
        obj["cases"][0].update(id="reject-input", subject="POST", rule="reject", input="abc", expected=400,
                               environment="runtime", variant="invalid")
        ctx = Audit(self.root)
        ctx.project["rust_workspace"] = True
        ctx.plans["G06"] = dict(matrix=[])
        obj["commands"]["tests"] = "cargo test"
        with self.assertRaisesRegex(ValueError, "xtask"):
            validate_plan(ctx, "G08", obj, Evidence(self.root))
        obj["commands"]["tests"] = "cargo xtask verify"
        validate_plan(ctx, "G08", obj, Evidence(self.root))

    def test_invalid_input(self):
        with self.assertRaisesRegex(ValueError, "scope|empty"):
            initialize(self.root, "G00", "scope", "Ruby", "PHP")
        for raw in ('{"v": 1, "v": 2}', '{"bad": NaN}', '[]', '{'):
            (self.root / "project.json").write_text(raw)
            with self.assertRaises(ValueError):
                Audit(self.root)


if __name__ == "__main__":
    unittest.main()

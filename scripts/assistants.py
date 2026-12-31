"""Resolve pinned reading material only. Never import, install or execute a helper."""

import hashlib
import json
import os
from pathlib import Path

from gate_checks import require, safe_path
from gate_policy import GUIDE

REFERENCE_VERSION = "1.10.0"


def resolve(spec, roots):
    for root in roots:
        try:
            root = root.resolve()
            paths = []
            for name, expected in spec["files"].items():
                path = safe_path(root, spec["id"] + "/" + name)
                if path.stat().st_size > 2_000_000:
                    break
                raw = path.read_bytes().replace(b"\r\n", b"\n")
                if hashlib.sha256(raw).hexdigest() != expected:
                    break
                paths.append(str(path))
            else:
                return paths
        except (OSError, ValueError, RuntimeError):
            continue
    return []


def assistants(gates, http=None, roots=None):
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    if roots is None:
        roots = [GUIDE.parent / "skills", home / "skill-resources" / "rust-server-architecture" / REFERENCE_VERSION,
                 home / "skills", Path.home() / ".agents" / "skills"]
    routes = []
    for spec in json.loads(GUIDE.with_name("assistants.json").read_text(encoding="utf-8")):
        applicable = sorted(set(gates).intersection(spec["gates"]))
        if not applicable or (http is False and spec["http_only"]):
            continue
        paths = resolve(spec, roots)
        required = any(g <= "G14" for g in applicable)
        routes.append(dict(id=spec["id"], gates=applicable, task=spec["task"], required=required,
                           http_only=spec["http_only"], references=paths,
                           mode="local-reference" if paths else ("missing" if required else "builtin")))
    return routes


# Only these verified Markdown sections are inputs. No commands from them are evaluated.
BLUEPRINT = "architecture-blueprint-generator"
WRITING = "documentation"
TOPICS = {
    BLUEPRINT: {
        "stack": "1. Architecture Detection and Analysis",
        "architecture": "2. Architectural Overview",
        "diagrams": "3. Architecture Visualization",
        "dependencies": "5. Architectural Layers and Dependencies",
        "data": "6. Data Architecture",
        "risks": "7. Cross-Cutting Concerns Implementation",
        "calls": "8. Service Communication Patterns",
        "tests": "11. Testing Architecture",
        "deployment": "12. Deployment Architecture",
    },
    WRITING: {"decisions": "Architecture Doc", "summary": "Principles"},
}


DESIGN_TOPICS = {
    BLUEPRINT: {**TOPICS[BLUEPRINT],
                "components": "4. Core Architectural Components",
                "implementation": "10. Implementation Patterns",
                "evolution": "13. Extension and Evolution Patterns"},
    WRITING: {**TOPICS[WRITING], "runbook": "Runbook"},
}


OPENAPI = "openapi-spec-generation"
CONTRACT_TOPICS = {
    WRITING: {"summary": "Principles", "docs": "API Documentation",
              "flows": "Architecture Doc", "recovery": "Runbook"},
    OPENAPI: {"standard": "1. OpenAPI 3.1 Structure", "approach": "2. Design Approaches",
              "security": "Don'ts", "examples": "Do's", "template": "Template 1: Complete API Specification"},
}


TECHNIQUES = "test-design-techniques"
GENERATOR = "api-to-testcase-generator"
PROPERTIES = "property-based-testing"
TEST_TOPICS = {
    "G14": {
        "release-engineering": {"manifest": "Bind release inputs", "enabled": "Compare entry sets"},
        "reproducible-build-verification": {"clean": "Isolate both builds", "reproduce": "Compare binary digests"},
        "deployment-validation": {"deploy": "Inspect the deployed instance", "health": "Check live endpoints"},
        "release-readiness-review": {"blockers": "Resolve release blockers", "limits": "Evaluate recovery bounds"},
        "cutover-rehearsal": {"traffic": "Verify traffic steps", "transfer": "Transfer write ownership"},
        "rollback-rehearsal": {"rollback": "Execute the recovery plan", "fallback": "Exercise restoration"},
        "observability-validation": {"signals": "Correlate observable signals", "resources": "Enforce operating budgets"},
        "inflight-operation-reconciliation": {"ledger": "Reconcile accepted operations", "once": "Check ambiguous acknowledgements"},
        "fault-injection-testing": {"inject": "Contain injected faults", "recover": "Confirm recovery"},
        "database-compatibility-testing": {"schema": "Inspect the schema", "transaction": "Exercise transactions"},
        "data-migration-validation": {"snapshot": "Preserve representative history", "balance": "Reconcile every key"},
        "property-based-testing": {"property": "Property catalog", "seeds": "Pin the edge cases you already know about"},
        "regression-impact-analysis": {"impact": "Follow consumers", "history": "Replay accepted history"},
    },
    "G13": {
        "performance-testing": {"baseline": "Match performance inputs", "latency": "Recompute latency"},
        "load-testing": {"load": "Check load bands", "stress": "Observe peak traffic"},
        "capacity-planning": {"capacity": "Measure capacity", "headroom": "Check headroom"},
        "concurrency-testing": {"contention": "Observe contention", "idempotent": "Verify idempotent effects"},
        "security-acceptance-testing": {"permission": "Review permissions", "isolation": "Check ownership"},
        "endurance-testing": {"soak": "Sustain traffic", "cooldown": "Verify cooldown"},
        "resource-profiling": {"budget": "Check resource ceilings", "leak": "Detect retained resources"},
        "fault-injection-testing": {"inject": "Contain injected faults", "recover": "Confirm recovery"},
        "database-compatibility-testing": {"schema": "Inspect the schema", "transaction": "Exercise transactions"},
        "data-migration-validation": {"snapshot": "Preserve representative history", "balance": "Reconcile every key"},
        "property-based-testing": {"property": "Property catalog", "seeds": "Pin the edge cases you already know about"},
        "regression-impact-analysis": {"impact": "Follow consumers", "history": "Replay accepted history"},
    },
    "G12": {
        "consumer-integration-testing": {"inventory": "Identify deployed consumers", "integrity": "Check runtime integrity"},
        "end-to-end-testing": {"journey": "Trace a complete journey", "terminal": "Read terminal outcomes"},
        "consumer-driven-contract-testing": {"usage": "Extract client dependencies", "wire": "Verify on the wire"},
        "async-workflow-testing": {"events": "Follow asynchronous delivery", "recovery": "Check bounded recovery"},
        "api-compatibility-testing": {"endpoint": "Match endpoints", "rejection": "Compare rejections"},
        "behavior-equivalence-testing": {"transition": "Check state transitions", "effects": "Verify effects"},
        "data-migration-validation": {"snapshot": "Preserve representative history", "balance": "Reconcile every key"},
        "fault-injection-testing": {"inject": "Contain injected faults", "recover": "Confirm recovery"},
        "regression-impact-analysis": {"impact": "Follow consumers", "history": "Replay accepted history"},
        GENERATOR: {"contract": "Quality Checklist", "execute": "Step 3 — Generate Test Code"},
        PROPERTIES: {"property": "Property catalog", "regression": "Pin the edge cases you already know about"}},

    "G11": {
        "differential-testing": {"pair": "Pair independent observations", "isolate": "Isolate and restore"},
        "api-compatibility-testing": {"endpoint": "Match endpoints", "rejection": "Compare rejections"},
        "response-diff-analysis": {"structure": "Preserve structure", "normalize": "Constrain normalization"},
        "behavior-equivalence-testing": {"transition": "Check state transitions", "effects": "Verify effects"},
        "database-compatibility-testing": {"schema": "Inspect the schema", "transaction": "Exercise transactions"},
        "data-migration-validation": {"snapshot": "Preserve representative history", "balance": "Reconcile every key"},
        "fault-injection-testing": {"inject": "Contain injected faults", "recover": "Confirm recovery"},
        "regression-impact-analysis": {"impact": "Follow consumers", "history": "Replay accepted history"},
        GENERATOR: {"contract": "Quality Checklist", "execute": "Step 3 — Generate Test Code"},
        PROPERTIES: {"property": "Property catalog", "regression": "Pin the edge cases you already know about"}},

    "G10": {
        "dependency-integration-testing": {"inventory": "Freeze the inventory", "instance": "Observe the instance"},
        "database-compatibility-testing": {"schema": "Inspect the schema", "transaction": "Exercise transactions"},
        "middleware-integration-testing": {"expiry": "Check cache boundaries", "delivery": "Trace delivery and storage"},
        "external-service-contract-testing": {"protocol": "Check the remote contract", "callback": "Read the terminal result"},
        "data-migration-validation": {"snapshot": "Preserve representative history", "balance": "Reconcile every key"},
        "fault-injection-testing": {"inject": "Contain injected faults", "recover": "Confirm recovery"},
        "regression-impact-analysis": {"impact": "Follow consumers", "history": "Replay accepted history"},
        GENERATOR: {"contract": "Quality Checklist", "execute": "Step 3 — Generate Test Code"},
        PROPERTIES: {"property": "Property catalog", "regression": "Pin the edge cases you already know about"}},

    "G09": {
        "batch-implementation-planning": {"plan": "Reconcile the wave", "checkpoint": "Set a checkpoint"},
        "batch-code-implementation": {"implement": "Implement the task", "restore": "Verify the source and recovery"},
        "architecture-conformance-review": {"boundary": "Check the dependency graph", "deviation": "Resolve design drift"},
        "regression-impact-analysis": {"impact": "Follow consumers", "history": "Replay accepted history"},
        "pilot-test-driven-development": {"red": "Expose a specific failure", "green": "Implement and repeat"},
        "pilot-code-review": {"architecture": "Inspect the implementation", "review": "Check independent evidence"},
        GENERATOR: {"contract": "Quality Checklist", "execute": "Step 3 — Generate Test Code"},
        PROPERTIES: {"property": "Property catalog", "regression": "Pin the edge cases you already know about"}},

    "G08": {
        "pilot-project-engineering": {"selection": "Choose the pilot", "build": "Build from clean sources",
                                      "recovery": "Rehearse restoration"},
        "pilot-test-driven-development": {"red": "Expose a specific failure", "green": "Implement and repeat"},
        "pilot-code-review": {"architecture": "Inspect the implementation", "review": "Check independent evidence"},
        GENERATOR: {"contract": "Quality Checklist", "execute": "Step 3 — Generate Test Code"},
        PROPERTIES: {"property": "Property catalog", "regression": "Pin the edge cases you already know about"}},

    "G06": {
        TECHNIQUES: {"partition": "Equivalence partitioning", "boundary": "Boundary value analysis",
                     "decision": "Decision tables", "transition": "State-transition testing"},
        GENERATOR: {"extract": "Step 1 — Parse the API Definition", "strategy": "Step 2 — Determine Test Strategy",
                    "runner": "Step 3 — Generate Test Code"}},
    "G07": {
        GENERATOR: {"audit": "Quality Checklist", "delivery": "Step 4 — Output Structure"},
        PROPERTIES: {"property": "Property catalog", "vacuity": "The two ways a property test asserts nothing",
                     "seeds": "Pin the edge cases you already know about",
                     "shrink": "Ground the property before you trust the failure",
                     "review": "Tautological"}},
}


def instructions(gate, roots=None, http=True):
    """Bind stable, portable method inputs to a seal, never machine-specific paths."""
    import re
    selected = {s["id"]: s for s in assistants([gate], roots=roots, http=http)}
    methods = {}
    topics = DESIGN_TOPICS if gate == "G04" else TOPICS
    if gate == "G05":
        topics = CONTRACT_TOPICS if http else {WRITING: CONTRACT_TOPICS[WRITING]}
    if gate in TEST_TOPICS:
        topics = TEST_TOPICS[gate]
    for name in (topics if gate >= "G03" else [BLUEPRINT]):
        route = selected.get(name)
        require(route and route["mode"] == "local-reference", f"required analysis skill missing or invalid: {name}")
        raw = Path(route["references"][0]).read_bytes().replace(b"\r\n", b"\n")
        spec = next(s for s in json.loads(GUIDE.with_name("assistants.json").read_text(encoding="utf8"))
                    if s["id"] == name)
        sha = hashlib.sha256(raw).hexdigest()
        require(sha == spec["files"]["SKILL.md"], "analysis skill changed during read")
        text = raw.decode("utf8")
        for rel, path in zip(list(spec["files"])[1:], route["references"][1:]):
            extra = Path(path).read_bytes().replace(b"\r\n", b"\n")
            require(hashlib.sha256(extra).hexdigest() == spec["files"][rel], "skill template changed")
            text += "\n" + extra.decode("utf8")
        sections = {}
        for key, heading in topics[name].items():
            match = re.search(r"^#{2,3} " + re.escape(heading) + r"\n(.*?)(?=^#{2,3} |\Z)", text, re.M | re.S)
            require(match and match[1].strip(), "missing analysis instruction " + key)
            sections[key] = dict(heading=heading, guidance=match[1].strip())
        methods[name] = dict(source=spec["source"], sha256=sha, sections=sections)
        if gate >= "G05":
            methods[name]["files"] = spec["files"]
    return methods

"""Strict validation of one backend gate. No subprocesses or network access."""

import datetime as dt
import hashlib
import json
import math
import re
import stat
from collections import Counter
from pathlib import Path, PureWindowsPath

from gate_policy import (
    CARDS, COVERAGE, ROLES, DISPOSITIONS, ENGINEERING, LIMITS, MODES, STATES, ZERO,
    case_template, plan_template,
)


class AssertionFailure(ValueError):
    """An actual measurement violates the gate, even if later checks are missing."""


def passed(ok, reason):
    if not ok:
        raise AssertionFailure(reason)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"duplicate key: {key}")
        obj[key] = value
    return obj


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def read(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    encode(data)  # disallow nonfinite numbers, including overflowing exponents
    require(type(data) is dict, f"object required: {path.name}")
    return data


def fields(obj, expected):
    require(type(obj) is dict, "expected an object")
    diff = set(obj) ^ set(expected)
    require(not diff, f"missing or unexpected fields: {sorted(diff)}")


def string(value):
    require(isinstance(value, str) and value.strip().lower() not in
            ("", "-", "todo", "tbd", "n/a", "null", "...", "pass", "待填"), f"missing text: {value!r}")
    return value


def texts(obj, names):
    for key in names.split():
        try:
            string(obj[key])
        except ValueError as exc:
            raise ValueError(f"{key}: {exc}") from exc


def ids(seq, label):
    require(type(seq) is list, f"{label}: list required")
    result = set(map(string, seq))
    require(len(seq) == len(result), f"{label}: duplicate ID")
    return result


def equal_sets(expected, actual, label):
    require(expected == actual, f"{label}: missing={sorted(expected-actual)}, extra={sorted(actual-expected)}")


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def count(x, minimum=0):
    return type(x) is int and x >= minimum


def compare(actual, op, target):
    if op == "eq":
        return encode(actual) == encode(target)
    if op == "set":
        return ids(actual, "actual") == ids(target, "expected")
    require(op in ("<=", ">=") and number(target) and number(actual), "invalid numerical assertion")
    return actual <= target if op == "<=" else actual >= target


def safe_path(root, rel):
    string(rel)
    path = root
    for part in rel.split("/"):
        require(part and part not in (".", "..") and not part.endswith((" ", "."))
                and not re.search(r'[\\:\x00-\x1f]', part)
                and not PureWindowsPath(part).is_reserved(), f"unsafe path: {rel}")
        path = path / part
        info = path.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                f"linked path: {rel}")
    require(path.is_file() and root in path.resolve().parents, f"expected local file: {rel}")
    return path


class Evidence:
    """Capture file contents, not just filenames, for the phase seal."""

    def __init__(self, root):
        self.root = root
        self.files = {}

    def add(self, rel):
        require(string(rel).startswith("evidence/"), "use evidence/<relative-file>")
        if rel in self.files:
            return self.root / rel
        path = safe_path(self.root, rel)
        raw = path.read_bytes()
        require(bool(raw.strip()), f"empty evidence: {rel}")
        self.files[rel] = hashlib.sha256(raw).hexdigest()
        return path


def validate_case(c, matrix=False):
    keys = set(case_template())
    if matrix:
        keys.update(("gate", "environment"))
        require(c["gate"] in ("G08", "G09", "G10", "G11", "G12", "G13", "G14"),
                "invalid execution gate")
        string(c["environment"])
    fields(c, keys)
    texts(c, "id subject rule input environment variant")
    target = c["expected"]
    if isinstance(target, str):
        string(target)
    require(target is not None and compare(target, c["op"], target), f"invalid expectation {c['id']}")


def validate_plan(ctx, gate, plan, proof):
    fields(plan, plan_template(gate))
    texts(plan, "owner scope environment version inputs method budget stop_action")
    proof.add(plan["inputs"])
    cases = plan["cases"]
    require(type(cases) is list and cases, "empty required set")
    for c in cases:
        validate_case(c)
    selected = ids([c["id"] for c in cases], "cases")
    exclusions = plan["exclusions"]
    require(type(exclusions) is dict and not selected.intersection(exclusions), "conflicting exclusions")
    for key, basis in exclusions.items():
        string(key)
        proof.add(basis)
    if gate in MODES:
        require(plan["mode"] in MODES[gate], f"mode must be one of {MODES[gate]}")
    if gate == "G02":
        groups = plan["operations"]
        fields(groups, DISPOSITIONS)
        all_ops = ids([x for k in groups for x in sorted(ids(groups[k], k))], "operations")
        require(all_ops, "empty discovery")
    if gate == "G06":
        matrix = plan["matrix"]
        require(type(matrix) is list and matrix, "missing case matrix")
        for row in matrix:
            validate_case(row, True)
        ids([r["id"] for r in matrix], "matrix")
    if gate in COVERAGE:
        require(ctx.enabled <= {c["subject"] for c in cases}, "untested enabled operations")
    if gate in ENGINEERING:
        commands = plan["commands"]
        require(type(commands) is dict and "tests" in commands, "native tests required")
        for key, cmd in commands.items():
            string(key)
            string(cmd)
        if ctx.project["rust_workspace"]:
            require("cargo xtask verify" in commands.values(), "missing cargo xtask verify")
    if gate in LIMITS:
        limits = plan["limits"]
        require(type(limits) is dict and LIMITS[gate].keys() <= limits.keys(), "missing mandatory limits")
        for name, limit in limits.items():
            fields(limit, ("op", "unit", "target"))
            string(name)
            string(limit["unit"])
            op, target = limit["op"], limit["target"]
            required = LIMITS[gate].get(name)
            require(op in ("<=", ">=") and required in (op, None) and number(target),
                    f"invalid limit {name}")
            if required:
                require(target >= 0 and (op == "<=" or target > 0), f"invalid target {name}")
            if name == "traffic_percent":
                require(target <= 100, "invalid traffic")
            if name == "samples":
                require(count(target, 1), "invalid sample count")
    if gate == "G10" and plan["mode"] == "no-dependency":
        require("dependencies" in exclusions, "missing no-dependency basis")
    if gate == "G14":
        require(not ctx.groups["pending"], "undecided operations")
        require("static" not in [ctx.comparison_scope["shared"], *ctx.comparison_scope["levels"].values()],
                "G11 static reference insufficient for readiness")
        for earlier, restricted in (("G09", "simulation"), ("G11", "static"), ("G12", "equivalent-replay")):
            require(ctx.plans[earlier]["mode"] != restricted, f"{earlier} insufficient for readiness")
    if "G10" <= gate <= "G15":
        require(plan["version"] == ctx.plans["G09"]["version"], "STALE candidate version")
    if gate == "G15":
        point = plan["checkpoint"]
        fields(point, ("duration_seconds", "samples", "traffic_percent"))
        require(count(point["samples"], 1), "invalid checkpoint samples")
        for key, v in point.items():
            require(number(v) and 0 < v <= plan["limits"][key]["target"], f"invalid checkpoint {key}")
        auth = read(proof.add(plan["authorization"]))
        fields(auth, "approved authority reference scope version environment traffic_percent".split())
        texts(auth, "authority reference")
        require(auth["approved"] is True and auth["scope"] == ctx.project["scope"]
                and auth["version"] == plan["version"] and auth["environment"] == plan["environment"]
                and number(auth["traffic_percent"])
                and auth["traffic_percent"] == plan["limits"]["traffic_percent"]["target"],
                "release authorization mismatch")


def timestamp(value):
    time = dt.datetime.fromisoformat(string(value).replace("Z", "+00:00"))
    require(time.utcoffset() is not None and time <= dt.datetime.now(dt.timezone.utc), "invalid time")
    return time


def validate_runs(plan, record, proof, final, stats):
    expected = {c["id"]: c for c in plan["cases"]}
    runs = record["runs"]
    require(type(runs) is list and runs, "missing runs")
    observed = ids([r["id"] for r in runs], "runs")
    require(observed <= expected.keys(), f"unplanned runs: {sorted(observed-expected.keys())}")
    results = dict.fromkeys(expected, "NOT_RUN")
    errors = []
    for row in runs:
        fields(row, ("id", "actual", "status", "evidence"))
        key, status = row["id"], row["status"]
        require(status in STATES, f"{key}: invalid status")
        results[key] = status
        if status in ("PASS", "FAIL"):
            c = expected[key]
            if row["actual"] is None or not compare(row["actual"], c["op"], c["expected"]):
                results[key] = "FAIL"
            try:
                proof.add(row["evidence"])
            except (ValueError, OSError) as err:
                errors.append(f"{key}: {err}")
                if results[key] != "FAIL":
                    results[key] = "STALE"
    counts = Counter(results.values())
    stats.update(results=results, counts=dict(counts), required=len(expected),
                 executed=counts["PASS"] + counts["FAIL"], passed=counts["PASS"])
    bad = {k: v for k, v in results.items() if v != "PASS" and (final or k in observed)}
    require(not errors and not bad, f"unmet cases {bad} {errors}")


def validate_final(ctx, gate, plan, record, proof):
    if gate in LIMITS:
        measured = record["measurements"]
        fields(measured, plan["limits"])
        shortfalls = []
        for name, limit in plan["limits"].items():
            actual = measured[name]
            ok = compare(actual, limit["op"], limit["target"])
            if not ok and name in ("duration_seconds", "samples"):
                shortfalls.append(name)
            else:
                passed(ok, f"missed threshold {name}")
            if name in LIMITS[gate] and name != "quality_metric":
                require(actual >= 0, f"invalid measurement {name}")
            if name == "samples":
                require(count(actual, 1), "invalid sample count")
            if name == "traffic_percent":
                require(actual == limit["target"], "unauthorized traffic")
        require(not shortfalls, f"PARTIAL missed threshold {shortfalls}")
    if gate in ENGINEERING:
        fields(record["commands"], plan["commands"])
        for key, cmd in record["commands"].items():
            fields(cmd, "exit_code executed failed ignored log".split())
            for k in ("exit_code", "failed", "ignored"):
                passed(count(cmd[k]) and cmd[k] == 0, f"{key}: {k}")
            passed(count(cmd["executed"], 1), f"{key}: executed must be positive")
            proof.add(cmd["log"])
    if gate in COVERAGE:
        reachable = ids(record["reachable"], "reachable")
        tested = {c["subject"] for c in plan["cases"]}
        planned = ctx.enabled
        diff = {"P-A": sorted(planned-reachable), "A-P": sorted(reachable-planned),
                "P-T": sorted(planned-tested), "A&D": sorted(reachable & set(ctx.groups["disable"]))}
        passed(not any(diff.values()), f"coverage: {diff}")
    if "G02" <= gate <= "G06":
        groups = plan["operations"] if gate == "G02" else ctx.groups
        required = set(sum(groups.values(), [])) if gate <= "G04" else ctx.enabled | set(ctx.groups["disable"])
        equal_sets(required, ids(record["mapped_operations"], "mapped"), "operations")
    if gate == "G07":
        controls = {"missing", "duplicate", "wrong-version", "empty-observation",
                    "wrong-value", "extra-effect", "out-of-order", "early-stop"}
        require(controls <= ids(record["rejected"], "rejected"), "missing negative controls")
    if gate == "G16":
        require(encode(record["recovered"]) == encode(ctx.index()), "incorrect recovery index")


def validate_observation(ctx, gate, phase, plan, record, interim, proof, stats):
    final = phase == "final"
    texts(record, "run_id collector evidence environment version")
    for key in ("version", "environment", "mode"):
        require(record.get(key) == plan.get(key), f"STALE {key}")
    at = timestamp(record["at"])
    observation = read(proof.add(record["evidence"]))
    counts = record["counts"]
    fields(counts, ZERO[gate][int(final)].split())
    for name, value in counts.items():
        require(count(value), f"missing count {name}")
        passed(value == 0, f"{name} must be zero")
    if final:
        string(record["independent_method"])
        require(record["independent_method"] != plan["method"], "independent verification required")
        require(record["run_id"] != interim["run_id"] and at >= timestamp(interim["at"])
                and record["evidence"] != interim["evidence"], "reused or out-of-order observation")
    else:
        string(record["counterexample"])
        if gate == "G15":
            point = record["checkpoint"]
            fields(point, plan["checkpoint"])
            for key, target in plan["checkpoint"].items():
                passed(number(point[key]) and point[key] >= target, f"checkpoint shortfall {key}")
            passed(count(point["samples"], 1) and
                   point["traffic_percent"] == plan["checkpoint"]["traffic_percent"],
                   "invalid checkpoint samples or traffic")
    validate_runs(plan, record, proof, final, stats)
    if final:
        validate_final(ctx, gate, plan, record, proof)
    # Independently exported observations bind each value to a run and candidate.
    measured = {k: record[k] for k in ("run_id", "version", "environment", "mode", "counts",
                                      "measurements", "checkpoint", "reachable", "mapped_operations", "rejected")
                if k in record}
    measured["values"] = {r["id"]: r["actual"] for r in record["runs"]}
    if final and gate in ENGINEERING:
        measured["commands"] = {
            key: dict(command=plan["commands"][key], **{k: v for k, v in result.items() if k != "log"})
            for key, result in record["commands"].items()
        }
    require(encode(observation) == encode(measured), "STALE observation export mismatch")


def validate_receipt(gate, receipt, proof, ctx=None):
    texts(receipt, "receiver reproduce next_action")
    require(type(receipt["open_items"]) is list, "invalid open items")
    index = {}
    for item in receipt["open_items"]:
        fields(item, "id owner impact resume gate obligations due blocking".split())
        texts(item, "id owner impact resume due")
        require(item["gate"] in CARDS and type(item["blocking"]) is bool, "unclassified issue")
        require(ids(item["obligations"], "affected obligations"), "missing issue scope")
        require(item["id"] not in index, "duplicate issue")
        index[item["id"]] = item
    blockers = {k for k, v in index.items() if v["blocking"]}
    require(ids(receipt["blockers"], "blockers") == blockers, "blockers disagree with open items")
    if gate != "G16":
        require(not blockers, "unresolved blockers")
    if ctx is not None:
        for key, item in index.items():
            if not item["blocking"]:
                from gate_contracts import outside, same
                decision = outside(ctx, "deferred").get(key)
                require(decision is not None and key not in CARDS, "unapproved deferral")
                fields(decision, ("reviewer", "basis", "issue"))
                texts(decision, "reviewer basis")
                same(decision["issue"], digest(item), "deferral approval")
                # Only separately declared future work can be deferred. Unknown IDs fail closed.
                future = outside(ctx, "future")
                protected = set(ctx.cases) | set(CARDS) | set(ROLES) | set(getattr(ctx, "rules", {}))
                protected.update(r["slot"] for r in getattr(ctx, "rules", {}).values())
                if "G02" in ctx.plans:
                    protected.update(sum(ctx.groups.values(), []))
                for name, plan in ctx.plans.items():
                    protected.update(plan.get("limits", {}))
                    protected.update(plan.get("composition", {}).values())
                    for case in plan["cases"] + plan.get("matrix", []):
                        protected.update((case["id"], case["subject"], case["rule"]))
                for obligation in item["obligations"]:
                    require(obligation in future and obligation not in protected and
                            obligation.startswith("future/"), "cannot defer required evidence")
                    string(future[obligation])
        if gate == "G16":
            from gate_contracts import outside, same
            same(sorted(outside(ctx, "deferred")), sorted(set(index) - blockers), "deferred register")
            for key, item in ctx.open_items.items():
                same(index.get(key), item, "dropped recovery issue")
            ctx.release_blockers = sorted(blockers)
        for key, item in index.items():
            require(key not in ctx.open_items or ctx.open_items[key] == item, "changed open issue")
            ctx.open_items[key] = item
    fields(receipt["deliveries"], CARDS[gate]["roles"])
    documents, records = {}, {}
    from deliveries import typed, verify
    for role, entry in receipt["deliveries"].items():
        fields(entry, ("file", "anchor"))
        rel = string(entry["file"])
        require(entry["anchor"] == role, "wrong role anchor")
        if rel not in documents:
            documents[rel] = read(proof.add(rel))
        item = documents[rel][role]
        fields(item, "gate scope version cases source content".split())
        require(item["gate"] == gate, "wrong delivery gate")
        linked = ids(item["cases"], "receipt cases")
        require(linked, "unlinked delivery")
        if ctx is not None:
            plan = ctx.plans[gate]
            require(item["scope"] == ctx.project["scope"] and item["version"] == plan["version"],
                    "STALE delivery scope or version")
            equal_sets({c["id"] for c in plan["cases"]}, linked, "unknown case reference")
        require(item["source"] != rel, "self-referencing delivery")
        proof.add(item["source"])
        content = item["content"]
        fields(content, ROLES[role]["fields"].split())
        for key, value in content.items():
            require(not isinstance(value, str) or value.strip().lower() not in ("x", "xx", "yy", "todo", "tbd"),
                    f"{role}.{key} missing content")
            typed(ROLES[role]["checks"][key], value)
        records[role] = item
    if ctx is not None:
        return verify(gate, receipt, records, proof, ctx)

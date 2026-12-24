"""Initialize, seal and independently recheck a backend refactoring record."""

import argparse
import json
import sys
from pathlib import Path

from gate_checks import (
    AssertionFailure, Evidence, digest, fields, read, require, safe_path, string, texts,
    validate_observation, validate_plan, validate_receipt,
)
from gate_policy import CARDS, GATES, PHASES, STATES, VERSION, draft, plan_template

ERRORS = (ValueError, KeyError, OSError, TypeError, OverflowError, RecursionError, AttributeError)


def write(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(obj, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


def route(through):
    return GATES[:GATES.index(through) + 1] + ("G16",)


def initialize(root, through, scope, source, target, rust_workspace=False):
    project = dict(version=VERSION, scope=scope, source=source, target=target,
                   through=through, rust_workspace=rust_workspace)
    texts(project, "scope source target")
    root.mkdir(parents=True, exist_ok=True)
    require(not any(root.iterdir()), "use a new or empty record directory")
    (root / "evidence").mkdir()
    write(root / "project.json", project)
    for gate in route(through):
        (root / gate).mkdir()
        write(root / gate / "plan.json", plan_template(gate))


class Audit:
    def __init__(self, root):
        self.root = root.resolve()
        p = self.project = read(safe_path(self.root, "project.json"))
        fields(p, "version scope source target through rust_workspace".split())
        texts(p, "scope source target")
        require(p["version"] == VERSION and p["through"] in GATES[:-1]
                and type(p["rust_workspace"]) is bool, "invalid project")
        self.route = route(p["through"])
        self.parent = digest({"project": p, "cards": CARDS})
        self.plans = {}
        self.report = {}
        self.seen_runs = set()

    @property
    def groups(self):
        return self.plans["G02"]["operations"]

    @property
    def enabled(self):
        return set(self.groups["enable"])

    @property
    def matrix(self):
        return self.plans["G06"]["matrix"]

    def index(self):
        return {g: {"status": row["status"], "seal": row.get("seal"),
                    "incomplete": row.get("incomplete")}
                for g, row in self.report.items() if g != "G16" and "status" in row}

    def inspect(self, gate, phase, row, commit):
        prefix = f"{gate}/{phase}"
        record = read(safe_path(self.root, prefix + ".json"))
        proof = Evidence(self.root)
        if phase == "plan":
            validate_plan(self, gate, record, proof)
            self.plans[gate] = record
            row.update({k: record[k] for k in ("version", "environment", "mode", "exclusions")
                        if k in record})
        else:
            plan = self.plans[gate]
            fields(record, draft(gate, phase, plan, self.index()))
            if phase == "collect":
                validate_receipt(gate, record, proof)
                if gate == "G16":
                    pending = {g for g, r in self.index().items()
                               if r["status"] not in ("PASS", "OUT_OF_SCOPE")}
                    missing = pending - {item["id"] for item in record["open_items"]}
                    require(not missing, f"missing recovery instructions: {sorted(missing)}")
            else:
                require(record["run_id"] not in self.seen_runs, "duplicate run ID")
                stats = row[phase] = {}
                validate_observation(self, gate, phase, plan, record,
                                     row.get("_interim"), proof, stats)
                self.seen_runs.add(record["run_id"])
                if phase == "interim":
                    row["_interim"] = record
        lock = dict(parent=self.parent, record=digest(record), evidence=proof.files)
        seal = digest({"stage": prefix, "lock": lock})
        name = prefix + ".lock.json"
        lock_path = self.root / name
        if commit and not lock_path.exists():
            if phase == "plan":
                for later in PHASES[1:]:
                    path = self.root / gate / (later + ".json")
                    if not path.exists():
                        write(path, draft(gate, later, record, self.index()))
            write(lock_path, lock)
        require(lock_path.exists(), f"unsealed {prefix}")
        require(read(safe_path(self.root, name)) == lock, f"STALE seal {prefix}")
        self.parent = row["seal"] = seal
        row.setdefault("files", {}).update(proof.files)
        row["sealed"] = phase

    def run(self, stop=None):
        blocked = False
        for gate in GATES:
            if gate not in self.route:
                self.report[gate] = {"status": "OUT_OF_SCOPE"}
                continue
            if gate == "G16":
                # Even a stopped run may collect evidence. Never erase an upstream failure.
                self.parent = digest({"chain": self.parent, "index": self.index()})
            elif blocked:
                self.report[gate] = {"status": "BLOCKED", "error": "upstream gate incomplete"}
                if stop and stop[0] == gate:
                    raise ValueError(f"{gate}: upstream gate incomplete")
                continue
            row = self.report[gate] = {}
            for phase in PHASES:
                commit = stop == (gate, phase)
                try:
                    self.inspect(gate, phase, row, commit)
                except ERRORS as exc:
                    if stop and stop[0] == gate:
                        raise ValueError(f"{gate}/{phase}: {exc}") from exc
                    blocked = True
                    stats = row.get(phase, {})
                    sealed = (self.root / gate / (phase + ".lock.json")).exists()
                    state = next((s for s in STATES[:-1] if stats.get("counts", {}).get(s)),
                                 "BLOCKED" if row.get("sealed") else "NOT_RUN")
                    if isinstance(exc, AssertionFailure):
                        state = "FAIL"
                    if sealed or "STALE" in str(exc):
                        state = "STALE"
                        stats.clear()
                    if gate in self.plans and phase in ("interim", "final") and not stats:
                        fallback = "STALE" if state == "STALE" else "NOT_RUN"
                        cases = self.plans[gate]["cases"]
                        row[phase] = stats = dict(required=len(cases), executed=0, passed=0,
                                                  counts={fallback: len(cases)},
                                                  results={c["id"]: fallback for c in cases})
                    row.update(status=state, phase=phase, error=str(exc))
                    if gate != "G16":
                        row["incomplete"] = digest({"status": state, "phase": phase, "stats": stats})
                    break
                if commit:
                    return dict(gate=gate, sealed=phase, digest=self.parent,
                                scope_complete=False if phase != "collect" or gate != "G16"
                                else not blocked)
            else:
                row["status"] = "PASS"
            row.pop("_interim", None)
        require(not stop, "gate outside this scope")
        passed = [g for g in self.route[:-1] if self.report[g]["status"] == "PASS"]
        return dict(project=self.project, gates=self.report, complete=not blocked,
                    highest=passed[-1] if passed else None, digest=self.parent)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="create plans in an empty directory")
    init.add_argument("directory", type=Path)
    init.add_argument("--through", choices=GATES[:-1], required=True)
    for key in ("scope", "source", "target"):
        init.add_argument("--" + key, required=True)
    init.add_argument("--rust-workspace", action="store_true")
    seal = sub.add_parser("seal", help="verify and freeze a phase and its evidence")
    seal.add_argument("directory", type=Path)
    seal.add_argument("gate", choices=GATES)
    seal.add_argument("phase", choices=PHASES)
    report = sub.add_parser("report", help="read-only audit, including G16")
    report.add_argument("directory", type=Path)
    report.add_argument("--pin", help="trusted digest from a previous complete run")
    sub.add_parser("catalog", help="show required checks and deliverables")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "catalog":
            result = CARDS
        elif args.command == "init":
            initialize(args.directory, args.through, args.scope, args.source,
                       args.target, args.rust_workspace)
            result = {"created": str(args.directory), "route": route(args.through)}
        elif args.command == "seal":
            result = Audit(args.directory).run((args.gate, args.phase))
        else:
            result = Audit(args.directory).run()
            if args.pin is not None and args.pin != result["digest"]:
                result.update(complete=False, error="untrusted digest")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(not result.get("complete", True))
    except ERRORS as exc:
        print(f"refactor: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

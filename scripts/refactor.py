"""Initialize, seal and independently recheck a backend refactoring record."""

import argparse
import json
import hashlib
import sys
from pathlib import Path

import runtime_evidence as runtime
import project_analysis as analysis
import design_model
import api_contract
import contract_model
import testing
import testing_model
import pilot
import pilot_model
import implementation
import integration
import comparison
import consumer
import quality
import release
import refactoring_plan as design
from assistants import assistants, instructions
from field_rules import artifacts, failed_hits, coverage, field_observation, field_plan
from gate_checks import (
    AssertionFailure, Evidence, digest, fields, read, require, safe_path, string, texts,
    validate_observation, validate_plan, validate_receipt,
)
from gate_contracts import (check_contract, failed_snapshot, inspect_observation, outside,
                            same, trust_templates)
from gate_policy import ROLES, TASKS, CARDS, GATES, PHASES, STATES, RECORD_VERSION, ACCEPTANCE_MODES, draft, plan_template

ERRORS = (ValueError, KeyError, OSError, TypeError, OverflowError, IndexError, RecursionError, AttributeError)


def write(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(obj, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


def route(through):
    return GATES[:GATES.index(through) + 1]


def authority(root, trust=None):
    path = (trust or root.with_name(root.name + ".policy")).resolve()
    require(path != root and root not in path.parents, "policy must be outside the record")
    return path


def initialize(root, through, scope, source, target, rust_workspace=False, *,
               baseline="baseline-v1", environment="isolated", trust=None, revision="1", workspace=None,
               mode="personal", adapter=None):
    root = root.resolve()
    policy = authority(root, trust)
    require(through in TASKS.values(), "unsupported scope")
    require(mode in ACCEPTANCE_MODES, "unknown acceptance mode")
    require(adapter is None or mode == "personal", "enterprise adapter must be pinned in external policy")
    if adapter is not None:
        from workflow_evidence import sha
        adapter_pin = sha(adapter.resolve(strict=True))
    project = dict(version=RECORD_VERSION, mode=mode, workspace=workspace or digest(str(root.parent)), scope=scope, source=source, target=target,
                   through=through, rust_workspace=rust_workspace, baseline=baseline,
                   environment=environment, revision=revision)
    texts(project, "scope source target baseline environment revision")
    require(not root.exists() or not any(root.iterdir()), "use a new or empty record directory")
    require(not policy.exists() or not any(policy.iterdir()), "use an empty policy directory")
    root.mkdir(parents=True, exist_ok=True)
    policy.mkdir(parents=True, exist_ok=True)
    (root / "evidence").mkdir()
    if through >= "G06":
        (root / "evidence/tests").mkdir()
    if through >= "G08":
        (root / "evidence/pilot").mkdir()
    if through >= "G09":
        (root / "evidence/implementation/batches").mkdir(parents=True)
    if through >= "G10":
        (root / "evidence/integration").mkdir()
        (root / "scripts/integration").mkdir(parents=True)
    if through >= "G11":
        (root / "evidence/comparison").mkdir()
        (root / "scripts/comparison").mkdir()
    if through >= "G12":
        (root / "evidence/consumer").mkdir()
        (root / "evidence/consumers").mkdir()
        (root / "scripts/consumer").mkdir()
    if through >= "G13":
        (root / "evidence/quality").mkdir()
        (root / "scripts/quality").mkdir()
    if through >= "G14":
        (root / "evidence/release").mkdir()
        (root / "scripts/release").mkdir()
    write(root / "project.json", project)
    policies = trust_templates(project)
    if mode == "personal":
        (policy/"resources").mkdir()
        if adapter is not None:
            policies["automation"]["adapter_sha256"] = adapter_pin
    for name, spec in policies.items():
        write(policy / (name + ".json"), spec)
    for gate in route(through):
        (root / gate).mkdir()
        draft_plan = plan_template(gate)
        draft_plan.update(scope=scope, environment=environment)
        if gate == "G01":
            draft_plan["version"] = baseline
        write(root / gate / "plan.json", draft_plan)


class Audit:
    def __init__(self, root, trust=None, expected=None, mode=None):
        self.root = root.resolve()
        self.trust = authority(self.root, trust)
        p = self.project = read(safe_path(self.root, "project.json"))
        require(p.get("version") in ("15", RECORD_VERSION),
                f"unsupported record version, expected {RECORD_VERSION}. Use the original checker for archived records.")
        keys = "version workspace scope source target through rust_workspace baseline environment revision".split()
        # Archived v15 mandates predate the selector and always require independent signatures.
        fields(p, keys if p["version"] == "15" else [*keys, "mode"])
        self.mode = p.get("mode", "enterprise")
        require(self.mode in ACCEPTANCE_MODES, "unknown acceptance mode")
        require(mode is None or mode == self.mode, "acceptance mode mismatch, start a new revision")
        texts(p, "workspace scope source target baseline environment revision")
        require(p["through"] in TASKS.values()
                and type(p["rust_workspace"]) is bool, "invalid project")
        same(p, outside(self, "mandate"), "external mandate")
        if expected is not None:
            require(p["through"] == expected, "task endpoint mismatch")
        self.route = route(p["through"])
        self.parent = digest({"project": p, "cards": CARDS, "roles": ROLES})
        self.last_verified = None
        self.input_digest = {}
        self.plans = {}
        self.report = {}
        self.seen_runs = set()
        self.runtime = {}
        self.execution_ids = set()
        self.cases = {}
        self.trace_ids = set()
        self.trace_links = {}
        self.chain_links = {}
        self.open_items = {}
        self.automation = {}
        self.proposal = None
        self.checked_receipt = None
        self.delivered = {}
        self.history = {}
        self.attempt_ids = set()
        self.archive = outside(self, "history")
        require(type(self.archive) is dict, "prior attempt register")
        for run, prior in self.archive.items():
            string(run)
            fields(prior, ("revision", "version", "cases", "seal"))
            texts(prior, "revision version")
            require(type(prior["cases"]) is dict and prior["cases"], "empty prior run")
            from gate_contracts import hash_value
            hash_value(prior["seal"])
            for case, status in prior["cases"].items():
                string(case)
                require(status in STATES, "invalid archived verdict")
                self.history.setdefault(case, []).append(dict(run_id=run, revision=prior["revision"],
                    version=prior["version"], outcome=status, seal=prior["seal"], archived=True,
                    eligible=False))
        self.future = outside(self, "future")
        self.parent = digest([self.parent, self.future, self.archive])
        self.release_blockers = []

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
        index = {g: {"status": row["status"], "seal": row.get("seal"),
                    "incomplete": row.get("incomplete")}
                for g, row in self.report.items() if "status" in row}

        if "G03" in index:
            index["G03"]["field_coverage"] = coverage(self)
        return index

    def inspect(self, gate, phase, row, commit):
        prefix = f"{gate}/{phase}"
        record = read(safe_path(self.root, prefix + ".json"))
        proof = Evidence(self.root)
        external = None
        if phase == "plan":
            validate_plan(self, gate, record, proof)
            external = check_contract(self, gate, record)
            external = field_plan(self, gate, record, proof, external)
            external = runtime.plan_evidence(self, gate, record, proof, external)
            external = analysis.plan_evidence(self, gate, proof, external)
            if gate == "G04":
                external = dict(policy=external, design_methods=instructions(gate))
            if gate == "G05":
                external = contract_model.plan_evidence(self, external)
            if gate in ("G06", "G07"):
                external = testing_model.plan_evidence(self, gate, proof, external)
            if gate == "G08":
                external = pilot_model.plan_evidence(self, record, proof, external)
            if gate == "G09":
                external = implementation.plan_evidence(self, record, proof, external)
            if gate == "G10":
                external = integration.plan_evidence(self, record, proof, external)
            if gate == "G11":
                external = comparison.plan_evidence(self, record, proof, external)
            if gate == "G14":
                external = release.plan_evidence(self, record, proof, external)
            if gate == "G13":
                external = quality.plan_evidence(self, record, proof, external)
            if gate == "G12":
                external = consumer.plan_evidence(self, record, proof, external)
            self.input_digest[gate] = proof.files[record["inputs"]]
            self.plans[gate] = record
            row.update({k: record[k] for k in ("version", "environment", "mode", "exclusions")
                        if k in record})
        else:
            plan = self.plans[gate]
            fields(record, draft(gate, phase, plan))
            if phase == "collect":
                approved = validate_receipt(gate, record, proof, self)
                external = dict(approved=approved)
                if gate == self.project["through"] or record["open_items"]:
                    external["deferred"] = outside(self, "deferred")
                import workflow_evidence
                self.proposal = None
                self.checked_receipt = gate
                external["execution"] = workflow_evidence.verify(self, gate, proof, approved)
            else:
                require(record["run_id"] not in self.archive, "STALE archived attempt")
                require(record["run_id"] not in self.seen_runs | self.execution_ids, "duplicate run ID")
                stats = row[phase] = {}
                try:
                    validate_observation(self, gate, phase, plan, record,
                                         row.get("_interim"), proof, stats)
                except ERRORS:
                    try:
                        failed_hits(self, gate, phase, record, proof, stats)
                    except ERRORS as issue:
                        stats["diagnostic_error"] = str(issue)
                    raise
                try:
                    inspect_observation(self, gate, phase, plan, record, proof)
                    field_observation(self, gate, phase, record, proof, stats)
                    if (gate, phase) == ("G04", "final"):
                        design_model.final_evidence(self, proof)
                    if (gate, phase) == ("G05", "final"):
                        contract_model.final_evidence(self, proof)
                    if gate in ("G06", "G07") and phase == "final":
                        testing.final_evidence(self, gate, proof, record)
                    external = runtime.observe(self, gate, phase, record, proof)
                    if gate == "G08" and phase == "final":
                        external = pilot.final_evidence(self, proof, record, external)
                    if gate == "G09" and phase == "final":
                        external = implementation.final_evidence(self, proof, record, external)
                    if gate == "G10" and phase == "final":
                        external = integration.final_evidence(self, proof, record, external)
                    if gate == "G11" and phase == "final":
                        external = comparison.final_evidence(self, proof, record, external)
                    if gate == "G14" and phase == "final":
                        external = release.final_evidence(self, proof, record, external)
                    if gate == "G13" and phase == "final":
                        external = quality.final_evidence(self, proof, record, external)
                    if gate == "G12" and phase == "final":
                        external = consumer.final_evidence(self, proof, record, external)
                except ERRORS:
                    # A PASS is provisional until independently sourced evidence matches.
                    stats.clear()
                    raise
                self.seen_runs.add(record["run_id"])
                if phase == "interim":
                    row["_interim"] = record
        lock = dict(parent=self.parent, record=digest(record), evidence=proof.files,
                    external=digest(external))
        seal = digest({"stage": prefix, "lock": lock})
        name = prefix + ".lock.json"
        lock_path = self.root / name
        if commit and not lock_path.exists():
            if phase == "plan":
                form = self.root / gate / "deliveries.template.json"
                if not form.exists():
                    write(form, {
                        role: dict(gate=gate, scope=record["scope"], version=record["version"],
                                   cases=[c["id"] for c in record["cases"]], source="",
                                   content=dict.fromkeys(ROLES[role]["fields"].split(), ""))
                        for role in CARDS[gate]["roles"]
                    })
                for later in PHASES[1:]:
                    path = self.root / gate / (later + ".json")
                    if not path.exists():
                        write(path, draft(gate, later, record))
            write(lock_path, lock)
        require(lock_path.exists(), f"unsealed {prefix}")
        require(read(safe_path(self.root, name)) == lock, f"STALE seal {prefix}")
        if "G08" <= gate <= "G14" and phase in ("interim", "final"):
            self.runtime.setdefault(gate, {})[phase] = external
        self.parent = row["seal"] = seal
        row.setdefault("files", {}).update(proof.files)
        row["sealed"] = phase
        if phase == "final":
            for case in self.plans[gate]["cases"]:
                self.history.setdefault(case["id"], []).append(dict(
                    gate=gate, revision=self.project["revision"], version=row["version"],
                    environment=case["environment"], run_id=record["run_id"],
                    subject=case["subject"], rule=case["rule"], variant=case["variant"],
                    input_sha256=digest(case["input"]), outcome=row["final"]["results"][case["id"]],
                    archived=False, eligible=gate == "G14", seal=seal))

    def run(self, stop=None, *, project=None, workspace_id=None):
        blocked = False
        for gate in GATES:
            if gate not in self.route:
                self.report[gate] = {"status": "OUT_OF_SCOPE"}
                continue
            if blocked:
                snapshot = failed_snapshot(self, gate, "upstream", "BLOCKED", {})
                self.report[gate] = {"status": "BLOCKED", "error": "upstream gate incomplete",
                                     "incomplete": digest(snapshot), "snapshot": snapshot["files"]}
                if stop and stop[0] == gate:
                    raise ValueError(f"{gate}: upstream gate incomplete")
                continue
            row = self.report[gate] = {}
            for phase in PHASES:
                commit = stop == (gate, phase)
                try:
                    if commit and stop in (("G01", "plan"), ("G03", "collect"), ("G04", "collect"), ("G05", "collect"),
                                          ("G06", "collect"), ("G07", "collect")):
                        analysis.check_workspace(self, project or Path.cwd(), workspace_id)
                    self.inspect(gate, phase, row, commit)
                except ERRORS as exc:
                    if stop and stop[0] == gate:
                        if commit and phase in ("interim", "final") and "G08" <= gate <= "G14":
                            try:
                                draft_record = read(safe_path(self.root, f"{gate}/{phase}.json"))
                                runtime.retain_failure(self, gate, phase, draft_record, row.get(phase, {}))
                            except ERRORS as error:
                                raise ValueError(f"{gate}/{phase}: {exc}, failure journal: {error}") from exc
                        raise ValueError(f"{gate}/{phase}: {exc}") from exc
                    blocked = True
                    self.delivered.pop(gate, None)
                    self.automation.pop(gate, None)
                    stats = row.get(phase, {})
                    sealed = (self.root / gate / (phase + ".lock.json")).exists()
                    state = next((s for s in STATES[:-1] if stats.get("counts", {}).get(s)),
                                 "BLOCKED" if row.get("sealed") else "NOT_RUN")
                    if isinstance(exc, AssertionFailure):
                        state = "FAIL"
                    if "PARTIAL" in str(exc) and state != "FAIL":
                        state = "PARTIAL"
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
                    snapshot = failed_snapshot(self, gate, phase, state, stats)
                    row["incomplete"] = digest(snapshot)
                    row["snapshot"] = snapshot["files"]
                    break
                if commit:
                    return dict(gate=gate, sealed=phase, mode=self.mode, digest=self.parent,
                                scope_complete=phase == "collect" and gate == self.project["through"])
            else:
                row["status"] = "PASS"
            row.pop("_interim", None)
        require(not stop, "gate outside this scope")
        passed = [g for g in self.route if self.report[g]["status"] == "PASS"]
        if blocked:
            # Failed drafts and their raw evidence are outside the last successful seal.
            self.parent = digest({"chain": self.parent, "index": self.index()})
        cov = coverage(self)
        passed_fields = (cov["status"] == "NO_FIELDS" or
                         (cov["status"] == "TRACKED" and "G14" in passed and
                          not cov["executions"]["G14"]["passed"]["missing"]))
        operations = runtime.coverage(self)
        complete = not blocked and not self.release_blockers
        return dict(project=self.project, mode=self.mode, gates=self.report, execution=self.automation, field_coverage=cov, complete=complete,
                    project_analysis=analysis.REPORT if "G03" in passed else None,
                    refactoring_plan=design.REPORT if "G04" in passed else None,
                    api_contract=api_contract.REPORT if "G05" in passed else None,
                    contract_coverage=self.contract_coverage if "G05" in passed else {"status": "UNKNOWN"},
                    release_kit=self.release_kit if "G14" in passed else None,
                    release_report=release.REPORT if "G14" in passed else None,
                    release_acceptance=self.release_acceptance if "G14" in passed else {"status": "UNKNOWN"},
                    quality_report=quality.REPORT if "G13" in passed else None,
                    quality_acceptance=self.quality_acceptance if "G13" in passed else {"status": "UNKNOWN"},
                    consumer_report=consumer.REPORT if "G12" in passed else None,
                    consumer_acceptance=self.consumer_acceptance if "G12" in passed else {"status": "UNKNOWN"},
                    comparison_report=comparison.REPORT if "G11" in passed else None,
                    comparison_acceptance=self.comparison_acceptance if "G11" in passed else {"status": "UNKNOWN"},
                    integration_report=integration.REPORT if "G10" in passed else None,
                    integration_acceptance=self.integration_acceptance if "G10" in passed else {"status": "UNKNOWN"},
                    implementation_report=implementation.REPORT if "G09" in passed else None,
                    implementation_acceptance=self.implementation_acceptance if "G09" in passed else {"status": "UNKNOWN"},
                    pilot_report="evidence/pilot/pilot-report.md" if "G08" in passed else None,
                    pilot_acceptance=self.pilot_acceptance if "G08" in passed else {"status": "UNKNOWN"},
                    test_design=testing.REPORT if "G07" in passed else None,
                    test_coverage=self.test_coverage if "G07" in passed else {"status": "UNKNOWN"},
                    operation_coverage=operations, case_history=self.history, open_items=self.open_items,
                    release_blockers=self.release_blockers,
                    highest=passed[-1] if passed else None, digest=self.parent,
                    scope_complete=complete, ready_for_release=(complete and passed_fields and
                        operations["status"] == "VERIFIED" and "G14" in passed),
                    release_authorized=False)


def discover(directory):
    """Compute read-only discovery hints. The G01 protected manifest covers actual source."""
    names = {"Cargo.toml": "Rust", "go.mod": "Go", "package.json": "Node.js",
             "pyproject.toml": "Python", "requirements.txt": "Python", "pom.xml": "JVM",
             "build.gradle": "JVM", "build.gradle.kts": "JVM", "composer.json": "PHP",
             "Gemfile": "Ruby", "CMakeLists.txt": "C/C++", "mix.exs": "Elixir"}
    fingerprints = {}
    stacks = set()
    for file in directory.iterdir():
        label = names.get(file.name)
        if file.suffix in (".csproj", ".fsproj", ".sln"):
            label = ".NET"
        if label and file.is_file() and not file.is_symlink():
            stacks.add(label)
            fingerprints[file.name] = hashlib.sha256(file.read_bytes()).hexdigest()
    template = ("Rust" in stacks and (directory / "architecture.toml").is_file()
                and (directory / "xtask" / "Cargo.toml").is_file())
    return "+".join(sorted(stacks)) or "backend", digest(fingerprints), template


def main():
    if sys.argv[1:2] == ["workflow"]:
        import automation
        return automation.main(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("start", aliases=["init"], help="create a record and separate policy")
    init.add_argument("directory", type=Path)
    init.add_argument("--project", type=Path, default=Path.cwd())
    for key in ("scope", "source", "target", "baseline", "environment"):
        init.add_argument("--" + key)
    init.add_argument("--adapter", type=Path, help="pin a personal exporter at creation")
    init.add_argument("--revision", default="1")
    init.add_argument("--workspace-id", help="stable trusted checkout identity, defaults to digest of project path")
    init.add_argument("--rust-workspace", action="store_true")
    seal = sub.add_parser("seal", help="verify and freeze a phase and its evidence")
    seal.add_argument("directory", type=Path)
    seal.add_argument("--project", type=Path, default=Path.cwd(), help="source for G01 plan, G03 to G07 collect")
    seal.add_argument("--workspace-id")
    seal.add_argument("gate", choices=GATES)
    seal.add_argument("phase", choices=PHASES)
    report = sub.add_parser("report", help="read-only audit against the caller's task")
    report.add_argument("directory", type=Path)
    report.add_argument("--config-pin", help="trusted automation policy digest")
    report.add_argument("--pin", help="trusted digest from a previous run")
    helper = sub.add_parser("assist", help="read pinned offline stage instructions")
    helper.add_argument("gate", choices=GATES)
    helper.add_argument("--non-http", action="store_true")
    field = sub.add_parser("fields", help="generate field evidence without overwriting files")
    field.add_argument("directory", type=Path)
    field.add_argument("action", choices=("discover", "expand", "extract", "examples", "render"))
    analyze = sub.add_parser("analysis", help="inventory source, prepare the analysis model or render G03")
    analyze.add_argument("directory", type=Path)
    analyze.add_argument("action", choices=("scan", "prepare", "render"))
    analyze.add_argument("--project", type=Path, default=Path.cwd())
    analyze.add_argument("--workspace-id")
    plan = sub.add_parser("design", help="prepare, check or render the G04 refactoring plan")
    plan.add_argument("directory", type=Path)
    plan.add_argument("action", choices=("prepare", "check", "render"))
    contract = sub.add_parser("contract", help="prepare, validate and render the G05 contract")
    contract.add_argument("directory", type=Path)
    contract.add_argument("action", choices=("scope", "diff", "prepare", "check", "render"))
    suite = sub.add_parser("testing", help="prepare, build and verify the G06/G07 test design")
    suite.add_argument("directory", type=Path)
    suite.add_argument("action", choices=("scope", "prepare", "check", "build", "review", "render"))
    trial = sub.add_parser("pilot", help="scope, package and verify the G08 implementation")
    trial.add_argument("directory", type=Path)
    trial.add_argument("action", choices=("scope", "package", "prepare", "check", "render"))
    trial.add_argument("--project", type=Path, help="clean source export for package")
    batch = sub.add_parser("implementation", help="prepare, seal and replay G09 development batches")
    batch.add_argument("directory", type=Path)
    batch.add_argument("action", choices=("scope", "package", "prepare", "check", "seal", "status", "render"))
    batch.add_argument("--project", type=Path, help="clean source export for package")
    batch.add_argument("--batch", help="exact G04 wave ID")
    deps = sub.add_parser("integration", help="G10 dependency, snapshot and recovery checks")
    deps.add_argument("directory", type=Path)
    deps.add_argument("action", choices=("scope", "cases", "prepare", "check", "render"))
    diff = sub.add_parser("comparison", help="G11 differential and compatibility verification")
    diff.add_argument("directory", type=Path)
    diff.add_argument("action", choices=("scope", "prepare", "check", "render"))
    clients = sub.add_parser("consumer", help="G12 consumer journeys and terminal acceptance")
    clients.add_argument("directory", type=Path)
    clients.add_argument("action", choices=("scope", "cases", "prepare", "check", "render"))
    quality_cli = sub.add_parser("quality", help="G13 quality evidence and load windows")
    quality_cli.add_argument("directory", type=Path)
    quality_cli.add_argument("action", choices=("scope", "prepare", "check", "render"))
    release_cli = sub.add_parser("release", help="G14 prepare launch materials and verify isolated rehearsal evidence")
    release_cli.add_argument("directory", type=Path)
    release_cli.add_argument("action", choices=("scope", "prepare", "check", "render"))
    pack = sub.add_parser("bundle", help="export accepted records and current gaps as JSON")
    pack.add_argument("directory", type=Path)
    pack.add_argument("--config-pin", help="trusted automation policy digest")
    view = sub.add_parser("preview", help="show derived delivery facts after sealing final")
    view.add_argument("directory", type=Path)
    view.add_argument("gate", choices=GATES)
    for command in (init, seal, report, field, analyze, plan, contract, suite, trial, batch, deps, diff, clients, quality_cli, release_cli, pack, view):
        command.add_argument("--mode", choices=ACCEPTANCE_MODES, default="personal" if command is init else None,
                             help="select at start, otherwise assert the recorded mode")
        command.add_argument("--task", choices=TASKS, default="full")
        command.add_argument("--policy", type=Path, help="external trusted input directory")
    sub.add_parser("profiles", help="list available type and format scenarios")
    sub.add_parser("catalog", help="list controls and required delivery fields")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "profiles":
            from api_contracts import profile_catalog
            result = profile_catalog()
        elif args.command == "assist":
            result = assistants([args.gate], http=not args.non_http)
            if args.gate <= "G14":
                methods = instructions(args.gate, http=not args.non_http)
                for item in result:
                    item.update(methods[item["id"]])
        elif args.command == "catalog":
            result = {g: dict(card, requirements={r: ROLES[r] for r in card["roles"]})
                      for g, card in CARDS.items()}
        elif args.command in ("init", "start"):
            through = TASKS[args.task]
            source, baseline, rust = discover(args.project.resolve())
            initialize(args.directory, through, args.scope or args.directory.resolve().name,
                       args.source or source, args.target or args.source or source,
                       args.rust_workspace or rust, baseline=args.baseline or baseline,
                       environment=args.environment or "isolated",
                       trust=args.policy, revision=args.revision, mode=args.mode, adapter=args.adapter,
                       workspace=args.workspace_id or digest(str(args.project.resolve())))
            result = {"created": str(args.directory), "mode": args.mode, "route": route(through),
                      "assistants": assistants(route(through)),
                      "policy": str(authority(args.directory.resolve(), args.policy))}
        else:
            audit = Audit(args.directory, args.policy, TASKS[args.task], args.mode)
            if getattr(args, "config_pin", None) is not None:
                same(args.config_pin, digest(outside(audit, "automation")), "trusted automation policy")
            if args.command == "preview":
                from deliveries import preview
                result = preview(audit, args.gate)
            elif args.command == "bundle":
                from deliveries import bundle
                audit.run()
                result = bundle(audit)
            elif args.command in ("fields", "analysis", "design", "contract", "testing", "pilot", "implementation", "integration", "comparison", "consumer", "quality", "release"):
                if args.command == "analysis":
                    files = analysis.artifacts(audit, args.action, args.project, args.workspace_id)
                elif args.command == "design":
                    files = design.artifacts(audit, args.action)
                elif args.command == "contract":
                    files = api_contract.artifacts(audit, args.action)
                elif args.command == "release":
                    files = release.artifacts(audit, args.action)
                elif args.command == "quality":
                    files = quality.artifacts(audit, args.action)
                elif args.command == "consumer":
                    files = consumer.artifacts(audit, args.action)
                elif args.command == "comparison":
                    files = comparison.artifacts(audit, args.action)
                elif args.command == "integration":
                    files = integration.artifacts(audit, args.action)
                elif args.command == "implementation":
                    files = implementation.artifacts(audit, args.action, args.batch, args.project)
                elif args.command == "pilot":
                    files = pilot.artifacts(audit, args.action, args.project)
                elif args.command == "testing":
                    files = testing.artifacts(audit, args.action)
                else:
                    files = artifacts(audit, args.action)
                require((audit.root / "evidence").resolve() == audit.root / "evidence", "linked evidence")
                for rel in files:
                    require((audit.root / rel).parent.resolve() == (audit.root / rel).parent, "linked output")
                    require(not (audit.root / rel).exists(), f"refusing to overwrite {rel}")
                for rel, obj in files.items():
                    if args.command == "implementation":
                        (audit.root / rel).parent.mkdir(parents=True, exist_ok=True)
                    if type(obj) is bytes:
                        with (audit.root / rel).open("xb") as stream:
                            stream.write(obj)
                        continue
                    with (audit.root / rel).open("x", encoding="utf-8", newline="\n") as stream:
                        if type(obj) is str:
                            stream.write(obj)
                        else:
                            json.dump(obj, stream, ensure_ascii=False, indent=2)
                            stream.write("\n")
                result = {"generated": list(files)}
                if args.command == "release":
                    result.update(audit.release_status)
                    if args.action == "prepare":
                        result["instructions"] = instructions("G14")
                if args.command == "quality":
                    result.update(audit.quality_status)
                    if args.action == "prepare":
                        result["instructions"] = instructions("G13")
                if args.command == "consumer":
                    result.update(audit.consumer_status)
                    if args.action == "prepare":
                        result["instructions"] = instructions("G12")
                if args.command == "comparison":
                    result.update(audit.comparison_status)
                    if args.action == "prepare":
                        result["instructions"] = instructions("G11")
                if args.command == "integration":
                    result.update(audit.integration_status)
                    if args.action == "prepare":
                        result["instructions"] = instructions("G10")
                if args.command == "implementation":
                    result.update(audit.batch_status)
                    if args.action == "prepare":
                        result["instructions"] = instructions("G09")
                if args.command == "pilot":
                    result["instructions"] = instructions("G08")
                    if args.action == "package":
                        result["source"] = hashlib.sha256(files[pilot_model.SOURCE]).hexdigest()
                    if args.action == "check":
                        result["validated"] = pilot_model.MODEL
                if args.command == "testing" and args.action in ("prepare", "review"):
                    result["instructions"] = audit.testing_methods["G06" if args.action == "prepare" else "G07"]
                if args.command == "testing" and args.action == "check":
                    result["validated"] = testing_model.MODEL
                if args.command == "analysis" and args.action == "prepare":
                    result["instructions"] = instructions("G03")
                if args.command == "design" and args.action == "prepare":
                    result.update(instructions=instructions("G04"), forms=design_model.forms())
                if args.command == "design" and args.action == "check":
                    result["validated"] = design.MODEL
                if args.command == "contract" and args.action == "prepare":
                    result.update(instructions=audit.contract_methods)
                if args.command == "contract" and args.action == "check":
                    result["validated"] = contract_model.MODEL
            elif args.command == "seal":
                result = audit.run((args.gate, args.phase), project=args.project, workspace_id=args.workspace_id)
                if args.phase == "plan":
                    result["assistants"] = assistants([args.gate], http=getattr(audit, "contract_http", None))
            else:
                result = audit.run()
                if args.pin is not None and args.pin != result["digest"]:
                    result.update(complete=False, scope_complete=False, ready_for_release=False,
                                  release_kit=None, error="untrusted digest")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(args.command == "report" and not result["complete"])
    except ERRORS as exc:
        print(f"refactor: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

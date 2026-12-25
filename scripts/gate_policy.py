"""Fixed controls for the backend refactoring workflow."""

import json
import re
from pathlib import Path

RECORD_VERSION = "13"
GATES = tuple(f"G{i:02}" for i in range(17))
PHASES = ("plan", "interim", "final", "collect")
STATES = ("FAIL", "BLOCKED", "PARTIAL", "STALE", "SKIPPED", "NOT_RUN", "PASS")
GUIDE = Path(__file__).resolve().parents[1] / "references" / "backend-refactor.md"


def catalog():
    """The published stage cards are the single source for deliverable names."""
    cards = {}
    for section in GUIDE.read_text(encoding="utf-8").split("### G")[1:]:
        number, title = section.splitlines()[0].split("　")
        rows = dict(re.findall(r"^\*\*(.+?)\*\*　(.+)$", section, re.M))
        cards["G" + number] = {
            "title": title, "interim": rows["中间验证"], "final": rows["最终放行"],
            "roles": rows["必须回收"].split("。")[0].split("、"),
        }
    roles = [r for card in cards.values() for r in card["roles"]]
    if tuple(cards) != GATES or len(set(roles)) != len(roles) or len(roles) != 87:
        raise ValueError("invalid bundled gate catalog")
    return cards


CARDS = catalog()
ROLES = json.loads(GUIDE.with_name("deliverables.json").read_text(encoding="utf-8"))
if set(ROLES) != {r for card in CARDS.values() for r in card["roles"]}:
    raise ValueError("delivery schema and gate catalog disagree")
for role, schema in ROLES.items():
    if set(schema["checks"]) != set(schema["fields"].split()):
        raise ValueError("incomplete acceptance rules for " + role)
TASKS = {"analysis": "G03", "plan": "G04", "contract": "G05", "tests": "G07",
         "pilot": "G08", "batch": "G09", "dependencies": "G10", "compare": "G11",
         "integration": "G12", "quality": "G13", "full": "G14", "rollout": "G15"}
CONTROLS = ("missing", "duplicate", "wrong-version", "empty-observation",
            "wrong-value", "extra-effect", "out-of-order", "early-stop")

# Each observation must include these measured counts, in addition to case assertions.
# All counts are nonnegative integers. The named defects must be absent.
ZERO = {
    "G00": ("conflicting_decisions", "unowned_requirements unauthorized_actions"),
    "G01": ("baseline_mismatches", "protected_changes missing_sources"),
    "G02": ("unexplained_source_diffs", "unclassified duplicate_ids"),
    "G03": ("missed_side_effects", "unmapped_rules unsafe_transitions"),
    "G04": ("dangling_dependencies", "unassigned_operations unsafe_waves"),
    "G05": ("binding_mismatches", "unresolved_references unclassified_breaks"),
    "G06": ("missing_state_assertions", "unmapped_branches missing_oracles"),
    "G07": ("missed_negative_controls", "false_accepts unresolved_gaps"),
    "G08": ("unexpected_startups", "pilot_failures rollback_failures"),
    "G09": ("missed_dependents", "regressions unsafe_fallbacks"),
    "G10": ("mode_mismatches", "unreconciled unexpected_writes"),
    "G11": ("unpaired_keys", "unapproved_diffs unresolved_diffs"),
    "G12": ("consumer_workarounds", "missing_terminal_reads incomplete_journeys"),
    "G13": ("missing_windows", "unauthorized_success duplicates unexplained_losses"),
    "G14": ("artifact_mismatches", "unowned_inflight duplicate_actions"),
    "G15": ("stop_triggers", "unreconciled version_mismatches"),
    "G16": ("missing_files", "unassigned_items unaccounted_resources"),
}
# Required measured bounds. Projects set their own targets before collecting observations.
LIMITS = {
    "G13": {"duration_seconds": ">=", "samples": ">=", "quality_metric": None},
    "G14": {"recovery_seconds": "<=", "rpo_seconds": "<=", "lost_units": "<="},
    "G15": {"duration_seconds": ">=", "samples": ">=", "traffic_percent": ">="},
}
ENGINEERING = ("G08", "G09", "G14")
COVERAGE = ("G12", "G14", "G15")
MODES = {
    "G08": ("runtime",), "G09": ("runtime", "simulation"),
    "G10": ("real-dependency", "no-dependency"),
    "G11": ("paired", "replay", "static"),
    "G12": ("consumer", "equivalent-replay"),
    "G13": ("runtime",), "G14": ("rehearsal",), "G15": ("live",),
    "G16": ("clean-copy",),
}
DISPOSITIONS = ("enable", "retain", "later", "disable", "pending")


def plan_template(gate):
    plan = dict(owner="", scope="", environment="", version="", inputs="", method="",
                budget="", stop_action="", cases=[case_template()], exclusions={})
    if gate in ("G08", "G09"):
        plan["composition"] = dict.fromkeys(("source", "artifact", "configuration",
                                             "dependencies", "instances", "flags"), "")
    if gate in LIMITS:
        plan["limits"] = {k: {"op": op or "", "target": None, "unit": ""}
                          for k, op in LIMITS[gate].items()}
    if gate in ENGINEERING:
        plan["commands"] = {"tests": ""}
    if gate == "G09":
        plan["affected"] = []
    if gate == "G02":
        plan["operations"] = {k: [] for k in DISPOSITIONS}
    if gate == "G06":
        plan["matrix"] = [dict(case_template(), gate="G09")]
    if gate == "G15":
        plan["authorization"] = ""
        plan["checkpoint"] = dict(samples=None, duration_seconds=None, traffic_percent=None)
    if gate in MODES:
        plan["mode"] = MODES[gate][0]
    return plan


def case_template():
    return dict(id="", subject="", rule="", input="", environment="", variant="", op="eq", expected=None)


def draft(gate, phase, plan, previous):
    if phase == "collect":
        return dict(receiver="", reproduce="", next_action="", open_items=[], blockers=[],
                    deliveries={r: {"file": f"evidence/{gate}-deliveries.json", "anchor": r}
                                for r in CARDS[gate]["roles"]})
    counts = ZERO[gate][int(phase == "final")].split()
    result = dict(run_id="", at="", verified_at="", reuse=None, collector="", evidence="", version=plan["version"],
                  environment=plan["environment"], counts=dict.fromkeys(counts),
                  runs=[dict(id=c["id"], status="NOT_RUN", actual=None, evidence="")
                        for c in plan["cases"]])
    if gate == "G15" or (phase == "final" and gate in ("G07", "G13", "G16")):
        result["detail"] = ""
    if "mode" in plan:
        result["mode"] = plan["mode"]
    if phase == "interim":
        result["counterexample"] = ""
        if gate == "G15":
            result["checkpoint"] = dict.fromkeys(plan["checkpoint"])
        return result
    result["independent_method"] = ""
    if gate in LIMITS:
        result["measurements"] = dict.fromkeys(plan["limits"])
    if gate in ENGINEERING:
        result["commands"] = {key: dict(exit_code=None, executed=None, failed=None,
                                        ignored=None, log="") for key in plan["commands"]}
    if gate in COVERAGE:
        result["reachable"] = []
    if gate in ("G02", "G03", "G04", "G05", "G06"):
        result["mapped_operations"] = []
    if gate == "G07":
        result["rejected"] = []
    if gate == "G16":
        result["recovered"] = previous
    return result

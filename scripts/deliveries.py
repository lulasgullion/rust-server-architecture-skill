"""Role-specific acceptance. Recompute the facts available from the sealed workflow."""
import re

from gate_checks import digest, fields, ids, number, read, require, safe_path, string
from gate_contracts import hash_value, outside, same
from gate_policy import CARDS, ROLES


def meaningful(value):
    value = string(value).strip()
    require(len(value) >= 4 and len(set(value.casefold())) >= 3 and not re.fullmatch(
        r"(?:placeholder|sample|unknown|test|待确认|占位|待补充|未填写)[-_ 0-9]*", value, re.I),
        "missing content or placeholder")


def typed(kind, value):
    if kind == "text":
        meaningful(value)
    elif kind == "hash":
        hash_value(value)
    elif kind == "number":
        require(number(value) and value > 0, "positive measurement required")
    elif kind == "boolean":
        require(type(value) is bool, "boolean decision required")
    elif kind == "zero":
        same(value, [], "unresolved items")
    elif kind in ("rows", "list") or kind.startswith("#"):
        require(type(value) is list and (value or kind != "rows"), "missing content rows")
        seen = set()
        for row in value:
            fields(row, ["id", "finding", "basis"])
            require(string(row["id"]) not in seen, "duplicate fact")
            seen.add(row["id"])
            meaningful(row["finding"])
            meaningful(row["basis"])
            require(row["finding"] != row["basis"], "circular observation")
    else:
        require(kind.startswith("@"), "unknown delivery constraint")


def facts(root, gate, receipt, project, plans, policy):
    """Used for the writer's preview and independently recomputed during collect."""
    def at(path):
        return read(safe_path(root, path))

    plan = plans[gate]
    final = at(gate + "/final.json")
    runs = final["runs"]
    result = dict(project, plan=plan, final=final, receipt=receipt,
                  interim=at(gate + "/interim.json"), logs=sorted({r["evidence"] for r in runs}),
                  planned=sorted(c["id"] for c in plan["cases"]),
                  run_ids=sorted(r["id"] for r in runs), run_digest=digest(final),
                  inputs={c["id"]: c["input"] for c in plan["cases"]},
                  plan_keys={c["id"]: [c[k] for k in ("subject", "rule", "environment", "variant")]
                             for c in plan["cases"]},
                  environments=sorted({c["environment"] for c in plan["cases"]}),
                  actual={r["id"]: r["actual"] for r in runs})
    if gate in ("G02", "G04"):
        result["external"] = policy(gate)
    if gate in ("G02", "G04", "G05", "G06", "G11", "G12"):
        groups = plans["G02"]["operations"]
        result.update(operations=sorted(sum(groups.values(), [])), enabled=groups["enable"],
                      disabled=groups["disable"])
    if gate == "G04":
        from refactoring_plan import facts as design_facts
        result["design"] = design_facts(root)
    if gate == "G03":
        from project_analysis import hashes
        result["analysis"] = hashes(root, plans["G02"]["operations"])
        rules = at("evidence/field-inventory.json")
        result.update(rules=sorted(rules), slots=sorted({v["slot"] for v in rules.values()}))
    if gate == "G05":
        from api_contract import facts as contract_facts
        result.update(contract=contract_facts(root), contract_changes=sorted(policy("contract-scope")["approvals"]),
                      api=digest(policy("api")), judgments=digest(policy("judgments")))
    if gate in ("G06", "G07"):
        from testing import facts as testing_facts
        result["testing"] = testing_facts(root, gate)
    if gate in ("G06", "G07", "G11"):
        matrix = plans["G06"]["matrix"]
        result.update(matrix_hash=digest(matrix), matrix_ids=sorted(r["id"] for r in matrix),
                      matrix_env=sorted({r["environment"] for r in matrix}),
                      variants=sorted({r["variant"] for r in matrix}), denominator=len(matrix))
        for label, key in (("rules", "rule"), ("inputs", "input"), ("expected", "expected")):
            result["matrix_" + label] = {r["id"]: r[key] for r in matrix}
        result["matrix_keys"] = {r["id"]: [r[k] for k in ("subject", "rule", "environment", "variant")]
                                 for r in matrix}
    if gate == "G08":
        from pilot import facts as pilot_facts
        result["pilot"] = pilot_facts(root)
        for label, key in (("exits", "exit_code"), ("failures", "failed"), ("ignored", "ignored"),
                           ("command_logs", "log")):
            result[label] = {k: v[key] for k, v in final["commands"].items()}
    if gate == "G09":
        from implementation import facts as implementation_facts
        result["implementation"] = implementation_facts(root)
    if gate in ("G10", "G11", "G12"):
        logs = {rel: at(rel) for rel in result["logs"]}
        raw = {r["id"]: logs[r["evidence"]][r["id"]] for r in runs}
        if gate == "G10":
            import integration
            result["integration"] = integration.facts(root)
            result["instances"] = {k: v["instances"] for k, v in raw.items()}
            result["receipts"] = {k: {n: i["receipt"] for n, i in v["instances"].items()}
                                  for k, v in raw.items()}
        elif gate == "G11":
            import comparison
            result["comparison"] = comparison.facts(root)
            result["references"] = {k: v["reference"] for k, v in raw.items()}
        else:
            import consumer
            result["consumer"] = consumer.facts(root)
            result["journeys"] = {k: v["journey"] for k, v in raw.items()}
            result["readbacks"] = {k: v["readback"] for k, v in raw.items()}
    if gate == "G13":
        import quality
        result["quality"] = quality.facts(root)
        result["detail"] = at(final["detail"])
        result.update(targets={k: v["target"] for k, v in plan["limits"].items()},
                      samples=final["measurements"]["samples"],
                      duration=final["measurements"]["duration_seconds"])
    if gate == "G14":
        import release
        result["release"] = release.facts(root)
        result.update(candidate=plans["G09"]["composition"],
                      previous={g: digest(at(g + "/collect.lock.json")) for g in plans if g < gate})
    return result


def derived(values, check):
    for key in check[1:].split("."):
        values = values[key]
    return values


def verify(gate, receipt, records, proof, ctx):
    automatic = ctx.mode == "personal"
    policy = {} if automatic else outside(ctx, "accept-" + gate)
    if not automatic:
        fields(policy, CARDS[gate]["roles"])
    values = facts(ctx.root, gate, receipt, ctx.project, ctx.plans, lambda name: outside(ctx, name))
    sources = {}
    for role, item in records.items():
        content = item["content"]
        if automatic:
            # The source observation, run, derived values and native receipts are checked below.
            # This receipt is computed from the files, never taken from an approval form.
            policy[role] = dict(reviewer="local:delivery-checker", basis="replay source observations and sealed facts",
                                source_sha256=proof.files[item["source"]], content_sha256=digest(item))
        approval = policy[role]
        fields(approval, ("reviewer", "basis", "source_sha256", "content_sha256"))
        meaningful(approval["basis"])
        require(string(approval["reviewer"]) != ctx.plans[gate]["owner"], "independent reviewer required")
        for key, check in ROLES[role]["checks"].items():
            if check.startswith("@"):
                same(content[key], derived(values, check), role + "." + key)
            elif check.startswith("#"):
                same(sorted(row["id"] for row in content[key]), sorted(derived(values, check)),
                     role + "." + key + " missing coverage")
        rel = item["source"]
        if rel not in sources:
            sources[rel] = read(proof.add(rel))
        same(approval["source_sha256"], proof.files[rel], "reviewed source")
        source = sources[rel][role]
        fields(source, ["anchor", "run_id", "observations"])
        meaningful(source["anchor"])
        same(source["run_id"], values["final"]["run_id"], "source run")
        manual = {k: v for k, v in content.items() if not ROLES[role]["checks"][k].startswith("@")}
        same(source["observations"], manual, "independent facts " + role)
        same(approval["content_sha256"], digest(item), "reviewed delivery " + role)
        if role == "protected-manifest" and not content["allowed_diff"]:
            same(content["before"], content["after"], "unauthorized protected changes")
    if gate == "G03":
        from project_analysis import verify as verify_analysis
        verify_analysis(ctx, records, proof, values["final"]["run_id"])
    if gate == "G04":
        from refactoring_plan import verify as verify_design
        verify_design(ctx, records, proof, values["final"]["run_id"])
    if gate == "G05":
        from api_contract import verify as verify_contract
        verify_contract(ctx, records, proof, values["final"]["run_id"])
    if gate in ("G06", "G07"):
        from testing import verify as verify_tests
        verify_tests(ctx, gate, proof, values["final"])
    if gate == "G08":
        from pilot import verify as verify_pilot
        verify_pilot(ctx, proof)
    if gate == "G09":
        from implementation import verify as verify_implementation
        verify_implementation(ctx, proof)
    if gate == "G10":
        from integration import verify as verify_integration
        verify_integration(ctx, proof)
    if gate == "G11":
        from comparison import verify as verify_comparison
        verify_comparison(ctx, proof)
    if gate == "G12":
        from consumer import verify as verify_consumer
        verify_consumer(ctx, proof)
    if gate == "G13":
        from quality import verify as verify_quality
        verify_quality(ctx, proof)
    if gate == "G14":
        from release import verify as verify_release
        verify_release(ctx, proof)
    ctx.delivered[gate] = records
    return policy


def preview(ctx, gate):
    """Derive only machine-checkable values. Leave judgments and approvals to reviewers."""
    ctx.run()
    require(ctx.report[gate].get("sealed") in ("final", "collect"), "seal final first")
    receipt = read(safe_path(ctx.root, gate + "/collect.json"))
    values = facts(ctx.root, gate, receipt, ctx.project, ctx.plans, lambda name: outside(ctx, name))
    result = {}
    for role in CARDS[gate]["roles"]:
        content = {}
        for name, check in ROLES[role]["checks"].items():
            if check.startswith("@"):
                content[name] = derived(values, check)
            elif check.startswith("#"):
                content[name] = [dict(id=k, finding=None, basis=None) for k in sorted(derived(values, check))]
            else:
                content[name] = None
        result[role] = content
    return result


def bundle(ctx):
    """Export accepted records and diagnostic evidence at the current endpoint."""
    from runtime_evidence import coverage
    api = None
    if "G05" in ctx.delivered:
        api = safe_path(ctx.root, "evidence/field-api.md").read_text(encoding="utf8")
    return dict(project=ctx.project, mode=ctx.mode, gates=ctx.index(), execution=ctx.automation, deliveries=dict(ctx.delivered),
                open_items=ctx.open_items, release_blockers=ctx.release_blockers, release_authorized=False,
                history=ctx.history, operation_coverage=coverage(ctx), api=api,
                release_kit=ctx.release_kit if "G14" in ctx.delivered else None,
                release_report=ctx.release_report if "G14" in ctx.delivered else None,
                release_acceptance=ctx.release_acceptance if "G14" in ctx.delivered else None,
                quality_report=ctx.quality_report if "G13" in ctx.delivered else None,
                quality_acceptance=ctx.quality_acceptance if "G13" in ctx.delivered else None,
                consumer_report=ctx.consumer_report if "G12" in ctx.delivered else None,
                consumer_acceptance=ctx.consumer_acceptance if "G12" in ctx.delivered else None,
                comparison_report=ctx.comparison_report if "G11" in ctx.delivered else None,
                comparison_acceptance=ctx.comparison_acceptance if "G11" in ctx.delivered else None,
                integration_report=ctx.integration_report if "G10" in ctx.delivered else None,
                integration_acceptance=ctx.integration_acceptance if "G10" in ctx.delivered else None,
                implementation_report=ctx.implementation_report if "G09" in ctx.delivered else None,
                implementation_acceptance=ctx.implementation_acceptance if "G09" in ctx.delivered else None,
                pilot_report=ctx.pilot_report if "G08" in ctx.delivered else None,
                pilot_acceptance=ctx.pilot_acceptance if "G08" in ctx.delivered else None,
                test_design=ctx.test_design if "G07" in ctx.delivered else None,
                test_coverage=ctx.test_coverage if "G07" in ctx.delivered else None,
                api_contract=ctx.api_contract if "G05" in ctx.delivered else None,
                contract_coverage=ctx.contract_coverage if "G05" in ctx.delivered else None,
                analysis_report=ctx.analysis_report if "G03" in ctx.delivered else None,
                refactoring_plan=ctx.refactoring_plan if "G04" in ctx.delivered else None)

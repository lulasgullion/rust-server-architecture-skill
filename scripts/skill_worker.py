"""Run pinned helper methods against real gate inputs. No execution of Markdown content."""
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from assistants import instructions
from gate_checks import digest, fields, read, require, safe_path, string
from gate_contracts import same
from gate_policy import CARDS

MODELS = dict(zip(("G03 G04 G05 G06 G07 G08 G09 G10 G11 G12 G13 G14").split(),
                  ("analysis-model refactoring-model api-model test-model test-review pilot-model "
                   "batches integration-model comparison-model consumer-model quality-model release-model").split()))


def methods(root, policy, gate):
    http = True
    if gate == "G05":
        from contract_model import http_entry
        operations = read(safe_path(policy, "contract-scope.json"))["operations"]
        http = any(http_entry(x[k]) for x in operations.values() for k in ("baseline", "target"))
    return instructions(gate, http=http)


def applications(root, gate):
    """Load the independently verified application of every section, including every batch."""
    if gate == "G09":
        from implementation_model import prefix
        waves = read(safe_path(root, "evidence/refactoring-model.json"))["waves"]
        paths = [prefix(w["id"])+"model.json" for w in waves]
    else:
        paths = ["evidence/"+MODELS[gate]+".json"]
    return {rel: read(safe_path(root, rel))["methods"] for rel in paths}


# Project the architecture blueprint onto the concrete observations available at each early gate.
EARLY = {
    "G00": {"stack":"scope.target", "architecture":"scope.requirements", "diagrams":"scope.disposition",
            "dependencies":"authority-map.resource", "data":"scope.allowed", "risks":"scope.exclusions",
            "calls":"authority-map.action", "tests":"decisions.impact", "deployment":"authority-map.revocation"},
    "G01": {"stack":"reproduce.toolchain", "architecture":"protected-manifest.paths", "diagrams":"baseline.changes",
            "dependencies":"reproduce.rebuild", "data":"sample-index.fingerprint", "risks":"sample-index.gaps",
            "calls":"reproduce.probe", "tests":"reproduce.output", "deployment":"baseline.artifact"},
    "G02": {"stack":"operations.protocol", "architecture":"operations.unit", "diagrams":"discovery-diff.aliases",
            "dependencies":"callers.consumer", "data":"callers.transfer", "risks":"discovery-diff.blindspots",
            "calls":"operations.operation", "tests":"discovery-diff.differences", "deployment":"operations.flag"},
}


def evaluate(root, policy, gate, challenge, specs=None):
    specs = specs or methods(root, policy, gate)
    final = read(safe_path(root, gate+"/final.json"))
    collect = read(safe_path(root, gate+"/collect.json"))
    fields(collect["deliveries"], CARDS[gate]["roles"])
    binding = digest([challenge, gate, final["version"], final["run_id"], collect])
    if gate < "G03":
        # The architecture method applies to the mandate, baseline and discovery inventories.
        basis, contents = {}, {}
        for role, item in collect["deliveries"].items():
            content = read(safe_path(root, item["file"]))[role]
            contents[role] = content["content"]
            source = read(safe_path(root, content["source"]))[role]
            same(source["run_id"], final["run_id"], "source run")
            basis[role] = dict(anchor=string(source["anchor"]), source=digest(source),
                               content=digest(content["content"]))
        if gate == "G01":
            from source_analysis import entries
            index = read(safe_path(root, "evidence/analysis-sources.json"))
            basis["inventory"] = dict(entries=entries(index), files=len(index["files"]), skipped=index["skipped"])
        if gate == "G02":
            native = read(safe_path(policy, "control-G02.json"))
            basis["runtime"] = {k: sorted(v["ids"]) for k,v in native["registrations"].items()}
        models = {}
    else:
        models = applications(root, gate)
        names = {k for v in specs.values() for k in v["sections"]}
        for results in models.values():
            fields(results, names)
    from acceptance_core import application
    runs = {}
    for helper, spec in specs.items():
        work = {}
        for topic, section in spec["sections"].items():
            source = spec.get("files", spec["sha256"])
            pin = digest([source, section])
            observations = {}
            for rel, rows in models.items():
                row = rows[topic]
                same([row["skill"], row["heading"], row["method_sha256"]],
                     [helper, section["heading"], pin], "unbound application " + topic)
                observations[rel] = dict(anchor=string(row["anchor"]), finding=string(row["finding"]),
                                         links={k:v for k,v in row.items() if k not in
                                                ("skill", "heading", "anchor", "finding", "method_sha256")})
            if gate < "G03":
                role, field = EARLY[gate][topic].split(".")
                observations = dict(role=role, field=field, observed=digest(contents[role][field]),
                                    proof=basis[role], inputs=digest(basis))
            require(observations, "empty application " + topic)
            work[topic] = dict(method=pin, findings=observations)
        proof = application(gate,helper,spec["sha256"],{k:v["method"] for k,v in work.items()},binding,work)
        runs[helper] = dict(proof,run_id=digest([binding, helper]),sections=work,output=digest([binding, work]))
    return runs


if __name__ == "__main__":
    request = json.load(sys.stdin)
    results = evaluate(Path(request["root"]), Path(request["policy"]), request["gate"], request["challenge"])
    print(json.dumps(results, ensure_ascii=False, allow_nan=False))

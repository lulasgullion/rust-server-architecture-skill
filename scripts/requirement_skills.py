"""Pinned, local methods for the planning phase. Markdown is read as data only."""
import hashlib
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate_checks import digest, encode, read, require, safe_path
from requirement_model import criteria, validate

ROOT = Path(__file__).resolve().parents[1]/"references"/"skills"


def requirements(data, mandate):
    features = data["functional-requirements"]
    return dict(sources={s:[f for f in features if s in features[f]["sources"]] for s in mandate["sources"]},
                goals={g:[f for f in features if features[f]["goal"] == g] for g in data["project-scope"]["goals"]},
                impact={s:sorted(k for k,c in data["use-cases"].items()
                                 if s in features[c["feature"]]["sources"]) for s in mandate["sources"]},
                decisions=data["project-scope"]["decisions"], exclusions=data["project-scope"]["excluded"])


def domain(data, mandate):
    relations = {k:[source for source,e in data["data-entities"].items() if k in e["relations"]]
                 for k in data["data-entities"]}
    return dict(incoming=relations,owners={k:e["module"] for k,e in data["data-entities"].items()},
                transitions={k:[c["before"], c["request"], c["after"], c["readback"]]
                             for k,c in data["use-cases"].items()})


def technology(data, mandate):
    return {k:[dict(choice=t["selected"], basis=t["basis"], tradeoff=t["cost"], check=t["verify"])
               for t in data["technology-selection"].values() if k in t["constraints"]]
            for k in data["project-profile"]["constraints"]}


def risk(data, mandate):
    ordered = sorted(data["risk-register"].items(), key=lambda r: (-r[1]["impact"]*r[1]["probability"], r[0]))
    return [dict(id=k, score=r["impact"]*r["probability"], module=r["module"], check=r["verify"],
                 priority="优先验证" if r["impact"]*r["probability"] >= 15 else "常规验证",
                 recovery=r["recovery"]) for k,r in ordered]


def architecture(data, mandate):
    pending = dict(data["modules"])
    layers = []
    while pending:
        ready = sorted(k for k,m in pending.items() if set(m["depends"]).isdisjoint(pending))
        require(ready, "cyclic dependency")
        layers.append(ready)
        for k in ready:
            del pending[k]
    return dict(layers=layers, paths={k:[f["role"], f["module"], f["entities"], f["dependencies"]]
                                     for k,f in data["functional-requirements"].items()})


def documentation(data, mandate):
    return dict(audiences={k:v["name"] for k,v in data["roles"].items()},
                index={k:dict(section=7, feature=c["feature"], example=c["request"], result=c["expected"],
                              criterion="A-"+k) for k,c in data["use-cases"].items()},
                decision_index={k:v["area"] for k,v in data["technology-selection"].items()})


def testing(data, mandate):
    cases = data["use-cases"]
    return {fid:{kind:[dict(id=k, condition=c["given"], request=c["request"], status=c["status"],
                           then=c["expected"]) for k,c in cases.items() if c["feature"] == fid and c["kind"] == kind]
                 for kind in ("success","rejection")} for fid in data["functional-requirements"]}


def capacity(data, mandate):
    plan = data["capacity-plan"]
    if "reason" in plan:
        return dict(applicable=False, reason=plan["reason"], measured=False)
    total = plan["instances"] * plan["instance_rps"]
    return dict(applicable=True, measured=False, estimated_rps=total,
                headroom_rps=total-plan["peak_rps"], reserve_percent=plan["reserve_percent"],
                usable_rps=total*(100-plan["reserve_percent"])//100, validation=plan["validate"])


# A change in any reference or selected section requires review and a new baseline.
METHODS = {
    "requirements-analysis": ("c13917771f225590ad075da56d933103364958a3141c2e88fdb0fc3ddd54ec4d",
                              ["需求分解","冲突核对"], requirements),
    "domain-modeling": ("48a859c562584363ac600be57f6f421cf2e4afc3fd3e807d183c81ebf8c44a79",
                        ["对象与归属","状态转换"], domain),
    "technology-selection": ("a078347a3f7cdc568a54a64af00322eccb492f338b403c3526d579ac05945817",
                             ["候选比较","约束核对"], technology),
    "project-risk-analysis": ("4129e03a2fcc1d6281663cb5532378bab8d24c1f87afe9a865235df7c0434c56",
                              ["风险评估","处置与验证"], risk),
    "architecture-blueprint-generator": ("a6a6f7a3b7a8210a9a391f2da3f3945bf86505341fd677eb2eb62e599520f512",
                                         ["3. Architecture Visualization","5. Architectural Layers and Dependencies"],
                                         architecture),
    "documentation": ("1d469418f786a05be83d2a05f04d68788aeed584d13863a650f5ad73c6c4cf50",
                      ["API Documentation","Architecture Doc"], documentation),
    "test-design-techniques": ("d6c61f67db885fb44cd81bea8244faa581bee261ab33b719bab7e1cb57fd4b9b",
                               ["Equivalence partitioning","Decision tables"], testing),
    "capacity-planning": ("edbfc156ad8b0637f4eb746f286283960155ef4a8c59b8f4f45f194b77ce4981",
                          ["Measure capacity","Check headroom"], capacity),
}


def instructions():
    result = {}
    for name,(pin, topics, _) in METHODS.items():
        path = safe_path(ROOT, name+"/SKILL.md")
        body = path.read_text("utf8")
        require(hashlib.sha256(body.encode()).hexdigest() == pin, "N19 modified Skill "+name)
        sections = {}
        for topic in topics:
            found = re.search(r"^#{2,3} "+re.escape(topic)+r"\n(.*?)(?=^#{1,3} |\Z)", body, re.M | re.S)
            require(found and found[1].strip(), "N19 missing method "+name+"/"+topic)
            sections[topic] = found[1].strip()
        result[name] = dict(sha256=pin, sections=sections)
    return result


def run(data, mandate):
    refs = instructions()
    source = digest([mandate, data, criteria(data)])
    runs = {}
    for name, (_, _, apply) in METHODS.items():
        findings = apply(data, mandate)
        require(findings, "empty findings "+name)
        runs[name] = dict(task=digest(["1",name,source,digest(findings)]),input_sha256=source, skill_sha256=refs[name]["sha256"],
                          methods={k:digest(v) for k,v in refs[name]["sections"].items()},
                          findings=findings, result_sha256=digest(findings))
    return runs


if __name__ == "__main__":
    folder = Path(sys.argv[1]).resolve(strict=True)
    args = read(safe_path(folder, "analysis.json"))
    request = read(safe_path(folder, "mandate.json"))
    validate(args, request)
    sys.stdout.buffer.write(encode(run(args, request)).encode())

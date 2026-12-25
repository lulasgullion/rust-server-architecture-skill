"""G11 scope and bindings are reconstructed from G03–G10, never from executed counts."""
import ast
import re
from assistants import instructions
from deliveries import meaningful
from gate_checks import count, digest, fields, number, read, require, safe_path, string
from gate_contracts import LEVELS, outside, same
import integration_model as im
import comparison_runner as engine


BASE = "evidence/comparison/"
MODEL = "evidence/comparison-model.json"
SCRIPTS = "scripts/comparison/"
RUNS = "evidence/comparison-runs/"
POLICIES = ("comparison-scope", "comparison-witness")
GROUPS = {
    "api": {"matrix", "scenario", "task"},
    "fields": {"field", "target", "matrix", "scenario", "property"},
    "validation": {"risk", "field", "target", "property"},
    "database": {"verify_database", "verify_compatibility", "verify_migration", "prepare_snapshot",
                 "restore_snapshot", "reconcile_data", "rollback"},
    "middleware": {"verify_cache", "verify_messages", "verify_storage"},
    "external_services": {"verify_external_services"},
    "states": {"scenario", "risk", "verify_recovery", "reconcile_data", "verify_messages"},
    "side_effects": {"scenario", "risk", "verify_dependencies", "prepare_environment", "verify_environment",
                     "verify_external_services", "cleanup", "verify_storage", "verify_messages"},
    "faults": {"inject_faults", "verify_recovery"},
}


def template(ctx):
    return dict(levels={op: ctx.strategy["comparison"].get(op, "paired") for op in ctx.design["operations"]},
                shared="paired", context_reader="", legacy_version="", legacy_adapter=None, legacy_artifact=None, history=None,
                context=dict(environment=ctx.integration_inputs["environment"], timezone="", clock="", identity="",
                             permissions="", flags="", faults="", window_ms=0), timeout=600,
                authorization="", isolation="", restoration="", limitations="", rules={}, approvals={})


def jobs(ctx, scope):
    rows = {}
    tests = ctx.integration_logs["run_regression"]["results"]
    data = read(safe_path(ctx.root, "evidence/test-data.json"))
    def add(source, name, kind, op, action, payload, criterion, **links):
        key = source + "/" + name
        groups = sorted(k for k, types in GROUPS.items() if kind in types)
        require(groups and key not in rows, "unclassified comparison " + key)
        level = scope["levels"][op] if op else scope["shared"]
        rows[key] = dict(source=source, id=name, kind=kind, action=action, operation=op, groups=groups,
                         level=level, input=payload, criterion=criterion, **links)
    fields(tests["cases"], ctx.test_model["cases"])
    for k, t in sorted(ctx.test_model["cases"].items()):
        b = t["binding"]
        add("case", k, b["kind"], b["operation"], "run_regression",
            dict(data=data[k], binding=b, setup=t["setup"], steps=t["steps"], identity=t["identity"]),
            t["acceptance"], case=k)
    for op, trials in sorted(tests["properties"].items()):
        case = next(k for k, t in sorted(ctx.test_model["cases"].items()) if t["binding"]["operation"] == op)
        add("property", op, "property", op, "run_regression",
            dict(plan=ctx.test_scope["properties"][op], samples=[r["input"] for r in trials]),
            "同种子、同序列、每次属性观测均与独立参照相符", case=case)
    for k, p in sorted(ctx.integration_cases.items()):
        binding = ctx.integration_model["checks"][k]
        add("probe", k, p["action"], p.get("operation", ""), p["action"],
            {n: v for n, v in p.items() if n not in ("expected", "criterion")}, p["criterion"],
            case=binding["case"], anchor=binding["anchor"])
    return rows


def field_at(ctx, job, path, side):
    meta = ctx.contract_scope["operations"][job["operation"]][side]["fields"]
    for slot, f in meta.items():
        if f["direction"] != "response":
            continue
        at = engine.pointer([path.split("/")[1], *f["at"]])
        if at == path and f["outcome"] == ctx.integration_logs["run_regression"]["results"]["cases"][
                job["id"]]["observed"].get("outcome"):
            return slot, f
    return None, {}


def policies(ctx, s, work, owner):
    for part in ("rules", "approvals"):
        require(type(s[part]) is dict and s[part].keys() <= work.keys(), "unknown comparison scope " + part)
        for key, rules in s[part].items():
            job = work[key]
            require(type(rules) is dict and rules and job["source"] == "case", "invalid comparison rule")
            for path, item in rules.items():
                require(job["operation"] and re.fullmatch(r"/(?:emission|response)(?:/(?:[^~/]|~[01])+)+", path),
                        "only explicit response fields may vary")
                parts = [p.casefold().replace("_", "").replace("-", "") for p in path.split("/")]
                require(not set(parts).intersection({"owner", "ownerid", "tenant", "tenantid", "identity", "user",
                        "userid", "permission", "permissions", "roles", "effects", "sideeffects", "state",
                        "authorization", "access", "principal", "accountid"}), "protected response path")
                before, original = field_at(ctx, job, path, "baseline")
                slot, spec = field_at(ctx, job, path, "target")
                require(before or slot, "unknown response field")
                for field in (original, spec):
                    require(not field or field["security"] != "secret", "protected secret")
                meaningful(item["reason"])
                if part == "approvals":
                    fields(item, ("legacy", "candidate", "change", "reviewer", "reason"))
                    decision = ctx.contract_scope["approvals"][item["change"]]
                    require(string(item["reviewer"]) != owner and job["operation"] == decision["operation"]
                            and decision["path"][:1] == ["fields"] and decision["path"][1] in (before, slot)
                            and decision["task"] in job["input"]["binding"]["tasks"],
                            "unrelated or self-approved change")
                    for v in (item["legacy"], item["candidate"]):
                        fields(v, ("present", "value") if v["present"] else ("present",))
                        require(type(v["present"]) is bool, "presence flag")
                        require(not isinstance(v.get("value"), (dict, list)), "approval must identify a leaf")
                    require(digest(item["legacy"]) != digest(item["candidate"]), "empty approval")
                else:
                    require(before == slot and spec["normalization"].startswith("dynamic:" + item["kind"] + " ")
                            and "object" not in spec["types"], "undeclared dynamic field")
                    kind = item["kind"]
                    keys = ["kind", "reason"]
                    if kind in ("seconds", "numeric"):
                        keys.append("limit")
                        require(number(item["limit"]) and item["limit"] >= 0, "negative tolerance")
                    elif kind == "identity":
                        keys.append("mapping")
                        mapping = item["mapping"]
                        require(type(mapping) is dict and mapping and
                                len({string(v) for v in mapping.values()}) == len(mapping), "non-bijective identity")
                    else:
                        require(kind == "unordered", "unknown normalization")
                    fields(item, keys)
    for key in set(s["rules"]) | set(s["approvals"]):
        paths = [p for n in ("rules", "approvals") for p in s[n].get(key, {})]
        require(len(paths) == len(set(paths)) and not any(a.startswith(b + "/") for a in paths for b in paths),
                "overlapping normalization or approval")


def plan(ctx, record, proof, previous):
    s = outside(ctx, POLICIES[0])
    ref = template(ctx)
    fields(s, ref)
    fields(s["levels"], ref["levels"])
    fields(s["context"], ref["context"])
    for k in ("authorization", "isolation", "restoration", "limitations"):
        meaningful(s[k])
    for k in ("timezone", "clock", "identity", "permissions", "flags", "faults"):
        string(s["context"][k])
    require(count(s["context"]["window_ms"], 1) and count(s["timeout"], 1), "comparison window")
    same(s["context"]["environment"], record["environment"], "comparison environment")
    same(record["version"], ctx.integration_inputs["version"], "G10 candidate")
    require(string(s["legacy_version"]) != record["version"], "legacy and candidate must be distinct")
    for op, minimum in ref["levels"].items():
        require(LEVELS.index(s["levels"][op]) >= LEVELS.index(minimum), "comparison level too low " + op)
    require(s["shared"] in LEVELS, "unknown shared comparison level")
    grades = {s["shared"], *s["levels"].values()}
    weakest = min(grades, key=LEVELS.index)
    require(LEVELS.index(record["mode"]) >= LEVELS.index(weakest), "comparison level too low")
    same(record["mode"], weakest, "comparison campaign level")
    work = jobs(ctx, s)
    require({j["level"] for j in work.values()} == grades, "unexercised comparison level")
    policies(ctx, s, work, record["owner"])
    for name, rel, enabled in (("context_reader", engine.CONTEXT, True),
                               ("legacy_adapter", engine.LEGACY, "paired" in grades),
                               ("legacy_artifact", engine.ARTIFACT, "paired" in grades),
                               ("history", engine.HISTORY, grades != {"paired"})):
        if enabled:
            proof.add(rel)
            same(proof.files[rel], s[name], "legacy input " + rel)
        else:
            same(s[name], None, "unused comparison input " + rel)
    if s["legacy_adapter"]:
        try:
            tree = ast.parse(proof.add(engine.LEGACY).read_text("utf-8-sig"))
        except SyntaxError as exc:
            raise ValueError("invalid legacy adapter") from exc
        require(any(isinstance(n, ast.Call) for n in ast.walk(tree)), "empty legacy adapter")
        require(s["legacy_artifact"] not in (ctx.integration_inputs["source"],
                ctx.batches[-1].composition["artifact"]), "candidate reused as legacy")
    ctx.comparison_scope, ctx.comparison_jobs = s, work
    ctx.comparison_methods = instructions("G11", http=ctx.contract_http)
    ctx.comparison_inputs = dict(seals=dict(ctx.integration_inputs["seals"], G10=ctx.report["G10"]["seal"]),
        baseline=ctx.project["baseline"], version=record["version"], integration=digest(ctx.integration_receipt),
        batches=ctx.integration_inputs["batches"], source=ctx.integration_inputs["source"],
        methods=digest(ctx.comparison_methods), scope=digest(s), jobs=digest(work))
    if s["history"]:
        engine.legacy_rows(config(ctx), "", read(proof.add(engine.HISTORY)), False)
    return dict(policy=previous, inputs=ctx.comparison_inputs)


def config(ctx):
    s = ctx.comparison_scope
    assets = {p: h for p, h in ctx.integration_receipt["files"].items()
              if p.startswith(im.SCRIPTS) or p in (im.CONFIG, im.ADAPTER, im.SNAPSHOT)}
    return dict({k: s[k] for k in ("context_reader", "legacy_adapter", "legacy_artifact", "history", "legacy_version", "context",
                                   "rules", "approvals", "timeout")},
                version=ctx.comparison_inputs["version"], baseline=ctx.project["baseline"], snapshot=ctx.snapshot,
                jobs=ctx.comparison_jobs, campaign=im.ACTIONS, assets=assets, inputs=ctx.comparison_inputs)


def choices(ctx, skill):
    kinds = {
        "differential-testing": ("matrix", "prepare_snapshot", "restore_snapshot"),
        "api-compatibility-testing": ("matrix", "scenario", "risk"),
        "response-diff-analysis": ("matrix", "field", "target", "scenario"),
        "behavior-equivalence-testing": ("scenario", "risk", "verify_recovery"),
        "database-compatibility-testing": ("verify_database", "verify_compatibility"),
        "data-migration-validation": ("prepare_snapshot", "verify_migration", "reconcile_data", "restore_snapshot"),
        "fault-injection-testing": ("inject_faults", "verify_recovery"),
        "property-based-testing": ("property",),
        "api-to-testcase-generator": ("field", "target", "scenario", "matrix"),
        "regression-impact-analysis": ("task", "scenario", "risk", "reconcile_data"),
    }[skill]
    return [k for k, j in ctx.comparison_jobs.items() if j["kind"] in kinds] or [
        k for k, j in ctx.comparison_jobs.items() if j["kind"] == "verify_environment"]


def model_template(ctx):
    methods = {}
    for skill, spec in ctx.comparison_methods.items():
        for name, sec in spec["sections"].items():
            methods[name] = dict(skill=skill, heading=sec["heading"], method_sha256=digest([spec["files"], sec]),
                                 job="", case="", anchor="", finding="")
    return dict(inputs=ctx.comparison_inputs, methods=methods, limitations="", defects={}, resolutions={})


def review(ctx, model, diff, old, new, capture):
    draft = model_template(ctx)
    fields(model, draft)
    same(model["inputs"], draft["inputs"], "comparison model inputs")
    meaningful(model["limitations"])
    fields(model["methods"], draft["methods"])
    findings = set()
    last = ctx.batches[-1]
    for key, ref in draft["methods"].items():
        row = model["methods"][key]
        fields(row, ref)
        for name in ("skill", "heading", "method_sha256"):
            same(row[name], ref[name], "wrong comparison method")
        job = row["job"]
        require(job in choices(ctx, row["skill"]), "irrelevant method evidence " + key)
        same(row["case"], ctx.comparison_jobs[job]["case"], "method case")
        path, _, line = string(row["anchor"]).rpartition("#L")
        binding = last.pilot["cases"][row["case"]]
        require(path in last.archive and set(binding["tasks"]).intersection(last.scope["files"][path])
                and re.fullmatch("[1-9][0-9]*", line), "irrelevant comparison source")
        lines = last.archive[path].decode("utf-8-sig").splitlines()
        require(int(line) <= len(lines) and lines[int(line)-1].strip(), "missing comparison source line")
        meaningful(row["finding"])
        require(row["finding"].strip() not in findings, "duplicate comparison finding")
        findings.add(row["finding"].strip())
    approved = {k for k, row in diff.items() if row["status"] == "approved"}
    fields(model["resolutions"], approved)
    for k, item in model["resolutions"].items():
        fields(item, ("reason", "retest"))
        meaningful(item["reason"])
        same(item["retest"], new[diff[k]["job"]], "change retest")
    require(type(model["defects"]) is dict, "comparison defect register")
    for name, d in model["defects"].items():
        string(name)
        fields(d, "job classification prior_run evidence legacy candidate cause fix retest status".split())
        for k in ("cause", "fix"):
            meaningful(d[k])
        require(d["classification"] in ("implementation", "baseline", "environment") and
                d["status"] == "closed" and string(d["prior_run"]) != ctx.comparison_run, "unresolved difference")
        job = d["job"]
        path = string(d["evidence"])
        require(path.startswith("evidence/comparison-failures/") and path.endswith(".json"), "prior pair path")
        previous = read(capture(path))
        same(previous, dict(run_id=d["prior_run"], job=job, input_sha256=digest(ctx.comparison_jobs[job]["input"]),
                            legacy=d["legacy"], candidate=d["candidate"]), "prior comparison observation")
        require(engine.differences(job, d["legacy"], d["candidate"], {}, {}), "missing failure")
        same(d["retest"], dict(legacy=old[job], candidate=new[job]), "difference retest")
    return model

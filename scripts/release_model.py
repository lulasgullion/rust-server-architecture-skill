"""Frozen release inputs, executable rehearsal plan and applied method register."""
import ast
from assistants import instructions
from deliveries import meaningful
from gate_checks import count, digest, fields, require, string
from gate_contracts import outside, same
from implementation_model import prefix
import integration_model
import quality_model as previous
import quality_runner as quality
import release_runner as engine

BASE = "evidence/release/"
RUNS = "evidence/release-runs/"
MODEL = "evidence/release-model.json"
SCRIPTS = "scripts/release/"
POLICIES = ("release-scope", "release-witness")
REGRESSION = [*(a+".json" for a in quality.ACTIONS), *("regression/"+k for k in previous.REGRESSION)]
LABELS = ("authorization", "isolation", "stop", "trigger", "restore", "deployment", "rollback_owner")
OPTIONAL = ("messages", "tasks", "alternatives", "defects")
METHODS = dict(manifest="verify_artifact", enabled="verify_consumers", clean="build_candidate",
               reproduce="build_candidate", deploy="deploy_candidate", health="verify_health",
               blockers="evaluate_readiness", limits="calculate_recovery_metrics", traffic="verify_traffic",
               transfer="rehearse_cutover", rollback="rehearse_rollback", fallback="verify_restoration",
               signals="verify_observability", resources="verify_resources", ledger="reconcile_inflight",
               once="reconcile_data", inject="inject_cutover_faults", recover="verify_restoration",
               schema="verify_database_cutover", transaction="revalidate_quality", snapshot="prepare_snapshot",
               balance="reconcile_data", property="run_final_regression", seeds="run_post_rollback_regression",
               impact="verify_modules", history="run_post_rollback_regression")


def template(ctx):
    def steps(matrix):
        return [dict(id=k, writer=w, percent=n, command="", operator="", seconds=None,
                     precondition="", expected={}, failure="") for k,w,n in matrix]
    return dict(dict.fromkeys(LABELS, ""), timeout=600, driver="", reader="", instances={}, budget={},
                cutover=steps(engine.CUT), rollback=steps(engine.BACK), faults={k: dict(action="", expected="")
                for k in engine.FAULTS}, inflight={k: dict(operation=k, owner="", effects=[]) for k in sorted(ctx.enabled)},
                messages={}, tasks={}, alternatives={}, permitted_losses=[], migrated=ctx.snapshot, restored=ctx.snapshot,
                migrations={k: dict(action="", reversible=None) for k in ctx.snapshot},
                defects={k: v["job"] for k,v in ctx.quality_model["defects"].items()}, exclusions={}, risks={})


def scope_check(ctx, s, owner):
    fields(s, template(ctx))
    for k in LABELS:
        meaningful(s[k])
    require(count(s["timeout"], 1) and type(s["instances"]) is dict and s["instances"], "deployment inventory")
    for k, target in s["instances"].items():
        string(k)
        meaningful(target)
    fields(s["budget"], ctx.quality_scope["ceilings"].keys() - set(previous.SERVICE))
    for key, val in s["budget"].items():
        require(engine.num(val) and val <= ctx.quality_scope["ceilings"][key]["target"], "release resource budget")
    for phase, matrix in (("cutover", engine.CUT), ("rollback", engine.BACK)):
        rows = s[phase]
        require(type(rows) is list and len(rows) == len(matrix), "rehearsal steps")
        for step, (key, writer, percent) in zip(rows, matrix):
            fields(step, "id writer percent command operator seconds precondition expected failure".split())
            same([step["id"], step["writer"]], [key, writer], "step order or writer")
            require(count(step["seconds"], 1) and count(step["percent"]) and
                    (0 < step["percent"] < 100 if percent == 50 else step["percent"] == percent), "step bounds")
            if key == "fence":
                same(rows[1]["percent"], step["percent"], "traffic changed during fence")
            for item in ("command", "operator", "precondition", "failure"):
                meaningful(step[item])
            require(type(step["expected"]) is dict and step["expected"], "empty step criterion")
    fields(s["faults"], engine.FAULTS)
    for group in ("faults", "alternatives"):
        for row in s[group].values():
            fields(row, ("action", "expected"))
            meaningful(row["action"])
            meaningful(row["expected"])
    fields(s["migrations"], ctx.snapshot)
    for k, row in s["migrations"].items():
        fields(row, ("action", "reversible"))
        meaningful(row["action"])
        require(type(row["reversible"]) is bool and (row["reversible"] or k in s["alternatives"]),
                "unverified irreversible migration")
    for rows in (s["migrated"], s["restored"]):
        integration_model.validate_rows(rows, ctx.integration_scope["tables"], False)
        fields(rows, ctx.snapshot)
        for table, data in rows.items():
            require(ctx.snapshot[table].keys() <= data.keys(), "missing historical row")
    for k in OPTIONAL:
        require(type(s[k]) is dict, "invalid release inventory")
    fields(s["exclusions"], [k for k in OPTIONAL if not s[k]])
    for row in s["exclusions"].values():
        fields(row, ("basis", "reviewer"))
        meaningful(row["basis"])
        require(string(row["reviewer"]) != owner, "independent exclusion")
    for group in ("messages", "tasks"):
        for k, item in s[group].items():
            string(k)
            fields(item, ("before", "after"))
            require(count(item["before"]) and count(item["after"]) and item["after"] > item["before"], "cursor drift")
    require(type(s["inflight"]) is dict and s["inflight"], "empty operation register")
    for k, row in s["inflight"].items():
        string(k)
        fields(row, ("operation", "owner", "effects"))
        require(row["owner"] in ("legacy", "candidate") and type(row["effects"]) is list, "invalid owner or effects")
    fields({v["operation"]: True for v in s["inflight"].values()}, ctx.enabled)
    losses = s["permitted_losses"]
    require(type(losses) is list and len(set(losses)) == len(losses) and set(losses) <= s["inflight"].keys(),
            "lost unit population")
    for k, prior in ctx.quality_model["defects"].items():
        same(s["defects"][k], prior["job"], "missing historical defect")
    for k, job in s["defects"].items():
        string(k)
        require(job in ctx.consumer_jobs, "unknown retest")
    require(type(s["risks"]) is dict, "risk register")
    for key, row in s["risks"].items():
        string(key)
        fields(row, "owner mitigation status".split())
        meaningful(row["owner"])
        meaningful(row["mitigation"])
        require(row["status"] == "closed", "open release risk")


def plan(ctx, record, proof, upstream):
    scope = outside(ctx, POLICIES[0])
    q = ctx.quality_config
    same(record["version"], q["version"], "G13 candidate")
    same(record["environment"], q["environment"]["environment"], "G13 environment")
    scope_check(ctx, scope, record["owner"])
    limits = record["limits"]
    fields(limits, ("recovery_seconds", "rpo_seconds", "lost_units"))
    require(count(limits["lost_units"]["target"]) and len(scope["permitted_losses"]) <= limits["lost_units"]["target"],
            "unapproved loss budget")
    methods = instructions("G14", http=ctx.contract_http)
    last = ctx.batches[-1]
    base = prefix(last.wave["id"])
    assets = {k: v for k,v in ctx.quality_receipt["files"].items()
              if k in q["assets"] or k == quality.CONFIG or k.startswith(previous.SCRIPTS)}
    trees = set()
    for k, rel in (("driver", engine.DRIVER), ("reader", engine.READER)):
        path = proof.add(rel)
        same(scope[k], proof.files[rel], "release program drift")
        assets[rel] = scope[k]
        try:
            tree = ast.parse(path.read_text("utf-8-sig"))
        except SyntaxError as exc:
            raise ValueError("invalid release program") from exc
        require(any(isinstance(n, ast.Call) for n in ast.walk(tree)), "empty program")
        trees.add(ast.dump(tree))
    require(len(trees) == 2, "independent release reader")
    for name in ("source.zip", "artifact.bin", "dependencies.bin", "configuration.bin", "instances.bin", "flags.bin",
                 "run_batch.py", "batch-launch.json"):
        rel = base + name
        proof.add(rel)
        assets[rel] = proof.files[rel]
        if name.endswith((".zip", ".bin")):
            same(assets[rel], last.composition[name.split(".")[0]], "batch bytes "+name)
    ctx.release_methods = methods
    ctx.release_inputs = dict(seals=dict(ctx.quality_inputs["seals"], G13=ctx.report["G13"]["seal"]),
        version=q["version"], quality=digest(ctx.quality_receipt), methods=digest(methods), scope=digest(scope),
        limits=limits, cases=record["cases"], commands=record["commands"])
    ctx.release_config = dict(scope=scope, assets=assets, version=q["version"], inputs=ctx.release_inputs,
        manifest=last.composition, legacy=q["legacy"], base=base, files=q["files"], targets=q["targets"],
        artifact=last.scope["artifact"], build=last.scope["commands"]["build"], environment=q["environment"],
        limits=limits, regression=REGRESSION, groups=q["groups"], snapshot=ctx.snapshot,
        dependencies=ctx.integration_scope["dependencies"], jobs={k: dict(expected=j["expected"])
        for k,j in ctx.consumer_jobs.items()})
    return dict(policy=upstream, inputs=ctx.release_inputs)


def model_template(ctx):
    methods = {}
    for name, spec in ctx.release_methods.items():
        for k, section in spec["sections"].items():
            methods[k] = dict(skill=name, heading=section["heading"], method_sha256=digest([spec["files"], section]),
                              action=METHODS[k], job="", anchor="", observation="", finding="")
    fields(methods, METHODS)
    return dict(inputs=ctx.release_inputs, methods=methods, limitations="")


def review(ctx, model):
    ref = model_template(ctx)
    fields(model, ref)
    same(model["inputs"], ref["inputs"], "release inputs")
    meaningful(model["limitations"])
    previous.verify_methods(ctx, model, ref, ctx.release_results)
    return model

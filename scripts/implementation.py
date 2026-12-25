"""G09 evidence replay. Only the explicit package command may invoke Git."""
from copy import copy
import re
from assistants import instructions
from gate_checks import Evidence, digest, fields, read, require, safe_path, string, timestamp
from gate_contracts import outside, same
import implementation_model as m
import implementation_report as report
import pilot
import pilot_model
import suite_runner as suite
import testing

KIT = "evidence/implementation-kit.zip"
REPORT = m.BASE + "implementation-report.md"


def policy_names(ctx):
    yield from ("implementation-scope", "build-G09")
    for wave in getattr(ctx, "design", {}).get("waves", []):
        yield "batch-" + m.key(wave["id"])


def paths(ctx):
    yield KIT
    yield from (m.BASE + f for f in report.FILES)
    for wave in getattr(ctx, "design", {}).get("waves", []):
        yield from (m.prefix(wave["id"]) + f for f in (*m.EXTRA, *m.OUT))


def setup(ctx):
    ctx.batch_methods = instructions("G09", http=ctx.contract_http)
    ctx.batch_scope = m.validate_scope(ctx, outside(ctx, "implementation-scope"))
    ctx.batch_inputs = dict(seals={g: ctx.report[g]["seal"] for g in ("G03", "G04", "G05", "G06", "G07", "G08")},
                            design=digest(ctx.design), contract=digest(ctx.contract_model),
                            suite=digest(ctx.test_model), review=digest(ctx.test_review),
                            pilot=digest(ctx.pilot_acceptance), scope=digest(ctx.batch_scope),
                            methods=digest(ctx.batch_methods))
    ctx.batches = []
    ctx.batch_runs = {t["run_id"] for r in ctx.pilot_result["history"].values() for t in r["trials"]}


def validate_site(view, row, binding):
    path, sep, line = string(row["anchor"]).rpartition("#L")
    require(sep and re.fullmatch("[1-9][0-9]*", line) and path in view.pilot_files and
            set(binding["tasks"]).intersection(view.pilot_scope["files"][path]), "unrelated implementation site")
    lines = view.pilot_files[path].decode("utf-8-sig").splitlines()
    require(int(line) <= len(lines) and lines[int(line)-1].strip(), "missing implementation site")


def review(ctx, view):
    obj = view.record
    fields(obj, m.draft_observation(view))
    same(obj["version"], view.pilot_inputs["version"], "batch version")
    pilot_model.text_fields(obj, "review reuse")
    same(obj["deviations"], [], "unresolved design deviation")
    owners = {view.wave["owner"], *(ctx.design["tasks"][t]["owner"] for t in view.current)}
    require(string(obj["observer"]) not in owners, "independent batch review required")
    methods = view.model["methods"]
    old = {r["finding"].strip() for v in ctx.batches for r in v.model["methods"].values()}
    for item in methods.values():
        require(item["task"] in view.current and item["finding"].strip() not in old, "reused method finding")
    for path, data in view.pilot_files.items():
        if path.lower().endswith((".rs", ".py", ".ts", ".js", ".go", ".java", ".cs", ".cpp")):
            require(not re.search(rb"(?mi)^\s*(?:todo!\s*\(|unimplemented!\s*\(|raise\s+NotImplementedError\b|"
                                  rb"panic\(\s*[\x22']not implemented|(?:#|//)\s*(?:TODO|FIXME)\b)", data),
                    "unimplemented branch " + path)
    for part in ("calls", "permissions", "flows"):
        fields(obj[part], view.pilot["operations"])
    for op, item in obj["permissions"].items():
        fields(item, ("rule", "case", "anchor", "verification"))
        same(item["rule"], ctx.contract_model["operations"][op]["target"]["permissions"], "permission rule")
        pilot_model.meaningful(item["verification"])
        binding = view.pilot["cases"][item["case"]]
        active = ctx.test_scope["risks"][op]["authorization"]["scenarios"]
        require(binding["operation"] == op and (binding["risk"] == "authorization" if active else
                binding["kind"] == "scenario"), "permission case")
        validate_site(view, item, binding)
    for op, flows in obj["flows"].items():
        expected = ctx.design["operations"][op]["data"]
        require(type(flows) is list and len(flows) == len(expected), "incomplete implementation data flow")
        for row, ref in zip(flows, expected):
            fields(row, [*ref, "anchor", "case"])
            same({k: row[k] for k in ref}, ref, "observed data flow")
            b = view.pilot["cases"][row["case"]]
            require(b["operation"] == op and b["kind"] in ("scenario", "risk", "field", "target"), "data flow case")
            validate_site(view, row, b)
    for op, steps in obj["calls"].items():
        expected = ctx.design["operations"][op]["steps"]
        require(type(steps) is list and len(steps) == len(expected), "incomplete implementation call chain")
        for row, ref in zip(steps, expected):
            fields(row, [*ref, "anchor", "case"])
            same({k: row[k] for k in ref}, ref, "call chain")
            binding = view.pilot["cases"][row["case"]]
            module = row["module"]
            validate_site(view, row, binding)
            owners = view.pilot_scope["files"][row["anchor"].rpartition("#L")[0]]
            require(any(ctx.design["tasks"][t]["module"] == module for t in owners), "wrong call module")
            require(module in binding["modules"] and (binding["operation"] == op or
                    (binding["kind"] == "task" and any(op in ctx.design["tasks"][t]["operations"]
                                                       for t in binding["tasks"]))), "unverified call")
    require(type(obj["defects"]) is dict, "batch defect register")
    for name, defect in obj["defects"].items():
        string(name)
        fields(defect, "task case failure cause fix retest status".split())
        pilot_model.text_fields(defect, "cause fix")
        case = defect["case"]
        require(defect["task"] in view.pilot["cases"][case]["tasks"] and defect["status"] == "closed",
                "unresolved defect")
        reason = suite.compare(defect["failure"], ctx.test_model["cases"][case]["oracle"])
        require(reason not in ("accepted", "shape"), "missing failure evidence")
        same(defect["retest"], view.run["cases"][case]["observed"], "defect retest")


def inspect(ctx, wave, proof, preview=False):
    name = wave["id"]
    base = m.prefix(name)
    view = m.view_for(ctx, wave, ctx.batch_scope[name], ctx.batches, proof)
    def load(file):
        return read(proof.add(base + file))
    view.origin = load("origin.json")
    m.check_origin(view.scope, view.archive, view.origin)
    for rel, data in m.launcher(view).items():
        require(proof.add(base + rel).read_bytes() == data, "batch launcher drift")
    model, history, checks, run, record = map(load, m.RAW)
    view.model = pilot_model.validate(view, model)
    view.history, view.checks, view.run, view.record = history, checks, run, record
    review(ctx, view)
    previous = ctx.batches[-1].record if ctx.batches else read(safe_path(ctx.root, "G08/final.json"))
    start = timestamp(previous["at"])
    require(start < timestamp(record["at"]), "batch observation order")
    current = copy(view)
    current.pilot = dict(view.pilot, tasks=view.current)
    previous_ids = ctx.execution_ids - getattr(ctx, "sealed_batch_runs", set())
    current.seen_runs = ctx.seen_runs | previous_ids | ctx.batch_runs | set(ctx.archive)
    run_id = string(record["run_id"])
    require(run_id not in current.seen_runs, "duplicate batch run")
    pilot.check_history(current, history, record)
    for item in history.values():
        require(timestamp(item["trials"][0]["at"]) > start, "recycled TDD evidence")
    ctx.batch_runs.update(t["run_id"] for r in history.values() for t in r["trials"])
    ctx.batch_runs.add(run_id)
    for k in ("actions", "readbacks"):
        same(checks[k], m.checks(view)[k], "batch paths")
    pilot.check_actions(view, proof, checks, record, record["observer"])
    require(timestamp(load("restore-before.json")["at"]) > start, "recycled restore observation")
    current.pilot = dict(view.pilot, operations=view.regression_ops)
    pilot.execution(current, proof, run, dict(record, runs=[]))
    view.receipt = dict(batch=name, observer=record["observer"], version=record["version"], run_id=run_id,
                        parent=view.pilot_inputs["parent"], files={f: proof.files[base + f] for f in m.EXTRA})
    if not preview:
        same(outside(ctx, "batch-" + m.key(name)), view.receipt, "independent batch witness")
    view.seal = digest(view.receipt)
    view.coverage = report.coverage(ctx, view)
    return view


def replay(ctx, proof, stop=None):
    setup(ctx)
    for wave in ctx.design["waves"]:
        name = wave["id"]
        if name == stop:
            return wave
        view = inspect(ctx, wave, proof)
        for f, data in report.batch_files(view).items():
            require(proof.add(m.prefix(name) + f).read_bytes() == data, "batch delivery differs " + name + "/" + f)
        ctx.batches.append(view)
    require(stop is None, "unknown batch")


def plan_evidence(ctx, plan, proof, previous):
    replay(ctx, proof)
    final = ctx.batches[-1]
    same(final.composition, plan["composition"], "last batch candidate")
    for k in ("tasks", "modules", "operations"):
        fields(final.model[k], ctx.design[k])
    fields(final.run["cases"], ctx.test_model["cases"])
    fields(final.model["files"], final.archive)
    ctx.sealed_batch_runs = set(ctx.batch_runs)
    ctx.execution_ids.update(ctx.sealed_batch_runs)
    return dict(policy=previous, inputs=ctx.batch_inputs, batches=[v.seal for v in ctx.batches])


def final_evidence(ctx, proof, record, runtime):
    view = ctx.batches[-1]
    require(timestamp(read(safe_path(ctx.root, "G09/interim.json"))["at"]) > timestamp(view.record["at"]),
            "G09 must follow the batch campaign")
    for row in record["runs"]:
        k = row["id"]
        result = view.run["cases"][k]["observed"]
        raw = read(proof.add(row["evidence"]))[k]
        same(result["result"], row["actual"], "G09 native regression " + k)
        for attr in ("outcome", "emission"):
            if attr in result:
                same(result[attr], raw[attr], "G09 native " + attr)
    ctx.implementation_runtime = read(proof.add(runtime["pointer"]["file"]))
    ctx.implementation_final = record
    return dict(runtime, batches=[v.seal for v in ctx.batches])


def render(ctx):
    docs = report.outputs(ctx)
    fields(docs, report.FILES)
    files = {m.BASE + f: testing.content(v) for f, v in docs.items()}
    assets = [*testing.FILES["G06"], *testing.FILES["G07"]]
    assets.extend(m.prefix(v.wave["id"]) + f for v in ctx.batches for f in (*m.EXTRA, *m.OUT))
    kit = {f: safe_path(ctx.root, f).read_bytes() for f in assets}
    kit.update(files)
    kit["README.md"] = testing.content(report.readme(ctx))
    files[KIT] = pilot_model.archive(kit)
    return files


def facts(root):
    files = {rel: suite.sha(safe_path(root, rel).read_bytes()) if (root / rel).exists() else None
             for rel in [KIT, *(m.BASE + f for f in report.FILES)]}
    return dict(files=files, fingerprint=digest(files))


def verify(ctx, proof):
    files = render(ctx)
    for rel, data in files.items():
        require(proof.add(rel).read_bytes() == data, "implementation delivery differs " + rel)
    ctx.implementation_report = files[REPORT].decode()
    ctx.implementation_acceptance = read(proof.add(m.BASE + "implementation-acceptance.json"))


def artifacts(ctx, action, batch=None, folder=None):
    ctx.run()
    require("G09" in ctx.route and "G08" in ctx.delivered, "seal G08 collect first")
    ctx.batch_status = {}
    if action == "scope":
        return {"implementation-scope.template.json": m.scope_template(ctx)}
    if action == "render":
        require(ctx.report["G09"].get("sealed") in ("final", "collect"), "seal G09 final first")
        return render(ctx)
    waves = [w["id"] for w in ctx.design["waves"]]
    proof = Evidence(ctx.root)
    if action == "status":
        batch = next((n for n in waves if not (ctx.root / m.prefix(n) / "acceptance.json").exists()), None)
        replay(ctx, proof, batch)
        ctx.batch_status.update(completed=[v.wave["id"] for v in ctx.batches], remaining=waves[len(ctx.batches):])
        return {}
    require(batch in waves, "choose a G04 batch with --batch")
    wave = replay(ctx, proof, batch)
    base = m.prefix(batch)
    require(not (ctx.root / base / "acceptance.json").exists(), "batch already sealed")
    scope = ctx.batch_scope[batch]
    if action == "package":
        data, origin = m.export(folder, scope)
        previous = ctx.batches[-1].archive if ctx.batches else ctx.pilot_files
        m.delta(previous, pilot_model.sources(data, scope["files"]), scope["changes"])
        ctx.batch_status.update(source=suite.sha(data))
        return {base + m.SOURCE: data, base + "origin.json": origin}
    if action == "prepare":
        view = m.view_for(ctx, wave, scope, ctx.batches, proof)
        ctx.batch_status.update(composition=view.composition, version=view.pilot_inputs["version"])
        files = m.draft(view)
    else:
        view = inspect(ctx, wave, proof, preview=action == "check")
        ctx.batch_status.update(receipt=view.receipt, coverage=view.coverage)
        files = {} if action == "check" else report.batch_files(view)
    return {base + k: v for k, v in files.items()}

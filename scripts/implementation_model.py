"""Derive one immutable G09 checkpoint from the G04 schedule and frozen G06 population."""
from copy import copy
import hashlib
import re
import subprocess
from gate_checks import count, digest, fields, ids, require, string
from gate_contracts import hash_value, same
import pilot_model as m
import pilot
from suite_runner import sha

BASE = "evidence/implementation/"
BATCH = BASE + "batches/"
SOURCE = "source.zip"
ARTIFACT = "artifact.bin"
RUNNER = "run_batch.py"
CONFIG = "batch-launch.json"
RAW = ("model.json", "history.json", "checks.json", "execution.json", "observation.json")
OUT = ("batch-report.md", "batch-manifest.json", "tasks.json", "changes.json", "test-results.json",
       "regression.json", "defects.json", "rollback.json", "acceptance.json")
SNAPSHOTS = ("configuration", "dependencies", "instances", "flags")
EXTRA = (*(k + ".bin" for k in SNAPSHOTS), "origin.json", SOURCE, ARTIFACT, CONFIG, RUNNER, *RAW,
         *("action-" + k + ".json" for k in m.ACTIONS), *("restore-" + k + ".json" for k in ("before", "changed", "restored")))


def key(name):
    # Preserve arbitrary G04 identifiers in records without treating them as paths.
    if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        try:
            m.filename(name)
            return name
        except ValueError:
            pass
    return "~" + digest(name)


def prefix(wave):
    return BATCH + key(wave) + "/"


def scope_template(ctx):
    files = dict(ctx.pilot_scope["files"])
    result = {}
    waves = ctx.design["waves"]
    require(len({key(w["id"]).lower() for w in waves}) == len(waves), "ambiguous batch paths")
    for wave in waves:
        name = wave["id"]
        changes = {}
        for t, row in ctx.design["tasks"].items():
            if row["wave"] == name:
                path = row["file"]
                if path not in files:
                    changes[path] = "A"
                files[path] = sorted(set(files.get(path, [])) | {t})
        config = {k: ctx.pilot_scope[k] for k in ("commands", "rejected", "timeout", "artifact")}
        result[name] = dict(config, files=dict(files), changes=changes, revision="",
                            composition={k: v for k, v in ctx.plans["G08"]["composition"].items()
                                         if k not in ("source", "artifact")})
    return result


def validate_scope(ctx, scope):
    ref = scope_template(ctx)
    fields(scope, ref)
    prior = ctx.pilot_scope["files"]
    active = set()
    for name, template in ref.items():
        row = scope[name]
        fields(row, template)
        active.update(t for t, task in ctx.design["tasks"].items() if task["wave"] == name)
        fields(row["composition"], template["composition"])
        for value in row["composition"].values():
            hash_value(value)
        require(row["revision"] == "" or re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", row["revision"]),
                "use a full commit ID")
        fields(row["commands"], m.ACTIONS)
        for argv in row["commands"].values():
            require(type(argv) is list and argv and all("\0" not in string(v) for v in argv), "batch command")
        fields(row["rejected"], ("exit_code", "diagnostic"))
        m.meaningful(row["rejected"]["diagnostic"])
        require(count(row["rejected"]["exit_code"], 1) and count(row["timeout"], 1), "batch limits")
        m.filename(row["artifact"])
        files = row["files"]
        require(type(files) is dict and type(row["changes"]) is dict, "invalid batch scope")
        for path, owners in files.items():
            m.filename(path)
            assigned = ids(owners, path)
            require(assigned and assigned <= active | set(prior.get(path, [])), "unknown or future owner")
            require(set(prior.get(path, [])) <= assigned, "lost source owner")
        for t in active:
            require(t in files.get(ctx.design["tasks"][t]["file"], []), "missing planned task file " + t)
        prior = files
    return scope


def export(folder, scope):
    """Only the explicit package command accesses Git. A directory export includes untracked files."""
    revision = scope["revision"]
    if not revision:
        return m.package(folder, scope), dict(kind="snapshot", revision="", blobs={})
    require(folder and folder.is_dir(), "missing repository")
    def git(*args):
        r = subprocess.run(["git", "--no-replace-objects", "-C", str(folder), *args],
                           capture_output=True, timeout=120)
        require(r.returncode == 0, "cannot read reviewed Git revision")
        return r.stdout
    same(git("cat-file", "-t", revision).strip().decode(), "commit", "Git object")
    blobs = {}
    for entry in git("ls-tree", "-rz", revision).split(b"\0")[:-1]:
        head, path = entry.decode().split("\t", 1)
        mode, kind, oid = head.split()
        require(kind == "blob" and mode in ("100644", "100755"), "export regular files only")
        blobs[path] = oid
    fields(blobs, scope["files"])
    data = {p: git("cat-file", "blob", oid) for p, oid in blobs.items()}
    return m.archive(data), dict(kind="git", revision=revision, blobs=blobs)


def check_origin(scope, files, origin):
    blobs = {}
    rev = scope["revision"]
    if rev:
        for name, data in files.items():
            blobs[name] = hashlib.new("sha1" if len(rev) == 40 else "sha256",
                                      f"blob {len(data)}\0".encode() + data).hexdigest()
    same(origin, dict(kind="git" if rev else "snapshot", revision=rev, blobs=blobs), "source origin")


def delta(before, after, allowed):
    rows = {k: "D" for k in before.keys() - after.keys()}
    rows.update({k: "A" for k in after.keys() - before.keys()})
    rows.update({k: "M" for k in after.keys() & before.keys() if before[k] != after[k]})
    for name, op in allowed.items():
        if string(op).startswith("R:"):
            old = op[2:]
            require(rows.get(old) == "D" and rows.get(name) == "A" and before[old] == after[name],
                    "invalid move " + name)
            del rows[old]
            rows[name] = op
    same(rows, allowed, "unauthorized or missing changes")
    return {p: dict(action=a, before=sha(before[a[2:] if a.startswith("R:") else p]) if a != "A" else None,
                    after=sha(after[p]) if a != "D" else None) for p, a in sorted(rows.items())}


def impact(ctx, view, prior, current):
    owners = set(current)
    for p, item in view.changes.items():
        owners.update(prior.get(item["action"][2:] if item["action"].startswith("R:") else p, []))
        owners.update(view.scope["files"].get(p, []))
    mods = ctx.design["modules"]
    touched = {ctx.design["tasks"][t]["module"] for t in owners}
    closure = set(touched)
    while True:
        more = {k for k, v in mods.items() if closure.intersection(v["depends"])} - closure
        if not more:
            break
        closure.update(more)
    ops = {op for t in ctx.design["tasks"].values() if t["module"] in closure for op in t["operations"]}
    graph = ctx.strategy.get("graph", {})
    ops.update(op for op, modules in graph.get("operations", {}).items() if closure.intersection(modules))
    ops.update(view.wave["operations"])
    return dict(direct=sorted(touched), consumers=sorted(closure), operations=sorted(ops & set(view.regression_ops)),
                future=sorted(ops - set(view.regression_ops)))


def view_for(ctx, wave, scope, batches, proof):
    prior = batches[-1] if batches else None
    name = wave["id"]
    path = prefix(name)
    view = copy(ctx)
    view.wave, view.scope = wave, scope
    data = proof.add(path + SOURCE).read_bytes()
    view.archive = files = m.sources(data, scope["files"])
    previous = prior.archive if prior else ctx.pilot_files
    view.changes = delta(previous, files, scope["changes"])
    for k in SNAPSHOTS:
        rel = path + k + ".bin"
        proof.add(rel)
        same(proof.files[rel], scope["composition"][k], "batch build bytes " + k)
    proof.add(path + ARTIFACT)
    view.composition = dict(scope["composition"], source=sha(data), artifact=proof.files[path + ARTIFACT])
    view.plans = dict(ctx.plans, G08=dict(composition=view.composition))
    view.current = sorted(t for t, r in ctx.design["tasks"].items() if r["wave"] == name)
    active = set(view.current) | (set(prior.pilot["tasks"]) if prior else set())
    ops = set(wave["operations"]) | (set(prior.pilot["operations"]) if prior else set())
    view.regression_ops = sorted(ops | set(ctx.pilot["operations"]))
    cases = {k: b for k, v in ctx.test_model["cases"].items() if (b := v["binding"])["operation"] in view.regression_ops
             or k in ctx.pilot["cases"] or (b["kind"] == "task" and active.intersection(b["tasks"]))}
    view.pilot = dict(tasks=sorted(active), operations=sorted(ops), cases=cases,
                      modules=sorted({ctx.design["tasks"][t]["module"] for t in active}))
    view.pilot_scope = dict(scope, files={p: sorted(active.intersection(ts)) for p, ts in scope["files"].items()
                                          if active.intersection(ts)})
    view.pilot_files = {p: files[p] for p in view.pilot_scope["files"]}
    for p in files.keys() - view.pilot_files.keys():
        require(p in previous and files[p] == previous[p], "unassigned change " + p)
    view.pilot_methods = ctx.batch_methods
    view.pilot_inputs = dict(batch=name, parent=prior.seal if prior else ctx.report["G08"]["seal"],
                             baseline=ctx.batch_inputs, version=digest(view.composition), source=sha(data),
                             scope=digest(scope), tasks=view.current, tests=sorted(cases))
    view.impact = impact(ctx, view, prior.scope["files"] if prior else ctx.pilot_scope["files"], view.current)
    return view


def launcher(view):
    import json
    import testing
    original = m.launcher(view)
    cfg = json.loads(original[m.LAUNCH])
    cfg["operations"] = view.regression_ops
    cfg["files"] = {p: sha(data) for p, data in view.archive.items()}
    runner = original[m.RUNNER].decode().replace("pilot-launch.json", CONFIG).replace("pilot-source.zip", SOURCE)
    runner = runner.replace("report.update(execute(base, cfg))", "report.update(execute(base.parents[2], cfg))")
    return {CONFIG: testing.content(cfg), RUNNER: runner.encode()}


def checks(view):
    obj = pilot.checks_template(view)
    base = prefix(view.wave["id"])
    obj.update(actions={k: base + "action-" + k + ".json" for k in m.ACTIONS},
               readbacks={k: base + "restore-" + k + ".json" for k in obj["readbacks"]})
    return obj


def draft(view):
    history = pilot.history_template(view)
    return {**launcher(view), "model.template.json": m.template(view),
            "history.template.json": {t: history[t] for t in view.current},
            "checks.template.json": checks(view),
            "observation.template.json": draft_observation(view)}


def draft_observation(view):
    calls = {op: [dict(step, anchor="", case="") for step in view.design["operations"][op]["steps"]]
             for op in view.pilot["operations"]}
    permissions = {op: dict(rule=view.contract_model["operations"][op]["target"]["permissions"],
                            case="", anchor="", verification="") for op in view.pilot["operations"]}
    flows = {op: [dict(flow, case="", anchor="") for flow in view.design["operations"][op]["data"]]
             for op in view.pilot["operations"]}
    return dict(version=view.pilot_inputs["version"], run_id="", at="", observer="", review="", reuse="",
                permissions=permissions, flows=flows,
                defects={}, deviations=[], calls=calls)

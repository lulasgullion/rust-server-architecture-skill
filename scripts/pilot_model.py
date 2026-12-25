"""Derive the pilot perimeter from G03–G07 and bind it to a reviewed source archive."""
import io
from pathlib import Path, PureWindowsPath
import re
import zipfile

from assistants import instructions
from deliveries import meaningful
from gate_checks import count, digest, fields, ids, read, require, safe_path, string
from gate_contracts import outside, same
from suite_runner import sha
import testing

SOURCE = "evidence/pilot-source.zip"
MODEL = "evidence/pilot-model.json"
HISTORY = "evidence/pilot-history.json"
RUN = "evidence/pilot-execution.json"
CHECKS = "evidence/pilot-checks.json"
LAUNCH = "evidence/pilot-launch.json"
RUNNER = "evidence/run_pilot.py"
ACTIONS = ("build", "reject-config", "start", "check", "stop", "rollback")
CAPABILITIES = ("configuration", "startup", "identity", "validation", "storage", "transaction",
                "diagnostics", "errors", "timeout", "budget", "shutdown", "isolation")
SELECTION = "assumption representative risk isolation coverage reversal reuse"
NOTES = "implementation acceptance anchor case"


def text_fields(row, keys):
    for key in keys.split():
        meaningful(row[key])


def filename(name):
    for part in string(name).split("/"):
        require(part not in ("", ".", "..") and not part.endswith((" ", "."))
                and not PureWindowsPath(part).is_reserved() and not re.search(r'[\\:*?"<>|\x00-\x1f]', part)
                and part.lower() not in (".git", ".env", ".ssh", ".aws") and not part.lower().endswith(
                    (".pem", ".pfx", ".key", ".p12")), "unsafe pilot path " + name)


def scope_template(ctx, plan):
    operations = sorted({row["subject"] for row in plan["cases"]})
    require(operations and set(operations) <= ctx.contract_model["operations"].keys(), "select G05 operations")
    tests = ctx.test_model["cases"]
    tasks = set()
    for case in tests.values():
        if case["binding"]["operation"] in operations:
            tasks.update(case["binding"]["tasks"])
    for op in operations:
        tasks.update(k for k, item in ctx.design["tasks"].items() if op in item["operations"])
    files = {}
    for name in sorted(tasks):
        files.setdefault(ctx.design["tasks"][name]["file"], []).append(name)
    return dict(operations={op: dict.fromkeys(SELECTION.split(), "") for op in operations},
                files=files, commands={key: [] for key in ACTIONS}, timeout=300, artifact="",
                rejected=dict(exit_code=1, diagnostic=""),
                baseline=dict(command="", revision=ctx.project["baseline"], result="", log=""))


def perimeter(ctx, plan, scope):
    expected = scope_template(ctx, plan)
    fields(scope, expected)
    fields(scope["operations"], expected["operations"])
    for row in scope["operations"].values():
        fields(row, SELECTION.split())
        text_fields(row, SELECTION)
    filename(scope["artifact"])
    fields(scope["rejected"], ("exit_code", "diagnostic"))
    require(count(scope["rejected"]["exit_code"], 1), "expected rejection exit")
    meaningful(scope["rejected"]["diagnostic"])
    fields(scope["commands"], ACTIONS)
    require(count(scope["timeout"], 1), "pilot deadline")
    for argv in scope["commands"].values():
        require(type(argv) is list and argv, "missing pilot command")
        for arg in argv:
            require("\x00" not in string(arg), "invalid argument")
    fields(scope["baseline"], expected["baseline"])
    text_fields(scope["baseline"], "command result")
    same(scope["baseline"]["revision"], ctx.project["baseline"], "original baseline")
    tasks = set()
    require(isinstance(scope["files"], dict) and scope["files"], "source inventory")
    for name, owners in scope["files"].items():
        filename(name)
        assigned = ids(owners, name)
        require(assigned and assigned <= ctx.design["tasks"].keys(), "unassigned pilot file")
        tasks.update(assigned)
    for t in tasks:
        name = ctx.design["tasks"][t]["file"]
        require(t in scope["files"].get(name, []), "missing implementation " + name)
    for name, owners in expected["files"].items():
        require(set(owners) <= set(scope["files"].get(name, [])), "missing planned file " + name)
    modules = {ctx.design["tasks"][t]["module"] for t in tasks}
    ops = set(scope["operations"])
    cases = {k: r["binding"] for k, r in ctx.test_model["cases"].items()
             if r["binding"]["operation"] in ops or (r["binding"]["kind"] == "task"
                                                     and tasks.intersection(r["binding"]["tasks"]))}
    require(all(r["id"] in cases for r in plan["cases"]), "untracked pilot case")
    require(all(any(b["operation"] == op and b["kind"] == "scenario" for b in cases.values())
                for op in ops), "missing behavior scenario")
    return dict(operations=sorted(ops), tasks=sorted(tasks), modules=sorted(modules), cases=cases,
                remaining=dict(operations=sorted(ctx.contract_model["operations"].keys() - ops),
                               tasks=sorted(ctx.design["tasks"].keys() - tasks),
                               modules=sorted(ctx.design["modules"].keys() - modules),
                               cases=sorted(ctx.test_model["cases"].keys() - cases.keys())))


def archive(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as bundle:
        for name, data in sorted(files.items()):
            filename(name)
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, data)
    return stream.getvalue()


def package(folder, scope):
    require(folder and folder.is_dir() and folder.absolute() == folder.resolve(), "use clean source directory")
    folder = folder.resolve()
    actual = set()
    for p in folder.rglob("*"):
        rel = p.relative_to(folder).as_posix()
        require(not p.is_symlink() and p.resolve() == p, "linked pilot input")
        if not p.is_dir():
            actual.add(rel)
    require(actual == set(scope["files"]), "unreviewed or missing source file")
    return archive({n: safe_path(folder, n).read_bytes() for n in scope["files"]})


def sources(data, names):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as bundle:
            require(sorted(bundle.namelist()) == sorted(names)
                    and len(set(n.casefold() for n in names)) == len(names), "source roster mismatch")
            require(all(i.compress_type == zipfile.ZIP_STORED and i.file_size <= len(data)
                        for i in bundle.infolist()), "require generated source ZIP")
            files = {n: bundle.read(n) for n in names}
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise ValueError("invalid pilot archive") from exc
    require(archive(files) == data, "noncanonical pilot source")
    return files


def plan_evidence(ctx, plan, proof, previous):
    scope = ctx.pilot_scope = outside(ctx, "pilot-scope")
    ctx.pilot = perimeter(ctx, plan, scope)
    methods = ctx.pilot_methods = instructions("G08", http=ctx.contract_http)
    data = proof.add(SOURCE).read_bytes()
    same(sha(data), plan["composition"]["source"], "deployed source")
    ctx.pilot_files = sources(data, scope["files"])
    proof.add(scope["baseline"]["log"])
    ctx.pilot_inputs = dict(seals={g: ctx.report[g]["seal"] for g in ("G03", "G04", "G05", "G06", "G07")},
                            upstream=ctx.test_model["inputs"], model=digest(ctx.test_model),
                            review=digest(ctx.test_review), scope=digest(scope), version=plan["version"],
                            source=sha(data), baseline=proof.files[scope["baseline"]["log"]])
    return dict(policy=previous, scope=scope, methods=methods, inputs=ctx.pilot_inputs)


def launcher(ctx):
    files = {name: sha(data) for name, data in ctx.pilot_files.items()}
    assets = {k.removeprefix("evidence/"): v for gate in ("G06", "G07")
              for k, v in testing.facts(ctx.root, gate)["files"].items()}
    config = dict(version=ctx.pilot_inputs["version"], source=ctx.pilot_inputs["source"], files=files,
                  artifact=ctx.pilot_scope["artifact"], artifact_sha256=ctx.plans["G08"]["composition"]["artifact"],
                  rejected=ctx.pilot_scope["rejected"], assets=assets, commands=ctx.pilot_scope["commands"], timeout=ctx.pilot_scope["timeout"],
                  cases=sorted(ctx.pilot["cases"]), operations=ctx.pilot["operations"])
    return {LAUNCH: testing.content(config),
            RUNNER: Path(__file__).with_name("pilot_runner.py").read_text(encoding="utf8").encode()}


def template(ctx):
    pilot = ctx.pilot
    def note(**kw):
        return dict(**kw, **dict.fromkeys(NOTES.split(), ""))
    methods = {}
    for name, spec in ctx.pilot_methods.items():
        for k, section in spec["sections"].items():
            methods[k] = dict(skill=name, heading=section["heading"], method_sha256=digest([spec["files"], section]),
                              anchor="", case="", task="", finding="")
    operations = {}
    for op in pilot["operations"]:
        target = ctx.contract_model["operations"][op]["target"]
        operations[op] = dict(detail=note(), fields={k: note() for k in target["fields"]},
                              scenarios={k: note() for k in target["scenarios"]})
    return dict(inputs=ctx.pilot_inputs, methods=methods, operations=operations,
                files={n: note(symbol="", sha256=sha(v)) for n, v in ctx.pilot_files.items()},
                modules={k: note(depends=sorted(ctx.design["modules"][k]["depends"]), reuse="", limits="")
                         for k in pilot["modules"]},
                tasks={k: note() for k in pilot["tasks"]},
                capabilities={k: dict(applicable=None, basis="", anchor="", case="", verification="")
                              for k in CAPABILITIES})


def validate(ctx, obj):
    expected = template(ctx)
    fields(obj, expected)
    same(obj["inputs"], expected["inputs"], "pilot provenance")
    cases = ctx.pilot["cases"]
    ownership = ctx.pilot_scope["files"]

    def locate(row, path=None):
        name, sep, line = string(row["anchor"]).rpartition("#L")
        require(sep and re.fullmatch("[1-9][0-9]*", line) and name in ownership
                and (path is None or name == path), "pilot code anchor")
        lines = ctx.pilot_files[name].decode("utf-8-sig").splitlines()
        require(int(line) <= len(lines) and lines[int(line)-1].strip(), "empty or missing code line")
        require(row["case"] in cases, "unknown pilot case")
        bind = cases[row["case"]]
        require(set(bind["tasks"]).intersection(ownership[name]), "unrelated task/anchor")
        return name, bind, lines[int(line)-1]

    def detail(row, ref, path=None):
        fields(row, ref)
        text_fields(row, "implementation acceptance")
        require(row["implementation"] != row["acceptance"], "implementation used as criterion")
        return locate(row, path)

    for part in ("methods", "operations", "files", "modules", "tasks", "capabilities"):
        fields(obj[part], expected[part])
    findings = set()
    for k, row in obj["methods"].items():
        ref = expected["methods"][k]
        fields(row, ref)
        for name in ("skill", "heading", "method_sha256"):
            same(row[name], ref[name], "pilot method " + name)
        name, b, _ = locate(row)
        require(row["task"] in b["tasks"] and row["task"] in ownership[name], "method task mismatch")
        meaningful(row["finding"])
        require(row["finding"].strip() not in findings, "duplicate method application")
        findings.add(row["finding"].strip())
    for path, row in obj["files"].items():
        _, _, line = detail(row, expected["files"][path], path)
        same(row["sha256"], sha(ctx.pilot_files[path]), "pilot file content")
        require(string(row["symbol"]) in line, "symbol not found at anchor")
    for key, row in obj["modules"].items():
        ref = expected["modules"][key]
        _, b, _ = detail(row, ref)
        require(key in b["modules"], "wrong pilot module")
        same(row["depends"], ref["depends"], "module dependency")
        text_fields(row, "reuse limits")
    for key, row in obj["tasks"].items():
        path = ctx.design["tasks"][key]["file"]
        _, b, _ = detail(row, expected["tasks"][key], path)
        require(key in b["tasks"], "wrong pilot task")
    for op, entry in obj["operations"].items():
        ref = expected["operations"][op]
        fields(entry, ref)
        _, b, _ = detail(entry["detail"], ref["detail"])
        same(b["operation"], op, "wrong operation")
        for part, attr in (("fields", "slot"), ("scenarios", "scenario")):
            fields(entry[part], ref[part])
            for key, row in entry[part].items():
                _, b, _ = detail(row, ref[part][key])
                require(b["operation"] == op and b[attr] == key, "wrong field or scenario test")
    for k, row in obj["capabilities"].items():
        fields(row, expected["capabilities"][k])
        require(type(row["applicable"]) is bool, "capability applicability")
        require(row["applicable"] or k not in ("configuration", "startup", "shutdown", "isolation"),
                "required pilot capability")
        text_fields(row, "basis verification")
        locate(row)
    return obj

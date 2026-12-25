"""G08 checks are read-only. Running a project requires the separate, explicit launcher."""
from gate_checks import Evidence, digest, fields, read, require, safe_path, string, timestamp
from gate_contracts import hash_value, outside, same
import pilot_model as m
import pilot_report as report
import suite_runner as suite
import testing

KIT = "evidence/pilot-kit.zip"


def kit(ctx, outputs):
    """The G16 startup role must carry every file needed on a clean machine."""
    rels = [*testing.FILES["G06"], *testing.FILES["G07"], m.LAUNCH, m.RUNNER, m.SOURCE,
            m.MODEL, m.HISTORY, m.RUN, m.CHECKS, *ctx.pilot_result["checks"]["actions"].values(),
            *ctx.pilot_result["checks"]["readbacks"].values()]
    files = {rel: safe_path(ctx.root, rel).read_bytes() for rel in rels}
    files.update(outputs)
    files["README.md"] = testing.content(
        "# 试点工程复验\n\n先阅读 [试点报告](evidence/pilot/pilot-report.md) 和入口配置。"
        "确认隔离环境、项目依赖及授权，审查源码、适配器与命令。使用 Python 3.10+。"
        "在本目录执行以下步骤，每次复验使用新目录、独立编号及新的输出路径。"
        "使用项目要求的工具链和同版解释器。测试结束后即使失败也要停止服务并核验恢复。\n\n"
        + "\n".join("    python -B evidence/run_pilot.py " + name + " --project clean" +
                    (" --run-id replay --output replay-" + name + ".json" if name != "unpack" else "")
                    for name in ("unpack", "build", "reject-config", "start", "check", "test", "stop", "rollback"))
        + "\n")
    return m.archive(files)


OUTPUTS = (KIT, m.SOURCE, m.MODEL, m.LAUNCH, m.RUNNER, m.HISTORY, m.CHECKS, m.RUN,
           *("evidence/pilot/" + f for f in report.FILES))


def facts(root):
    files = {rel: suite.sha(safe_path(root, rel).read_bytes()) if (root / rel).exists() else None
             for rel in OUTPUTS}
    return dict(files=files, fingerprint=digest(files))


def history_template(ctx):
    return {task: dict(case="", trials=[dict(stage=stage, at="", run_id="", source="", observed=None)
                                      for stage in ("red", "green", "refactor")])
            for task in ctx.pilot["tasks"]}


def check_history(ctx, history, record):
    fields(history, ctx.pilot["tasks"])
    attempts = set()
    for task, row in history.items():
        fields(row, ("case", "trials"))
        name = row["case"]
        require(name in ctx.pilot["cases"] and task in ctx.pilot["cases"][name]["tasks"],
                "unrelated development trial")
        oracle = ctx.test_model["cases"][name]["oracle"]
        trials = row["trials"]
        require(type(trials) is list and len(trials) == 3, "development trials")
        last = None
        for stage, item in zip(("red", "green", "refactor"), trials):
            fields(item, ("stage", "at", "run_id", "source", "observed"))
            same(item["stage"], stage, "development order")
            run = string(item["run_id"])
            require(run not in attempts | ctx.seen_runs | {record["run_id"]}, "duplicate development run")
            attempts.add(run)
            moment = timestamp(item["at"])
            require((last is None or last < moment) and moment <= timestamp(record["at"]), "development chronology")
            last = moment
            hash_value(item["source"])
            result = suite.compare(item["observed"], oracle)
            require(result != "shape" and (result == "accepted") == (stage != "red"),
                    "wrong development observation " + stage)
        require(trials[0]["source"] != trials[1]["source"], "red and green share a source revision")
        same(trials[-1]["source"], ctx.pilot_inputs["source"], "refactored source")


def checks_template(ctx):
    return dict(actions={k: "evidence/pilot-" + k + ".json" for k in m.ACTIONS},
                dependencies={k: ctx.design["modules"][k]["depends"] for k in ctx.pilot["modules"]},
                readbacks={k: "evidence/restore-" + k + ".json" for k in ("before", "changed", "restored")},
                rollback=dict(point="", trigger="", steps=[], before={}, changed={}, restored={}, pending=[]),
                findings=[], limitations="")


def check_actions(ctx, proof, checks, record, observer=None):
    ref = checks_template(ctx)
    fields(checks, ref)
    fields(checks["actions"], m.ACTIONS)
    same(checks["dependencies"], ref["dependencies"], "observed architecture")
    same(checks["findings"], [], "open quality issues")
    m.meaningful(checks["limitations"])
    for key, rel in checks["actions"].items():
        row = read(proof.add(rel))
        fields(row, "run_id version source action command exit_code stdout stderr artifact".split())
        for k in ("run_id", "version"):
            same(row[k], record[k], "pilot action " + k)
        same(row["source"], ctx.pilot_inputs["source"], "action source")
        same(row["action"], key, "pilot action")
        same(row["command"], ctx.pilot_scope["commands"][key], "pilot command")
        same(row["artifact"], ctx.plans["G08"]["composition"]["artifact"], "loaded pilot artifact")
        rc = row["exit_code"]
        require(type(rc) is int and (rc > 0 if key == "reject-config" else rc == 0), "pilot command failed " + key)
        require(all(isinstance(row[s], str) for s in ("stdout", "stderr")), "command output")
        if key == "reject-config":
            expected = ctx.pilot_scope["rejected"]
            require(rc == expected["exit_code"] and expected["diagnostic"] in row["stderr"] + row["stdout"],
                    "configuration rejection did not match")
    r = checks["rollback"]
    fields(r, ref["rollback"])
    m.text_fields(r, "point trigger")
    require(m.ids(r["steps"], "recovery steps"), "missing rollback steps")
    require(type(r["before"]) is dict and r["before"], "missing restore point")
    fields(r["changed"], r["before"])
    require(digest(r["changed"]) != digest(r["before"]), "unobserved rollback")
    same(r["restored"], r["before"], "rollback readback")
    same(r["pending"], [], "unclean rollback")
    fields(checks["readbacks"], ref["readbacks"])
    last = None
    observer = observer or outside(ctx, "witness-G08-final")["observer"]
    for phase in ("before", "changed", "restored"):
        row = read(proof.add(checks["readbacks"][phase]))
        fields(row, "phase observer at run_id version state".split())
        same(row["phase"], phase, "restore phase")
        same(row["observer"], observer, "independent recovery observer")
        for key in ("run_id", "version"):
            same(row[key], record[key], "restore " + key)
        at = timestamp(row["at"])
        require((last is None or last < at) and at <= timestamp(record["at"]), "rollback observation order")
        last = at
        same(row["state"], r[phase], "independent state")


def execution(ctx, proof, run, record):
    fields(run, "run_id version source action cases properties suite".split())
    for key in ("run_id", "version"):
        same(run[key], record[key], "pilot suite " + key)
    same(run["action"], "test", "pilot action")
    same(run["source"], ctx.pilot_inputs["source"], "pilot execution source")
    same(run["suite"], digest(read(proof.add(testing.SUITE))), "G06 executable suite")
    fields(run["cases"], ctx.pilot["cases"])
    for name, row in run["cases"].items():
        fields(row, ("observed", "cleanup", "reason"))
        expected = ctx.test_model["cases"][name]["oracle"]
        require(row["cleanup"] is True and row["reason"] == "accepted"
                and suite.compare(row["observed"], expected) == "accepted", "pilot assertion " + name)
    for row in record["runs"]:
        key = row["id"]
        item = run["cases"][key]["observed"]
        raw = read(proof.add(row["evidence"]))[key]
        same(item["result"], row["actual"], "native result " + key)
        for k in ("outcome", "emission"):
            if k in item:
                same(item[k], raw[k], "native " + k)
    fields(run["properties"], ctx.pilot["operations"])
    for op, trials in run["properties"].items():
        suite.validate_trials(ctx.test_scope["properties"][op], trials)


def verify_launcher(ctx, proof):
    for rel, data in m.launcher(ctx).items():
        require(proof.add(rel).read_bytes() == data, "pilot launcher drift " + rel)


def final_evidence(ctx, proof, record, runtime):
    verify_launcher(ctx, proof)
    ctx.pilot_model = m.validate(ctx, read(proof.add(m.MODEL)))
    history = read(proof.add(m.HISTORY))
    checks = read(proof.add(m.CHECKS))
    run = read(proof.add(m.RUN))
    check_history(ctx, history, record)
    check_actions(ctx, proof, checks, record)
    execution(ctx, proof, run, record)
    witness = outside(ctx, "pilot-witness")
    same(witness, dict(observer=runtime["pointer"]["observer"], run_id=record["run_id"],
                       version=record["version"], files={k: proof.files[k] for k in
                       [m.MODEL, m.HISTORY, m.RUN, m.CHECKS, *checks["actions"].values(), *checks["readbacks"].values()]}),
         "independent pilot witness")
    ctx.pilot_result = dict(history=history, checks=checks, execution=run, witness=witness,
                            runtime=read(proof.add(runtime["pointer"]["file"])))
    return dict(runtime, pilot=witness)


def render(ctx):
    files = {"evidence/pilot/" + k: testing.content(v) for k, v in report.outputs(ctx).items()}
    files[KIT] = kit(ctx, files)
    return files


def verify(ctx, proof):
    wanted = render(ctx)
    fields(wanted, [KIT, *("evidence/pilot/" + k for k in report.FILES)])
    for name, data in wanted.items():
        require(proof.add(name).read_bytes() == data, "pilot delivery differs " + name)
    ctx.pilot_report = wanted["evidence/pilot/pilot-report.md"].decode("utf8")
    ctx.pilot_acceptance = read(proof.add("evidence/pilot/pilot-acceptance.json"))


def artifacts(ctx, action, folder=None):
    ctx.run()
    require("G07" in ctx.delivered, "seal G07 collect first")
    plan = read(safe_path(ctx.root, "G08/plan.json"))
    if action == "scope":
        return {"pilot-scope.template.json": m.scope_template(ctx, plan)}
    if action == "package":
        scope = outside(ctx, "pilot-scope")
        m.perimeter(ctx, plan, scope)
        return {m.SOURCE: m.package(folder, scope)}
    state = ctx.report["G08"].get("sealed")
    require(state, "seal G08 plan first")
    if action == "prepare":
        return {**m.launcher(ctx), "pilot.template.json": m.template(ctx),
                "pilot-checks.template.json": checks_template(ctx), "pilot-history.template.json": history_template(ctx)}
    if action == "check":
        proof = Evidence(ctx.root)
        verify_launcher(ctx, proof)
        m.validate(ctx, read(proof.add(m.MODEL)))
        return {}
    require(state in ("final", "collect"), "seal G08 final first")
    return render(ctx)

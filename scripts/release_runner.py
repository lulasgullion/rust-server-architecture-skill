"""G14 isolated candidate verification. Only run with reviewed inputs and explicit authorization."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from quality_runner import canonical, check, checked, decode, keys, load, natural, now, num, pin, same, sha, stamp

DRIVER = "evidence/release-driver.py"
READER = "evidence/release-reader.py"
CONFIG = "evidence/release-config.json"
ACTIONS = """prepare_environment verify_environment verify_source build_candidate verify_artifact verify_dependencies
verify_configuration deploy_candidate verify_health verify_security verify_observability verify_resources verify_modules
verify_apis verify_fields verify_consumers run_final_regression revalidate_quality verify_coexistence prepare_snapshot
rehearse_cutover verify_traffic verify_database_cutover verify_message_handover verify_task_handover reconcile_inflight
inject_cutover_faults rehearse_rollback verify_restoration reconcile_data calculate_recovery_metrics
run_post_rollback_regression evaluate_readiness cleanup""".split()
REPLAYS = {"run_final_regression": "before", "run_post_rollback_regression": "after"}
GROUPS = dict(verify_modules="modules", verify_apis="operations", verify_fields="fields", verify_consumers="journeys")
READS = {"verify_restoration", "reconcile_data", "reconcile_inflight", "verify_traffic",
         "verify_database_cutover", "verify_message_handover", "verify_task_handover", "verify_observability"}
FAULTS = ("partial", "control_lost", "redelivery", "legacy_rejoin", "ack_lost")
CUT = (("baseline", "legacy", 0), ("split", "legacy", 50), ("fence", "none", 50), ("takeover", "candidate", 100))
BACK = (("stop", "none", 0), ("drain", "none", 0), ("restore", "none", 0), ("resume", "legacy", 0))


def build(root, cfg, run, out):
    runner = root / cfg["base"] / "run_batch.py"
    results = []
    for i in range(2):
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            dest, log = Path(tmp)/"src", Path(tmp)/"build.json"
            for action, extra in (("unpack", []), ("build", ["--run-id", pin([run, i]), "--output", log])):
                subprocess.run([sys.executable, "-I", "-B", runner, action, "--project", dest, *extra],
                               check=True, timeout=cfg["scope"]["timeout"])
            checked(dest, cfg["artifact"], cfg["manifest"]["artifact"])
            results.append(decode(log.read_bytes()))
    return results


def timeline(cfg, run, phase, events, start, end):
    steps = cfg["scope"][phase]
    check(type(events) is list and len(events) == len(steps), "incomplete "+phase)
    cursor = stamp(start)
    for event, step in zip(events, steps):
        keys(event, "id started ended command operator writer percent observations")
        same([event[k] for k in ("id", "command", "operator", "writer", "percent")],
             [pin([run, phase, step["id"]]), step["command"], step["operator"], step["writer"], step["percent"]],
             "wrong step "+step["id"])
        begin, finish = stamp(event["started"]), stamp(event["ended"])
        check(cursor <= begin < finish <= stamp(end) and (finish-begin).total_seconds() <= step["seconds"],
              "step time "+step["id"])
        cursor = finish
        same(event["observations"], step["expected"], "step criterion "+step["id"])


def probes(cfg, side):
    return {op: v[side] for op, v in cfg["targets"].items()}


def recovery(cfg, prior):
    state = prior["verify_restoration"]["data"]
    trigger = stamp(prior["inject_cutover_faults"]["triggered"])
    checkpoint = stamp(state["checkpoint"])
    restored = stamp(state["healthy"])
    book = prior["reconcile_inflight"]["data"]
    actual = prior["reconcile_data"]["data"]
    missing = sorted(set(book)-set(actual["committed"]))
    check(set(missing) <= set(cfg["scope"]["permitted_losses"]), "unapproved loss")
    proof = prior["reconcile_inflight"]
    same([state["checkpoint"], state["checkpoint_sha256"]], [proof["checkpoint"], proof["checkpoint_sha256"]],
         "recovery point changed")
    check(stamp(prior["prepare_snapshot"]["at"]) <= checkpoint <= trigger < restored,
          "invalid recovery point")
    for k, row in book.items():
        check(k not in missing or stamp(row["committed"]) > checkpoint,
              "lost operation before checkpoint")
    values = dict(recovery_seconds=(restored-trigger).total_seconds(),
                  rpo_seconds=(trigger-checkpoint).total_seconds(), lost_units=len(missing))
    for k, val in values.items():
        check(val <= cfg["limits"][k]["target"], "recovery budget "+k)
    return dict(measurements=values, lost=missing, checkpoint=state["checkpoint"],
                trigger=prior["inject_cutover_faults"]["triggered"], restored=state["healthy"])


def validate(cfg, run, name, value, prior, start, end):
    s = cfg["scope"]
    v = value
    if name in READS:
        extra = ["checkpoint", "checkpoint_sha256"] if name == "reconcile_inflight" else []
        keys(v, ["reader", "run_id", "data", *extra])
        check(type(v["reader"]) is str and v["reader"].strip() and v["run_id"] == run, "readback identity")
        v = v["data"]
    def within(t):
        check(stamp(start) <= stamp(t) <= stamp(end), "observation time "+name)
    if name == "build_candidate":
        check(type(v) is list and len(v) == 2, "require clean builds")
        for i, raw in enumerate(v):
            keys(raw, "run_id version source action command exit_code stdout stderr artifact")
            check(type(raw["stdout"]) is str and type(raw["stderr"]) is str, "native output")
            same(dict(raw, stdout="", stderr=""), dict(run_id=pin([run, i]), version=cfg["version"],
                 source=cfg["manifest"]["source"], action="build", command=cfg["build"], exit_code=0, stdout="",
                 stderr="", artifact=cfg["manifest"]["artifact"]), "build mismatch")
    elif name == "verify_observability":
        keys(v, s["instances"])
        for key, row in v.items():
            keys(row, "log alert resolved before after")
            same(row["log"], pin([run, key]), "uncorrelated log")
            within(row["alert"])
            within(row["resolved"])
            check(stamp(row["alert"]) < stamp(row["resolved"]) and natural(row["before"])
                  and natural(row["after"]) and row["after"] > row["before"], "unconfirmed alert")
    elif name == "verify_resources":
        keys(v, s["instances"])
        for row in v.values():
            keys(row, s["budget"])
            check(all(num(n) and n <= s["budget"][k] for k, n in row.items()), "resource budget")
    elif name == "prepare_snapshot":
        keys(v, "at rows")
        within(v["at"])
        same(v["rows"], cfg["snapshot"], "pre-switch data")
    elif name in ("rehearse_cutover", "rehearse_rollback"):
        timeline(cfg, run, name.split("_")[1], v, start, end)
    elif name == "verify_traffic":
        keys(v, [step["id"] for step in s["cutover"]])
        for step in s["cutover"]:
            rows = v[step["id"]]
            keys(rows, cfg["targets"])
            for op, counts in rows.items():
                keys(counts, "legacy candidate")
                total = sum(counts.values())
                check(all(natural(n) for n in counts.values()) and total > 0 and
                      counts["candidate"]*100 == total*step["percent"], "invalid traffic "+op)
    elif name == "reconcile_inflight":
        check(stamp(prior["prepare_snapshot"]["at"]) <= stamp(value["checkpoint"]) <= stamp(end),
              "checkpoint outside rehearsal")
        token = value["checkpoint_sha256"]
        check(type(token) is str and len(token) == 64 and all(c in "abcdef0123456789" for c in token),
              "invalid checkpoint digest")
        keys(v, s["inflight"])
        for key, job in s["inflight"].items():
            row = v[key]
            keys(row, "key accepted committed owner attempts commits effects operation")
            same([row["key"], row["operation"], row["owner"], row["commits"], row["effects"]],
                 [pin([run, key]), job["operation"], job["owner"], 1, job["effects"]], "inflight mismatch "+key)
            fence, takeover = prior["rehearse_cutover"][2:]
            accepted, committed = stamp(row["accepted"]), stamp(row["committed"])
            check(natural(row["attempts"], 1) and stamp(prior["prepare_snapshot"]["at"]) <= accepted
                  <= stamp(fence["started"]) and accepted <= committed <= stamp(end), "inflight chronology")
            check(committed < stamp(fence["started"]) if row["owner"] == "legacy"
                  else committed >= stamp(takeover["started"]), "commit outside ownership window")
    elif name == "inject_cutover_faults":
        keys(v, "faults triggered trigger")
        keys(v["faults"], FAULTS)
        within(v["triggered"])
        same(v["trigger"], s["trigger"], "rollback trigger")
        cursor = stamp(start)
        for k in FAULTS:
            row = v["faults"][k]
            keys(row, "at id observed writer commits pending")
            check(cursor <= stamp(row["at"]) <= stamp(v["triggered"]), "fault time")
            cursor = stamp(row["at"])
            same([row["id"], row["observed"], row["writer"], row["commits"], row["pending"]],
                 [pin([run, k]), s["faults"][k]["expected"], "candidate", 1, []], "unsafe fault "+k)
    elif name == "verify_restoration":
        keys(v, "checkpoint checkpoint_sha256 healthy writer responses alternatives tasks messages")
        within(v["healthy"])
        same([v["writer"], v["responses"], v["alternatives"]], ["legacy", probes(cfg, "legacy"),
              {k: x["expected"] for k, x in s["alternatives"].items()}], "restoration failed")
        for group in ("messages", "tasks"):
            same(v[group], {k: dict(owner="legacy", cursor=j["after"]) for k,j in s[group].items()},
                 "rollback ownership")
    elif name == "reconcile_data":
        keys(v, "committed rows unexpected")
        book = prior["reconcile_inflight"]["data"]
        check(type(v["committed"]) is dict and book.keys()-v["committed"].keys() <= set(s["permitted_losses"]),
              "unexpected loss")
        same(v, dict(committed={k: dict(key=r["key"], owner=r["owner"], effects=r["effects"], commits=1)
                                for k, r in book.items() if k in v["committed"]},
                     rows=s["restored"], unexpected=[]), "restored ledger")
    elif name in ("verify_message_handover", "verify_task_handover"):
        group = "messages" if name == "verify_message_handover" else "tasks"
        same(v, {k: dict(**j, owners=["legacy", "none", "candidate"], executions=1) for k,j in s[group].items()},
             "handover "+group)
    elif name == "verify_database_cutover":
        same(v, dict(before=cfg["snapshot"], after=s["migrated"], writer="candidate",
                     migrations=s["migrations"]), "database takeover")
    else:
        instances = s["instances"]
        expected = dict(prepare_environment=dict(isolated=True, version=cfg["version"], outbound=[]),
                        verify_environment=cfg["environment"], verify_dependencies=cfg["dependencies"],
                        verify_configuration={k: cfg["manifest"][k] for k in ("configuration", "flags", "instances")},
                        deploy_candidate={k: dict(target=t, artifact=cfg["manifest"]["artifact"], started=True)
                                          for k,t in instances.items()},
                        verify_health={k: dict(live=True, ready=True) for k in instances},
                        verify_security={k: dict(authorized=True, denied=True, changes=[]) for k in instances},
                        verify_coexistence={side: probes(cfg, side) for side in ("legacy", "candidate")},
                        cleanup=dict(remaining=[], writes=[], outbound=[], restored=cfg["snapshot"]))
        same(v, expected[name], "release "+name)


def derive(cfg, run, name, prior, logs):
    if name == "verify_source":
        return cfg["files"]
    if name == "verify_artifact":
        return cfg["manifest"]
    if name in GROUPS:
        return cfg["groups"][GROUPS[name]]
    if name in REPLAYS:
        keys(logs, cfg["regression"])
        phase = REPLAYS[name]
        for k, row in logs.items():
            check(row["run_id"] == run+"-"+phase and "error" not in row, "wrong regression run "+k)
        calls = logs["regression/run_journeys.json"]["results"]
        keys(calls, cfg["jobs"])
        for k, row in calls.items():
            same(row["response"], cfg["jobs"][k]["expected"], "unexpected terminal response "+k)
        return {k: pin(v) for k, v in logs.items()}
    if name == "revalidate_quality":
        return logs["recalculate_metrics.json"]["results"]
    if name == "calculate_recovery_metrics":
        return recovery(cfg, prior)
    check(name == "evaluate_readiness", "unknown action")
    return dict(actions={k: pin(v) for k, v in prior.items()}, release_authorized=False,
                measurements=prior["calculate_recovery_metrics"]["measurements"])


DERIVED = {*GROUPS, *REPLAYS, "verify_source", "verify_artifact", "revalidate_quality",
           "calculate_recovery_metrics", "evaluate_readiness"}


def invoke(root, project, work, cfg, run, name):
    adapter = READER if name in READS else DRIVER
    program = checked(root, adapter, cfg["assets"][adapter])
    s = cfg["scope"]
    request = dict(action=name, run_id=run, version=cfg["version"], project=str(project),
                   legacy=str(root / cfg["legacy"]), base=str(root / cfg["base"]), environment=cfg["environment"],
                   snapshot=cfg["snapshot"], targets={k: v["input"] for k,v in cfg["targets"].items()},
                   settings={k: s[k] for k in ("instances", "messages", "tasks", "migrations", "trigger", "stop")},
                   faults={k:v["action"] for k,v in s["faults"].items()},
                   alternatives={k:v["action"] for k,v in s["alternatives"].items()},
                   inflight={k:v["operation"] for k,v in s["inflight"].items()},
                   steps={phase: [{k:v for k,v in row.items() if k != "expected"} for row in s[phase]]
                          for phase in ("cutover", "rollback")})
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", program], cwd=work,
                            input=canonical(request).encode(), stdout=subprocess.PIPE, check=True, timeout=s["timeout"])
    return decode(result.stdout)["result"]


def main(action=None):
    root = Path(__file__).resolve().parents[2]
    plan = "__RELEASE_SHA256__"
    cfg = decode(checked(root, CONFIG, plan).read_bytes())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--authorize-isolated", action="store_true", required=True)
    args = parser.parse_args()
    project, out, run = args.project.absolute(), args.output.absolute(), args.run_id
    check(run.strip() and project.is_dir() and project.resolve() == project and out.resolve() == out and
          project != out and project not in out.parents and out not in project.parents, "separate local paths required")
    work = out / "work"
    if action in (None, ACTIONS[0]):
        out.mkdir(exist_ok=False, parents=True)
        work.mkdir()
    check(work.is_dir() and work.resolve() == work, "fresh release workspace required")
    common = dict(run_id=run, version=cfg["version"], plan=plan)
    prior = {}

    def logs(name):
        phase = REPLAYS.get(name, "before")
        return {p: load(out/phase, p) for p in cfg["regression"]} if name in (*REPLAYS, "revalidate_quality") else {}

    def verify(raw, name):
        check(raw["action"] == name and all(raw[k] == v for k,v in common.items()) and "error" not in raw,
              "earlier action mismatch")
        val = raw["results"]
        if name in DERIVED:
            same(val, derive(cfg, run, name, prior, logs(name)), "release replay "+name)
        else:
            validate(cfg, run, name, val, prior, raw["started"], raw["ended"])
        prior[name] = val

    if action and action != "cleanup":
        for name in ACTIONS[:ACTIONS.index(action)]:
            verify(load(out, name+".json"), name)

    def execute(name):
        raw = dict(common, action=name, started=now())
        with (out / (name + ".json")).open("xb") as output:
            try:
                if name != "cleanup":
                    for path, fingerprint in cfg["assets"].items():
                        checked(root, path, fingerprint)
                    for path, fingerprint in cfg["files"].items():
                        checked(project, path, fingerprint)
                if name in REPLAYS:
                    phase = REPLAYS[name]
                    subprocess.run([sys.executable, "-I", "-B", root / "scripts/quality/run_all.py",
                                    "--project", project, "--authorize-isolated", "--run-id", run+"-"+phase,
                                    "--output", out/phase], check=True)
                if name in DERIVED:
                    raw["results"] = derive(cfg, run, name, prior, logs(name))
                elif name == "build_candidate":
                    raw["results"] = build(root, cfg, run, out)
                else:
                    raw["results"] = invoke(root, project, work, cfg, run, name)
                raw["ended"] = now()
                verify(raw, name)
                if name == "cleanup":
                    check(not list(work.iterdir()), "release residue")
                    for path, fingerprint in cfg["files"].items():
                        checked(project, path, fingerprint)
                return True
            except Exception as exc:
                raw["error"] = type(exc).__name__
                print(name, type(exc).__name__, str(exc)[:160], file=sys.stderr)
                return False
            finally:
                raw.setdefault("ended", now())
                output.write(canonical(raw).encode())
    if action:
        return int(not execute(action))
    ok = False
    try:
        ok = all(execute(name) for name in ACTIONS[:-1])
    finally:
        clean = execute("cleanup")
    return int(not (ok and clean))


if __name__ == "__main__":
    sys.exit(main())

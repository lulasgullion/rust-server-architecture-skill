"""Portable G13 runtime. Run only with reviewed programs in an authorized isolated environment."""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

ACTIONS = """prepare_environment verify_environment verify_candidate prepare_test_data prepare_snapshot
verify_quality_targets run_baseline run_load_test compare_performance run_stress_test assess_capacity
run_endurance_test collect_resources analyze_resource_leaks run_security_acceptance verify_permissions
run_concurrency verify_idempotency verify_transactions inject_faults verify_recovery reconcile_data
recalculate_metrics run_regression run_module_performance run_api_performance run_field_boundaries
run_retest cleanup""".split()
DRIVER = "evidence/quality-driver.py"
READER = "evidence/quality-reader.py"
CONFIG = "evidence/quality-config.json"
SCENARIOS = dict(run_security_acceptance="security", run_concurrency="concurrency",
                 verify_idempotency="idempotency", verify_transactions="transaction", inject_faults="fault")
LIVE = {*SCENARIOS, "prepare_environment", "verify_environment", "prepare_snapshot", "run_baseline",
        "run_load_test", "verify_recovery", "reconcile_data", "cleanup"}
RESOURCES = ("cpu_pct", "memory_bytes", "connections", "handles", "queue", "tasks")
BANDS = ("cold", "warmup", "load", "peak", "endurance", "recovery")
UNITS = dict(p50_ms="ms", p95_ms="ms", p99_ms="ms", max_ms="ms", throughput="req/s", error_pct="%",
             timeout_pct="%", cpu_pct="%", memory_bytes="bytes", **dict.fromkeys(RESOURCES[2:], "count"))


def check(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pin(value):
    return sha(canonical(value).encode())


def same(a, b, message):
    check(canonical(a) == canonical(b), message)


def unique(pairs):
    check(len(pairs) == len(dict(pairs)), "duplicate observation key")
    return dict(pairs)


def decode(raw):
    obj = json.loads(raw, object_pairs_hook=unique)
    canonical(obj)
    check(type(obj) is dict, "missing observation")
    return obj


def file(base, name):
    path = base / name
    check(path.resolve() == path and base in path.parents and path.is_file(), "unsafe path " + name)
    return path


def load(base, name):
    return decode(file(base, name).read_bytes())


def checked(base, name, digest):
    path = file(base, name)
    check(sha(path.read_bytes()) == digest, "changed asset " + name)
    return path


def now():
    return datetime.now(timezone.utc).isoformat()


def natural(v, start=0):
    return type(v) is int and v >= start


def num(v):
    return type(v) in (int, float) and math.isfinite(v) and v >= 0


def keys(obj, names):
    check(type(obj) is dict and set(obj) == set(names.split() if type(names) is str else names),
          "missing or extra quality fields " + str(names)[:120])


def stamp(text):
    instant = datetime.fromisoformat(text)
    check(instant.tzinfo is not None, "quality timestamp requires timezone")
    return instant


def latency(values):
    values = sorted(values)
    check(values, "missing latency samples")
    return {label: values[math.ceil(len(values)*p/100)-1]/1000
            for label, p in (("p50_ms", 50), ("p95_ms", 95), ("p99_ms", 99), ("max_ms", 100))}


def distribution(rows, seconds):
    n = len(rows)
    ok = sum(r["status"] == "ok" for r in rows)
    timeout = sum(r["status"] == "timeout" for r in rows)
    return dict(latency([r["elapsed_us"] for r in rows]), samples=n, successes=ok, errors=n-ok,
                timeouts=timeout, error_pct=(n-ok)*100/n, timeout_pct=timeout*100/n, throughput=ok/seconds)


def enforce(values, bounds):
    for k, b in bounds.items():
        v = values[k]
        check(v <= b["target"] if b["op"] == "<=" else v >= b["target"], "quality breach " + k)


def schedule(cfg, band):
    traffic = cfg["scope"]["traffic"]
    balanced = [op for i in range(max(r["weight"] for r in traffic.values()))
                for op in sorted(traffic) if i < traffic[op]["weight"]] * band["repeats"]
    if band.get("name")=="peak":
        # Group hot keys without changing the frozen request counts.
        return sorted(balanced,key=lambda op:(-traffic[op]["weight"],op))
    if band.get("name")=="endurance":
        return sorted(balanced,key=lambda op:pin([op,traffic[op]["weight"]]))
    return balanced


def workload(cfg, band):
    counts = dict.fromkeys(cfg["targets"], 0)
    for op in schedule(cfg, band):
        pool = cfg["variants"][op]
        yield op, pool[counts[op] % len(pool)]
        counts[op] += 1


def measure(cfg, run, raw, side):
    keys(raw, "run_id side origin version environment snapshot windows complete stop")
    s = cfg["scope"]
    same([raw[k] for k in ("run_id", "side", "version", "environment", "snapshot", "complete", "stop")],
         [run, side, cfg["versions"][side], cfg["environment"], pin(cfg["snapshot"]), True, "completed"],
         "PARTIAL quality run or environment mismatch")
    origin = stamp(raw["origin"])
    windows = raw["windows"]
    check(type(windows) is list and len(windows) == len(s["bands"]), "missing quality window")
    elapsed, bands, detail, all_rows = 0, [], [], []
    for index, (b, window) in enumerate(zip(s["bands"], windows)):
        keys(window, "name samples resources")
        same(window["name"], b["name"], "load stage")
        stream = window["samples"]
        sequence = schedule(cfg, b)
        check(type(stream) is list and len(stream) == len(sequence), "missing load samples")
        busy, peak, slots = [], 0, set()
        slots_count = min(math.ceil(len(sequence)/b["parallel"]), b["seconds"]//s["interval"])
        for i, (r, (op, target)) in enumerate(zip(stream, workload(cfg, b))):
            keys(r, "id operation input_sha256 start_us elapsed_us status response")
            same([r["id"], r["operation"], r["input_sha256"]],
                 [pin([run, side, index, i]), op, pin(target["input"])], "sample binding")
            start, cost = r["start_us"], r["elapsed_us"]
            check(natural(start) and natural(cost, 1) and start+cost <= b["seconds"]*1000000,
                  "sample outside observation window")
            check(r["status"] in ("ok", "error", "timeout"), "unknown outcome")
            if r["status"] == "ok":
                same(r["response"], target[side], "incorrect load result")
            else:
                check(r["response"] is None, "ambiguous failed call")
            slots.add(start*slots_count//(b["seconds"]*1000000))
            busy.extend(((start, 1), (start+cost, -1)))
        check(len(slots) == slots_count, "load concentrated in part of window")
        concurrent = 0
        for _, delta in sorted(busy):
            concurrent += delta
            peak = max(peak, concurrent)
        check(peak == b["parallel"], "observed concurrency differs from plan")
        series = window["resources"]
        check(type(series) is list and len(series) == b["seconds"]//s["interval"]+1, "resource gap")
        for n, point in enumerate(series):
            keys(point, ("offset", *RESOURCES))
            check(natural(point["offset"]) and point["offset"] == n*s["interval"] and
                  num(point["cpu_pct"]) and all(natural(point[k]) for k in RESOURCES[1:]), "resource sample")
        stats = distribution(stream, b["seconds"])
        stats.update({k: max(p[k] for p in series) for k in RESOURCES})
        stats["quality_metric"] = stats[s["metric"]]
        if side == "candidate":
            enforce(stats, s["ceilings"])
            check(stats["throughput"] >= b["min_rps"], "throughput below target")
            for op in cfg["targets"]:
                part = distribution([r for r in stream if r["operation"] == op], b["seconds"])
                check(part["successes"] > 0, "unverified operation")
                enforce(part, s["per_api"][op])
        start = origin + timedelta(seconds=elapsed)
        elapsed += b["seconds"]
        end = origin + timedelta(seconds=elapsed)
        metrics = {k: stats[k] for k in cfg["limits"] if k not in ("samples", "duration_seconds")}
        if side == "candidate":
            enforce(metrics, {k: cfg["limits"][k] for k in metrics})
        detail.append(dict(start=start.isoformat(), end=end.isoformat(), samples=len(stream), metrics=metrics))
        bands.append(dict(stats, name=b["name"], parallel=peak))
        all_rows.extend(stream)
    worst = {k: (min if cfg["limits"][k]["op"] == ">=" else max)(row["metrics"][k] for row in detail)
             for k in detail[0]["metrics"]}
    measurements = dict(worst, duration_seconds=elapsed, samples=len(all_rows))
    if side == "candidate":
        enforce(measurements, cfg["limits"])
    return dict(measurements=measurements, bands=bands, overall=distribution(all_rows, elapsed),
                detail=dict(complete=True, stop="completed", target_source=s["target_source"],
                            units={k: v["unit"] for k, v in cfg["limits"].items()}, windows=detail))


def experiments(cfg, kind):
    return {k: v for k, v in cfg["scope"]["scenarios"].items() if v["kind"] == kind}


def validate(cfg, run, name, val, prior):
    s = cfg["scope"]
    if name in ("run_baseline", "run_load_test"):
        measure(cfg, run, val, "legacy" if name == "run_baseline" else "candidate")
    elif name in SCENARIOS:
        jobs = experiments(cfg, SCENARIOS[name])
        keys(val, jobs)
        for k, job in jobs.items():
            row = val[k]
            keys(row, "id input_sha256 results intervals overlap_us injected recovery_ms")
            same([row["id"], row["input_sha256"], row["results"], row["injected"]],
                 [pin([run, k]), pin(job["input"]), job["results"], job["fault"]], "scenario result " + k)
            intervals = row["intervals"]
            check(type(intervals) is list and len(intervals) == len(job["results"]), "attempt count")
            for pair in intervals:
                check(type(pair) is list and len(pair) == 2 and all(natural(t) for t in pair) and
                      pair[0] < pair[1] <= job["deadline_ms"]*1000, "operation duration")
            overlap = max(0, min(p[1] for p in intervals)-max(p[0] for p in intervals)) if len(intervals)>1 else 0
            same(row["overlap_us"], overlap, "overlap evidence")
            if job["kind"] == "concurrency":
                check(overlap > 0, "missing concurrent overlap")
            if job["kind"] == "idempotency":
                check(all(a[1] <= b[0] for a,b in zip(intervals, intervals[1:])), "expected sequential replay")
            check(natural(row["recovery_ms"]) and row["recovery_ms"] <= job["deadline_ms"], "recovery budget")
    elif name in ("verify_recovery", "reconcile_data"):
        keys(val, "reader run_id rows")
        check(val["run_id"] == run and type(val["reader"]) is str and val["reader"].strip(), "independent reader")
        if name == "verify_recovery":
            expected = {k: dict(id=pin([run, k]), restored=True, pending=[], residual=[])
                        for k in experiments(cfg, "fault")}
        else:
            expected = {k: dict(id=pin([run, k]), before=cfg["snapshot"], snapshot=v["snapshot"],
                                effects=v["effects"], commits=v["commits"], unexpected=[])
                        for k, v in s["scenarios"].items()}
        same(val["rows"], expected, "independent " + name)
    else:
        expected = dict(prepare_environment=dict(ready=True, isolated=True, version=cfg["version"]),
                        verify_environment=cfg["environment"], prepare_snapshot=cfg["snapshot"],
                        cleanup=dict(remaining=[], writes=[], outbound=[], restored=cfg["snapshot"]))
        same(val, expected[name], "quality " + name)


def derive(cfg, run, action, prior, logs):
    s = cfg["scope"]
    if action == "verify_candidate":
        return dict(files=cfg["files"], versions=cfg["versions"])
    if action == "prepare_test_data":
        return {k: v["input"] for k, v in cfg["targets"].items()}
    if action == "verify_quality_targets":
        return dict(limits=cfg["limits"], ceilings=s["ceilings"], traffic=s["bands"])
    if action == "verify_permissions":
        return {k: dict(prior["run_security_acceptance"][k], permission="denied")
                for k, v in experiments(cfg, "security").items()}
    if action == "run_regression":
        return {k: pin(v) for k, v in logs.items()}
    if action.startswith(("run_module", "run_api", "run_field")) or action == "run_retest":
        calls = logs["run_journeys.json"]["results"]
        terminal = logs["verify_terminal_states.json"]["results"]["rows"]
        keys(calls, cfg["steps"])
        keys(terminal, calls)
        if action == "run_retest":
            return {k: dict(id=r["correlation"], outcome=pin(terminal[k]), response=pin(r["response"]))
                    for k, r in calls.items()}
        group = {"run_module_performance":"modules", "run_api_performance":"operations",
                 "run_field_boundaries":"fields"}[action]
        result = {}
        for item, jobs in cfg["groups"][group].items():
            values = [calls[k]["elapsed_ms"]*1000 for k in jobs]
            check(all(natural(v) for v in values), "invalid functional timing")
            result[item] = dict(latency(values), jobs=jobs, terminal={k: pin(terminal[k]) for k in jobs})
        return result
    current = prior["run_load_test"]
    if action == "collect_resources":
        return [r["resources"] for r in current["windows"]]
    if action == "analyze_resource_leaks":
        series = prior["collect_resources"]
        delta = {k: series[-1][-1][k]-series[0][0][k] for k in s["retained"]}
        check(all(v <= s["retained"][k] for k, v in delta.items()), "resource leak")
        for k, limit in s["retained"].items():
            values = [r[k] for r in series[-2]]
            width = max(1, len(values)//3)
            growth = (sum(values[-width:])-sum(values[:width]))/width
            check(growth <= limit, "endurance resource growth "+k)
            recovery = [r[k] for r in series[-1]]
            check(max(recovery[-max(1, len(recovery)//2):])-series[0][0][k] <= limit,
                  "unstable resource recovery "+k)
        return delta
    now_stats = measure(cfg, run, current, "candidate")
    bands = now_stats["bands"]
    if action == "compare_performance":
        old = measure(cfg, run, prior["run_baseline"], "legacy")
        changes = []
        for a, b in zip(old["bands"], bands):
            delta = b["p99_ms"]-a["p99_ms"]
            check(delta <= s["max_p99_delta_ms"] and a["successes"] == a["samples"], "baseline comparison")
            changes.append(dict(name=a["name"], delta_ms=delta, throughput_delta=b["throughput"]-a["throughput"]))
        return dict(legacy=old, candidate=now_stats, changes=changes)
    if action == "run_stress_test":
        return [x for x in bands if x["name"] == "peak"]
    if action == "assess_capacity":
        return dict(max_rps=max(row["throughput"] for row in bands),
                    parallel=max(row["parallel"] for row in bands),
                    margin=[row["throughput"]-b["min_rps"] for row, b in zip(bands, s["bands"])])
    if action == "run_endurance_test":
        return [x for x in bands if x["name"] in ("endurance", "recovery")]
    check(action == "recalculate_metrics", "unknown quality action")
    return now_stats


def invoke(root, project, work, cfg, run, name):
    rel = READER if name in ("verify_recovery", "reconcile_data") else DRIVER
    adapter = checked(root, rel, cfg["assets"][rel])
    s = cfg["scope"]
    jobs = {k: dict(operation=v["operation"], kind=v["kind"], input=v["input"], fault=v["fault"])
            for k, v in experiments(cfg, SCENARIOS.get(name)).items()}
    req = dict(action=name, run_id=run, project=str(project), version=cfg["version"], versions=cfg["versions"],
               legacy=str(root / cfg["legacy"]), snapshot=cfg["snapshot"], environment=cfg["environment"],
               bands=s["bands"], interval=s["interval"], targets=derive(cfg, run, "prepare_test_data", {}, {}),
               schedule=[[dict(operation=op, input=t["input"]) for op,t in workload(cfg, b)] for b in s["bands"]],
               stop=s["stop"], limits=cfg["limits"], ceilings=s["ceilings"], jobs=jobs)
    proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", adapter], cwd=work,
                          input=canonical(req).encode(), stdout=subprocess.PIPE, check=True, timeout=s["timeout"])
    return decode(proc.stdout)


def main(action=None):
    root = Path(__file__).resolve().parents[2]
    plan = "__QUALITY_SHA256__"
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
    check(work.is_dir() and work.resolve() == work, "fresh quality workspace required")
    common = dict(run_id=run, version=cfg["version"], plan=plan)
    prior = {}
    if action and action != "cleanup":
        for name in ACTIONS[:ACTIONS.index(action)]:
            log = load(out, name + ".json")
            check(log["action"] == name and all(log[k] == v for k, v in common.items()) and "error" not in log,
                  "earlier action mismatch")
            prior[name] = log["results"]

    def execute(name):
        raw = dict(common, action=name, started=now())
        with (out / (name + ".json")).open("xb") as output:
            try:
                if name != "cleanup":
                    for path, fingerprint in cfg["assets"].items():
                        checked(root, path, fingerprint)
                if name not in ("cleanup", "run_regression"):
                    for path, fingerprint in cfg["files"].items():
                        checked(project, path, fingerprint)
                regression = {}
                if name in LIVE:
                    result = invoke(root, project, work, cfg, run, name)
                    raw["results"] = result
                    validate(cfg, run, name, result, prior)
                    if name == "cleanup":
                        check(not list(work.iterdir()), "quality residue")
                        for path, fingerprint in cfg["files"].items():
                            checked(project, path, fingerprint)
                else:
                    dest = out / "regression"
                    if name == "run_regression":
                        subprocess.run([sys.executable, "-I", "-B", root / "scripts/consumer/run_all.py",
                                        "--project", project, "--authorize-isolated", "--run-id", run,
                                        "--output", dest], check=True)
                    if ACTIONS.index(name) >= ACTIONS.index("run_regression"):
                        regression = {p: load(dest, p) for p in cfg["regression"]}
                    result = derive(cfg, run, name, prior, regression)
                prior[name] = raw["results"] = result
                return True
            except Exception as exc:
                raw["error"] = type(exc).__name__
                print(name, type(exc).__name__, str(exc)[:160], file=sys.stderr)
                return False
            finally:
                raw["ended"] = now()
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

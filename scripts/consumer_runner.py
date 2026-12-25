"""G12 standalone runner. Only execute reviewed adapters in an authorized disposable environment."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ACTIONS = """prepare_environment verify_environment discover_consumers analyze_consumer_sources verify_consumer_artifacts verify_consumer_config verify_contracts verify_permissions prepare_snapshot run_consumers run_journeys verify_requests verify_responses verify_async_tasks verify_messages verify_callbacks verify_retries verify_terminal_states reconcile_data verify_side_effects detect_workarounds inject_faults run_regression cleanup""".split()
DRIVER = "evidence/consumer-driver.py"
READER = "evidence/consumer-reader.py"
ARCHIVE = "evidence/consumer-history.json"
CONFIG = "evidence/consumer-plan.json"
LIVE = ("prepare_environment", "verify_environment", "prepare_snapshot", "run_consumers",
        "run_journeys", "verify_terminal_states", "inject_faults", "cleanup")
KINDS = ("message", "event", "callback", "ack", "retry", "timeout", "concurrency",
         "idempotence", "accepted", "submitted", "recovered", "completed", "rejected")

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


def asset(profile, kind):
    return "evidence/consumers/" + profile + "/" + dict(source="source.txt", artifact="artifact.bin",
                                                       config="config.json")[kind]


def correlation(run, key):
    return pin([run, key])


def inventory(cfg):
    return {k: {f: row[f] for f in ("consumer", "version", "role", "identity", "environment", "artifact", "config")}
            for k, row in cfg["profiles"].items()}


def sources(root, cfg):
    result = {}
    for name, p in cfg["profiles"].items():
        text = checked(root, asset(name, "source"), p["source"]).read_text("utf-8-sig").splitlines()
        used = {}
        for op, site in p["operations"].items():
            line = site["line"]
            check(type(line) is int and 1 <= line <= len(text) and site["marker"].strip()
                  and site["marker"] in text[line-1], "missing consumer call site " + op)
            used[op] = dict(line=line, sha256=pin(text[line-1]), marker=site["marker"])
        result[name] = dict(source=p["source"], operations=used)
    return result


def hashes(root, cfg, kind):
    values = {}
    for name, p in cfg["profiles"].items():
        raw = checked(root, asset(name, kind), p[kind]).read_bytes()
        check(raw and (kind != "config" or decode(raw)), "empty consumer asset")
        values[name] = sha(raw)
    return values


def actual_inputs(cfg, run):
    return {key: dict(job=key, case=j["case"], profile=j["profile"], operation=j["operation"],
                      input=j["input"], journey=j["journey"], ordinal=j["ordinal"],
                      correlation=correlation(run, key))
            for key, j in cfg["jobs"].items()}


def validate_rows(cfg, run, observed, independent):
    same(sorted(observed), sorted(cfg["jobs"]), "consumer step IDs")
    order = set()
    for chain, steps in cfg["flows"].items():
        last, previous, snapshot = -1, None, cfg["snapshot"]
        for index, key in enumerate(steps):
            row = observed[key]
            seq = row["sequence"]
            check(type(seq) is int and seq > last and seq not in order, "out-of-order consumer chain")
            order.add(seq)
            same([row["flow"], row["ordinal"], row["previous"]],
                 [correlation(run, chain), index, previous], "wrong journey predecessor")
            if independent:
                same(row["before"], snapshot, "discontinuous journey state")
                snapshot = row["snapshot"]
            last, previous = seq, row["correlation"]
    same(sorted(order), list(range(len(cfg["jobs"]))), "incomplete execution order")
    for key, j in cfg["jobs"].items():
        r, oracle = observed[key], cfg["oracles"][key]
        client = cfg["profiles"][j["profile"]]
        essential = dict(correlation=correlation(run, key), request=oracle["request"], response=j["expected"],
                         events=oracle["events"], identity=client["identity"], profile=j["profile"],
                         permission=oracle["permission"], sequence=r["sequence"], flow=r["flow"],
                         previous=r["previous"], ordinal=r["ordinal"])
        if independent:
            expected = dict(essential, before=r["before"], effects=oracle["effects"], snapshot=oracle["snapshot"],
                            state="completed", forbidden_effects=[])
        else:
            check(type(r["elapsed_ms"]) is int and 0 <= r["elapsed_ms"] <= oracle["window_ms"],
                  "observation outside window " + key)
            expected = dict(essential, elapsed_ms=r["elapsed_ms"], input_sha256=pin(j["input"]),
                            artifact=client["artifact"], config=client["config"], workarounds=[])
        same(r, expected, "terminal readback " + key if independent else "consumer observation " + key)


def link_readbacks(calls, reads):
    for k, row in calls.items():
        for field in ("sequence", "correlation", "permission", "identity", "flow", "ordinal", "previous"):
            same(row[field], reads[k][field], "independent consumer " + field)


def validate(cfg, run, name, val):
    if name == "run_journeys":
        validate_rows(cfg, run, val, False)
    elif name == "verify_terminal_states":
        check(set(val) == {"reader", "run_id", "rows"} and val["run_id"] == run and
              type(val["reader"]) is str and val["reader"].strip(), "independent consumer reader")
        validate_rows(cfg, run, val["rows"], True)
    else:
        expected = {
            "prepare_environment": dict(ready=True, isolated=True, version=cfg["version"]),
            "verify_environment": cfg["environment"],
            "prepare_snapshot": cfg["snapshot"],
            "run_consumers": dict(profiles=inventory(cfg), reachable=cfg["reachable"], proxies=[]),
            "inject_faults": {k: dict(fault=o["fault"], recovery=o["recovery"], correlation=correlation(run, k))
                              for k, o in cfg["oracles"].items() if o["fault"]},
            "cleanup": dict(remaining=[], writes=[], outbound=[], restored=cfg["snapshot"],
                            artifacts={k: p["artifact"] for k, p in cfg["profiles"].items()},
                            configurations={k: p["config"] for k, p in cfg["profiles"].items()}),
        }
        same(val, expected[name], "consumer " + name)


def history(cfg, raw, run):
    check(set(raw) == {"run_id", "inputs", "results"} and type(raw["run_id"]) is str and
          raw["run_id"].strip() and raw["run_id"] != run, "invalid archive run")
    same(raw["inputs"], cfg["archive_inputs"], "unbound consumer archive")
    same(sorted(raw["results"]), sorted(LIVE), "incomplete replay")
    return raw["run_id"]


def derive(root, cfg, action, prior, regression):
    jobs = cfg["jobs"]
    if action == "discover_consumers":
        return inventory(cfg)
    if action == "analyze_consumer_sources":
        return sources(root, cfg)
    if action in ("verify_consumer_artifacts", "verify_consumer_config"):
        return hashes(root, cfg, "artifact" if action.endswith("artifacts") else "config")
    if action == "verify_contracts":
        return {k: dict(operation=j["operation"], binding=j["input"]["binding"],
                        input_sha256=pin(j["input"]), expected=pin(j["expected"])) for k, j in jobs.items()}
    if action == "verify_permissions":
        return {k: dict(role=cfg["profiles"][j["profile"]]["role"],
                        identity=cfg["profiles"][j["profile"]]["identity"], permission=cfg["oracles"][k]["permission"])
                for k, j in jobs.items()}
    if action == "run_regression":
        return {k: pin(v) for k, v in regression.items()}
    rows = prior["run_journeys"]
    if action in ("verify_requests", "verify_responses"):
        attr = "request" if action == "verify_requests" else "response"
        return {k: r[attr] for k, r in rows.items()}
    categories = dict(verify_messages=("message", "event"), verify_callbacks=("callback", "ack"),
                      verify_retries=("retry", "timeout", "idempotence", "concurrency"))
    if action == "verify_async_tasks":
        return {k: r["events"] for k, r in rows.items() if cfg["oracles"][k]["async"]}
    if action in categories:
        return {k: [e for e in r["events"] if e["kind"] in categories[action]] for k, r in rows.items()
                if any(e["kind"] in categories[action] for e in r["events"])}
    if action == "detect_workarounds":
        return {k: dict(artifact=r["artifact"], config=r["config"], workarounds=r["workarounds"])
                for k, r in rows.items()}
    check(action in ("reconcile_data", "verify_side_effects"), "unknown consumer action")
    field = "snapshot" if action == "reconcile_data" else "effects"
    return {k: r[field] for k, r in prior["verify_terminal_states"]["rows"].items()}


def invoke(root, project, work, cfg, run, name):
    rel = READER if name == "verify_terminal_states" else DRIVER
    adapter = checked(root, rel, cfg["assets"][rel])
    jobs = actual_inputs(cfg, run) if name in ("run_journeys", "verify_terminal_states", "inject_faults") else {}
    if name == "inject_faults":
        jobs = {k: dict(v, fault=cfg["oracles"][k]["fault"]) for k, v in jobs.items()
                if cfg["oracles"][k]["fault"]}
    clients = {k: {kind: str(root / asset(k, kind)) for kind in ("source", "artifact", "config")}
               for k in cfg["profiles"]}
    request = dict(action=name, run_id=run, version=cfg["version"], project=str(project),
                   clients=clients, snapshot=cfg["snapshot"], jobs=jobs, flows=cfg["flows"])
    proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", adapter], cwd=work,
                          input=canonical(request).encode(), stdout=subprocess.PIPE, check=True, timeout=cfg["timeout"])
    return decode(proc.stdout)


def main(action=None):
    root = Path(__file__).resolve().parents[2]
    plan = "__CONSUMER_SHA256__"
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
    check(work.is_dir() and work.resolve() == work, "fresh consumer workspace required")
    common = dict(run_id=run, version=cfg["version"], plan=plan)
    prior = {}
    replay = cfg["mode"] == "equivalent-replay"
    if replay:
        archive = decode(checked(root, ARCHIVE, cfg["assets"][ARCHIVE]).read_bytes())
        observed = history(cfg, archive, run)
    else:
        observed = run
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
                    result = archive["results"][name] if replay else invoke(root, project, work, cfg, run, name)
                    raw["results"] = result
                    validate(cfg, observed, name, result)
                    if name == "verify_terminal_states":
                        link_readbacks(prior["run_journeys"], result["rows"])
                    if name == "cleanup":
                        check(not list(work.iterdir()), "consumer residue")
                        for kind in ("source", "artifact", "config"):
                            hashes(root, cfg, kind)
                else:
                    if name == "run_regression":
                        dest = out / "regression"
                        subprocess.run([sys.executable, "-I", "-B", root / "scripts/comparison/run_all.py",
                                        "--project", project, "--authorize-isolated", "--run-id", run,
                                        "--output", dest], check=True)
                        regression = {p: load(dest, p) for p in cfg["regression"]}
                    result = derive(root, cfg, name, prior, regression)
                prior[name] = raw["results"] = result
                return True
            except Exception as exc:
                raw["error"] = type(exc).__name__
                print(name, type(exc).__name__, file=sys.stderr)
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

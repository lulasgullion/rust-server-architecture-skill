"""Standalone G11 execution plus pure, deterministic replay of comparison observations."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys


ACTIONS = """prepare_environment verify_environment prepare_snapshot verify_baseline run_legacy run_candidate
replay_history run_paired_tests normalize_results compare_api compare_fields compare_validation compare_database
compare_middleware compare_external_services compare_states compare_side_effects compare_faults run_regression
restore_snapshot cleanup""".split()
KINDS = tuple(a[8:] for a in ACTIONS if a.startswith("compare_"))
CONTEXT = "evidence/comparison-context.py"
LEGACY = "evidence/comparison-legacy.py"
ARTIFACT = "evidence/comparison-legacy.bin"
HISTORY = "evidence/comparison-history.json"
CONFIG = "evidence/comparison-plan.json"
LIVE = ("prepare_environment", "verify_environment", "prepare_snapshot", "verify_baseline",
        "run_legacy", "restore_snapshot", "cleanup")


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


def pointer(parts):
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def stamp(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    check(dt.utcoffset() is not None, "unqualified time")
    return dt.astimezone(timezone.utc)


def equivalent(old, new, rule):
    kind = rule["kind"]
    if kind == "unordered":
        return (type(old) is type(new) is list and
                sorted(map(canonical, old)) == sorted(map(canonical, new)))
    if kind == "identity":
        return type(old) is type(new) is str and rule["mapping"].get(old) == new
    if kind in ("numeric", "seconds"):
        limit = rule["limit"]
        check(type(limit) in (float, int) and math.isfinite(limit) and limit >= 0, "invalid limit")
        if kind == "seconds":
            if type(old) is not str or type(new) is not str:
                return False
            delta = abs(stamp(old) - stamp(new))
            gap = Decimal(delta.days * 86400 + delta.seconds) + Decimal(delta.microseconds) / 1000000
        else:
            if type(old) is not type(new) or type(old) not in (int, float):
                return False
            gap = abs(Decimal(str(old)) - Decimal(str(new)))
        return gap <= Decimal(str(limit))
    raise ValueError("unknown normalization")


def differences(key, old, new, rules, approvals):
    """Preserve missing vs null, array positions, distinct numeric types and multiplicity."""
    missing = object()
    used, rows = set(), {}
    def entry(value):
        return dict(present=False) if value is missing else dict(present=True, value=value)
    def walk(a, b, path):
        ptr = pointer(path)
        rule = rules.get(ptr)
        if rule:
            used.add(ptr)
        if a is not missing and b is not missing and canonical(a) == canonical(b):
            if rule:
                check(equivalent(a, b, rule), "invalid normalization rule " + ptr)
                return
            if type(a) not in (dict, list):
                return
        if rule and a is not missing and b is not missing and equivalent(a, b, rule):
            status = "normalized"
        elif not rule and type(a) is type(b) is dict:
            for k in sorted(a.keys() | b.keys()):
                walk(a.get(k, missing), b.get(k, missing), [*path, k])
            return
        elif not rule and type(a) is type(b) is list:
            for i in range(max(len(a), len(b))):
                walk(a[i] if i < len(a) else missing, b[i] if i < len(b) else missing, [*path, i])
            return
        else:
            status = "unapproved"
        change = dict(job=key, path=ptr, legacy=entry(a), candidate=entry(b))
        approval = approvals.get(ptr)
        if approval and canonical([change["legacy"], change["candidate"]]) == canonical(
                [approval["legacy"], approval["candidate"]]):
            status = "approved"
        row_id = "D-" + pin(change)[:24]
        rows[row_id] = dict(change, status=status, rule=rule, approval=approval)
    walk(old, new, [])
    check(used == set(rules), "unobserved normalization path " + key)
    return rows


def compare(jobs, old, new, rules, approvals):
    check(set(jobs) == set(old) == set(new), "unpaired comparison keys")
    rows = {}
    for key in sorted(jobs):
        rows.update(differences(key, old[key], new[key], rules.get(key, {}), approvals.get(key, {})))
    return rows


def fresh_values(cfg, campaign):
    values = {}
    for k, job in cfg["jobs"].items():
        results = campaign[job["action"]]["results"]
        if job["source"] == "case":
            value = results["cases"][job["id"]]["observed"]
        elif job["source"] == "property":
            value = results["properties"][job["id"]]
        else:
            value = results[job["id"]]
        values[k] = value
    return values


def selection(cfg, live):
    return {k: job for k, job in cfg["jobs"].items() if (job["level"] == "paired") == live}


def environment(cfg, action):
    return {
        "prepare_environment": dict(isolated=True, ready=True),
        "verify_environment": cfg["context"],
        "prepare_snapshot": cfg["snapshot"],
        "verify_baseline": dict(baseline=cfg["baseline"], version=cfg["legacy_version"],
                                artifact=cfg["legacy_artifact"]),
        "restore_snapshot": cfg["snapshot"],
        "cleanup": dict(remaining=[], unexpected_writes=[], outbound=[]),
    }[action]


def legacy_rows(cfg, run_id, raw, live):
    jobs = selection(cfg, live)
    if not jobs:
        same(raw, {}, "extra legacy responses")
        return {}
    check(set(raw) == {"reader", "run_id", "baseline", "version", "context", "rows"}, "legacy receipt")
    for k, expected in dict(version=cfg["legacy_version"], baseline=cfg["baseline"], context=cfg["context"]).items():
        same(raw[k], expected, "legacy " + k)
    check(type(raw["reader"]) is str and raw["reader"].strip(), "missing legacy reader")
    check(type(raw["run_id"]) is str and raw["run_id"].strip() and
          (raw["run_id"] == run_id) == live, "legacy run identity")
    check(set(raw["rows"]) == set(jobs), "unpaired legacy observations")
    result = {}
    for key, job in jobs.items():
        row = raw["rows"][key]
        same(row, dict(level=job["level"], input_sha256=pin(job["input"]), value=row["value"]),
             "wrong level or input " + key)
        result[key] = row["value"]
    return result


def derive(cfg, run_id, action, prior, campaign):
    if action == "run_candidate":
        return dict(actions={k: pin(v) for k, v in campaign.items()},
                    context=cfg["context"], version=cfg["version"], run_id=run_id)
    old = {**legacy_rows(cfg, run_id, prior["run_legacy"], True),
           **legacy_rows(cfg, run_id, prior["replay_history"], False)}
    new = fresh_values(cfg, campaign)
    if action == "run_paired_tests":
        return {k: dict(level=j["level"], input_sha256=pin(j["input"]), legacy=pin(old[k]),
                        candidate=pin(new[k])) for k, j in cfg["jobs"].items()}
    if action == "normalize_results":
        return compare(cfg["jobs"], old, new, cfg["rules"], cfg["approvals"])
    diff = prior["normalize_results"]
    if action == "run_regression":
        tests = campaign["run_regression"]["results"]
        required = {(k, p) for k, changes in cfg["approvals"].items() for p in changes}
        found = {(r["job"], r["path"]) for r in diff.values() if r["status"] == "approved"}
        check(required == found, "unused approval")
        return dict(cases={k: v["reason"] for k, v in tests["cases"].items()},
                    properties={k: pin(v) for k, v in tests["properties"].items()},
                    unapproved=sorted(k for k, v in diff.items() if v["status"] == "unapproved"),
                    actions=sorted(campaign))
    kind = action.removeprefix("compare_")
    selected = {k for k, j in cfg["jobs"].items() if kind in j["groups"]}
    return dict(checked=sorted(selected), differences=sorted(k for k, v in diff.items() if v["job"] in selected))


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


def invoke(cfg, root, work, run_id, action):
    if not selection(cfg, True):
        return {}
    adapter = checked(root, LEGACY, cfg["legacy_adapter"])
    source = checked(root, ARTIFACT, cfg["legacy_artifact"])
    payload = dict(action=action, run_id=run_id, artifact=str(source), baseline=cfg["baseline"],
                   version=cfg["legacy_version"], context=cfg["context"], snapshot=cfg["snapshot"],
                   jobs=selection(cfg, True) if action == "run_legacy" else {})
    proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(adapter)], cwd=work,
                          input=canonical(payload).encode(), stdout=subprocess.PIPE,
                          timeout=cfg["timeout"], check=True)
    return decode(proc.stdout)


def observe_context(root, project, cfg, run_id):
    reader = checked(root, CONTEXT, cfg["context_reader"])
    req = dict(action="read_context", version=cfg["version"], run_id=run_id)
    proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", reader], cwd=project,
                          input=canonical(req).encode(), stdout=subprocess.PIPE, check=True, timeout=cfg["timeout"])
    observed = decode(proc.stdout)
    same(observed, dict(version=cfg["version"], run_id=run_id, context=cfg["context"]),
         "candidate context or observation window")
    return observed


def main(action=None):
    root = Path(__file__).resolve().parents[2]
    plan = "__COMPARISON_SHA256__"
    cfg = decode(checked(root, CONFIG, plan).read_bytes())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--authorize-isolated", action="store_true", required=True)
    args = parser.parse_args()
    project, out = args.project.absolute(), args.output.absolute()
    run_id = args.run_id
    work = out / "legacy"
    check(run_id.strip() and project.resolve() == project and out.resolve() == out and
          project != out and project not in out.parents and out not in project.parents, "use separate local directories")
    if action in (None, ACTIONS[0]):
        out.mkdir(exist_ok=False, parents=True)
        work.mkdir()
    check(work.is_dir() and work.resolve() == work, "need fresh comparison workspace")
    common = dict(run_id=run_id, version=cfg["version"], plan=plan)
    failures, prior, campaign = [], {}, {}
    if action and action not in ACTIONS[-2:]:
        for name in ACTIONS[:ACTIONS.index(action)]:
            log = load(out, name + ".json")
            check(log["action"] == name and all(log[k] == v for k, v in common.items())
                  and "error" not in log, "invalid earlier action")
            prior[name] = log["results"]
    def execute(name):
        raw = dict(common, action=name, started=now())
        with (out / (name + ".json")).open("xb") as stream:
            try:
                if name in LIVE:
                    val = invoke(cfg, root, work, run_id, name)
                    raw["results"] = val
                    if name == "run_legacy":
                        legacy_rows(cfg, run_id, val, True)
                    elif selection(cfg, True):
                        same(val, environment(cfg, name), "legacy environment " + name)
                    if name == "cleanup":
                        check(not list(work.iterdir()), "legacy residue")
                elif name == "replay_history":
                    val = decode(checked(root, HISTORY, cfg["history"]).read_bytes()) if cfg["history"] else {}
                    legacy_rows(cfg, run_id, val, False)
                else:
                    if name == "run_candidate":
                        for rel, fingerprint in cfg["assets"].items():
                            checked(root, rel, fingerprint)
                        observed = observe_context(root, project, cfg, run_id)
                        env = dict(os.environ, COMPARISON_CONTEXT=canonical(observed["context"]))
                        subprocess.run([sys.executable, "-I", "-B", root / "scripts/integration/run_all.py",
                                        "--project", project, "--authorize-isolated", "--run-id", run_id,
                                        "--output", out / "candidate"], env=env, check=True)
                        same(observed, observe_context(root, project, cfg, run_id), "changed context")
                    if not campaign:
                        campaign.update({a: load(out / "candidate", a + ".json") for a in cfg["campaign"]})
                    val = derive(cfg, run_id, name, prior, campaign)
                    if name == "run_candidate":
                        val.update(observed)
                prior[name] = raw["results"] = val
                if name == "run_regression":
                    check(not val["unapproved"] and set(val["cases"].values()) == {"accepted"},
                          "unapproved difference or regression")
            except Exception as exc:
                failures.append(name)
                raw["error"] = type(exc).__name__
                print(name, type(exc).__name__, file=sys.stderr)
            finally:
                raw["ended"] = now()
                stream.write(canonical(raw).encode())
    if action:
        execute(action)
    else:
        try:
            for name in ACTIONS[:-2]:
                execute(name)
                if failures:
                    break
        finally:
            for name in ACTIONS[-2:]:
                try:
                    execute(name)
                except Exception as exc:
                    failures.append(name)
                    print(name, type(exc).__name__, file=sys.stderr)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())

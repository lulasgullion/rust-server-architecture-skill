"""Portable G06 suite. Only explicit CLI invocations launch the pinned native adapter."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def load(data):
    value = json.loads(data, object_pairs_hook=unique)
    canonical(value)
    return value


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def result_matches(actual, rule, desired):
    if rule == "eq":
        return canonical(actual) == canonical(desired)
    if rule == "set":
        return (type(actual) is list and all(type(x) is str for x in actual) and
                len(set(actual)) == len(actual) and set(actual) == set(desired))
    return type(actual) in (int, float) and (
        (rule == "<=" and actual <= desired) or (rule == ">=" and actual >= desired))


def compare(actual, expected):
    values = expected["values"]
    if type(actual) is not dict or actual.keys() != values.keys():
        return "shape"
    for key in sorted(values):
        rule = expected["operator"] if key == "result" else "eq"
        if not result_matches(actual[key], rule, values[key]):
            return key
    return "accepted"


def controls(oracles):
    """Exercise the same comparator used on adapter responses. No service writes."""
    observations = {}
    for name, expected in sorted(oracles.items()):
        good = expected["values"]
        check(compare(good, expected) == "accepted", "valid probe rejected " + name)
        faults = {}
        for key, value in sorted(good.items()):
            other = None if value is not None else False
            if key == "effects":
                other = ["unexpected"] if value != ["unexpected"] else []
            mutated = dict(good, **{key: other})
            reason = compare(mutated, expected)
            check(reason == key, "surviving mutation " + name + "/" + key)
            faults[key] = dict(changed=other, reason=reason, sha256=fingerprint(mutated))
        check(compare({}, expected) == "shape", "missing observation accepted")
        observations[name] = dict(original=fingerprint(good), missing="shape", faults=faults)
    return observations


def samples(plan):
    """Draw from a bounded domain, keeping endpoints and earlier regressions."""
    seed, count = plan["seed"], plan["count"]
    lo, hi = plan["min"], plan["max"]
    check(type(seed) is int and type(count) is int and 2 <= count <= 1000, "invalid property budget")
    check(type(lo) is int and type(hi) is int and -10**12 <= lo < hi <= 10**12, "bad bounds")
    kind = plan["domain"]
    check(kind in ("integer", "text", "list"), "unknown generator")
    check(kind == "integer" or 0 <= lo < hi <= 4096, "invalid length bounds")
    rng = random.Random(seed)
    edges = plan["regressions"]
    check(type(edges) is list, "pinned examples must be a list")
    for v in edges:
        check((type(v) is int and kind == "integer" and lo <= v <= hi) or
              (type(v) is str and kind == "text" and lo <= len(v) <= hi) or
              (type(v) is list and kind == "list" and lo <= len(v) <= hi and
               all(type(n) is int for n in v)), "invalid regression")
    values = list(edges)
    for n in [lo, hi] + [rng.randint(lo, hi) for _ in range(count)]:
        if kind == "integer":
            values.append(n)
        elif kind == "text":
            values.append("".join(rng.choice("abZ09 _-汉Ω") for _ in range(n)))
        else:
            values.append([rng.randint(-100, 100) for _ in range(n)])
    return values


def property_ok(plan, value, observation):
    if type(observation) is not dict:
        return False
    kind = plan["kind"]
    if kind == "roundtrip":
        return (set(observation) == {"encoded", "decoded"} and observation["encoded"] is not None
                and canonical(observation["decoded"]) == canonical(value))
    if kind == "idempotence":
        return (set(observation) == {"once", "twice"} and observation["once"] is not None and
                canonical(observation["once"]) == canonical(observation["twice"]))
    if kind == "oracle":
        return (set(observation) == {"reference", "candidate"} and observation["reference"] is not None and
                canonical(observation["reference"]) == canonical(observation["candidate"]))
    return (kind == "invariant" and set(observation) == {"observed"} and
            canonical(observation["observed"]) == canonical(plan["invariant"]))


def validate_trials(plan, rows):
    values = samples(plan)
    check(type(rows) is list and len(rows) == len(values), "missing property trials")
    for i, (value, row) in enumerate(zip(values, rows)):
        check(set(row) == {"trial", "input", "observed"} and type(row["trial"]) is int and row["trial"] == i
              and canonical(value) == canonical(row["input"]), "property input drift")
        check(property_ok(plan, value, row["observed"]), "failed property trial " + str(i))
    if plan["kind"] == "roundtrip":
        encoded = {}
        for row in rows:
            wire = canonical(row["observed"]["encoded"])
            check(encoded.setdefault(wire, canonical(row["input"])) == canonical(row["input"]),
                  "roundtrip collision")


def smaller(value, plan):
    if type(value) is int:
        for n in (0, int(value / 2), value - (1 if value > 0 else -1)):
            if plan["min"] <= n <= plan["max"] and abs(n) < abs(value):
                yield n
    else:
        for n in (plan["min"], len(value) // 2, len(value) - 1):
            if plan["min"] <= n < len(value):
                yield value[:n]


def shrink(value, plan, fails):
    for _ in range(64):
        candidate = next((x for x in smaller(value, plan) if fails(x)), None)
        if candidate is None:
            break
        value = candidate
    return value


def verify_evidence(report, run_id, version, suite, oracles):
    check(type(report) is dict and set(report) == {"run_id", "version", "suite", "controls", "properties"},
          "incomplete verification")
    check(report["run_id"] == run_id and report["version"] == version and
          report["suite"] == fingerprint(suite), "wrong test suite, run or version")
    check(canonical(report["controls"]) == canonical(controls(oracles)), "mutation replay differs")
    check(type(report["properties"]) is dict and suite["properties"].keys() == report["properties"].keys(),
          "property coverage")
    for op, plan in suite["properties"].items():
        validate_trials(plan, report["properties"][op])


def invoke(adapter, expected_hash, payload, timeout):
    check(not adapter.is_symlink() and sha(adapter.read_bytes()) == expected_hash, "native adapter drift")
    run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(adapter)], input=canonical(payload).encode(),
                         capture_output=True, timeout=timeout, check=True)
    return load(run.stdout)


def test_properties(plans, call):
    results = {}
    for op, plan in sorted(plans.items()):
        def observe(x):
            return call(dict(action="property", operation=op, kind=plan["kind"], input=x,
                             subject=plan["subject"]), plan["deadline"])
        records = []
        for i, value in enumerate(samples(plan)):
            result = observe(value)
            if not property_ok(plan, value, result):
                minimal = shrink(value, plan, lambda x: not property_ok(plan, x, observe(x)))
                raise ValueError(canonical(dict(operation=op, seed=plan["seed"], trial=i,
                                                counterexample=value, reduced=minimal)))
            records.append(dict(trial=i, input=value, observed=result))
        validate_trials(plan, records)
        results[op] = records
    return results


def execute(cases, data, oracles, call, selected=None):
    names = sorted(cases if selected is None else selected)
    check(names and set(names) <= cases.keys() and len(names) == len(set(names)), "unknown or duplicate case")
    rows = {}
    for name in names:
        row = cases[name]
        job = dict(action="case", id=name, input=data[name],
                   case={k: v for k, v in row.items() if k != "acceptance"})
        answer = call(job, row["deadline"])
        check(type(answer) is dict and set(answer) == {"observed", "cleanup"} and answer["cleanup"] is True,
              "missing cleanup receipt " + name)
        reason = compare(answer["observed"], oracles[name])
        rows[name] = dict(reason=reason, observed=answer["observed"], cleanup=True)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("self-test", "verify", "execute"))
    parser.add_argument("--case", action="append")
    parser.add_argument("--run-id")
    parser.add_argument("--version")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    home = Path(__file__).resolve().parent
    base = home.parent
    suite = load((home / "suite.json").read_bytes())
    for rel, expected in suite["files"].items():
        check(sha((base / rel).read_bytes()) == expected, "changed test asset " + rel)
    assets = [load((base / ("test-" + s + ".json")).read_bytes()) for s in ("cases", "data", "oracles")]
    cases, data, oracles = assets
    check(cases and cases.keys() == data.keys() == oracles.keys(), "missing case data")
    if args.action != "execute":
        check(not args.case, "partial verification not permitted")
    if args.output:
        check(not args.output.exists(), "output already exists")
    def call(payload, timeout):
        return invoke(home / "native_adapter.py", suite["adapter"], payload, timeout)
    if args.action == "self-test":
        result = dict(comparator=controls(oracles))
    elif args.action == "verify":
        check(args.run_id and args.version, "supply the G07 final run ID and version")
        result = dict(run_id=args.run_id, version=args.version, suite=fingerprint(suite),
                      controls=controls(oracles), properties=test_properties(suite["properties"], call))
        verify_evidence(result, args.run_id, args.version, suite, oracles)
    else:
        result = dict(suite=fingerprint(suite), cases=execute(cases, data, oracles, call, args.case))
    if args.output:
        with args.output.open("x", encoding="utf8", newline="\n") as output:
            output.write(canonical(result) + "\n")
    else:
        sys.stdout.buffer.write((canonical(result) + "\n").encode())
    return int(any(r["reason"] != "accepted" for r in result.get("cases", {}).values()))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)

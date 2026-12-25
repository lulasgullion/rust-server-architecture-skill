"""Execute reviewed G10 adapters only inside an authorized, isolated test environment."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate observation")
    return dict(pairs)


def dump(value):
    return json.dumps(value, allow_nan=False, ensure_ascii=False, sort_keys=True).encode()


def checked(root, name, pin):
    path = root / name
    if root not in path.parents or path.resolve() != path or sha(path.read_bytes()) != pin:
        raise ValueError("unverified file " + name)
    return path


def now():
    return datetime.now(timezone.utc).isoformat()


def run(root, project, cfg, action, run_id):
    inputs = cfg["inputs"]
    if action in ("rollback", "restore_snapshot", "cleanup"):
        # Teardown must still run after candidate or test-asset drift.
        return invoke(root, project, cfg, action, run_id)
    for name, pin in cfg["assets"].items():
        checked(root, name, pin)
    base = root / cfg["runner"]
    batch = json.loads((base / "batch-launch.json").read_bytes())
    for name, pin in batch["assets"].items():
        checked(root / "evidence", name, pin)
    for name, pin in batch["files"].items():
        checked(project, name, pin)
    checked(project, batch["artifact"], batch["artifact_sha256"])
    if (batch["version"], batch["source"]) != (inputs["version"], inputs["source"]):
        raise ValueError("different G09 candidate")
    if action == "run_regression":
        spec = importlib.util.spec_from_file_location("batch", base / "run_batch.py")
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        return runner.execute(root / "evidence", batch)
    return invoke(root, project, cfg, action, run_id)


def invoke(root, project, cfg, action, run_id):
    inputs = cfg["inputs"]
    probes = {k: {n: v for n, v in row.items() if n not in ("expected", "criterion")}
              for k, row in cfg["cases"].items() if row["action"] == action}
    if not probes:
        return {}
    adapter = checked(root, "evidence/integration-adapter.py", cfg["adapter"])
    snapshot = checked(root, "evidence/integration-snapshot.json", cfg["snapshot"])
    payload = dict(action=action, probes=probes, run_id=run_id, version=inputs["version"],
                   environment=inputs["environment"], snapshot=json.loads(snapshot.read_bytes()))
    proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(adapter)],
                          input=dump(payload), stdout=subprocess.PIPE, check=True, cwd=project,
                          timeout=cfg["timeout"])
    return json.loads(proc.stdout, object_pairs_hook=unique)


def main(action=None):
    root = Path(__file__).resolve().parents[2]
    pin = "__PLAN_SHA256__"
    cfg = json.loads(checked(root, "evidence/integration-plan.json", pin).read_bytes())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--authorize-isolated", action="store_true", required=True)
    args = parser.parse_args()
    project = args.project.absolute()
    dest = args.output.absolute()
    if not args.run_id.strip() or project != project.resolve() or dest != dest.resolve():
        parser.error("need run identity and local, unlinked paths")
    dest.mkdir(exist_ok=bool(action), parents=True)
    version = cfg["inputs"]["version"]
    os.environ.update(PILOT_PROJECT=str(project), PILOT_RUN_ID=args.run_id, PILOT_VERSION=version)
    failures = []
    def execute(name):
        raw = dict(action=name, plan=pin, run_id=args.run_id, version=version, started=now())
        with (dest / (name + ".json")).open("xb") as out:
            try:
                values = run(root, project, cfg, name, args.run_id)
                raw.update(results=values)
                if name == "run_regression":
                    if not values["cases"] or any(row["reason"] != "accepted" or row["cleanup"] is not True
                                                  for row in values["cases"].values()):
                        raise ValueError("failed cumulative regression")
                else:
                    expected = {k: r["expected"] for k, r in cfg["cases"].items() if r["action"] == name}
                    if dump(values) != dump(expected):
                        raise ValueError("unexpected observations")
            except Exception as exc:
                failures.append(name)
                raw["error"] = type(exc).__name__
                print(name, type(exc).__name__, file=sys.stderr)
            finally:
                raw["ended"] = now()
                out.write(dump(raw))
    if action:
        execute(action)
    else:
        try:
            for name in cfg["actions"][:-3]:
                execute(name)
                if failures:
                    break
        finally:
            for name in cfg["actions"][-3:]:
                try:
                    execute(name)
                except Exception as exc:
                    failures.append(name)
                    print(name, type(exc).__name__, file=sys.stderr)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())

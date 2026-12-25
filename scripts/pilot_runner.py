"""Explicit, offline pilot launcher. Never imported by the audit command to run a project."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PureWindowsPath
import subprocess
import sys
import zipfile


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked(root, name, expected):
    path = root / name
    check(not path.is_symlink() and path.resolve() == path and root in path.parents
          and sha(path.read_bytes()) == expected, "file mismatch " + name)
    return path


def unpack(zip_path, target, sources):
    target.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(zip_path) as archive:
        check(sorted(archive.namelist()) == sorted(sources), "unexpected source entry")
        for name in sorted(sources):
            dest = target / name
            check(target in dest.resolve().parents and dest.resolve() == dest and "\\" not in name
                  and ":" not in name and not PureWindowsPath(name).is_reserved(), "unsafe source name")
            data = archive.read(name)
            check(sha(data) == sources[name], "corrupt source")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as file:
                file.write(data)


def execute(base, cfg):
    for name, expected in cfg["assets"].items():
        checked(base, name, expected)
    path = base / "tests/run_tests.py"
    spec = importlib.util.spec_from_file_location("frozen_suite", path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    def load(name):
        return runner.load((base / name).read_bytes())
    suite = load("tests/suite.json")
    adapter = base / "tests/native_adapter.py"
    def call(payload, timeout):
        return runner.invoke(adapter, suite["adapter"], payload, timeout)
    rows = runner.execute(load("test-cases.json"), load("test-data.json"), load("test-oracles.json"),
                          call, cfg["cases"])
    properties = runner.test_properties({op: suite["properties"][op] for op in cfg["operations"]}, call)
    return dict(cases=rows, properties=properties, suite=runner.fingerprint(suite))


def main():
    base = Path(__file__).resolve().parent
    cfg = json.loads((base / "pilot-launch.json").read_bytes())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["unpack", "test", *cfg["commands"]])
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--run-id")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    folder = args.project.absolute()
    check(folder == folder.resolve(), "linked workspace")
    source = checked(base, "pilot-source.zip", cfg["source"])
    if args.action == "unpack":
        unpack(source, folder, cfg["files"])
        return 0
    check(args.run_id and args.output and not args.output.exists(), "supply run ID and fresh output file")
    for name, expected in cfg["files"].items():
        checked(folder, name, expected)
    if args.action == "build":
        entries = set()
        for p in folder.rglob("*"):
            check(not p.is_symlink() and p.resolve() == p, "linked pilot input")
            if not p.is_dir():
                entries.add(p.relative_to(folder).as_posix())
        check(entries == set(cfg["files"]), "unexpected build inputs")
    else:
        checked(folder, cfg["artifact"], cfg["artifact_sha256"])
    os.environ.update(PILOT_PROJECT=str(folder), PILOT_RUN_ID=args.run_id, PILOT_VERSION=cfg["version"])
    report = dict(run_id=args.run_id, version=cfg["version"], source=cfg["source"], action=args.action)
    if args.action == "test":
        report.update(execute(base, cfg))
        ok = all(row["reason"] == "accepted" for row in report["cases"].values())
    else:
        command = cfg["commands"][args.action]
        argv = [sys.executable if word == "{python}" else word for word in command]
        run = subprocess.run(argv, cwd=folder, capture_output=True, timeout=cfg["timeout"], check=False)
        report.update(command=command, exit_code=run.returncode,
                      stdout=run.stdout.decode("utf8", "replace"), stderr=run.stderr.decode("utf8", "replace"))
        if args.action == "reject-config":
            ok = (run.returncode == cfg["rejected"]["exit_code"] and
                  cfg["rejected"]["diagnostic"] in report["stderr"] + report["stdout"])
        else:
            ok = run.returncode == 0
        if args.action == "build" and ok:
            checked(folder, cfg["artifact"], cfg["artifact_sha256"])
            for name, expected in cfg["files"].items():
                checked(folder, name, expected)
        report["artifact"] = cfg["artifact_sha256"]
    with args.output.open("x", encoding="utf8", newline="\n") as out:
        json.dump(report, out, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2)
        out.write("\n")
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)

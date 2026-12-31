"""Collect and replay native Rust observations in independent workspaces."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid

from gate_checks import digest, fields, read, require, safe_path
from requirements import sha, write


CI = ("preflight","requirements","workspace","dependencies","architecture","configuration","verify")


def commands(app):
    return {
        "rustc": ["rustc", "-Vv"],
        "cargo": ["cargo", "--version"],
        "rustfmt": ["rustfmt", "--version"],
        "clippy": ["cargo", "clippy", "--version"],
        "metadata": ["cargo", "metadata", "--format-version", "1", "--all-features", "--locked"],
        "build": ["cargo", "build", "-p", app, "--locked", "--message-format=json"],
        **{k:["python3","scripts/"+k+".py"] for k in CI},
    }


def snapshot(root):
    result = {}
    for path in sorted(root.rglob("*")):
        require(path.resolve() == path, "E05 linked path "+str(path))
        if not path.is_dir():
            result[path.relative_to(root).as_posix()] = sha(path.read_bytes())
    return result


def materialize(folder, files):
    for path, body in files.items():
        target = folder/path
        target.parent.mkdir(parents=True, exist_ok=True)
        write(target, body)
        if path.startswith("scripts/"):
            target.chmod(0o755)


def flags(root, host):
    args = ["--remap-path-prefix="+str(root)+"=/engineering"]
    if "windows-msvc" in host:
        args += ["-Clink-arg=/Brepro"]
    elif "apple-darwin" in host:
        args += ["-Clink-arg=-Wl,-no_uuid"]
    return args


def collect(folder, app, sources):
    folder.mkdir()
    expected = {k:sha(v) for k,v in sources.items()}
    for index in ("a","b"):
        with tempfile.TemporaryDirectory(prefix="e02-") as scratch:
            root = Path(scratch).resolve()
            src = root/"source"
            target = root/"target"
            from new_project import sources as regenerate
            prefix = "docs/01-requirements/"
            inputs = {k[len(prefix):]:v for k,v in sources.items() if k.startswith(prefix)}
            generated,_ = regenerate(app,inputs)
            require(generated==sources, "E21 regeneration drift")
            materialize(src, generated)
            require(snapshot(src) == expected and not target.exists(), "E21 dirty build input")
            env = dict(os.environ, CARGO_TARGET_DIR=str(target), CARGO_PROFILE_DEV_DEBUG="0",
                       CARGO_INCREMENTAL="0", CARGO_TERM_COLOR="never")
            for key in ("RUSTFLAGS","CARGO_ENCODED_RUSTFLAGS","RUSTC_WRAPPER","RUSTC_WORKSPACE_WRAPPER"):
                env.pop(key, None)
            tools = {}
            run = dict(id=uuid.uuid4().hex, root=str(root), source=digest(expected), commands={})
            for name, cmd in commands(app).items():
                if index == "b" and name not in ("rustc","cargo","build"):
                    continue
                if name == "workspace":
                    # Supply the exact workspace contract consumed by the generated CI job.
                    path = src/"docs/02-engineering/workspace-manifest.json"
                    path.parent.mkdir()
                    members = {app:"apps/"+app, "xtask":"xtask"}
                    for package in ("server-web","server-infra","server-runtime","server-validation"):
                        members[package] = "crates/"+package
                    write(path, dict(members=members))
                actual = [sys.executable,"-I","-B",cmd[1]] if name in CI else cmd
                proc = subprocess.run(actual, cwd=src, env=env, capture_output=True, timeout=1800)
                if name == "workspace":
                    path.unlink()
                    path.parent.rmdir()
                for stream in ("stdout","stderr"):
                    write(folder/f"{index}-{name}.{stream}", getattr(proc,stream))
                run["commands"][name] = dict(argv=cmd, exit=proc.returncode,
                                             stdout=sha(proc.stdout), stderr=sha(proc.stderr))
                gate = {"architecture":"E10","verify":"E20","metadata":"E09","build":"E21"}.get(name,"E20" if name in CI else "E03")
                require(proc.returncode == 0, f"{gate} {name} failed\n"+
                        (proc.stdout+proc.stderr).decode("utf8","replace")[-1200:])
                if gate=="E03":
                    tools[name] = proc.stdout.decode().strip()
                    if name=="cargo" or name=="clippy":
                        validate_tools(tools)
                if name == "rustc":
                    run["flags"] = flags(root, proc.stdout.decode())
                    env["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(run["flags"])
                if name == "build":
                    exe = executable(proc.stdout, app, root)
                    binary = exe.read_bytes()
                    require(binary, "E21 empty executable")
                    run["binary"] = sha(binary)
                    write(folder/(index+".bin"),binary)
            require(snapshot(src) == expected, "E21 generated tree changed during build")
            write(folder/(index+".json"), run)


def executable(raw, app, root):
    items = [json.loads(line) for line in raw.splitlines()]
    bins = [row for row in items if row.get("executable") and row["target"]["name"] == app]
    require(len(bins)==1 and not bins[0]["fresh"] and items[-1].get("success"), "E21 missing fresh executable")
    path = Path(bins[0]["executable"])
    require(path.parent == root/"target"/"debug" and path.name in (app,app+".exe"), "E21 invalid output path")
    return path


TESTS = {
    "E14":"bind_configuration_is_typed_and_fails_closed",
    "E16":"default_router_serves_health_without_test_routes",
    "E17":"probe_validates_normalized_input_and_limits_raw_bytes",
    "E18":"protocol_covers_normal_and_early_responses",
    "diagnostics":"custom_validator_messages_cannot_leak_secrets",
    "nested":"nested_validation_preserves_indexed_field_paths",
}


def validate_tools(tools):
    for k,v in tools.items():
        require(re.match(r"^"+k+r" \d+\.\d+\.\d+",v), "E03 bad version "+k)
    require(all(tuple(map(int,tools[k].split()[1].split(".")[:2])) >= (1,85)
                for k in ("rustc","cargo")), "E03 Rust and Cargo 1.85+ required")


def replay(folder, app, sources):
    expected = digest({k:sha(v) for k,v in sources.items()})
    logs, runs, names = {}, {}, set()
    for index in ("a","b"):
        names.update((index+".json",index+".bin"))
        run = runs[index] = read(safe_path(folder,index+".json"))
        fields(run,"id root source commands flags binary".split())
        root = Path(run["root"])
        binary = safe_path(folder,index+".bin").read_bytes()
        require(binary and sha(binary)==run["binary"],"E21 binary changed")
        require(root.is_absolute() and re.fullmatch("[a-f0-9]{32}",run["id"]) and
                re.fullmatch("[a-f0-9]{64}",run["binary"]) and run["source"] == expected, "E21 invalid build binding")
        command_set = commands(app)
        if index == "b":
            command_set = {k:command_set[k] for k in ("rustc","cargo","build")}
        fields(run["commands"], command_set)
        for name, cmd in command_set.items():
            key = index+"-"+name
            streams = {}
            for stream in ("stdout","stderr"):
                path = key+"."+stream
                names.add(path)
                streams[stream] = safe_path(folder,path).read_bytes()
            require(run["commands"][name] == dict(argv=cmd,exit=0,stdout=sha(streams["stdout"]),
                                                  stderr=sha(streams["stderr"])), "E21 changed log "+key)
            logs[key] = streams["stdout"].decode("utf8","replace")
        executable(logs[index+"-build"],app,root)
        require(run["flags"] == flags(root,logs[index+"-rustc"]), "E21 changed flags")
    require(set(snapshot(folder)) == names, "E21 unexpected build evidence")
    a,b = runs.values()
    require(a["id"]!=b["id"] and Path(a["root"])!=Path(b["root"]) and a["binary"]==b["binary"] and
            all(logs["a-"+k]==logs["b-"+k] for k in ("rustc","cargo")), "E21 build mismatch")
    tools = {k:logs["a-"+k].strip() for k in ("rustc","cargo","rustfmt","clippy")}
    validate_tools(tools)
    require("PASS: architecture" in logs["a-architecture"], "E10 architecture did not pass")
    require("verified " in logs["a-requirements"] and "xtask" in logs["a-workspace"] and
            "rustc " in logs["a-preflight"] and app in logs["a-dependencies"] and
            TESTS["E14"]+" ... ok" in logs["a-configuration"], "E20 generated CI job did not execute")
    tests = logs["a-verify"]
    require("PASS: verify" in tests and "test result: FAILED" not in tests, "E20 verification failed")
    for gate, name in TESTS.items():
        require(re.search(r"^test (?:\w+::)*"+name+r" \.\.\. ok\r?$",tests,re.M), gate+" missing "+name)
    return dict(tools=tools, minimum="Rust / Cargo 1.85", runs=runs, tests=TESTS,
                environment=dict(CARGO_PROFILE_DEV_DEBUG=0,CARGO_INCREMENTAL=0)), json.loads(logs["a-metadata"])

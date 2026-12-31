"""Build and compare an exact source export. Operate on the approved project only."""
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib
import zipfile

import engineering_build as native
from gate_checks import digest, require, safe_path
from requirements import sha


def export(root):
    files = {}
    def visit(folder):
        for path in folder.iterdir():
            rel = path.relative_to(root).as_posix()
            if rel in (".git","target"):
                continue
            require(path.resolve()==path and not path.is_symlink(),"I01 linked source "+rel)
            if path.is_dir():
                visit(path)
                continue
            name = path.name.lower()
            require(not name.endswith((".key",".pem",".pfx",".p12",".pyc",".local",".exe",".dll",".bin")) and
                    name not in ("credentials","credentials.toml","id_rsa","id_ed25519") and
                    (not name.startswith(".env") or name.endswith(".example")), "I01 remove local material "+rel)
            body = safe_path(root,rel).read_bytes()
            require(not re.search(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----",body),"I01 private key in source")
            files[rel] = body
    visit(root)
    return dict(sorted(files.items()))


def hashes(files):
    return {k:sha(v) for k,v in files.items()}


def archive(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data,"w") as z:
        for k,body in sorted(files.items()):
            require("\\" not in k and ":" not in k,"H03 non-portable archive path")
            info = zipfile.ZipInfo(k)
            info.create_system = 3
            info.external_attr = (0o100755 if k.startswith("scripts/") else 0o100644)<<16
            z.writestr(info,body,compress_type=zipfile.ZIP_DEFLATED)
    return data.getvalue()


def commands(app):
    return {**{k:native.commands(app)[k] for k in ("rustc","build")},
            "architecture":["cargo","xtask","architecture"],"verify":["cargo","xtask","verify"]}


def unpack(raw):
    # Accept only the exact normalized archive produced by this checker.
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files = {}
            seen = set()
            for info in z.infolist():
                key = info.filename
                require(key.casefold() not in seen and not re.search(r"[\\:]",key) and
                        all(v not in ("",".","..",".git","target") and v==v.rstrip(". ") for v in key.split("/")),
                        "H03 unsafe archive entry")
                seen.add(key.casefold())
                files[key] = z.read(info)
    except zipfile.BadZipFile as exc:
        raise ValueError("H03 broken archive") from exc
    require(files and archive(files)==raw,"H03 noncanonical archive")
    return files


def build(files,app):
    with tempfile.TemporaryDirectory(prefix="delivery-") as tmp:
        base = Path(tmp).resolve()
        src = base/"source"
        native.materialize(src,files)
        require(native.snapshot(src)==hashes(files),"I01 dirty source")
        env = dict(os.environ,CARGO_TARGET_DIR=str(base/"target"),CARGO_PROFILE_DEV_DEBUG="0",
                   CARGO_INCREMENTAL="0",CARGO_TERM_COLOR="never")
        for key in ("RUSTFLAGS","CARGO_ENCODED_RUSTFLAGS","RUSTC_WRAPPER","RUSTC_WORKSPACE_WRAPPER"):
            env.pop(key,None)
        logs = {}
        for key,argv in commands(app).items():
            p = subprocess.run(argv,capture_output=True,timeout=1800,env=env,cwd=src)
            require(p.returncode==0,"I02 "+key+" failed "+(p.stdout+p.stderr).decode("utf8","replace")[-1200:])
            logs[key] = dict(command=argv,exit=p.returncode,stdout=p.stdout.decode("utf8","replace"),
                             stderr=p.stderr.decode("utf8","replace"))
            if key=="rustc":
                env["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(native.flags(base,logs[key]["stdout"]))
            if key=="build":
                binary = native.executable(p.stdout,app,base).read_bytes()
        require(native.snapshot(src)==hashes(files),"I01 source drift while building")
        return dict(logs=logs,root=str(base),source=digest(hashes(files)),binary=sha(binary)),binary


def verify(row,binary,files,app):
    require(row["source"]==digest(hashes(files)) and binary and row["binary"]==sha(binary),"I02 build binding")
    logs = row["logs"]
    for k,cmd in commands(app).items():
        require(logs[k]["command"]==cmd and logs[k]["exit"]==0,"I02 failed "+k)
    native.executable(logs["build"]["stdout"],app,Path(row["root"]))
    raw = logs["verify"]["stdout"]
    require("PASS: architecture" in logs["architecture"]["stdout"] and "PASS: verify" in raw and
            "test result: FAILED" not in raw and not re.search(r"\b[1-9]\d* ignored;",raw),
            "I03 architecture, quality or skipped tests")
    tests = re.findall(r"^test (\S+) \.\.\. ok\r?$",raw,re.M)
    require(all(any(t.split("::")[-1]==s for t in tests) for s in native.TESTS.values()),"I04 lost baseline test")
    return tests


def allowed(path):
    return (path.startswith(("apps/","crates/","docs/","acceptance/","migrations/","tests/")) or
            path in ("Cargo.lock","Cargo.toml","architecture.toml")) and not path.startswith(
            ("docs/01-requirements/","docs/02-engineering/"))


def rust_code(body):
    """Mask Rust literals and nested comments, retaining source coordinates."""
    out = list(body)
    start,level,i = 0,0,0
    while i<len(body):
        if body.startswith("/*",i):
            if not level:
                start = i
            level += 1
            i += 2
        elif level:
            if body.startswith("*/",i):
                level -= 1
                i += 2
                if not level:
                    out[start:i] = ["\n" if c=="\n" else " " for c in body[start:i]]
            else:
                i += 1
        else:
            literal = RUST_LITERAL.match(body,i)
            if literal:
                out[i:literal.end()] = ["\n" if c=="\n" else " " for c in literal[0]]
                i = literal.end()
            else:
                i += 1
    return "".join(out)


RUST_LITERAL = re.compile(r'//[^\n]*|b?r(\#*)".*?"\1|b?"(?:\\.|[^"\\])*"|\x27(?:\\.|[^\\\x27])\x27',re.S)


def implementation(data,plan,original,files,tests):
    current, baseline = hashes(files),hashes(original)
    changes = {k:dict(before=baseline.get(k),after=current.get(k)) for k in sorted(set(current)|set(baseline))
               if baseline.get(k)!=current.get(k)}
    require(changes and all(allowed(k) for k in changes),"I05 unexpected engineering changes")
    def roles(tree):
        rules = tomllib.loads(tree["architecture.toml"].decode())["crates"]
        return {(rule["name"],rule["path"],rule["role"]) for rule in rules}
    require(roles(original)<=roles(files),"I05 changed baseline crate or role")
    app = data["project-profile"]["name"]
    linked = {}
    for key,item in plan["interfaces"].items():
        feature = data["functional-requirements"][key]
        prefix = f"apps/{app}/src/modules/"+item["module"]+"/"
        anchors = item["anchors"]
        require(prefix+"mod.rs" in files and prefix+"http.rs" in anchors and
                "apps/"+app+"/src/bootstrap.rs" in anchors,"I06 missing entry "+key)
        positions = {}
        for path,token in anchors.items():
            require(path in files and path in changes and token.strip(),"I06 missing changed source "+path)
            body = files[path].decode()
            lines = (rust_code(body) if path.endswith(".rs") else body).splitlines()
            matches = [n for n,line in enumerate(lines,1) if token in line and not line.strip().startswith("//")]
            require(matches,"I06 missing anchor "+path)
            positions[path] = matches
        if tests is not None:
            bodies = [rust_code(files[path].decode()) for path in changes if path.endswith(".rs") and path in files]
            for test in item["tests"]:
                name = test.split("::")[-1]
                require(test in tests and name not in native.TESTS.values() and
                        any(re.search(r"\bfn\s+"+re.escape(name)+r"\s*\(",body) for body in bodies),
                        "I07 missing implementation test "+test)
        linked[key] = dict(module=feature["module"],directory=item["module"],batch=feature["batch"],files=positions,tests=item["tests"],
                           acceptance=feature["acceptance"],recovery=feature["recovery"])
    authorized = set(plan["shared_files"]) | {k for f in plan["interfaces"].values() for k in f["anchors"]}
    require(set(changes)==authorized,"I08 unaccounted file changes "+str(sorted(set(changes)^authorized)))
    return dict(changes=changes,implementation=linked,tests=tests)

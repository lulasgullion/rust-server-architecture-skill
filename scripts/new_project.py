"""Create an independent Rust workspace from the skill's bundled template."""

import argparse
from pathlib import Path, PureWindowsPath
import re
import shutil
import tempfile
import sys

if __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import requirements



TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "workspace"


def stage_template(staged: Path) -> list[Path]:
    """Copy only bundled sources, even when the template is a local working tree."""
    manifest = TEMPLATE.with_name("workspace-files.txt")
    files = []
    for entry in manifest.read_text(encoding="utf-8").splitlines():
        rel = Path(entry)
        if not rel.parts or rel.anchor or ".." in rel.parts or rel in files:
            raise ValueError(f"Invalid template entry: {entry!r}")
        src = TEMPLATE / rel
        if src.resolve(strict=True) != src or not src.is_file():
            raise ValueError(f"Expected a regular template file: {entry}")
        dst = staged / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        files.append(rel)
    return files


def check_name(name: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", name):
        raise ValueError("Use a lowercase Cargo package name such as example-api.")
    lock = (TEMPLATE / "Cargo.lock").read_text(encoding="utf-8")
    packages = set(re.findall(r'^name = "([^"]+)"$', lock, re.M))
    reserved = {"build", "deps", "test", "examples", "incremental"}
    if name in packages - {"demo-server"} or PureWindowsPath(name).is_reserved() or name in reserved:
        raise ValueError(f"Choose a distinct Cargo application name: {name}")


def check_target(destination, name):
    check_name(name)
    destination = destination.resolve()
    if destination == TEMPLATE or TEMPLATE in destination.parents:
        raise ValueError("Choose a project directory outside the skill template.")
    if destination.exists() and (
        not destination.is_dir() or any(entry.name != ".git" for entry in destination.iterdir())
    ):
        raise ValueError(f"Project directory already contains files: {destination}")


def sources(name, baseline):
    from engineering_scripts import additions
    from gate_checks import digest, read, require
    pin = read(Path(__file__).resolve().parents[1]/"references"/"engineering-template.json")
    with tempfile.TemporaryDirectory(prefix="engineering-") as scratch:
        staged = Path(scratch)/"workspace"
        files = stage_template(staged)
        data = {p.as_posix():(staged/p).read_bytes().replace(b"\r\n", b"\n") for p in files}
    hashes = {p:requirements.sha(v) for p,v in data.items()}
    require(pin == dict(version=1,files=hashes) and
            digest(hashes) == "dd93903c3a69c36c0ec73ffdb815e2c390580da530bfae69aeace929b668efc0",
            "E04 changed template or manifest")
    result = {}
    for rel, body in data.items():
        if rel in ("Cargo.lock","architecture.toml","apps/demo-server/Cargo.toml","docs/architecture.md",
                   "xtask/tests/architecture.rs"):
            require(b"demo-server" in body,"E04 missing application marker")
            body = body.replace(b"demo-server",name.encode("ascii"))
        result[rel.replace("apps/demo-server/","apps/"+name+"/")] = body
    if "project-profile.json" in baseline:
        import json
        limit = json.loads(baseline["project-profile.json"])["constraints"].get("K_BODY_BYTES","4096")
        require(limit.isdecimal() and 1024 <= int(limit) <= 1048576,"E14 invalid body limit")
        path = "apps/"+name+"/src/http.rs"
        result[path] = result[path].replace(b"max(4096)",f"max({limit})".encode()).replace(
            b"repeat(4097)",f"repeat({int(limit)+1})".encode())
    result.update({"docs/01-requirements/"+k:v for k,v in baseline.items()})
    result.update(additions(name,baseline))
    return result, pin


def publish(record, mandate, baseline, files, seal):
    from requirement_trace import initialized
    destination = Path(mandate["destination"])
    check_target(destination, mandate["name"])
    new = not destination.exists()
    destination.mkdir(parents=True, exist_ok=True)
    created_files, created_dirs = [], []
    try:
        directories = {p for file in files for p in Path(file).parents if p != Path(".")}
        for rel in sorted(directories):
            folder = destination / rel
            folder.mkdir()
            created_dirs.append(folder)
        for rel, body in files.items():
            dst = destination / rel
            requirements.write(dst,body)
            created_files.append(dst)
            if rel.startswith("scripts/"):
                dst.chmod(0o755)
        from engineering import compare
        compare(destination,files,installed=True)
        initialized(record,destination,mandate,baseline,seal)
    except BaseException:
        for file in reversed(created_files):
            file.unlink(missing_ok=True)
        for folder in reversed(created_dirs):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        if new and not any(destination.iterdir()):
            destination.rmdir()
        raise


def generate(destination: Path, name: str, *, record=None, mode=None, policy=None, config_pin=None) -> None:
    destination = destination.resolve()
    check_target(destination, name)
    if record is None:
        raise ValueError("N20 missing --requirements, use requirements.py prepare, build and check first")
    mandate, baseline = requirements.check(record, mode, policy, config_pin)
    if mandate["name"] != name or Path(mandate["destination"]) != destination:
        raise ValueError("N01 project does not match requirements")
    import engineering
    engineering.install(record.resolve(), mandate, baseline, policy, config_pin)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New or empty project directory (may contain .git)")
    parser.add_argument("--name", required=True, help="Cargo application name, e.g. example-api")
    parser.add_argument("--requirements", required=True, type=Path, help="verified stage-one directory")
    requirements.options(parser)
    args = parser.parse_args()
    try:
        generate(args.destination, args.name, record=args.requirements, mode=args.mode,
                 policy=args.policy, config_pin=args.config_pin)
    except requirements.ERRORS as error:
        parser.exit(1, f"Could not initialize workspace: {error}\n")
    print(f"Created {args.name} in {args.destination.resolve()}")


if __name__ == "__main__":
    main()

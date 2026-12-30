"""Create an independent Rust workspace from the skill's bundled template."""

import argparse
from pathlib import Path, PureWindowsPath
import re
import shutil
import subprocess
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


def generate(destination: Path, name: str, *, record=None, mode=None, policy=None, config_pin=None) -> None:
    destination = destination.resolve()
    check_target(destination, name)
    if record is None:
        raise ValueError("N20 missing --requirements, use requirements.py prepare, build and check first")
    mandate, baseline = requirements.check(record, mode, policy, config_pin)
    if mandate["name"] != name or Path(mandate["destination"]) != destination:
        raise ValueError("N01 project does not match requirements")

    # Format and validate the named workspace before publishing any project file.
    with tempfile.TemporaryDirectory(prefix="new-rust-service-") as scratch:
        staged = Path(scratch) / "workspace"
        files = stage_template(staged)
        app = Path("apps/demo-server")
        if name != app.name:
            renamed = app.with_name(name)
            (staged / app).rename(staged / renamed)
            files = [renamed / p.relative_to(app) if p.is_relative_to(app) else p for p in files]
            for rel in (
                "Cargo.lock", "architecture.toml", f"apps/{name}/Cargo.toml",
                "docs/architecture.md", "xtask/tests/architecture.rs",
            ):
                file = staged / rel
                data = file.read_bytes()
                if b"demo-server" not in data:
                    raise ValueError(f"Template application name missing in {rel}")
                file.write_bytes(data.replace(b"demo-server", name.encode("ascii")))
        for file, content in baseline.items():
            rel = requirements.DOCS / file
            (staged / rel).parent.mkdir(exist_ok=True, parents=True)
            requirements.write(staged / rel, content)
            files.append(rel)
        subprocess.run(["cargo", "fmt", "--all"], cwd=staged, check=True)
        subprocess.run(
            ["cargo", "metadata", "--no-deps", "--format-version", "1", "--locked"],
            cwd=staged, check=True, stdout=subprocess.DEVNULL,
        )
        requirements.verify_files(staged / requirements.DOCS, baseline)
        check_target(destination, name)
        destination.mkdir(parents=True, exist_ok=True)
        created_files, created_dirs = [], []
        try:
            directories = {parent for file in files for parent in file.parents if parent != Path(".")}
            for rel in sorted(directories):
                folder = destination / rel
                folder.mkdir()
                created_dirs.append(folder)
            for rel in files:
                dst = destination / rel
                with (staged / rel).open("rb") as input_file, dst.open("xb") as output_file:
                    created_files.append(dst)
                    shutil.copyfileobj(input_file, output_file)
            from requirement_trace import initialized
            initialized(record.resolve(), destination, mandate, baseline)
        except BaseException:
            for file in reversed(created_files):
                file.unlink(missing_ok=True)
            for folder in reversed(created_dirs):
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
            raise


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

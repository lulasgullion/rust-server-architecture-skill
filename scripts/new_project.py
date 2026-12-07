"""Create an independent Rust workspace from the skill's bundled template."""

import argparse
from pathlib import Path, PureWindowsPath
import re
import shutil
import subprocess
import tempfile


def generate(destination: Path, name: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", name):
        raise ValueError("Use a lowercase Cargo package name such as inventory-api.")
    template = Path(__file__).resolve().parents[1] / "assets" / "workspace"
    destination = destination.resolve()
    if destination == template or template in destination.parents:
        raise ValueError("Choose a project directory outside the skill template.")
    if destination.exists() and (
        not destination.is_dir() or any(entry.name != ".git" for entry in destination.iterdir())
    ):
        raise ValueError(f"Project directory already contains files: {destination}")
    packages = set(re.findall(r'^name = "([^"]+)"$', (template / "Cargo.lock").read_text(encoding="utf-8"), re.M))
    if name in packages - {"demo-server"} or PureWindowsPath(name).is_reserved() or name in {"build", "deps", "test", "examples", "incremental"}:
        raise ValueError(f"Choose a distinct Cargo application name: {name}")

    # Format and validate the named workspace before publishing any project file.
    with tempfile.TemporaryDirectory(prefix="new-rust-service-") as scratch:
        staged = Path(scratch) / "workspace"
        shutil.copytree(template, staged, ignore=shutil.ignore_patterns("target", ".git"))
        app = staged / "apps" / "demo-server"
        if name != app.name:
            app.rename(app.with_name(name))
            for rel in (
                "Cargo.lock", "architecture.toml", f"apps/{name}/Cargo.toml",
                "docs/architecture.md", "xtask/tests/architecture.rs",
            ):
                file = staged / rel
                data = file.read_bytes()
                if b"demo-server" not in data:
                    raise ValueError(f"Template application name missing in {rel}")
                file.write_bytes(data.replace(b"demo-server", name.encode("ascii")))
        subprocess.run(["cargo", "fmt", "--all"], cwd=staged, check=True)
        subprocess.run(
            ["cargo", "metadata", "--no-deps", "--format-version", "1", "--locked"],
            cwd=staged, check=True, stdout=subprocess.DEVNULL,
        )
        destination.mkdir(parents=True, exist_ok=True)
        created_files, created_dirs = [], []
        try:
            for src in sorted(staged.rglob("*")):
                dst = destination / src.relative_to(staged)
                if src.is_dir():
                    dst.mkdir()
                    created_dirs.append(dst)
                else:
                    with src.open("rb") as input_file, dst.open("xb") as output_file:
                        created_files.append(dst)
                        shutil.copyfileobj(input_file, output_file)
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
    parser.add_argument("--name", required=True, help="Cargo application name, e.g. inventory-api")
    args = parser.parse_args()
    try:
        generate(args.destination, args.name)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Could not initialize workspace: {error}\n")
    print(f"Created {args.name} in {args.destination.resolve()}")


if __name__ == "__main__":
    main()

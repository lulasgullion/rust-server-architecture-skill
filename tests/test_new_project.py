"""Keep local additions out of the standalone Rust template."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import new_project
import requirements
from engineering_scripts import additions
from engineering_build import materialize


class ProjectTemplate(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.template = self.root / "workspace"
        self.manifest = self.root / "workspace-files.txt"
        self.destination = self.root / "generated"
        source = new_project.TEMPLATE
        shutil.copyfile(source.with_name(self.manifest.name), self.manifest)
        self.files = self.manifest.read_text(encoding="utf-8").splitlines()
        for rel in self.files:
            target = self.template / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / rel, target)
        override = patch.object(new_project, "TEMPLATE", self.template)
        self.record = self.root / "requirements"
        requirements.prepare(self.record,self.destination,"example-api","skeleton")
        requirements.build(self.record)
        self.baseline = {p.relative_to(self.record/"baseline").as_posix()
                         for p in (self.record/"baseline").rglob("*") if p.is_file()}
        override.start()
        self.addCleanup(override.stop)

    def test_only_bundled_files_reach_cargo_and_destination(self):
        for rel in (".env.local", "local.json", "docs/local.md", "apps/demo-server/src/modules/extra.rs"):
            (self.template / rel).write_text("synthetic", encoding="utf-8")
        expected = {rel.replace("apps/demo-server/", "apps/example-api/") for rel in self.files}

        expected.update("docs/01-requirements/"+p for p in self.baseline)

        def paths(root):
            return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}

        _,baseline = requirements.check(self.record)
        expected.update(additions("example-api",baseline))
        (self.destination / ".git").mkdir(parents=True)
        files,_ = new_project.sources("example-api",baseline)
        self.assertEqual(set(files), expected)
        materialize(self.destination,files)
        self.assertEqual(paths(self.destination), expected)
        self.assertTrue((self.destination / ".git").is_dir())
        src = self.destination / "apps/example-api/src"
        self.assertEqual(paths(src), {"bootstrap.rs", "http.rs", "main.rs", "modules/mod.rs"})
        self.assertTrue(all(not line.strip() or line.strip().startswith("//")
                            for line in (src / "modules/mod.rs").read_text(encoding="utf-8").splitlines()))

    def test_missing_file_stops_before_publishing(self):
        (self.template / "architecture.toml").unlink()
        with patch("engineering.new_project.TEMPLATE", self.template), self.assertRaises(FileNotFoundError):
            new_project.generate(self.destination, "example-api", record=self.record)
        self.assertFalse(self.destination.exists())

    def test_manifest_rejects_duplicate_and_outside_paths(self):
        for entry in ("Cargo.toml", "../workspace-files.txt", str(self.manifest)):
            with self.subTest(entry=entry):
                self.manifest.write_text("Cargo.toml\n" + entry + "\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Invalid template entry"):
                    new_project.sources("example-api",{})
                self.assertFalse(self.destination.exists())

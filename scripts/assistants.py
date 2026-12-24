"""Resolve pinned reading material only. Never import, install or execute a helper."""

import hashlib
import json
import os
from pathlib import Path

from gate_checks import safe_path
from gate_policy import GUIDE

REFERENCE_VERSION = "1.9.1"


def resolve(spec, roots):
    for root in roots:
        try:
            root = root.resolve()
            paths = []
            for name, expected in spec["files"].items():
                path = safe_path(root, spec["id"] + "/" + name)
                if path.stat().st_size > 2_000_000:
                    break
                raw = path.read_bytes().replace(b"\r\n", b"\n")
                if hashlib.sha256(raw).hexdigest() != expected:
                    break
                paths.append(str(path))
            else:
                return paths
        except (OSError, ValueError, RuntimeError):
            continue
    return []


def assistants(gates, http=None, roots=None):
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    if roots is None:
        roots = [home / "skill-resources" / "rust-server-architecture" / REFERENCE_VERSION,
                 home / "skills", Path.home() / ".agents" / "skills"]
    routes = []
    for spec in json.loads(GUIDE.with_name("assistants.json").read_text(encoding="utf-8")):
        applicable = sorted(set(gates).intersection(spec["gates"]))
        if not applicable or (http is False and spec["http_only"]):
            continue
        paths = resolve(spec, roots)
        routes.append(dict(id=spec["id"], gates=applicable, task=spec["task"],
                           http_only=spec["http_only"], references=paths,
                           mode="local-reference" if paths else "builtin"))
    return routes

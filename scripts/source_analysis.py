"""Read-only backend inventory. Record locations, not source text or literal arguments."""
import ast
import hashlib
import os
from pathlib import Path
import re
import stat

from assistants import BLUEPRINT, instructions
from gate_checks import count, digest, fields, require, string
from gate_contracts import hash_value, same

INDEX = "evidence/analysis-sources.json"
SKIP = {".git", "target", "node_modules", "vendor", "dist", "build", "__pycache__", "out", "obj"}
SOURCE = set("py js jsx ts tsx mts mjs cjs rs go java kt kts scala cs fs rb php ex exs cpp hpp h c "
             "swift dart lua sh ps1 sql proto graphql gql xml gradle toml yaml yml csproj fsproj mod "
             "clj cljs groovy pl pm hs erl hrl ml zig cts fsx vb pas cxx cc hxx".split())
MANIFESTS = {"Dockerfile", "Makefile", "Gemfile", "package.json", "composer.json", "requirements.txt",
             "analysis-inventory.json", "analysis-inventory.txt"}
# These are inspection leads. They do not establish registration or execution.
PATTERNS = {
    "dependency": r"^\s*(?:pub\s+)?(?:use|import|from|require|mod|using|include)\b",
    "dynamic": r"(?:#\[(?:\w+::)*(?:get|post|put|patch|delete|route|routes)\s*\(|"
               r"\b(?:include|routes|generate_handler|service_factory)!\s*\(|"
               r"\.(?:nest|mount|configure|include_router|register_blueprint|register_routes)\s*\(|"
               r"\b(?:app|router|server|api|dispatcher|registry|worker)\s*(?:\[|\.(?:register|add|bind)\s*\()|"
               r"\b(?:globals|locals)\s*\(\s*\)\s*\[|@(?:\w+\.)?(?:Controller|Route|Path)\b)",
    "symbol": r"\b(?:fn|func|function|class|interface|struct|trait|def|impl|enum|module)\s+\w+",
    "entry": r"(?:\bfn\s+main\s*\(|\bfunc\s+main\s*\(|\bstatic\s+void\s+main\s*\(|"
             r"\.(?:route|add_route|add_url_rule|HandleFunc|register_handler|subscribe|cron)\s*\(|"
             r"\b(?:app|router|server|api|dispatcher|registry|worker)\.(?:get|post|put|patch|delete|use|register)\s*\(|"
             r"""\b[\w$]+\s*\.\s*(?:get|post|put|patch|delete|options|head|all|use)\s*\(\s*['"`]/[^'"`]*['"`]\s*,|"""
             r"@(?:\w+\.)?(?:get|post|put|patch|delete|RequestMapping|GetMapping|PostMapping|Scheduled)\b)",
    "data": r"\b(?:SELECT|INSERT|UPDATE|DELETE|CREATE TABLE|execute|query|publish|emit|commit)\b",
    "call": r"\b[A-Za-z_]\w*\s*\(",
}
PATTERNS = {k: re.compile(v) for k, v in PATTERNS.items()}


def signals(path, text):
    hits = {}
    for line, value in enumerate(text.splitlines(), 1):
        if value.lstrip().startswith(("#", "//", "*", "--")) and not value.lstrip().startswith("#["):
            continue
        for kind, pattern in PATTERNS.items():
            if pattern.search(value):
                hits.setdefault(kind, set()).add(line)
    if path.suffix.lower() in (".js",".jsx",".ts",".tsx",".mjs",".cjs",".mts",".cts"):
        route = re.compile(r"""\b[\w$]+\s*(?:\.\s*(?:get|post|put|patch|delete|options|head|all|use)|"""
                           r"""\[\s*["'](?:get|post|put|patch|delete|options|head|all|use)["']\s*\])"""
                           r"""\s*\(\s*['"`]/[^'"`\n]*['"`]\s*,""")
        line,cursor = 1,0
        for match in route.finditer(text):
            line += text.count("\n",cursor,match.start())
            cursor = match.start()
            if not text[text.rfind("\n",0,match.start())+1:match.start()].lstrip().startswith(("//","*","/*")):
                hits.setdefault("entry",set()).add(line)
    if path.suffix.lower() == ".py":
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            hits["parse-error"] = {1}
        else:
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    hits.setdefault("call", set()).add(node.lineno)
                if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
                    if isinstance(node.test.left, ast.Name) and node.test.left.id == "__name__":
                        hits.setdefault("entry", set()).add(node.lineno)
    return {key: sorted(lines) for key, lines in hits.items()}


def scan(ctx, project, workspace_id=None):
    project = Path(project).resolve(strict=True)
    require(project.is_dir() and project not in (ctx.root, ctx.trust), "select the source directory")
    same(workspace_id or digest(str(project)), ctx.project["workspace"], "analysis workspace")
    files, skipped = {}, {}

    def fail(error):
        raise error

    for root, dirs, names in os.walk(project, onerror=fail):
        directories = set(dirs)
        for name in sorted(dirs + names):
            path = Path(root) / name
            rel = path.relative_to(project).as_posix()
            info = path.lstat()
            linked = stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            if name in directories:
                if linked or name.startswith(".") or name in SKIP or path in (ctx.root, ctx.trust):
                    dirs.remove(name)
                    if linked:
                        skipped[rel] = "link"
                continue
            if name.startswith(".") or (name not in MANIFESTS and path.suffix.lower()[1:] not in SOURCE):
                continue
            if linked or not stat.S_ISREG(info.st_mode) or info.st_size > 2_000_000:
                skipped[rel] = "link, special file or over 2 MB"
                continue
            raw = path.read_bytes()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                skipped[rel] = "non-UTF-8"
                continue
            if "\0" in text or not text.strip():
                skipped[rel] = "binary or empty"
                continue
            files[rel] = dict(sha256=hashlib.sha256(raw).hexdigest(), lines=len(text.splitlines()),
                              signals=signals(path, text))
    require(files, "no readable source files; provide an authorized source or native inventory")
    return dict(project=digest(ctx.project), skill=instructions("G01")[BLUEPRINT]["sha256"],
                files=files, skipped=skipped)


def validate_index(ctx, index):
    fields(index, ("project", "skill", "files", "skipped"))
    same(index["project"], digest(ctx.project), "source analysis baseline")
    same(index["skill"], instructions("G01")[BLUEPRINT]["sha256"], "source analysis skill")
    require(isinstance(index["skipped"], dict), "skipped source map")
    files = index["files"]
    require(type(files) is dict and files, "missing source inventory")
    for name, item in files.items():
        require(not string(name).startswith("/") and "\\" not in name and ":" not in name and
                all(p not in ("", ".", "..") for p in name.split("/")), "unsafe indexed source path")
        fields(item, ("sha256", "lines", "signals"))
        hash_value(item["sha256"])
        require(count(item["lines"], 1) and type(item["signals"]) is dict, "invalid indexed file")
        for kind, lines in item["signals"].items():
            require(kind in (*PATTERNS, "parse-error") and type(lines) is list and lines and
                    all(count(n, 1) and n <= item["lines"] for n in lines)
                    and lines == sorted(set(lines)), "invalid source signals")
    for name, reason in index["skipped"].items():
        string(name)
        string(reason)


def entries(index):
    return [f"{path}#L{n}" for path, file in sorted(index["files"].items())
            for n in file["signals"].get("entry", [])]


def check_anchor(index, anchor):
    path, marker, line = string(anchor).rpartition("#L")
    require(marker and path in index["files"] and re.fullmatch("[1-9][0-9]*", line)
            and int(line) <= index["files"][path]["lines"], "unknown source anchor " + anchor)

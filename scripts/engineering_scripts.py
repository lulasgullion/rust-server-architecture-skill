"""Generate project-local operations, CI and module boundaries."""
import json
from requirement_report import table

TASKS = {
    "preflight": "检查 Rust、Cargo、格式化和 Clippy 工具",
    "requirements": "核验随工程交付的需求材料摘要",
    "template": "验证全部初始工程文件与清单一致",
    "workspace": "核对锁定的工作区成员及路径",
    "dependencies": "输出全特性依赖与重复版本",
    "architecture": "执行 A001–A012 架构检查",
    "configuration": "运行配置边界与非法值测试",
    "reproduce": "在两个干净目录重新构建并比较可执行文件",
    "recover": "验证失败现场并记录恢复检查点",
    "verify": "运行架构、格式、Clippy 与测试全套检查",
}

HEADER = '''#!/usr/bin/env python3
from pathlib import Path
import subprocess
import os

root = Path(__file__).resolve().parents[1]
os.chdir(root)


def run(*cmd):
    subprocess.run(cmd, check=True)


'''

BODIES = {
    "preflight": """for cmd in (("rustc", "-Vv"), ("cargo", "--version"), ("rustfmt", "--version"),
            ("cargo", "clippy", "--version")):
    run(*cmd)
""",
    "dependencies": '''run("cargo", "tree", "--locked", "--workspace", "--all-features")
run("cargo", "tree", "--locked", "--workspace", "--all-features", "--duplicates")
''',
    "architecture": 'run("cargo", "xtask", "architecture")\n',
    "configuration": '''run("cargo", "test", "--locked", "-p", "APP_NAME", "bind_configuration_is_typed_and_fails_closed")
''',
    "verify": 'run("cargo", "xtask", "verify")\n',
    "workspace": '''import json
result = json.loads(subprocess.check_output(
    ["cargo", "metadata", "--locked", "--no-deps", "--format-version", "1"]))
actual = {p["name"]: Path(p["manifest_path"]).parent.relative_to(root).as_posix()
          for p in result["packages"]}
expected = json.loads(Path("docs/02-engineering/workspace-manifest.json").read_bytes())
if actual != expected["members"]:
    raise SystemExit("E06 workspace drift")
print(actual)
''',
}

CHECK = '''import json
import hashlib

base = Path("BASE")
expected = json.loads((base/"MANIFEST").read_bytes())["files"]
for path, item in expected.items():
    wanted = item if isinstance(item, str) else item["sha256"]
    p = Path("PREFIX")/path
    if p.resolve() != root/p or hashlib.sha256(p.read_bytes()).hexdigest() != wanted:
        raise SystemExit(f"changed file {path}")
print("verified", len(expected))
'''

OPERATION = '''import sys

if len(sys.argv) < 3:
    raise SystemExit("usage: SCRIPT.py SKILL_DIR RECORD_DIR [policy options]")
run(sys.executable, "-B", str(Path(sys.argv[1])/"scripts/engineering.py"),
    "SCRIPT", *sys.argv[2:])
'''


def additions(name, baseline):
    files = {}
    for task in TASKS:
        body = BODIES.get(task)
        if task == "requirements":
            body = CHECK.replace("BASE","docs/01-requirements").replace("PREFIX","docs/01-requirements").replace(
                "MANIFEST","verification-report.json")
        if task == "template":
            body = CHECK.replace("BASE","docs/02-engineering").replace("PREFIX",".").replace(
                "MANIFEST","source-file-manifest.json")
        if task in ("reproduce","recover"):
            body = OPERATION.replace("SCRIPT",task)
        files["scripts/"+task+".py"] = (HEADER+body.replace("APP_NAME",name)).encode()
    jobs = ["preflight","requirements","workspace","dependencies","architecture","configuration","verify"]
    ci = """name: Rust
on: [push, pull_request]
permissions:
  contents: read
jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
"""
    files[".github/workflows/engineering.yml"] = (ci+"".join(
        f"      - run: python3 scripts/{task}.py\n" for task in jobs)).encode()
    files["config/service.env.example"] = b"# Export explicitly before cargo run\nSERVICE_BIND_ADDR=127.0.0.1:8090\n"
    modules = json.loads(baseline["modules.json"])
    features = json.loads(baseline["functional-requirements.json"])
    plan = table("模块 名称 职责 依赖 功能 交付条件",
                 [(k,m["name"],m["responsibility"],m["depends"],[i for i,f in features.items()
                   if f["module"]==k],m["acceptance"]) for k,m in modules.items()])
    files["docs/module-plan.md"] = ("# "+name+" 模块边界\n\n仅装配健康检查。其余模块在契约确认后实现。\n\n"+plan+"\n").encode()
    return files

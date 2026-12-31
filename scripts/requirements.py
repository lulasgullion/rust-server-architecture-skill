"""First-stage requirements, technical verification and independent enterprise review."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

if __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate_checks import digest, encode, fields, read, require, safe_path, string, unique
from gate_policy import ACCEPTANCE_MODES
import requirement_model as model
import requirement_report as report
import requirement_skills as methods

DOCS = Path("docs/01-requirements")
ERRORS = (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError, RecursionError,
          subprocess.SubprocessError, ImportError, SyntaxError, IndexError)


def sha(body):
    return hashlib.sha256(body).hexdigest()


def dump(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)+"\n").encode()


def write(path, body):
    raw = body if isinstance(body, bytes) else dump(body)
    with path.open("xb") as handle:
        try:
            handle.write(raw)
            handle.flush()
        except OSError:
            handle.close()
            path.unlink(missing_ok=True)
            raise


def separate(a, b):
    require(a != b and a not in b.parents and b not in a.parents, "N01 keep records, project and policy separate")


def sources(brief):
    lines = [v.strip() for v in brief.splitlines() if v.strip()]
    return {"S0":model.HEALTH, **{"S"+str(i):v for i,v in enumerate(lines,1)}}


def check_mandate(root, mandate, mode=None):
    fields(mandate, "version name destination mode owner revision scope sources".split())
    require(mandate["version"] == 1 and mandate["mode"] in ACCEPTANCE_MODES, "N01 version or mode")
    require(mode is None or mandate["mode"] == mode, "N01 acceptance mode mismatch")
    dest = Path(string(mandate["destination"]))
    require(dest == dest.resolve(), "N01 destination mismatch")
    separate(root, dest)
    for key in ("name","revision","owner"):
        string(mandate[key])
    from new_project import check_name
    check_name(mandate["name"])
    require(mandate["scope"] in ("service","skeleton") and
            (len(mandate["sources"]) > 1) == (mandate["scope"] == "service"),
            "N03 service requires a nonempty original brief, skeleton accepts no feature brief")


def prepare(root, project, name, scope, brief=None, mode="personal", owner="Codex", revision="1"):
    from new_project import check_target
    project = project.resolve()
    check_target(project, name)
    original = brief.read_text("utf-8-sig") if brief else ""
    mandate = dict(version=1, destination=str(project), name=name, scope=scope, mode=mode, owner=owner,
                   revision=revision, sources=sources(original))
    root = root.resolve()
    check_mandate(root, mandate, mode)
    require(not root.exists() or not any(root.iterdir()), "N01 use a fresh requirements directory")
    root.mkdir(parents=True, exist_ok=True)
    write(root/"brief.txt", original.encode())
    write(root/"mandate.json", mandate)
    write(root/"analysis.json", model.draft(mandate))
    return dict(mode=mode, scope=scope, mandate_sha256=digest(mandate), sources=mandate["sources"],
                draft=str(root/"analysis.json"), accepted=False)


def bundle(root, mode=None, worker=False):
    mandate = read(safe_path(root, "mandate.json"))
    check_mandate(root, mandate, mode)
    if not (root/"initialization.json").exists():
        from new_project import check_target
        check_target(Path(mandate["destination"]), mandate["name"])
    require(mandate["sources"] == sources(safe_path(root,"brief.txt").read_text("utf8")), "N03 brief changed")
    data = json.loads(encode(read(safe_path(root,"analysis.json"))))
    model.validate(data, mandate)
    tools = ["cargo", "rustc", "rustfmt", "clippy-driver"]
    require(all(shutil.which(k) for k in tools), "N01 missing Cargo, Rust, rustfmt or Clippy")
    try:
        runs = methods.run(data, mandate)
        if worker:
            p = subprocess.run([sys.executable, "-I", "-B", str(Path(methods.__file__).resolve()), str(root)],
                               capture_output=True, timeout=90)
            require(not p.returncode, p.stderr.decode("utf8","replace")[-600:])
            require(encode(json.loads(p.stdout, object_pairs_hook=unique)) == encode(runs), "Skill results diverged")
    except ERRORS as exc:
        raise ValueError("N19 "+str(exc)) from exc
    charts = report.diagrams(data)
    fields(charts, report.CHARTS)
    matrix = report.trace(data, mandate)
    artifacts = {**data, "acceptance-criteria":model.criteria(data), "traceability-matrix":matrix,
                 "skill-execution":runs}
    files = {k+".json":dump(v) for k,v in artifacts.items()}
    files.update({"diagrams/"+k+".mmd":v.encode() for k,v in charts.items()})
    body = report.report(data, mandate, charts, matrix, runs)
    require(body.count("\n## ") == 20 and body.count("```mermaid") == 8, "N17 missing chapter or chart")
    files["requirements-report.md"] = body.encode()
    stats = {k:len(v) for k,v in artifacts.items()}
    evidence = [
        ["project-profile"], ["project-scope"], ["functional-requirements"], ["project-scope","use-cases"],
        ["modules","functional-requirements"], ["modules"], ["roles"], ["use-cases"],
        ["functional-requirements","use-cases"], ["data-entities"], ["use-cases","acceptance-criteria"],
        ["external-dependencies"], ["technology-selection"], ["nonfunctional-requirements"], ["capacity-plan"],
        ["risk-register"], ["diagrams","requirements-report.md"], ["traceability-matrix"], ["skill-execution"],
        ["unresolved-items","requirements-report.md"],
    ]
    checks = {k:dict(name=model.GATES[k], result="PASS",
                     evidence=[item+".json" if item in artifacts else item for item in refs])
              for k,refs in zip(model.GATES,evidence,strict=True)}
    from seven_proofs import planning
    planning(artifacts,mandate,files,checks)
    verify = dict(version=1, mode=mandate["mode"], mandate_sha256=digest(mandate), inputs=digest(data),
                  checks=checks, counts=stats, tools=tools, chapters=20, diagrams=len(charts),
                  technical_only=True, signatures_required=mandate["mode"] == "enterprise",
                  release_authorized=False, files={k:sha(v) for k,v in files.items()})
    files["verification-report.json"] = dump(verify)
    require(len(files) == 26 and len(checks) == 20, "N20 incomplete baseline")
    return mandate, files


def statement(mandate, files):
    return dict(mode=mandate["mode"], scope=mandate["scope"], project=mandate["destination"],
                mandate_sha256=digest(mandate), baseline_sha256=digest({k:sha(v) for k,v in files.items()}))


def build(root, mode=None):
    root = root.resolve()
    dest = root/"baseline"
    require(not dest.exists(), "N20 baseline already exists, use a fresh revision")
    mandate, files = bundle(root, mode, worker=True)
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        staged = Path(scratch)/"baseline"
        (staged/"diagrams").mkdir(parents=True)
        for rel, body in files.items():
            write(staged/rel, body)
        staged.rename(dest)
    return dict(statement(mandate, files), report=str(dest/"requirements-report.md"),
                technical_pass=True, next_action="sign" if mandate["mode"] == "enterprise" else "check")


def verify_files(folder, expected):
    require(folder.resolve() == folder and folder.is_dir(), "N20 missing or linked baseline")
    actual = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if not p.is_dir()}
    for name, body in expected.items():
        code = {"skill-execution.json":"N19", "traceability-matrix.json":"N18"}.get(name, "N20")
        if name.startswith("diagrams/"):
            code = "N17"
        try:
            require(safe_path(folder,name).read_bytes() == body, "content differs")
        except ERRORS as exc:
            raise ValueError(f"{code} {name}: {exc}") from exc
    require(actual == set(expected), "N20 unexpected baseline files")


def authorize(root, mandate, files, policy, pin, signing=None, *, engineering=False, stage=None):
    if mandate["mode"] == "personal":
        require(policy is None and pin is None and signing is None, "N20 personal cannot sign or consume enterprise policy")
        return
    from workflow_evidence import verify_signature
    require(policy and pin, "N20 enterprise requires external --policy and --config-pin")
    dest = Path(mandate["destination"])
    policy = policy.resolve(strict=True)
    separate(root, policy)
    separate(dest, policy)
    cfg = read(policy)
    require(digest(cfg) == pin, "N20 policy pin mismatch")
    fields(cfg, ("mandate_sha256","collector","reviewer"))
    require(cfg["mandate_sha256"] == digest(mandate), "N20 policy mandate mismatch")
    roles = ("collector","reviewer")
    for role in roles:
        fields(cfg[role], ("id","public_key"))
        string(cfg[role]["id"])
        require(len(bytes.fromhex(cfg[role]["public_key"])) == 32, "N20 invalid public key")
    require(len({mandate["owner"].strip().casefold(), *(cfg[r]["id"].strip().casefold() for r in roles)}) == 3
            and len({bytes.fromhex(cfg[r]["public_key"]) for r in roles}) == 2, "N20 independent approvals required")
    bound = statement(mandate, files)
    previous = None
    for role in roles:
        payload = ["rust-server-architecture/new-service/1", pin, bound, role, cfg[role], previous]
        filename = role+".signature.json"
        if engineering:
            payload[0] = "rust-server-architecture/new-service/engineering/1"
            filename = "engineering-"+filename
        elif stage:
            payload[0] = "rust-server-architecture/new-service/stage-"+stage+"/1"
            filename = "stage-"+stage+"-"+filename
        if signing and role == signing.role:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            require(signing.statement == bound["baseline_sha256"], "N20 stale statement")
            key = signing.key.resolve(strict=True)
            separate(root,key)
            separate(dest,key)
            require(key != policy, "N20 private key must be separate")
            signer = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(key.read_text("ascii").strip()))
            signature = signer.sign(encode(payload).encode()).hex()
            verify_signature(cfg[role], payload, signature)
            write(root/filename, dict(signature=signature, statement=digest(payload)))
            return
        receipt = read(safe_path(root,filename))
        fields(receipt, ("signature","statement"))
        require(receipt["statement"] == digest(payload), "N20 changed statement")
        verify_signature(cfg[role], payload, receipt["signature"])
        previous = receipt["signature"]


def check(root, mode=None, policy=None, config_pin=None, signing=None):
    root = root.resolve(strict=True)
    mandate, files = bundle(root, mode)
    verify_files(root/"baseline", files)
    authorize(root, mandate, files, policy, config_pin, signing)
    return mandate, files


def options(parser):
    parser.add_argument("--mode", choices=ACCEPTANCE_MODES, help="assert the original mode")
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--config-pin")


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    sub.add_parser("assist")
    pin = sub.add_parser("pin")
    pin.add_argument("file",type=Path)
    init = sub.add_parser("prepare")
    init.add_argument("directory", type=Path)
    init.add_argument("--project", required=True, type=Path)
    init.add_argument("--name", required=True)
    init.add_argument("--scope", required=True, choices=("service","skeleton"))
    init.add_argument("--brief", type=Path)
    init.add_argument("--owner", default="Codex")
    init.add_argument("--revision", default="1")
    init.add_argument("--mode", choices=ACCEPTANCE_MODES, default="personal")
    render = sub.add_parser("build")
    render.add_argument("directory", type=Path)
    render.add_argument("--mode", choices=ACCEPTANCE_MODES)
    for command in ("check","sign","trace","link"):
        cmd = sub.add_parser(command)
        cmd.add_argument("directory", type=Path)
        options(cmd)
        if command == "sign":
            cmd.add_argument("--role", required=True, choices=("collector","reviewer"))
            cmd.add_argument("--key", type=Path, required=True)
            cmd.add_argument("--statement", required=True)
        if command == "link":
            cmd.add_argument("--stage", choices=report.STAGES, required=True)
            cmd.add_argument("--evidence", type=Path, required=True)
        if command == "trace":
            cmd.add_argument("--through", choices=report.STAGES)
    args = cli.parse_args(argv)
    try:
        if args.action == "assist":
            result = methods.instructions()
        elif args.action == "pin":
            result = dict(config_pin=digest(read(args.file)))
        elif args.action == "prepare":
            result = prepare(args.directory,args.project,args.name,args.scope,args.brief,args.mode,args.owner,args.revision)
        elif args.action == "build":
            result = build(args.directory,args.mode)
        else:
            signing = args if args.action == "sign" else None
            mandate, files = check(args.directory,args.mode,args.policy,args.config_pin,signing)
            result = statement(mandate,files)
            if signing:
                result.update(signed=args.role, next_action="check")
            else:
                result.update(accepted=True, release_authorized=False, gates=list(model.GATES))
            if args.action in ("trace","link"):
                from requirement_trace import history
                result["trace"] = history(args.directory.resolve(), mandate, files, args if args.action=="link" else None,
                                          args.policy, args.config_pin)
                if getattr(args,"through",None):
                    require(all(s["status"] != "pending" for k,s in result["trace"]["stages"].items()
                                if k <= args.through), "N18 missing stage evidence")
        sys.stdout.buffer.write(dump(result))
        return 0
    except ERRORS as exc:
        print("requirements: "+str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

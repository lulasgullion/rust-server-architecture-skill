"""Generate immutable G06 execution assets and replay them at G06/G07 collection."""
import json
from pathlib import Path

from case_workbook import workbook
from gate_checks import digest, read, require, safe_path
from gate_contracts import same
import suite_runner as runner
import testing_model as model
import testing_report as report

REPORT = "evidence/test-design.md"
SUITE = "evidence/tests/suite.json"
SCRIPT = "evidence/tests/run_tests.py"
ASSETS = ("test-cases.json", "test-data.json", "test-oracles.json", "test-trace.json", "test-cases.xlsx",
          "test-coverage.json", "test-coverage.md", "test-environment.md", "test-execution-plan.md")
FILES = {"G06": [model.ADAPTER, model.MODEL, SUITE, SCRIPT, *("evidence/" + f for f in ASSETS)],
         "G07": [model.REVIEW, model.REPLAY, REPORT, "evidence/test-audit.md", "evidence/tool-selftest.md",
                 "evidence/mutation-report.md", "evidence/test-manifest.json"]}


def content(obj):
    if isinstance(obj, bytes):
        return obj
    if not isinstance(obj, str):
        obj = json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2) + "\n"
    return obj.encode("utf8")


def facts(root, gate):
    hashes = {rel: runner.sha(safe_path(root, rel).read_bytes()) if (root / rel).exists() else None
              for rel in FILES[gate]}
    return dict(files=hashes, fingerprint=digest(hashes))


def build(ctx):
    cases = ctx.test_model["cases"]
    trace, cov = report.index(ctx, cases)
    require(all(r["status"] != "GAP" for r in cov.values()), "test coverage gaps")
    sheets = report.tables(ctx, cov)
    summary, env, plan = report.plans(ctx, trace, cov, sheets)
    data = {k: r["input"] for k, r in cases.items()}
    oracles = {k: r["oracle"] for k, r in cases.items()}
    public = {k: {key: v for key, v in row.items() if key not in ("input", "oracle")} for k, row in cases.items()}
    outputs = dict(zip(ASSETS, (public, data, oracles, trace, workbook(sheets), cov, summary, env, plan)))
    outputs[SCRIPT.removeprefix("evidence/")] = Path(runner.__file__).read_text(encoding="utf8")
    files = {name: runner.sha(content(obj)) for name, obj in outputs.items()}
    suite = dict(files=files, model=digest(ctx.test_model), adapter=ctx.test_scope["adapter_sha256"],
                 properties=ctx.test_scope["properties"])
    outputs["tests/suite.json"] = suite
    return {"evidence/" + k: content(v) for k, v in outputs.items()}


def render(ctx, run):
    trace = read(safe_path(ctx.root, "evidence/test-trace.json"))
    cov = read(safe_path(ctx.root, "evidence/test-coverage.json"))
    outputs = {REPORT: report.render(ctx, trace, cov, run),
               "evidence/test-audit.md": report.audit(ctx), "evidence/tool-selftest.md": report.selftest(ctx, run),
               "evidence/mutation-report.md": report.mutation(ctx)}
    files = facts(ctx.root, "G06")["files"]
    for name in (model.REVIEW, model.REPLAY, run["detail"]):
        files[name] = runner.sha(safe_path(ctx.root, name).read_bytes())
    if ctx.cases:
        for name in ("evidence/field-controls.json", "evidence/mutation-runs.json"):
            files[name] = runner.sha(safe_path(ctx.root, name).read_bytes())
    files.update({k: runner.sha(content(v)) for k, v in outputs.items()})
    outputs["evidence/test-manifest.json"] = dict(version=run["version"], run_id=run["run_id"],
        revision=ctx.project["revision"], inputs=ctx.test_model["inputs"], G06=ctx.report["G06"]["seal"],
        methods={g: {k: v["files"] for k, v in spec.items()} for g, spec in ctx.testing_methods.items()}, files=files)
    return {rel: content(obj) for rel, obj in outputs.items()}


def final_evidence(ctx, gate, proof, run):
    if gate == "G06":
        ctx.test_model = model.validate(ctx, read(proof.add(model.MODEL)))
        return
    ctx.test_review = model.review(ctx, read(proof.add(model.REVIEW)))
    ctx.test_replay = read(proof.add(model.REPLAY))
    runner.verify_evidence(ctx.test_replay, run["run_id"], run["version"], read(proof.add(SUITE)),
                           read(proof.add("evidence/test-oracles.json")))


def verify(ctx, gate, proof, run):
    wanted = build(ctx) if gate == "G06" else render(ctx, run)
    for rel in FILES[gate]:
        path = proof.add(rel)
        if rel in wanted:
            require(path.read_bytes() == wanted[rel], "test asset differs from sealed inputs " + rel)
    if gate == "G06":
        same(read(proof.add(model.MODEL)), ctx.test_model, "test model")
        same(proof.files[model.ADAPTER], ctx.test_scope["adapter_sha256"], "adapter digest")
    else:
        ctx.test_design = wanted[REPORT].decode("utf8")
        ctx.test_coverage = read(proof.add("evidence/test-coverage.json"))


def artifacts(ctx, action):
    ctx.run()
    require("G05" in ctx.delivered, "seal G05 collect first")
    if action == "scope":
        return {"test-scope.template.json": model.scope_template(ctx),
                "test-matrix.template.json": model.matrix_template(ctx)}
    state = ctx.report["G06"].get("sealed")
    require(state, "seal G06 plan first")
    if action == "prepare":
        return {"test.template.json": model.template(ctx)}
    if action == "check":
        obj = read(safe_path(ctx.root, model.MODEL))
        model.validate(ctx, obj)
        return {}
    if action == "build":
        require(state in ("final", "collect"), "seal G06 final first")
        return build(ctx)
    require("G06" in ctx.delivered and ctx.report["G07"].get("sealed"), "seal G06 collect and G07 plan first")
    if action == "review":
        return {"test-review.template.json": model.review_template(ctx)}
    require(ctx.report["G07"]["sealed"] in ("final", "collect"), "seal G07 final first")
    return render(ctx, read(safe_path(ctx.root, "G07/final.json")))

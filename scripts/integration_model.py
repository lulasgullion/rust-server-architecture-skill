"""Freeze G10 independently of the implementation under test."""
import ast
from assistants import instructions
from gate_checks import count, digest, fields, ids, read, require, string
from gate_contracts import outside, same
from deliveries import meaningful
import implementation_model as batches

BASE = "evidence/integration/"
ADAPTER = "evidence/integration-adapter.py"
SNAPSHOT = "evidence/integration-snapshot.json"
MODEL = "evidence/integration-model.json"
CONFIG = "evidence/integration-plan.json"
SCRIPTS = "scripts/integration/"
RUNS = "evidence/integration-runs/"
ACTIONS = """prepare_environment verify_environment prepare_snapshot verify_dependencies verify_database
verify_cache verify_messages verify_storage verify_external_services verify_compatibility verify_migration
run_regression reconcile_data inject_faults verify_recovery rollback restore_snapshot cleanup""".split()
KINDS = {"database": ("verify_database", ("driver", "commit", "transaction-rollback", "concurrent")),
         "cache": ("verify_cache", ("roundtrip", "ttl", "invalidate", "consistency")),
         "message": ("verify_messages", ("publish", "consume", "order", "redelivery", "deduplication")),
         "storage": ("verify_storage", ("upload", "download", "permission", "integrity", "delete")),
         "external": ("verify_external_services", ("protocol", "authentication", "reject", "callback", "terminal"))}
FAULTS = ("reject", "timeout", "disconnect-after-accept", "repeat", "restart")
PAIRS = ("old-old", "old-new", "new-old", "new-new")
MIGRATION = ("upgrade", "interrupted", "resume", "repeat")
MODES = ("real", "isolated")
EXTRA = ("stub", "replay", "disabled")
POLICIES = ("integration-scope", "integration-oracles", "integration-witness")


def template(ctx):
    deps = ctx.strategy["dependencies"]
    ops = ctx.contract_model["operations"]
    return dict(dependencies={k: dict(kind="", id="", version="", mode="isolated", modules=[], config={})
                              for k in deps},
                routes={op: {k: "isolated" for k in r["target"]["dependencies"]} for op, r in ops.items()},
                supplemental={}, settings={}, tables={}, after={},
                mapping={op: {f: dict(columns={}, basis="") for f in r["target"]["fields"]} for op, r in ops.items()},
                authorization="", isolation="", restoration="", redaction="", limitations="",
                snapshot_sha256="", adapter_sha256="", timeout=120)


def validate_rows(data, tables, baseline):
    fields(data, tables)
    for table, records in data.items():
        require(type(records) is dict and (records or not baseline), "missing historical records")
        for key, row in records.items():
            string(key)
            fields(row, ("owner", "sample", "values"))
            string(row["owner"])
            string(row["sample"])
            fields(row["values"], tables[table]["columns"])
            for c, v in row["values"].items():
                require(v is not None or tables[table]["columns"][c]["nullable"], "null in required column")


def scope(ctx, proof):
    s = outside(ctx, POLICIES[0])
    ref = template(ctx)
    fields(s, ref)
    for k in ("authorization", "isolation", "restoration", "redaction", "limitations"):
        meaningful(s[k])
    require(count(s["timeout"], 1) and isinstance(s["settings"], dict) and s["settings"], "environment settings")
    for k, rel in (("adapter_sha256", ADAPTER), ("snapshot_sha256", SNAPSHOT)):
        proof.add(rel)
        same(proof.files[rel], s[k], k)
    try:
        tree = ast.parse(proof.add(ADAPTER).read_text("utf-8-sig"))
    except SyntaxError as exc:
        raise ValueError("invalid integration adapter") from exc
    require(any(isinstance(n, ast.Call) for n in ast.walk(tree)), "empty integration adapter")
    ctx.snapshot = read(proof.add(SNAPSHOT))
    for part in ("dependencies", "routes", "mapping"):
        fields(s[part], ref[part])
    deps = s["dependencies"]
    for dep, r in deps.items():
        fields(r, ref["dependencies"][dep])
        string(r["id"])
        string(r["version"])
        require(r["kind"] in KINDS and r["mode"] in MODES, "required real dependency " + dep)
        users = ids(r["modules"], "dependency users")
        require(users and users <= ctx.design["modules"].keys(), "unknown dependency module")
        require(type(r["config"]) is dict and r["config"], "dependency configuration")
    for op, paths in s["routes"].items():
        fields(paths, ref["routes"][op])
        used = {r["module"] for r in ctx.design["tasks"].values() if op in r["operations"]}
        for dep, mode in paths.items():
            require(dep in deps and mode == deps[dep]["mode"] and used.intersection(deps[dep]["modules"]),
                    "unbound dependency route " + op)
    require(type(s["supplemental"]) is dict, "supplemental checks")
    for name, item in s["supplemental"].items():
        string(name)
        fields(item, ("operation", "dependency", "mode", "basis"))
        require(item["dependency"] in s["routes"][item["operation"]] and item["mode"] in EXTRA,
                "invalid supplemental mode")
        meaningful(item["basis"])
    tables = s["tables"]
    require(type(tables) is dict, "table inventory")
    databases = {d for d, r in deps.items() if r["kind"] == "database"}
    for table, r in tables.items():
        string(table)
        fields(r, "dependency columns constraints indexes relations migration basis".split())
        require(r["dependency"] in databases and type(r["migration"]) is bool, "invalid table owner or migration")
        meaningful(r["basis"])
        require(type(r["columns"]) is dict and r["columns"], "empty column list")
        for c, col in r["columns"].items():
            string(c)
            fields(col, ("type", "nullable", "default"))
            string(col["type"])
            require(type(col["nullable"]) is bool, "missing nullable flag")
        for part in ("indexes", "constraints", "relations"):
            require(type(r[part]) is dict, "invalid schema entries")
            for k, v in r[part].items():
                string(k)
                if part == "relations":
                    require(v in tables, "unmapped foreign table")
                else:
                    string(v)
    require(databases == {r["dependency"] for r in tables.values()}, "database without tables")
    for op, slots in s["mapping"].items():
        fields(slots, ref["mapping"][op])
        for row in slots.values():
            fields(row, ("columns", "basis"))
            meaningful(row["basis"])
            require(type(row["columns"]) is dict, "column mapping")
            for t, names in row["columns"].items():
                cols = ids(names, "mapped columns")
                require(t in tables and tables[t]["dependency"] in s["routes"][op] and cols
                        and cols <= tables[t]["columns"].keys(), "unknown column mapping")
    validate_rows(ctx.snapshot, tables, True)
    validate_rows(s["after"], tables, False)
    ctx.integration_scope = s
    return s


def probes(s, snapshot):
    """Every obligation has a stable typed identity. Operators cannot drop generated tests."""
    rows = {}
    def add(action, check, subject="", fixed=None, **keys):
        identity = dict(action=action, check=check, subject=subject, **keys)
        key = "I-" + digest(identity)[:24]
        require(key not in rows, "duplicate integration obligation")
        rows[key] = dict(identity, expected=fixed, input={}, criterion="")
    add("prepare_environment", "isolation", fixed=dict(isolated=True, ready=True))
    add("verify_environment", "settings", fixed=s["settings"])
    add("prepare_snapshot", "before", fixed=snapshot)
    add("reconcile_data", "after", fixed=s["after"])
    add("restore_snapshot", "restored", fixed=snapshot)
    add("rollback", "baseline", fixed=dict(restored=True, pending=[]))
    add("cleanup", "residue", fixed=dict(remaining=[], unexpected_writes=[], unexpected_ddl=[], outbound=[]))
    for dep, r in sorted(s["dependencies"].items()):
        target = {k: r[k] for k in ("id", "version", "mode", "config")}
        add("verify_dependencies", "instance", dep, target, dependency=dep)
        for module in r["modules"]:
            add("verify_dependencies", "module", module, dependency=dep, module=module)
        action, checks = KINDS[r["kind"]]
        for check in checks:
            add(action, check, dep, dependency=dep)
        for fault in FAULTS:
            add("inject_faults", fault, dep, dependency=dep)
            add("verify_recovery", fault, dep, dependency=dep)
    for op, deps in sorted(s["routes"].items()):
        for dep, mode in sorted(deps.items()):
            add("verify_dependencies", "route", op, dependency=dep, operation=op, mode=mode)
    for name, r in s["supplemental"].items():
        add("verify_dependencies", "supplemental", name, operation=r["operation"],
            dependency=r["dependency"], mode=r["mode"])
    for table, r in sorted(s["tables"].items()):
        dest = dict(dependency=r["dependency"], table=table)
        add("verify_database", "table", table, {k: r[k] for k in ("columns", "constraints", "indexes", "relations")}, **dest)
        for part in ("columns", "indexes", "constraints", "relations"):
            for k, v in sorted(r[part].items()):
                add("verify_database", part, k, v, **dest)
        for pair in PAIRS:
            add("verify_compatibility", pair, table, **dest)
        if r["migration"]:
            for step in MIGRATION:
                add("verify_migration", step, table, **dest)
            add("rollback", "migration", table, **dest)
    return rows


def cases(ctx):
    required = probes(ctx.integration_scope, ctx.snapshot)
    actual = outside(ctx, POLICIES[1])
    fields(actual, required)
    for key, ref in required.items():
        row = actual[key]
        fields(row, ref)
        for k in ref.keys() - {"expected", "input", "criterion"}:
            same(row[k], ref[k], "integration probe " + key)
        meaningful(row["criterion"])
        require(type(row["input"]) is dict, "probe input")
        expected = row["expected"]
        if ref["expected"] is not None:
            same(expected, ref["expected"], "immutable integration oracle " + key)
        else:
            require(type(expected) is dict and expected and set(expected) - {"status", "pass", "ok", "success"},
                    "missing independent readback " + key)
        if row["check"] in ("route", "module"):
            target = ctx.integration_scope["dependencies"][row["dependency"]]
            for attr in ("id", "version", "mode"):
                same(expected.get(attr), target[attr], "unverified dependency " + attr)
            require(count(expected.get("calls"), 1), "missing real dependency call")
        if row["action"] == "inject_faults":
            fields(expected, ("fault", "accepted", "unknown", "commits"))
            require(expected["fault"] == row["check"] and type(expected["accepted"]) is bool
                    and type(expected["unknown"]) is bool and count(expected["commits"])
                    and expected["commits"] <= 1, "fault observation")
            if row["check"] == "disconnect-after-accept":
                require(expected["accepted"] and expected["unknown"], "missing ambiguous acceptance")
            if row["check"] == "reject":
                require(not expected["accepted"] and expected["commits"] == 0, "rejected write")
        if row["action"] == "verify_recovery":
            fields(expected, ("resolved", "commits", "pending"))
            require(expected["resolved"] is True and expected["pending"] == [] and
                    count(expected["commits"]) and expected["commits"] <= 1, "unresolved recovery")
    injected = {(r["dependency"], r["check"]): r["expected"] for r in actual.values()
                if r["action"] == "inject_faults"}
    for row in actual.values():
        if row["action"] == "verify_recovery":
            previous = injected[row["dependency"], row["check"]]
            commits = row["expected"]["commits"]
            require(previous["commits"] <= commits and (row["check"] != "reject" or commits == 0),
                    "recovery contradicts committed state")
    ctx.integration_cases = actual
    return actual


def plan(ctx, record, proof, previous):
    scope(ctx, proof)
    cases(ctx)
    ctx.integration_methods = instructions("G10", http=ctx.contract_http)
    final = ctx.batches[-1]
    same(record["version"], final.record["version"], "G09 candidate")
    ctx.integration_inputs = dict(seals={g: ctx.report[g]["seal"] for g in
                                  ("G03", "G04", "G05", "G06", "G07", "G08", "G09")},
                                  batches={v.wave["id"]: v.seal for v in ctx.batches},
                                  version=record["version"], environment=record["environment"],
                                  design=digest(ctx.design), contract=digest(ctx.contract_model),
                                  tests=digest(ctx.test_model), review=digest(ctx.test_review),
                                  source=final.composition["source"], scope=digest(ctx.integration_scope),
                                  cases=digest(ctx.integration_cases), methods=digest(ctx.integration_methods))
    return dict(policy=previous, inputs=ctx.integration_inputs)


def config(ctx):
    last = ctx.batches[-1]
    launch = batches.launcher(last)
    assets = {batches.prefix(last.wave["id"]) + k: batches.sha(v) for k, v in launch.items()}
    return dict(inputs=ctx.integration_inputs, runner=batches.prefix(last.wave["id"]), assets=assets,
                adapter=ctx.integration_scope["adapter_sha256"], snapshot=ctx.integration_scope["snapshot_sha256"],
                timeout=ctx.integration_scope["timeout"], cases=ctx.integration_cases, actions=ACTIONS)


def model_template(ctx):
    methods = {}
    for skill, spec in ctx.integration_methods.items():
        for k, sec in spec["sections"].items():
            methods[k] = dict(skill=skill, heading=sec["heading"], method_sha256=digest([spec["files"], sec]),
                              probe="", case="", anchor="", finding="")
    return dict(inputs=ctx.integration_inputs, methods=methods, limitations="", defects={},
                checks={k: dict(verification="", case="", anchor="") for k in ctx.integration_cases})


def validate_model(ctx, obj, results):
    ref = model_template(ctx)
    fields(obj, ref)
    same(obj["inputs"], ref["inputs"], "integration inputs")
    meaningful(obj["limitations"])
    last = ctx.batches[-1]
    def locate(row, key):
        probe = ctx.integration_cases[key]
        b = last.pilot["cases"][row["case"]]
        path, sep, line = string(row["anchor"]).rpartition("#L")
        require(sep and line.isascii() and line.isdigit() and path in last.archive, "integration source")
        lines = last.archive[path].decode("utf-8-sig").splitlines()
        require(0 < int(line) <= len(lines) and lines[int(line)-1].strip(), "integration line")
        owners = set(last.scope["files"][path]).intersection(b["tasks"])
        require(owners, "unrelated test and source")
        if "operation" in probe:
            same(b["operation"], probe["operation"], "integration operation")
        if "dependency" in probe:
            modules = ctx.integration_scope["dependencies"][probe["dependency"]]["modules"]
            require(any(ctx.design["tasks"][t]["module"] in modules for t in owners)
                    or b["operation"] in ctx.integration_scope["routes"] and
                    probe["dependency"] in ctx.integration_scope["routes"][b["operation"]], "unrelated dependency")
        if "module" in probe:
            require(probe["module"] in b["modules"] and any(ctx.design["tasks"][t]["module"] == probe["module"]
                    for t in owners), "unverified module")
    fields(obj["checks"], ref["checks"])
    for k, row in obj["checks"].items():
        fields(row, ref["checks"][k])
        meaningful(row["verification"])
        locate(row, k)
    fields(obj["methods"], ref["methods"])
    actions = {
        "dependency-integration-testing": ("verify_dependencies",),
        "database-compatibility-testing": ("verify_database", "verify_compatibility"),
        "middleware-integration-testing": ("verify_cache", "verify_messages", "verify_storage"),
        "external-service-contract-testing": ("verify_external_services",),
        "data-migration-validation": ("verify_migration", "reconcile_data", "restore_snapshot"),
        "fault-injection-testing": ("inject_faults", "verify_recovery"),
        "property-based-testing": ("verify_compatibility", "verify_recovery", "reconcile_data"),
        "api-to-testcase-generator": ("verify_dependencies", "verify_external_services"),
        "regression-impact-analysis": ("reconcile_data", "verify_recovery", "restore_snapshot"),
    }
    findings = set()
    for k, row in obj["methods"].items():
        fields(row, ref["methods"][k])
        for part in ("skill", "heading", "method_sha256"):
            same(row[part], ref["methods"][k][part], "integration method")
        allowed = [p for p, case in ctx.integration_cases.items() if case["action"] in actions[row["skill"]]]
        if not allowed:
            allowed = [p for p, case in ctx.integration_cases.items() if case["action"] == "verify_environment"]
        require(row["probe"] in allowed, "incorrect integration method binding")
        locate(row, row["probe"])
        meaningful(row["finding"])
        require(row["finding"].strip() not in findings, "duplicate integration finding")
        findings.add(row["finding"].strip())
    require(type(obj["defects"]) is dict, "missing defect register")
    for name, d in obj["defects"].items():
        string(name)
        fields(d, ("probe", "failure", "cause", "fix", "retest", "status"))
        meaningful(d["cause"])
        meaningful(d["fix"])
        require(d["status"] == "closed" and d["failure"] is not None and
                digest(d["failure"]) != digest(d["retest"]), "unresolved integration defect")
        same(d["retest"], results[d["probe"]], "defect retest")
    return obj

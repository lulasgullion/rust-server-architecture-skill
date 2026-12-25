"""Exercise the full gate chain with a local validator and synthetic service records."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_refactor as fx
from test_refactor import Audit, OP, PHASES, SCRIPTS, authority, initialize, read, route, save
from assistants import assistants, resolve
from field_cases import example_template, matrix, verify_value
from field_rules import CONTROLS, DOCUMENT, EXAMPLES, INVENTORY, trace_name
from field_sources import branches, openapi, variants, walk
from gate_checks import digest


def validator(value, limit=3):
    return len(value) <= limit


def source(root, payload, kind="schema"):
    rel = "evidence/contract.json"
    save(root / rel, payload)
    checksum = hashlib.sha256((root / rel).read_bytes()).hexdigest()
    save(authority(root) / "fields.json", {OP: [dict(
        kind=kind, location="message", file=rel, sha256=checksum, direction="request", outcome="",
        environments=["worker-a", "worker-b"], semantics="codepoints")]})


def raw_rules(root):
    from field_sources import inventory
    from gate_checks import Evidence
    policy = authority(root)
    return {INVENTORY: inventory(read(policy / "fields.json"), read(policy / "G02.json")["operations"],
                                 Evidence(root))}


def generate(root, action):
    cmd = [sys.executable, "-B", str(SCRIPTS / "refactor.py"), "fields", str(root), action]
    subprocess.run(cmd, check=True, capture_output=True)


def evaluate(rule, sample):
    v = sample["value"]
    if rule["direction"] == "response":
        ok = type(v) is bool
    else:
        ok = type(v) is str and validator(v)
    return dict(accepted=ok, code="OK" if ok else "INVALID", field="$", normalized=v,
                state=dict(outcome="done", message="ok" if ok else "bad", readback="unchanged"),
                effects=[])


def observed_chain(rules, rule_id, sample):
    rule = rules[rule_id]
    keys = []
    if rule["constraint"] == "profile":
        keys = [k for k, r in rules.items() if r["slot"] == rule["slot"] and k != rule_id]
    return [dict(rule=k, field="$", accepted=(not sample["present"] and k != rule_id)
                 or evaluate(rules[k], sample)["accepted"],
                 normalized=sample["value"]) for k in keys + [rule_id]]


def terminal(rule, sample):
    if rule["direction"] == "response":
        document = {"value": sample["value"]} if sample["present"] else {}
    else:
        document = {"value": evaluate(rule, sample)["accepted"]}
    return dict(document=document, metadata={})


def judgments(root, examples, rules):
    entries = {}
    for name, row in examples.items():
        sample = row["input"]
        key = row["branch"]["rule"]
        entries[name] = dict(input=digest(sample), branch=row["branch"], predicate="worker:3",
                             matched=True, decision=evaluate(rules[key], sample),
                             events=observed_chain(rules, key, sample), output=terminal(rules[key], sample))
    for name, entry in entries.items():
        branch = entry["branch"]
        target = rules[branch["rule"]]
        entry.update(native={}, control=None)
        if not entry["decision"]["accepted"]:
            positive = next(k for k, other in entries.items() if other["decision"]["accepted"]
                            and other["branch"]["environment"] == branch["environment"]
                            and rules[other["branch"]["rule"]]["slot"] == target["slot"])
            entry["control"] = dict(positive=positive, rule=branch["rule"], peers=digest({}), code="INVALID")
    return fx.export(root, "evidence/judge.json", dict(engine="worker", version="1",
                     source="worker:1", observations=entries))


def probes(root, gate, phase, record):
    examples = read(root / EXAMPLES)
    rules = read(root / INVENTORY)
    cases = {row["id"]: row for row in fx.CASES if row["id"] in examples}
    if gate == "G07" and phase == "final":
        controls = {}
        for case in cases.values():
            if not case["expected"]["accepted"]:
                controls[case["rule"]] = dict(
                    case=case["id"], version=record["version"], run_id=record["run_id"],
                    input_sha256=case["input"], original=case["expected"],
                    mutant=dict(field="$", accepted=True))
        invocations, builds = {}, {}
        for rule, item in controls.items():
            item["executions"] = {}
            for side in ("original", "mutant"):
                result = {k: item[k] for k in ("case", "run_id", "version", "input_sha256")}
                result.update(rule=rule, artifact=digest([side, rule]), invocation=rule + side,
                              observed=item[side])
                builds[result["artifact"]] = [] if side == "original" else [rule]
                invocations[result["invocation"]] = dict(result, side=side, changed=builds[result["artifact"]])
                item["executions"][side] = fx.export(root, "evidence/" + rule + side + ".json", result)
        save(root / "evidence/mutation-runs.json", dict(run_id=record["run_id"], version=record["version"],
                                                       invocations=invocations, artifacts=builds))
        save(root / CONTROLS, controls)
    if not "G08" <= gate <= "G14":
        return
    data = {}
    for run in record["runs"]:
        name = run["id"]
        if name not in cases:
            continue
        case = cases[name]
        sample = examples[name]["input"]
        rule = rules[case["rule"]]
        result = evaluate(rule, sample)
        accept = result["accepted"]
        mode = "mutation" if rule["direction"] == "response" and not accept else "live"
        wire = dict(direction=rule["direction"], outcome="done", location="message", path="$",
                    mode=mode, present=sample["present"], value=sample["value"])
        data[name] = dict(trace_id=record["run_id"] + name, run_id=record["run_id"],
                          version=record["version"], subject=OP, environment=case["environment"],
                          variant=case["variant"], input_sha256=digest(sample), result=result, wire=wire,
                          events=observed_chain(rules, case["rule"], sample))
    if data:
        log = root / f"evidence/{gate}-{phase}.txt"
        raw = read(log)
        judged = read(root / "evidence/judge.json")["observations"]
        for name in data:
            raw[name]["control"] = judged[name]["control"]
            raw[name]["trace_id"] = data[name]["trace_id"]
            raw[name]["chain_sha256"] = digest(data[name])
            wire = data[name]["wire"]
            raw[name]["emission"] = terminal(rules[cases[name]["rule"]], examples[name]["input"])
            if wire["direction"] == "response":
                raw[name]["output"] = dict(outcome="done", mode=wire["mode"], location="message",
                                           document={"value": wire["value"]} if wire["present"] else {},
                                           indices=[])
        save(log, raw)
        save(root / trace_name(gate, phase), data)


class FullFields(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = cls.root = Path(tmp.name) / "record"
        initialize(root, "G14", "test", "events", "worker")
        source(root, {"maxLength": 3})
        fx.complete(root, route("G14")[:3])
        pol = authority(root) / "fields.json"
        policy = read(pol)
        rel = "evidence/result.json"
        save(root / rel, {"type": "boolean"})
        policy[OP].append(dict(policy[OP][0], file=rel, direction="response", outcome="done",
                               sha256=hashlib.sha256((root / rel).read_bytes()).hexdigest()))
        save(pol, policy)
        fx.api(root)
        fx.fill(root, "G04", "plan")
        generate(root, "discover")
        generate(root, "extract")
        generate(root, "examples")
        rules = read(root / INVENTORY)
        examples = read(root / EXAMPLES)
        for name, row in examples.items():
            rule = rules[row["branch"]["rule"]]
            variant = row["branch"]["variant"]
            response = rule["direction"] == "response"
            sample = row["input"]
            sample["context"].update(condition=variant)
            values = {"at": "abc", "below": "ab", "above": "abcd", "is-boolean": True,
                      "wrong-type": 5, "present": True if response else "ok", "wrong-kind": 42,
                      "unicode-text": "汉字", "leading-space": " x", "trailing-space": "x ",
                      "text-boolean": "true", "numeric-boolean": 1}
            if variant in values:
                sample["value"] = values[variant]
            row["expected"] = evaluate(rule, sample)
            if response and not row["expected"]["accepted"]:
                cls.mutant = name
        save(root / EXAMPLES, examples)
        save(authority(root) / "oracles.json", {key: digest(row) for key, row in examples.items()})
        save(authority(root) / "judgments.json", judgments(root, examples, rules))
        generate(root, "render")
        rows = json.loads((root / "field-matrix.json").read_text(encoding="utf-8"))
        cls.name = rows[0]["id"]
        with patch.object(fx, "CASES", [{k: v for k, v in row.items() if k != "gate"}
                                        for row in rows] + fx.CASES):
            for gate in route("G14")[3:]:
                for phase in PHASES:
                    fx.fill(root, gate, phase)
                    if phase in ("interim", "final"):
                        probes(root, gate, phase, read(root / gate / (phase + ".json")))
                        fx.runtime_fixture.capture(root, gate, phase, read(root / gate / (phase + ".json")))
                    fx.seal(root, gate, phase)

    def test_full_report_and_recovery(self):
        result = Audit(self.root).run()
        self.assertTrue(result["ready_for_release"])
        cov = result["field_coverage"]
        self.assertEqual(cov["required"], 60)
        sections = cov["executions"]["G14"]["segments"]
        self.assertEqual(sections["direction/request"]["passed"], 38)
        self.assertEqual(sections["direction/response"]["passed"], 22)
        self.assertGreater(sections["response/mutation"]["passed"], 0)
        self.assertGreater(sections["response/live"]["passed"], 0)
        for gate in ("G09", "G10", "G11", "G12", "G14"):
            summary = cov["executions"][gate]
            self.assertEqual(summary["complete_rules"], 4)
            for key in ("executed", "hit", "passed"):
                self.assertEqual(summary[key]["percent"], 100)
        self.assertEqual(cov["executions"]["G08"]["passed"]["count"], 1)
        self.assertEqual(read(self.root / "G16/final.json")["recovered"]["G03"]["field_coverage"], cov)

    def reject(self, gate, path, mutate, message):
        file = self.root / path
        saved = file.read_bytes()
        try:
            if path == DOCUMENT:
                file.write_bytes(saved[:-5])
            else:
                data = read(file)
                mutate(data)
                save(file, data)
            report = Audit(self.root).run()
            self.assertFalse(report["ready_for_release"])
            self.assertIn(message, report["gates"][gate]["error"])
            cov = report["field_coverage"]
            if message in ("source hash", "contradicts wire type") or (message == "missing" and gate == "G03"):
                self.assertEqual(cov["status"], "UNKNOWN")
                self.assertIsNone(cov["required"])
            else:
                self.assertEqual(cov["executions"]["G14"]["passed"]["count"], 0)
        finally:
            file.write_bytes(saved)

    def test_inventory_policy_and_document_cannot_shrink(self):
        self.reject("G03", INVENTORY, lambda d: d.clear(), "field inventory")
        self.reject("G03", "evidence/contract.json", lambda d: d.update(maxLength=9), "source hash")
        self.reject("G04", authority(self.root) / "G04.json",
                    lambda d: d["requirements"].pop(0), "field requirements")
        self.reject("G05", EXAMPLES, lambda d: d.pop(self.name), "missing")
        self.reject("G05", authority(self.root) / "oracles.json", lambda d: d.clear(), "oracle")
        self.reject("G05", DOCUMENT, None, "API document")
        self.reject("G06", "G06/plan.json", lambda d: d["matrix"][0].update(input="x"), "case matrix")
        self.reject("G07", CONTROLS, lambda d: next(iter(d.values()))["mutant"].update(accepted=False),
                    "surviving")

    def test_no_inferred_or_reused_hits(self):
        for key, wrong, msg in [
                ("events", [], "validator hit"), ("version", "other", "trace version"),
                ("input_sha256", "other", "trace input"), ("result", {"code": "OK"}, "readback"),
                ("events", [{"rule": "upstream"}], "validator hit"),
                ("trace_id", "unlinked", "raw trace ID"),
                ("trace_id", "G14-interim" + self.name, "reused field trace")]:
            with self.subTest(key=key):
                self.reject("G14", trace_name("G14", "final"),
                            lambda d: d[self.name].update({key: wrong}), msg)

    def test_raw_output_cannot_drift(self):
        self.reject("G14", "evidence/G14-final.txt",
                    lambda d: d[self.mutant]["output"].update(document={"value": "forged"}),
                    "raw response value")

    def test_response_mutation_cannot_claim_live(self):
        self.reject("G14", trace_name("G14", "final"),
                    lambda d: d[self.mutant]["wire"].update(mode="live"), "wire field readback")

    def test_v17_regression_document_event_and_receipt(self):
        self.reject("G03", authority(self.root) / "api.json",
                    lambda d: next(m for m in d[OP]["fields"].values()
                                   if m["direction"] == "request").update(description="this input is an integer"),
                    "contradicts wire type")
        rules = read(self.root / INVENTORY)
        reply = next(k for k, r in rules.items() if r["direction"] == "response")
        def cross(data):
            accepted = next(t for t in data.values() if t["wire"]["direction"] == "request"
                            and t["result"]["accepted"])
            accepted["events"].insert(0, dict(rule=reply, field="$", accepted=False, normalized=None))
        self.reject("G14", trace_name("G14", "final"), cross, "direction order")
        path = self.root / "G16/collect.json"
        original = path.read_bytes()
        try:
            obj = read(path)
            obj["open_items"].append(dict(id="G14", owner="qa", impact="required output unverified",
                                          resume="repeat", blocking=True, gate="G14",
                                          obligations=[self.name], due="before release"))
            save(path, obj)
            result = Audit(self.root).run()
            self.assertIn("blockers", result["gates"]["G16"]["error"])
            self.assertFalse(result["ready_for_release"])
            # Re-seal a fresh collection, not merely a stale-file check.
            lock = self.root / "G16/collect.lock.json"
            old_lock = lock.read_bytes()
            saved = {p: p.read_bytes() for p in (self.root / "evidence/G16-deliveries.json",
                     self.root / "evidence/G16-review.json", authority(self.root) / "accept-G16.json")}
            try:
                lock.unlink()
                obj["blockers"] = ["G14"]
                fx.approve(self.root, "G16", obj)
                save(path, obj)
                self.assertFalse(Audit(self.root).run(("G16", "collect"))["scope_complete"])
                result = Audit(self.root).run()
                self.assertEqual(result["release_blockers"], ["G14"])
                self.assertEqual(result["gates"]["G16"]["status"], "PASS")
                self.assertFalse(result["ready_for_release"])
            finally:
                lock.write_bytes(old_lock)
                for p, data in saved.items():
                    p.write_bytes(data)
        finally:
            path.write_bytes(original)

    def test_independent_sources_and_complete_response(self):
        self.reject("G03", authority(self.root) / "review.json", lambda d: d.clear(), "missing")
        self.reject("G05", "evidence/judge.json", lambda d: d["observations"].clear(), "evidence pin")
        self.reject("G14", "evidence/G14-final.txt",
                    lambda d: d[self.name]["emission"].update(metadata={"unexpected": 1}),
                    "full terminal")
        self.reject("G07", CONTROLS, lambda d: next(iter(d.values()))["executions"].clear(), "missing")

    def test_hits_survive_failed_assertion_without_release_credit(self):
        log = self.root / "G14/final.json"
        lock = self.root / "G14/final.lock.json"
        original, seal = log.read_bytes(), lock.read_bytes()
        try:
            doc = read(log)
            next(r for r in doc["runs"] if r["id"] == self.name)["status"] = "FAIL"
            save(log, doc)
            lock.unlink()
            result = Audit(self.root).run()
            metrics = result["field_coverage"]["executions"]["G14"]
            self.assertIn(self.name, metrics["failed"])
            self.assertNotIn(self.name, metrics["hit"]["missing"])
            self.assertIn(self.name, metrics["passed"]["missing"])
            self.assertFalse(result["ready_for_release"])
        finally:
            log.write_bytes(original)
            lock.write_bytes(seal)

    def test_full_scope_cannot_defer_cases_or_slots(self):
        from gate_checks import Evidence, validate_receipt
        policy = authority(self.root) / "deferred.json"
        saved = policy.read_bytes()
        ctx = Audit(self.root)
        ctx.run()
        slot = next(iter(ctx.contracts[OP]["fields"]))
        try:
            for obligation in ("C1", slot, "G14", self.name, "unmapped"):
                with self.subTest(obligation=obligation):
                    item = dict(id="later", owner="reviewer", impact="open issue", resume="repeat",
                                blocking=False, gate="G14", obligations=[obligation], due="next revision")
                    save(policy, {"later": dict(reviewer="signed", basis="postpone", issue=digest(item))})
                    receipt = read(self.root / "G16/collect.json")
                    receipt["open_items"] = [item]
                    with self.assertRaisesRegex(ValueError, "cannot defer"):
                        validate_receipt("G16", receipt, Evidence(self.root), ctx)
        finally:
            policy.write_bytes(saved)

    def test_extra_raw_attempt(self):
        def extra(data):
            data["extra-attempt"] = dict(data["C1"], actual="FAILED")
        self.reject("G14", "evidence/G14-final.txt", extra, "raw attempt")

    def test_jointly_wrong_oracle_and_input(self):
        paths = [self.root / EXAMPLES, self.root / "evidence/judge.json",
                 authority(self.root) / "judgments.json", authority(self.root) / "oracles.json"]
        saved = {p: p.read_bytes() for p in paths}
        for mode in ("TYPE", "BOUND", "CONTROL"):
            with self.subTest(mode=mode):
                try:
                    examples = read(paths[0])
                    entries = read(paths[1])
                    row_id = next(k for k, row in examples.items()
                                  if row["branch"]["variant"] == "unicode-text")
                    row = examples[row_id]
                    observed = entries["observations"][row_id]
                    if mode == "BOUND":
                        row["input"]["value"] = row["expected"]["normalized"] = "甲乙丙丁"
                        observed.update(input=digest(row["input"]), decision=row["expected"])
                        for event in observed["events"]:
                            event["normalized"] = row["input"]["value"]
                        save(paths[0], examples)
                        save(paths[3], {k: digest(v) for k, v in examples.items()})
                        error = "accepted sample violates"
                    elif mode == "TYPE":
                        observed["output"]["document"]["value"] = 42
                        error = "terminal model violation"
                    else:
                        target = next(v for v in entries["observations"].values() if v["control"])
                        target["control"]["peers"] = digest(["different"])
                        error = "non-target input changed"
                    save(paths[2], fx.export(self.root, "evidence/judge.json", entries))
                    result = Audit(self.root).run()
                    self.assertFalse(result["ready_for_release"])
                    self.assertIn(error, result["gates"]["G05"]["error"])
                finally:
                    for path, data in saved.items():
                        path.write_bytes(data)

    def test_operation_terminal_and_stale_execution(self):
        self.reject("G14", "evidence/G14-final.txt",
                    lambda log: log["C1"]["emission"].update(document={"value": 42}),
                    "terminal model violation")
        self.reject("G14", "evidence/G14-final.txt",
                    lambda log: log["C1"].update(binding=log["C3"]["binding"]), "attempt binding")

    def test_unreported_mutation_child(self):
        self.reject("G07", "evidence/mutation-runs.json", lambda log: log["invocations"].update(extra={}),
                    "mutation child execution log")

    def test_shared_mutation_process(self):
        p = self.root / CONTROLS
        controls = read(p)
        saved = {p: p.read_bytes()}
        try:
            for item in controls.values():
                for side, ref in item["executions"].items():
                    path = self.root / ref["file"]
                    saved[path] = path.read_bytes()
                    row = dict(read(path), invocation="common-" + side, artifact=digest([side]))
                    item["executions"][side] = fx.export(self.root, ref["file"], row)
            save(p, controls)
            self.assertIn("reused mutation", Audit(self.root).run()["gates"]["G07"]["error"])
        finally:
            for path, data in saved.items():
                path.write_bytes(data)

    def test_cli_does_not_overwrite(self):
        with self.assertRaises(subprocess.CalledProcessError):
            generate(self.root, "examples")


class Extractor(unittest.TestCase):
    def test_openapi_nested_format_and_pattern(self):
        value = {"type": "string", "minLength": 5, "maxLength": 100, "format": "uri",
                 "pattern": "^https://"}
        body = {"required": True, "content": {"application/json": {"schema": {
            "type": "array", "items": {"$ref": "#/components/schemas/Probe"}}}}}
        doc = {"openapi": "3.1.0", "paths": {"/probe/{id}": {
            "parameters": [{"name": "id", "in": "path", "schema": {"type": "integer"}}],
            "post": {"operationId": "update", "requestBody": body}}},
            "components": {"schemas": {"Probe": {"type": "object", "required": ["value"],
                                                 "properties": {"value": value}}}}}
        found = {}
        openapi(doc, "update", lambda p, k, v, b: found.update({(p, k): b}))
        keys = {k: b for (p, k), b in found.items() if p.endswith("/*/value")}
        self.assertEqual(set(keys), set(value) | {"required"})
        self.assertEqual(keys["maxLength"], {"below": True, "at": True, "above": False})
        self.assertIn("null-value", keys["type"])
        self.assertEqual(len(keys["pattern"]), 4)
        self.assertIn(("POST /probe/{id}/path/id", "required"), found)
        with self.assertRaisesRegex(ValueError, "operationId"):
            openapi(doc, "other", None)

    def test_unknown_or_recursive_constraints_stop(self):
        for doc in [{"oneOf": []}, {"type": "string", "x-extra": "abc"},
                    {"$ref": "external"}, {"$defs": {"x": {"$ref": "#/$defs/x"}}, "$ref": "#/$defs/x"}]:
            with self.assertRaises(ValueError):
                walk(doc, doc, "$", lambda *args: None)

    def test_adjacent_bounds_and_type(self):
        for name, cap, variant, value in [("minLength", 5, "below", "a"),
                                           ("maximum", 7, "above", 9),
                                           ("type", "number", "wrong-type", 1),
                                           ("enum", ["a"], "outside", "a")]:
            rule = dict(constraint=name, value=cap, source={"kind": "schema"})
            with self.assertRaises(ValueError):
                verify_value(rule, variant, dict(present=True, value=value, context={}), False)
        self.assertFalse(variants("exclusiveMinimum", 1)["at"])
        self.assertNotIn("below", variants("minItems", 0))

    def test_format_annotation_is_not_an_assertion(self):
        from field_rules import artifacts
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "record"
            initialize(root, "G03", "sample", "queue", "worker")
            fx.fill(root, "G02", "plan")
            source(root, {"format": "uri", "pattern": "^https://", "maxLength": 64})
            policy = authority(root) / "fields.json"
            spec = read(policy)
            runtime = dict(engine="validator", version="2", flags=[], matching="search",
                           unit="codepoints", normalization="trim")
            spec[OP][0]["semantics"] = runtime
            save(policy, spec)
            with self.assertRaisesRegex(ValueError, "format assertion"):
                raw_rules(root)
            runtime["format_mode"] = "assertion"
            save(policy, spec)
            inv = raw_rules(root)[INVENTORY]
            self.assertEqual(len(inv), 3)
            self.assertEqual(len(branches(inv)), 18)

    def test_native_constraints(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "record"
            initialize(root, "G03", "sample", "queue", "worker")
            fx.fill(root, "G02", "plan")
            doc = dict(subject=OP, rules=[dict(path="$/bounds", constraint="paired-bounds",
                value="both or neither", variants=dict(both=True, neither=True, partial=False),
                anchor="validator:42")])
            source(root, doc, "native")
            rules = raw_rules(root)[INVENTORY]
            required = branches(rules)
            self.assertEqual(len(required), 6)
            examples = example_template(required)
            for item in examples.values():
                item["input"]["value"] = item["branch"]["variant"]
                item["expected"].update(state={}, field="$/bounds", code="checked")
            self.assertEqual(len(matrix(rules, required, examples)), 6)
            doc["rules"][0]["variants"].pop("partial")
            source(root, doc, "native")
            with self.assertRaisesRegex(ValueError, "negative"):
                raw_rules(root)

    def test_assist_cli_success_and_protocol_filter(self):
        command = [sys.executable, "-B", str(SCRIPTS / "refactor.py"), "assist", "G06"]
        for args, count in [([], 2), (["--non-http"], 2)]:
            result = subprocess.run(command + args, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(json.loads(result.stdout)), count)

    def test_offline_fallback_and_file_pin(self):
        routes = assistants(route("G14"), roots=[])
        self.assertEqual(len(routes), 23)
        self.assertEqual([r["mode"] for r in routes].count("missing"), 23)
        self.assertTrue(all(r["mode"] == ("missing" if r["required"] else "builtin") and r["task"]
                            for r in routes))
        self.assertEqual(len(assistants(route("G14"), http=False, roots=[])), 22)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "guide" / "SKILL.md"
            path.parent.mkdir()
            path.write_bytes(b"test\r\n")
            spec = dict(id="guide", files={"SKILL.md": fx.content_hash("test\n")})
            self.assertEqual(resolve(spec, [root]), [str(path.resolve())])
            path.write_bytes(b"changed")
            self.assertFalse(resolve(spec, [root]))

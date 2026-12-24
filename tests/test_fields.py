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
        kind=kind, location="message", file=rel, sha256=checksum,
        environments=["worker-a", "worker-b"], semantics="Unicode code points after decoding")]})


def generate(root, action):
    cmd = [sys.executable, "-B", str(SCRIPTS / "refactor.py"), "fields", str(root), action]
    subprocess.run(cmd, check=True, capture_output=True)


def probes(root, gate, phase, record):
    examples = read(root / EXAMPLES)
    cases = {row["id"]: row for row in fx.CASES if row["id"] in examples}
    if gate == "G07" and phase == "final":
        case = next(c for c in cases.values() if not c["expected"]["accepted"])
        value = examples[case["id"]]["input"]["value"]
        save(root / CONTROLS, {case["rule"]: dict(
            case=case["id"], version=record["version"], run_id=record["run_id"],
            input_sha256=case["input"], original=case["expected"],
            mutant=dict(field="$", accepted=validator(value, 4)))})
    if not "G08" <= gate <= "G14":
        return
    data = {}
    for run in record["runs"]:
        name = run["id"]
        if name not in cases:
            continue
        case = cases[name]
        sample = examples[name]["input"]
        value = sample["value"]
        accept = validator(value)
        result = dict(accepted=accept, code="OK" if accept else "LONG", field="$",
                      normalized=value, state="unchanged", effects=[])
        data[name] = dict(trace_id=record["run_id"] + name, run_id=record["run_id"],
                          version=record["version"], subject=OP, environment=case["environment"],
                          variant=case["variant"], input_sha256=digest(sample), result=result,
                          events=[dict(rule=case["rule"], field="$", accepted=accept, normalized=value)])
    if data:
        log = root / f"evidence/{gate}-{phase}.txt"
        raw = read(log)
        for name in data:
            raw[name]["trace_id"] = data[name]["trace_id"]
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
        fx.fill(root, "G04", "plan")
        generate(root, "extract")
        generate(root, "examples")
        examples = read(root / EXAMPLES)
        for row in examples.values():
            value = {"at": "abc", "below": "ab", "above": "abcd"}[row["branch"]["variant"]]
            row["input"]["value"] = value
            row["expected"].update(field="$", normalized=value, state="unchanged",
                                   code="LONG" if len(value) == 4 else "OK")
        save(root / EXAMPLES, examples)
        save(authority(root) / "oracles.json", {key: digest(row) for key, row in examples.items()})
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
                    Audit(root).run((gate, phase))

    def test_full_report_and_recovery(self):
        result = Audit(self.root).run()
        self.assertTrue(result["ready_for_release"])
        cov = result["field_coverage"]
        self.assertEqual(cov["required"], 6)
        for gate in ("G09", "G11", "G12", "G14"):
            summary = cov["executions"][gate]
            self.assertEqual(summary["complete_rules"], 1)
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
            if message == "source hash":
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

    def test_cli_does_not_overwrite(self):
        with self.assertRaises(subprocess.CalledProcessError):
            generate(self.root, "examples")


class Extractor(unittest.TestCase):
    def test_openapi_nested_email(self):
        email = {"type": "string", "minLength": 5, "maxLength": 100, "format": "email",
                 "pattern": "@example[.]org$"}
        body = {"required": True, "content": {"application/json": {"schema": {
            "type": "array", "items": {"$ref": "#/components/schemas/Address"}}}}}
        doc = {"openapi": "3.1.0", "paths": {"/addresses/{id}": {
            "parameters": [{"name": "id", "in": "path", "schema": {"type": "integer"}}],
            "post": {"operationId": "update", "requestBody": body}}},
            "components": {"schemas": {"Address": {"type": "object", "required": ["email"],
                                                   "properties": {"email": email}}}}}
        found = {}
        openapi(doc, "update", lambda p, k, v, b: found.update({(p, k): b}))
        keys = {k: b for (p, k), b in found.items() if p.endswith("/*/email")}
        self.assertEqual(set(keys), set(email) | {"required"})
        self.assertEqual(keys["maxLength"], {"below": True, "at": True, "above": False})
        self.assertIn("null-value", keys["type"])
        self.assertEqual(len(keys["pattern"]), 4)
        self.assertIn(("POST /addresses/{id}/path/id", "required"), found)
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
            source(root, {"format": "email", "pattern": "@example[.]org$", "maxLength": 64})
            policy = authority(root) / "fields.json"
            spec = read(policy)
            runtime = dict(engine="validator", version="2", flags=[], matching="search",
                           unit="codepoints", normalization="trim")
            spec[OP][0]["semantics"] = runtime
            save(policy, spec)
            with self.assertRaisesRegex(ValueError, "format assertion"):
                artifacts(Audit(root), "extract")
            runtime["format_mode"] = "assertion"
            save(policy, spec)
            inv = artifacts(Audit(root), "extract")[INVENTORY]
            self.assertEqual(len(inv), 3)
            self.assertEqual(len(branches(inv)), 18)

    def test_native_constraints(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "record"
            initialize(root, "G03", "sample", "queue", "worker")
            fx.fill(root, "G02", "plan")
            doc = dict(subject=OP, rules=[dict(path="event.region", constraint="region-pair",
                value="both or neither", variants=dict(both=True, neither=True, partial=False),
                anchor="validator:42")])
            source(root, doc, "native")
            from field_rules import artifacts
            rules = artifacts(Audit(root), "extract")[INVENTORY]
            required = branches(rules)
            self.assertEqual(len(required), 6)
            examples = example_template(required)
            for item in examples.values():
                item["input"]["value"] = item["branch"]["variant"]
                item["expected"].update(state={}, field="event.region", code="checked")
            self.assertEqual(len(matrix(rules, required, examples)), 6)
            doc["rules"][0]["variants"].pop("partial")
            source(root, doc, "native")
            with self.assertRaisesRegex(ValueError, "negative"):
                artifacts(Audit(root), "extract")

    def test_assist_cli_success_and_protocol_filter(self):
        command = [sys.executable, "-B", str(SCRIPTS / "refactor.py"), "assist", "G06"]
        for args, count in [([], 2), (["--non-http"], 1)]:
            result = subprocess.run(command + args, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(json.loads(result.stdout)), count)

    def test_offline_fallback_and_file_pin(self):
        routes = assistants(route("G14"), roots=[])
        self.assertEqual(len(routes), 6)
        self.assertTrue(all(r["mode"] == "builtin" and r["task"] for r in routes))
        self.assertEqual(len(assistants(route("G14"), http=False, roots=[])), 4)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "guide" / "SKILL.md"
            path.parent.mkdir()
            path.write_bytes(b"test\r\n")
            spec = dict(id="guide", files={"SKILL.md": fx.content_hash("test\n")})
            self.assertEqual(resolve(spec, [root]), [str(path.resolve())])
            path.write_bytes(b"changed")
            self.assertFalse(resolve(spec, [root]))

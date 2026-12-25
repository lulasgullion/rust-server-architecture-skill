"""Checks of the public contract interface with synthetic HTTP and native sources."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import test_refactor as fx
from test_fields import OP, source
from api_contracts import (PROFILES, bind, draft, scenarios, verify_contract_case,
                           verify_output, verify_profile, verify_trace)
from field_cases import verify_value
from field_sources import branches, inventory
from gate_checks import Evidence, read


class ApiContract(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name) / "test"
        fx.initialize(self.root, "G14", "demo", "HTTP", "worker")
        fx.fill(self.root, "G02", "plan")
        self.policy = fx.authority(self.root)
        self.groups = read(self.policy / "G02.json")["operations"]
        self.proof = Evidence(self.root)

    def http(self):
        value = {"type": "string", "format": "uri", "maxLength": 40, "pattern": "^https://"}
        body = {"type": "object", "required": ["value"], "properties": {"value": value}}
        op = {"operationId": OP, "requestBody": {"content": {"application/json": {"schema": body}}},
              "responses": {
                  "200": {"description": "OK", "headers": {"X-Count": {"schema": {"type": "integer"}}},
                          "content": {"application/json": {"schema": {"type": "array",
                              "items": {"type": "object", "properties": {"ok": {"type": "boolean"}}}}}}},
                  "422": {"description": "error", "content": {"application/json": {"schema": {
                      "type": "object", "properties": {"code": {"enum": ["bad", "denied"]}}}}}},
                  "204": {"description": "no content"}}}
        source(self.root, {"openapi": "3.1.0", "paths": {"/probe": {"post": op}}}, "openapi")
        policy = read(self.policy / "fields.json")
        item = policy[OP][0]
        del item["direction"], item["outcome"]
        item["semantics"] = dict(engine="validator", version="1", flags=[], matching="search",
                                 format_mode="assertion", unit="codepoints", normalization="trim")
        fx.save(self.policy / "fields.json", policy)
        rules = inventory(policy, self.groups, self.proof)
        spec = draft(policy, rules)
        return rules, policy, spec

    def test_names_do_not_define_semantics_and_secrets_remain_protected(self):
        from api_contracts import expand
        source(self.root, {"type": "object", "properties": {
            "url": {"type": "string"}, "fileId": {"type": "string"},
            "count": {"type": "integer"}, "newPassword": {"type": "string"},
            "key": {"type": "string", "format": "uuid"},
        }})
        policy = read(self.policy / "fields.json")
        policy[OP][0]["semantics"] = dict(engine="validator", version="1", flags=[],
                                          matching="assertion", unit="codepoints", normalization="none")
        rules = inventory(policy, self.groups, self.proof)
        spec = draft(policy, rules)
        fields = {f["path"].split("/")[-1]: f for f in spec[OP]["fields"].values()}
        for key in ("url", "fileId", "count"):
            self.assertEqual(fields[key]["profiles"], [])
            self.assertIn("preconditions", fields[key])
        self.assertEqual(fields["key"]["profiles"], ["id"])
        self.assertEqual(fields["newPassword"]["profiles"], ["password"])
        fields["count"]["profiles"] = ["integer"]
        expand(spec, rules)
        self.assertIn("fractional", fields["count"]["checks"])
        self.assertNotIn("fractional", fields["fileId"]["checks"])

    def test_resource_checks_require_an_explicit_reference(self):
        from api_contracts import expand
        source(self.root, {"type": "string", "format": "uuid"})
        policy = read(self.policy / "fields.json")
        policy[OP][0]["semantics"] = dict(engine="validator", version="1", flags=[],
                                          matching="assertion", unit="codepoints", normalization="none")
        fx.save(self.policy / "fields.json", policy)
        rules = inventory(policy, self.groups, self.proof)
        fx.api(self.root)
        contract = read(self.policy / "api.json")
        field = next(iter(contract[OP]["fields"].values()))
        field["checks"]["valid-id"] = True
        self.assertIn("malformed-id", field["checks"])
        required = {"missing-id", "wrong-owner", "unauthorized"}
        self.assertTrue(required.isdisjoint(field["checks"]))
        bind(policy, dict(rules), contract, self.proof)
        field["profiles"].append("reference")
        with self.assertRaisesRegex(ValueError, "wrong-owner"):
            bind(policy, dict(rules), contract, self.proof)
        expand(contract, rules)
        for variant in required:
            self.assertIsNone(field["checks"][variant])
            field["checks"][variant] = False
        bind(policy, dict(rules), contract, self.proof)

    def test_format_profiles_do_not_depend_on_the_field_name(self):
        from api_contracts import inferred
        for kind in ("email", "idn-email"):
            rule = dict(path="$/value", source=dict(kind="schema"), value=kind)
            self.assertEqual(inferred({"format": rule}), (["string"], ["email"]))

    def test_unknown_profile_requires_native_rules(self):
        from api_contracts import expand
        rules, _, spec = self.http()
        field = next(iter(spec[OP]["fields"].values()))
        field["profiles"].append("custom")
        with self.assertRaisesRegex(ValueError, "native rules"):
            expand(spec, rules)

    def test_response_headers_nested_arrays_and_statuses(self):
        rules, _, spec = self.http()
        self.assertEqual(set(spec[OP]["outcomes"]), {"200", "204", "422"})
        self.assertTrue(any("/header/X-Count" in r["path"] for r in rules.values()))
        rule = next(r for r in rules.values() if r["path"].endswith("/*/ok"))
        raw = dict(document={"value": [{"ok": True}, {"ok": False}]}, mode="live",
                   location="message", outcome="200", indices=[1])
        expected = dict(accepted=True, state=dict(outcome="200"))
        sample = dict(present=True, value=False, context=dict(indices=[1]))
        verify_output(rule, raw, sample, expected)
        for indices in ([0], [2], [-1], [], [1, 0]):
            with self.assertRaises(ValueError):
                verify_output(rule, dict(raw, indices=indices), sample, expected)
        empty = next(r for r in rules.values() if r["outcome"] == "204")
        self.assertEqual(empty["variants"], {"absent": True, "unexpected": False})
        with self.assertRaises(ValueError):
            verify_value(empty, "absent", dict(present=True, value=None, context={}), True)

    def test_response_or_specialist_omission(self):
        rules, policy, spec = self.http()
        item = spec[OP]
        item.update({k: "demo" for k, v in item.items() if v == ""})
        item["outcomes"] = dict.fromkeys(item["outcomes"], "terminal")
        for field in item["fields"].values():
            field.update({k: "reviewed-" + k for k, v in field.items() if v == "" and k != "outcome"})
            if not field["types"]:
                field["types"] = ["string"]
                field["checks"] = dict.fromkeys(scenarios(["string"], field["profiles"], {}))
            for key in field["checks"]:
                field["checks"][key] = key == "present"
        bind(policy, dict(rules), spec, self.proof)
        url = next(f for f in item["fields"].values() if "url" in f["profiles"])
        self.assertIn("priority", url["checks"])
        url["checks"].pop("scheme")
        with self.assertRaisesRegex(ValueError, "scheme"):
            bind(policy, dict(rules), spec, self.proof)
        url["checks"]["scheme"] = False
        item["outcomes"].pop("422")
        with self.assertRaisesRegex(ValueError, "422"):
            bind(policy, dict(rules), spec, self.proof)

    def test_additional_profile_and_competing_errors(self):
        from api_contracts import expand
        rules, _, spec = self.http()
        field = next(item for item in spec[OP]["fields"].values() if "url" in item["profiles"])
        field["profiles"].append("name")
        field["conflicts"]["limits"] = ["maxLength", "format"]
        expand(spec, rules)
        self.assertIsNone(field["checks"]["reserved-name"])
        self.assertFalse(field["checks"]["priority-limits"])

    def test_absence_needs_proof(self):
        source(self.root, {"type": "string"})
        policy = read(self.policy / "fields.json")
        rules = inventory(policy, self.groups, self.proof)
        fx.api(self.root)
        contract = read(self.policy / "api.json")
        self.assertIn("response", contract[OP]["absent"])
        bind(policy, dict(rules), contract, self.proof)
        contract[OP]["absent"].clear()
        with self.assertRaisesRegex(ValueError, "response"):
            bind(policy, rules, contract, self.proof)

    def test_text_and_numeric_samples(self):
        def probe(name, value, profile="email"):
            verify_profile(dict(types=["string"], profiles=[profile]), name,
                           dict(present=True, value=value, context=dict(condition="fixture")))
        for name, value in [("malformed", 42), ("domain", "x"), ("unicode-address", "a@x.test"),
                            ("fullwidth-space", " "), ("trailing-space", " x"), ("text-null", None)]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                probe(name, value)
        probe("unicode-address", "甲@x.test")
        probe("domain-case", "a@X.test")
        for value in ("0.00", "0.000000"):
            probe("zero", value, "decimal")
        for value in ("0.", "0.001", " 0", False):
            with self.subTest(value=value), self.assertRaises(ValueError):
                probe("zero", value, "decimal")
        for value, ok in [(0.3, True), (0.31, False)]:
            r = dict(constraint="multipleOf", value=0.1, source=dict(kind="schema"))
            verify_value(r, "valid" if ok else "invalid", dict(present=True, value=value, context={}), ok)

    def test_prefix_and_suffix_must_extend_actual_match(self):
        from field_cases import matrix, example_template
        from field_sources import variants
        rule = dict(subject=OP, path="$/ref", source=dict(kind="schema", environments=["test"]),
                    constraint="pattern", value="abc", variants=variants("pattern", "abc"))
        rules = {"r": rule}
        required = branches(rules)
        examples = example_template(required)
        for item in examples.values():
            variant = item["branch"]["variant"]
            item["input"]["value"] = dict(match="abc", mismatch="invalid", prefix="+abc",
                                          suffix="abc+")[variant]
            item["expected"].update(accepted=variant != "mismatch", field="$/ref", code="test", state={})
        matrix(rules, required, examples)
        item = next(item for item in examples.values() if item["branch"]["variant"] == "prefix")
        item["input"]["value"] = "unrelated"
        with self.assertRaisesRegex(ValueError, "extend"):
            matrix(rules, required, examples)

    def test_each_profile_expands(self):
        self.assertEqual(set(PROFILES), set(
            "email name password decimal integer datetime id reference enum url file array object boolean".split()))
        for name, probes in PROFILES.items():
            actual = scenarios(["string"], [name], {})
            self.assertTrue(set(probes.split()) <= set(actual))
            self.assertIn("explicit-null", actual)

    def test_native_profile_does_not_unpack_list_as_native_parameter(self):
        source(self.root, dict(subject=OP, rules=[dict(path="$/value", constraint="type", value="string",
               variants={"is-string": True, "wrong-type": False, "null-value": False},
               anchor="validator:1")]), "native")
        fx.api(self.root)
        policy = read(self.policy / "fields.json")
        rules = inventory(policy, self.groups, self.proof)
        bind(policy, rules, read(self.policy / "api.json"), self.proof)
        profile = next(r for r in rules.values() if r["constraint"] == "profile")
        verify_value(profile, "present", dict(present=True, value="a", context={}), True)
        self.assertGreater(len(branches(rules)), 6)

    def test_priority_and_secret_assertions(self):
        rule = dict(subject=OP, slot="x", direction="request", constraint="profile", path="$")
        meta = dict(order=["format", "pattern"], security="public", profiles=["url"], types=["string"])
        contracts = {OP: dict(fields={"x": meta}, outcomes={"422": "invalid"})}
        sample = dict(value="bad", present=True, context=dict(condition="both invalid",
                                                             conflicts=["format", "pattern"]))
        result = dict(accepted=False, state=dict(outcome="422", message="bad", winner="format", readback={}))
        verify_contract_case(contracts, rule, "priority", sample, result)
        ctx = SimpleNamespace(rules={"p": rule, "f": dict(rule, constraint="format")},
                              contracts=contracts, examples={"a": {"input": sample}})
        meta["location"], meta["path"] = "body", "$"
        case = dict(id="a", rule="p", variant="priority")
        trace = dict(wire=dict(direction="request", outcome="422", location="body", path="$",
                               mode="live", present=True, value="bad"),
                     events=[dict(rule=name, field="$", accepted=False) for name in ("f", "p")])
        verify_trace(ctx, case, trace, result)
        trace["events"].reverse()
        with self.assertRaisesRegex(ValueError, "order"):
            verify_trace(ctx, case, trace, result)
        result["state"]["winner"] = "pattern"
        with self.assertRaisesRegex(ValueError, "priority"):
            verify_contract_case(contracts, rule, "priority", sample, result)
        meta["security"] = "secret"
        with self.assertRaisesRegex(ValueError, "secret"):
            verify_contract_case(contracts, rule, "present", sample, result)

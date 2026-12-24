"""Regression boundaries for protocol-neutral 1.8 verification."""
import unittest
from types import SimpleNamespace

from test_refactor import OP
from api_contracts import verify_profile, verify_contract_case, verify_output
from assurance import validate_chain, no_echo, check_emission
from field_cases import verify_value, matrix
from field_sources import openapi, identity, requirement


class Assurance(unittest.TestCase):
    def parse(self, schema=None, reply=None, **extra):
        found = []
        def emit(*item):
            found.append(item)
        op = dict(operationId="call", responses={"200": reply or {"description": "ok",
                  "content": {"application/json": {"schema": {"type": "integer"}}}}}, **extra)
        if schema:
            op["requestBody"] = {"content": {"application/json": {"schema": schema}}}
        openapi({"openapi": "3.0.3", "paths": {"/": {"post": op}}}, "call", emit, emit)
        return found

    def test_unconstrained_field_cannot_be_lost(self):
        schema = dict(type="object", properties={"optional": {"additionalProperties": True}})
        with self.assertRaisesRegex(ValueError, "unconstrained"):
            self.parse(schema)
        with self.assertRaisesRegex(ValueError, "unconstrained"):
            self.parse(reply={"description": "data", "content": {"application/json": {"schema": schema}}})

    def test_nested_media_headers_and_status(self):
        from contract_runtime import validate_terminal
        specs, slots = {}, {}
        def slot(key, path, kind, param, types):
            specs[key] = dict(direction="response", outcome="2XX", path="GET /x/responses/2XX/" + path,
                              types=types)
            slots[key] = {kind: dict(source=dict(kind="openapi"), value=param, constraint=kind,
                                     subject="read")}
        slot("id", "header/X-Id", "required", True, ["string"])
        slot("body", "body/application~1json", "type", "array", ["array"])
        slot("item", "body/application~1json/*", "type", "boolean", ["boolean"])
        ctx = SimpleNamespace(contracts={"read": dict(outcomes={"2XX": "matched", "201": "separate"},
                              absent={}, fields=specs)}, by_slot=slots)
        good = dict(media="application/json", status="200", headers={"X-Id": "ok"})
        for change, doc in (({}, [True]), ({}, [True, 42]), ({"headers": {}}, [True]),
                            ({"media": "text/plain"}, [True]), ({"status": "201"}, [True])):
            data = dict(document={"value": doc}, metadata=dict(good, **change))
            if change or len(doc) > 1:
                with self.assertRaises(ValueError):
                    validate_terminal(ctx, "read", "2XX", data)
            else:
                validate_terminal(ctx, "read", "2XX", data)

    def test_portable_compositions_and_no_body_basis(self):
        cases = self.parse({"allOf": [{"type": "string"}, {"maxLength": 4}]})
        self.assertIn(("maxLength", 4), [r[1:3] for r in cases])
        for op in ("oneOf", "anyOf"):
            rows = self.parse({op: [{"type": "integer"}, {"type": "string"}]})
            self.assertIn(("type", ["integer", "string"]), [r[1:3] for r in rows])
            with self.assertRaises(ValueError):
                self.parse({op: [{"type": "integer"}, {"type": "number"}]})
        with self.assertRaises(ValueError):
            self.parse(reply={"description": "unknown", "x-no-body-basis": "unconfirmed"})

    def test_units_specialists_and_secret_fragments(self):
        from contract_runtime import length
        self.assertEqual(length("甲", {"semantics": "bytes"}), 3)
        self.assertEqual(length("😀", {"semantics": {"unit": "utf16"}}), 2)
        with self.assertRaises(ValueError):
            length("abc", {"semantics": "opaque"})
        with self.assertRaises(ValueError):
            no_echo("synthetic-marker", ["synthetic-", "marker"])
        for group, variant, value in (("datetime", "timezone", "2020-10-20T12:00:00"),
                                      ("decimal", "overflow", "1"), ("email", "address", "a@ ")):
            with self.assertRaises(ValueError):
                verify_profile(dict(types=["string"], profiles=[group]), variant,
                               dict(value=value, present=True, context=dict(condition=variant, range=[0, 10])))

    def test_unknown_body_is_not_empty(self):
        with self.assertRaises(ValueError):
            self.parse(reply={"description": "unspecified"})
        self.assertEqual(self.parse(reply={"description": "empty", "x-no-body-basis": "handler:4"})[0][1],
                         "noBody")

    def test_openapi30_conversion_and_identity(self):
        found = self.parse({"type": "number", "minimum": 5, "exclusiveMinimum": True, "nullable": True},
                           security=[{"client": []}])
        self.assertEqual(found[0][3], {"alternative-0": True, "anonymous": False, "invalid": False})
        self.assertIn(("type", ["number", "null"]), [v[1:3] for v in found])
        self.assertIn(("exclusiveMinimum", 5), [v[1:3] for v in found])
        for schema in ({"nullable": True}, {"oneOf": [{"type": "string"}]},
                       {"minimum": 1, "exclusiveMinimum": 5}):
            with self.assertRaises(ValueError):
                self.parse(schema)
        with self.assertRaises(ValueError):
            self.parse(parameters=[{"name": "x", "in": "query", "required": "false",
                                    "schema": {"type": "string"}}])

    def test_native_units_and_regex(self):
        for kind, cap, variant, value, settings in [
                ("maxLength", 3, "at", "中文甲", {"unit": "bytes"}),
                ("maximum", 1.0, "above", 90.0, {"step": 0.01}),
                ("pattern", "^abc$", "match", "xyz", {}),
                ("minimum", 0.5, "above", 0.51, {})]:
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                verify_value(dict(source=dict(kind="schema", semantics=settings), constraint=kind, value=cap),
                             variant, dict(present=True, value=value, context={}), True)
        verify_value(dict(source=dict(kind="schema", semantics={"unit": "bytes"}),
                          constraint="maxLength", value=3), "at",
                     dict(present=True, value="甲", context={}), True)

    def test_specialist_mislabels(self):
        for profile, variant, value in [("datetime", "invalid-date", "2024-02-29"),
                                        ("decimal", "precision", {}), ("email", "malformed", "a@b.test"),
                                        ("enum", "unknown-member", "A")]:
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                verify_profile(dict(types=["string"], profiles=[profile], members=["A"]), variant,
                               dict(value=value, context=dict(condition="probe"), present=True))

    def test_output_and_secret(self):
        with self.assertRaises(ValueError):
            no_echo("FAKE_MARKER", {"logs": ["value FAKE_MARKER"]})
        with self.assertRaisesRegex(ValueError, "coordinate"):
            verify_output(dict(outcome="200", source=dict(location="body", kind="schema"), path="$/a/*"),
                          dict(mode="live", location="body", outcome="200", indices=[1],
                               document={"value": {"a": ["a", "b"]}}),
                          dict(context=dict(indices=[0]), value="b", present=True),
                          dict(accepted=True, state=dict(outcome="200")))
        ctx = SimpleNamespace(cases={"c": {"rule": "r"}}, rules={"r": {}},
                              judgments={"c": {"output": {"document": {"value": {"ok": True}}}}},
                              examples={"c": {"input": {}}})
        with self.assertRaisesRegex(ValueError, "full terminal"):
            check_emission(ctx, "c", {"emission": {"document": {"value": {"ok": True, "extra": 1}}}})

    def test_unknown_key_needs_real_extra_property(self):
        r = dict(constraint="additionalProperties", value=False, shape={"properties": ["a"]},
                 source=dict(kind="schema"))
        with self.assertRaises(ValueError):
            verify_value(r, "unknown", dict(value={"a": 1}, present=True, context={}), False)
        verify_value(r, "unknown", dict(value={"a": 1, "b": 2}, present=True, context={}), False)

    def test_interacting_limits_and_chain(self):
        rules = {k: dict(subject="process", slot="s", direction="request", constraint=k, path="$",
                         value=3, variants={"above": k == "minLength"},
                         source=dict(kind="schema", environments=["dev"])) for k in ("minLength", "maxLength")}
        case = dict(rule="minLength", variant="above")
        contracts = {"process": {"fields": {"s": {"order": list(rules)}}}}
        result = dict(accepted=False, field="$", normalized="abcd", state=dict(rule_accepted=True),
                      code="bad", effects=[])
        events = [dict(rule=k, field="$", normalized="abcd", accepted=k == "minLength") for k in rules]
        validate_chain(rules, contracts, case, events, result)
        key = ("process", "minLength", "dev", "above")
        row = dict(branch=requirement(key), input=dict(value="abcd", present=True, context={}), expected=result)
        matrix(rules, {key: True}, {identity(key): row})
        for seq in (events[:1], events[1:], events[::-1], events * 2):
            with self.assertRaises(ValueError):
                validate_chain(rules, contracts, case, seq, result)

    def test_incomplete_success_sequence(self):
        rule = dict(subject=OP, slot="s", direction="request", constraint="type", path="$")
        with self.assertRaisesRegex(ValueError, "final validator"):
            validate_chain({"r": rule}, {OP: {"fields": {"s": {"order": ["type", "format"]}}}},
                           dict(rule="r", variant="is-string"),
                           [dict(rule="r", field="$", accepted=True, normalized="ok")],
                           dict(accepted=True, state={}, field="$", normalized="ok"))

    def test_application_rejection_is_explicit(self):
        contracts = {OP: dict(fields={"s": {"security": "public"}}, outcomes={"200": "ok"})}
        rule = dict(subject=OP, slot="s", direction="request", constraint="maximum")
        state = dict(outcome="200", message="rejected", readback={}, application_error=True)
        expected = dict(accepted=False, code="OK", state=state)
        verify_contract_case(contracts, rule, "above", {}, expected)
        state["application_error"] = False
        with self.assertRaisesRegex(ValueError, "application_error"):
            verify_contract_case(contracts, rule, "above", {}, expected)

    def test_outcome_tuple(self):
        with self.assertRaisesRegex(ValueError, "success code"):
            verify_contract_case({OP: dict(fields={"s": {"security": "public"}}, outcomes={"200": "ok"})},
                                 dict(subject=OP, slot="s", direction="request", constraint="maximum"),
                                 "above", {}, dict(accepted=False, code="SUCCESS",
                                 state=dict(outcome="200", message="success", readback={})))

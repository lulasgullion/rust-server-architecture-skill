"""Derive exact field tests and readable contract docs from the same reviewed examples."""

import html

from api_contracts import FIXED, summary, verify_contract_case
from gate_checks import digest, encode, fields, number, require, string, texts
from gate_contracts import same
from field_sources import BOUNDS, LENGTHS, identity, requirement


def example_template(required, rules=None):
    items = {identity(key): dict(branch=requirement(key), input=dict(present=True, value=None, context={}),
                                expected=dict(accepted=outcome, code="", field="", normalized=None,
                                              state=None, effects=[]))
            for key, outcome in required.items()}

    if rules is not None:
        for key in required:
            row = items[identity(key)]
            rule = rules[key[1]]
            kind, variant = rule["constraint"], key[3]
            row["expected"].update(field=rule["path"], state=dict(outcome=rule["outcome"], message="", readback=None))
            if (kind, variant) in (("required", "missing"), ("noBody", "absent"),
                                   ("profile", "omitted"), ("default", "omitted")):
                row["input"]["present"] = False
            if kind == "profile":
                row["input"]["value"] = FIXED.get(variant)
    return items


def matches(value, name):
    if name == "integer":
        return type(value) is int
    if name == "number":
        return number(value)
    return type(value) is {"object": dict, "string": str, "boolean": bool, "array": list,
                           "null": type(None)}[name]


def verify_value(rule, variant, sample, accepted):
    fields(sample, ("present", "value", "context"))
    v, present = sample["value"], sample["present"]
    require(type(present) is bool and (present or v is None) and type(sample["context"]) is dict,
            "invalid field input")
    kind, cap = rule["constraint"], rule["value"]
    native = rule["source"]["kind"] == "native"
    if kind == "profile":
        return
    if native:
        cap = cap["parameter"]
    if kind in ("noBody", "default"):
        require(present == (variant in ("unexpected", "supplied")), "wrong presence probe")
    elif kind == "required":
        require(present == accepted, "presence probe mismatch")
    elif not native:
        require(present, "missing probe value")
    if kind in BOUNDS and variant in ("below", "at", "above"):
        if kind in LENGTHS:
            target = str if kind.endswith("Length") else list if kind.endswith("Items") else dict
            require(type(v) is target, "wrong length probe type")
            runtime = rule["source"].get("semantics")
            unit = runtime.get("unit", "codepoints") if isinstance(runtime, dict) else "codepoints"
            if target is str:
                require(unit in ("codepoints", "bytes", "utf8", "utf16"), "unknown length unit")
                actual = (len(v.encode("utf-8")) if unit in ("bytes", "utf8") else
                          len(v.encode("utf-16-le")) // 2 if unit == "utf16" else len(v))
            else:
                actual = len(v)
        else:
            require(number(v), "numeric boundary probe required")
            actual = v
        delta = {"below": -1, "at": 0, "above": 1}[variant]
        from fractions import Fraction
        runtime = rule["source"].get("semantics")
        step = runtime.get("step") if isinstance(runtime, dict) else None
        if kind in LENGTHS or (step is None and type(cap) is int and type(actual) is int):
            step = 1
        require(number(step) and step > 0, "declare positive numeric step")
        require(Fraction(str(actual)) == Fraction(str(cap)) + delta * Fraction(str(step)),
                "expected adjacent boundary")
    elif kind == "additionalProperties":
        require(isinstance(v, dict) and "shape" in rule, "object declaration required")
        unknown = set(v) - set(rule["shape"]["properties"])
        require((not unknown) == accepted, "additional property mismatch")
    elif kind == "container":
        require(matches(v, cap) == accepted, "container kind")
    elif kind == "type":
        names = cap if type(cap) is list else [cap]
        if variant == "null-value":
            require(v is None, "null probe required")
        elif variant == "wrong-type":
            require(v is not None and not any(matches(v, n) for n in names), "wrong-type probe")
        elif variant.startswith("is-"):
            require(matches(v, variant[3:]), "wrong positive type")
    elif kind == "enum":
        if variant.startswith("member-"):
            same(v, cap[int(variant[7:])], "enum member")
        require((encode(v) in set(map(encode, cap))) == accepted, "enum probe mismatch")
    elif kind == "const":
        require((encode(v) == encode(cap)) == accepted, "const probe mismatch")
    elif kind == "multipleOf":
        from fractions import Fraction
        require(number(v) and ((Fraction(str(v)) / Fraction(str(cap))).denominator == 1) == accepted,
                "multipleOf probe mismatch")
    elif kind == "uniqueItems":
        require(type(v) is list and (len(set(map(encode, v))) == len(v)) == accepted,
                "unique items probe mismatch")
    elif kind in ("pattern", "format"):
        require(type(v) is str, "string probe required")
        if kind == "pattern":
            # Only interpret literal expressions. Never execute untrusted regex code.
            import re
            if re.fullmatch(r"\^?[a-zA-Z0-9 _-]+\$?", cap):
                sem = rule["source"].get("semantics")
                if not sem or not isinstance(sem, dict) or (not sem.get("flags") and
                        sem.get("matching") in ("fullmatch", "search") and
                        sem.get("normalization") in ("none", "identity")):
                    exactly = isinstance(sem, dict) and sem.get("matching") == "fullmatch"
                    match = re.fullmatch if exactly else re.search
                    require(bool(match(cap, v)) == accepted, "literal pattern verdict")


def matrix(rules, required, examples, contracts=None):
    fields(examples, map(identity, required))
    rows, seen = [], set()
    for key, outcome in required.items():
        name = identity(key)
        row = examples[name]
        fields(row, ("branch", "input", "expected"))
        same(row["branch"], requirement(key), "example branch")
        sample, expected = row["input"], row["expected"]
        fields(expected, "accepted code field normalized state effects".split())
        texts(expected, "field code")
        require(type(expected["accepted"]) is bool and type(expected["effects"]) is list
                and expected["state"] is not None, f"missing oracle: {name}")
        state = expected["state"]
        local = state.get("rule_accepted", expected["accepted"]) if isinstance(state, dict) else expected["accepted"]
        require(type(local) is bool and (local or not expected["accepted"]), "invalid local decision")
        if outcome is not None:
            same(outcome, local, f"branch verdict {name}")
        rule = rules[key[1]]
        same(expected["field"], rule["path"], "asserted field")
        if rule["constraint"] != "pattern":
            verify_value(rule, key[3], sample, local)
        if rule["constraint"] == "pattern" and key[3] in ("prefix", "suffix"):
            base = examples[identity((*key[:3], "match"))]["input"]["value"]
            value = sample["value"]
            require(type(base) is str and len(value) > len(base)
                    and (value.endswith(base) if key[3] == "prefix" else value.startswith(base)),
                    "regex probe must extend the matching input")
        if rule["constraint"] == "pattern":
            verify_value(rule, key[3], sample, local)
        if contracts is not None:
            verify_contract_case(contracts, rule, key[3], sample, expected)
        probe = (key[:3], digest(sample))
        require(probe not in seen, "duplicate field input")
        seen.add(probe)
        rows.append(dict(**requirement(key), gate="G09", id=name, input=digest(sample),
                         op="eq", expected=expected))
    return rows


def cell(value):
    return html.escape(encode(value), quote=False).replace("|", "&#124;").replace("`", "&#96;")


def markdown(rules, rows, examples, contracts):
    lines = summary(contracts, rules, rows, cell)
    grouped = {}
    for row in rows:
        grouped.setdefault(row["rule"], []).append(row)
    for name, rule in sorted(rules.items(), key=lambda pair: (pair[1]["subject"], pair[1]["path"], pair[0])):
        source = rule["source"]
        lines.extend(["", "## " + name, "",
                      "| 操作 | 方向 | 状态 | 位置 | 字段 | 约束 | 参数 |",
                      "|---|---|---|---|---|---|---|",
                      "| " + " | ".join(map(cell, [rule["subject"], rule["direction"], rule["outcome"],
                                                    source["location"], rule["path"],
                                                    rule["constraint"], rule["value"]])) + " |",
                      "", "来源与验证方式", "", "    " + encode(source), ""])
        if name not in grouped:
            lines.append("本次变更范围外，保留盘点记录。")
            continue
        lines.extend(["| 用例 | 环境 | 变体 | 接受 | 业务码 |",
                      "|---|---|---|---|---|"])
        for row in grouped[name]:
            expect = row["expected"]
            lines.append("| " + " | ".join(map(cell, [row["id"], row["environment"], row["variant"],
                                                      expect["accepted"], expect["code"]])) + " |")
        for row in grouped[name]:
            sample = examples[row["id"]]["input"]
            lines.extend(["", "### " + row["id"], "", "输入", "", "    " + encode(sample),
                          "", "预期结果和副作用", "", "    " + encode(row["expected"])])
    return "\n".join(lines) + "\n"

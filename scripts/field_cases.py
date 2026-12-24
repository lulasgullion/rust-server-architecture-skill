"""Derive exact field tests and readable contract docs from the same reviewed examples."""

import html

from gate_checks import digest, encode, fields, number, require, string, texts
from gate_contracts import same
from field_sources import BOUNDS, LENGTHS, identity, requirement


def example_template(required):
    return {identity(key): dict(branch=requirement(key), input=dict(present=True, value=None, context={}),
                                expected=dict(accepted=outcome, code="", field="", normalized=None,
                                              state=None, effects=[]))
            for key, outcome in required.items()}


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
    if native:
        cap = cap["parameter"]
    if kind == "required":
        require(present == accepted, "presence probe mismatch")
    elif not native:
        require(present, "missing probe value")
    if kind in BOUNDS and variant in ("below", "at", "above"):
        if kind in LENGTHS:
            target = str if kind.endswith("Length") else list if kind.endswith("Items") else dict
            require(type(v) is target, "wrong length probe type")
            actual = len(v)
        else:
            require(number(v), "numeric boundary probe required")
            actual = v
        delta = {"below": -1, "at": 0, "above": 1}[variant]
        if kind in LENGTHS or (type(cap) is int and type(actual) is int):
            require(actual == cap + delta, "expected adjacent boundary")
        else:
            require((actual > cap) - (actual < cap) == delta, "wrong boundary side")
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
    elif kind == "uniqueItems":
        require(type(v) is list and (len(set(map(encode, v))) == len(v)) == accepted,
                "unique items probe mismatch")
    elif kind in ("pattern", "format"):
        require(type(v) is str, "string probe required")


def matrix(rules, required, examples):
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
        if outcome is not None:
            same(outcome, expected["accepted"], f"branch verdict {name}")
        rule = rules[key[1]]
        same(expected["field"], rule["path"], "asserted field")
        verify_value(rule, key[3], sample, expected["accepted"])
        probe = (key[:3], digest(sample))
        require(probe not in seen, "duplicate field input")
        seen.add(probe)
        rows.append(dict(**requirement(key), gate="G09", id=name, input=digest(sample),
                         op="eq", expected=expected))
    return rows


def cell(value):
    return html.escape(encode(value), quote=False).replace("|", "&#124;").replace("`", "&#96;")


def markdown(rules, rows, examples):
    lines = ["# 接口字段契约与验收示例", "", "以下为冻结的预期值。实测结果见对应门禁报告。"]
    grouped = {}
    for row in rows:
        grouped.setdefault(row["rule"], []).append(row)
    for name, rule in sorted(rules.items(), key=lambda pair: (pair[1]["subject"], pair[1]["path"], pair[0])):
        source = rule["source"]
        lines.extend(["", "## " + name, "",
                      "| 操作 | 位置 | 字段 | 约束 | 参数 |",
                      "|---|---|---|---|---|",
                      "| " + " | ".join(map(cell, [rule["subject"], source["location"], rule["path"],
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

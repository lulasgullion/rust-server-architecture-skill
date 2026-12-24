"""Protocol-neutral operation, field and test contracts for the controlled G03 input."""

import re
from collections import defaultdict

from gate_checks import digest, fields, ids, read, require, string, texts
from gate_contracts import same
from field_sources import TYPES

# Names describe probes. Expected decisions come from the project's reviewed contracts.
PROFILES = {
    "email": "address malformed local-characters domain domain-case unicode-address",
    "phone": "national international country-code separators wrong-digits",
    "username": "allowed-name reserved-name mixed-case disallowed-character duplicate-name",
    "password": "valid-secret weak-secret forbidden-character preserve-spaces no-echo",
    "amount": "zero negative precision scale rounding currency overflow",
    "quantity": "zero negative fractional overflow",
    "datetime": "valid-date invalid-date timezone leap-day range-order",
    "id": "valid-id malformed-id missing-id wrong-owner unauthorized",
    "enum": "unknown-member case-variant deprecated-member",
    "url": "allowed-url scheme host port path malformed-url",
    "file": "file-size file-count extension media-type signature filename",
    "array": "empty-list repeated-element invalid-element order nested-element",
    "object": "empty-object missing-property unknown-property nested-property depth",
    "boolean": "true-value false-value text-boolean numeric-boolean",
}
BASE = "present omitted explicit-null wrong-kind"
STRINGS = ("empty spaces single-space fullwidth-space tab newline leading-space trailing-space "
           "text-null empty-list empty-object unicode-text")
FIXED = {"explicit-null": None, "empty": "", "spaces": "   ", "single-space": " ",
         "fullwidth-space": "\u3000", "tab": "\t", "newline": "\n", "text-null": "null",
         "empty-list": [], "empty-object": {}, "true-value": True, "false-value": False,
         "zero": 0}
OP_TEXT = "protocol entry summary authentication permissions idempotency effects"
FIELD_TEXT = ("label description presence default normalization unit characters precision "
              "relations business security error_policy basis")
FORMAT = {"email": "email", "idn-email": "email", "date": "datetime", "date-time": "datetime",
          "time": "datetime", "uuid": "id", "uri": "url", "url": "url", "password": "password",
          "binary": "file"}
ALIASES = {"email": "email", "phone": "phone", "mobile": "phone", "username": "username",
           "password": "password", "amount": "amount", "quantity": "quantity", "qty": "quantity",
           "datetime": "datetime", "date": "datetime", "id": "id", "url": "url", "file": "file"}


def profile_catalog():
    return dict(base=BASE.split(), string=STRINGS.split(),
                profiles={key: value.split() for key, value in PROFILES.items()})


def parameter(rule):
    value = rule["value"]
    return value["parameter"] if rule["source"]["kind"] == "native" else value


def group_fields(rules):
    slots = defaultdict(dict)
    for rule in rules.values():
        slots[rule["slot"]][rule["constraint"]] = rule
    return slots


def inferred(group):
    types, profiles = set(), set()
    if "type" in group:
        spec = parameter(group["type"])
        types.update(spec if isinstance(spec, list) else [spec])
    elif {"minLength", "maxLength", "pattern", "format"} & group.keys():
        types.add("string")
    elif {"minItems", "maxItems", "uniqueItems"} & group.keys():
        types.add("array")
    elif {"minProperties", "maxProperties", "additionalProperties"} & group.keys():
        types.add("object")
    elif {"minimum", "maximum", "multipleOf", "exclusiveMinimum", "exclusiveMaximum"} & group.keys():
        types.add("number")
    if "container" in group:
        types.add(parameter(group["container"]))
    if "noBody" in group:
        return ["absent"], []
    profiles.update(types & {"boolean", "array", "object"})
    if "enum" in group:
        profiles.add("enum")
    if "format" in group:
        kind = FORMAT.get(parameter(group["format"]))
        if kind:
            profiles.add(kind)
    name = re.split(r"[/.]", next(iter(group.values()))["path"])[-1]
    tokens = re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower()
    for token in re.split("[_-]", tokens):
        if token in ALIASES:
            profiles.add(ALIASES[token])
    return sorted(types), sorted(profiles)


def scenarios(types, profiles, group):
    if types == ["absent"]:
        return []
    names = set(BASE.split())
    if {"object", "string", "boolean", "array", "number"} <= set(types):
        names.discard("wrong-kind")
    if {"pattern", "format"} <= group.keys():
        names.add("priority")
    if "string" in types:
        names.update(STRINGS.split())
    for profile in profiles:
        names.update(PROFILES[profile].split())
    return sorted(names)


def coordinates(rule):
    return dict(direction=rule["direction"], outcome=rule["outcome"],
                location=rule["source"]["location"], path=rule["path"])


def draft(policy, rules):
    result = {op: dict(**dict.fromkeys(OP_TEXT.split(), ""), outcomes={}, absent={}, fields={})
              for op in policy}
    for slot, group in sorted(group_fields(rules).items()):
        rule = next(iter(group.values()))
        item = result[rule["subject"]]
        types, profiles = inferred(group)
        if rule["outcome"]:
            item["outcomes"][rule["outcome"]] = ""
        item["fields"][slot] = dict(**coordinates(rule), **dict.fromkeys(FIELD_TEXT.split(), ""),
                                    types=types, profiles=profiles, order=sorted(group),
                                    conflicts={}, checks=dict.fromkeys(scenarios(types, profiles, group)))
    for op, item in result.items():
        present = {entry["direction"] for entry in item["fields"].values()}
        item["absent"] = {side: "" for side in ("request", "response") if side not in present}
    return result


def expand(contracts, rules):
    """Prepare missing scenarios after reviewers assign native types and additional profiles."""
    grouped = group_fields(rules)
    for item in contracts.values():
        for slot, meta in item["fields"].items():
            profiles = set(meta["profiles"]) | (set(meta["types"]) & {"object", "array", "boolean"})
            meta["profiles"] = sorted(profiles)
            for variant in scenarios(meta["types"], profiles, grouped[slot]):
                meta["checks"].setdefault(variant, None)
            for name in meta["conflicts"]:
                meta["checks"].setdefault("priority-" + name, False)
    return contracts


def validate_field(meta, reference, group):
    fields(meta, reference)
    for key in ("direction", "outcome", "location", "path"):
        same(meta[key], reference[key], "field " + key)
    texts(meta, FIELD_TEXT)
    require(len(set(meta[k].strip() for k in FIELD_TEXT.split())) >= 3 and
            all(meta[k].strip().lower() not in ("x", "unknown", "待确认", "待核实") for k in FIELD_TEXT.split()),
            "unreviewed field text")
    types = meta["types"]
    if reference["types"]:
        same(types, reference["types"], "field types")
    else:
        actual = ids(types, "types")
        require(actual and actual <= TYPES, "specify wire types")
    declared = re.search(r"\b(?:is (?:an? )?|type[ :=]+)(integer|string|boolean|number|object|array)\b|"
                         r"类型[为：: ]+(整数|字符串|布尔|数字|对象|数组)", meta["description"].lower())
    if declared:
        kind = declared[1] or dict(zip("整数 字符串 布尔 数字 对象 数组".split(),
                                       "integer string boolean number object array".split()))[declared[2]]
        require(kind in types, "description contradicts wire type")
    profiles = ids(meta["profiles"], "profiles")
    mandatory = set(reference["profiles"]) | (set(types) & {"boolean", "array", "object"})
    require(mandatory <= profiles <= PROFILES.keys(), "missing or unknown specialist profile")
    require(ids(meta["order"], "validation order") == set(group), "incomplete validation order")
    checks = meta["checks"]
    require(type(meta["conflicts"]) is dict, "invalid conflict table")
    required = set(scenarios(types, profiles, group))
    for name, pair in meta["conflicts"].items():
        pair = ids(pair, string(name))
        require(len(pair) >= 2 and pair <= group.keys(), "invalid conflict rules")
        required.add("priority-" + name)
    fields(checks, required)
    require(all(type(value) is bool for value in checks.values()), "unresolved specialist scenario")
    if checks:
        from field_cases import matches
        for name, literal in FIXED.items():
            if name not in checks or not checks[name] or name == "zero":
                continue
            require(any(matches(literal, t) for t in types), "accepted literal contradicts field type")
            if type(literal) is str and "maxLength" in group:
                require(len(literal) <= parameter(group["maxLength"]), "accepted literal exceeds length")
        require(checks["present"], "missing positive field probe")
        if "required" in group:
            require(not checks["omitted"], "required field cannot be omitted")
        if "type" in group:
            require(checks["explicit-null"] == ("null" in types), "nullable mismatch")
            if not {"string", "object", "boolean", "array", "number"} <= set(types):
                require(not checks["wrong-kind"], "invalid type accepted")
        require(all(not ok for name, ok in checks.items() if name.startswith("priority")),
                "error priority probe must reject")
    if "password" in profiles:
        require(meta["security"] == "secret", "password must be secret")


def bind(policy, rules, contracts, proof):
    """Cross-check inventory and independent declarations before adding derived cases."""
    expected = draft(policy, rules)
    fields(contracts, expected)
    grouped = group_fields(rules)
    for subject, item in contracts.items():
        ref = expected[subject]
        fields(item, ref)
        texts(item, OP_TEXT)
        fields(item["absent"], ref["absent"])
        for direction, rel in item["absent"].items():
            record = read(proof.add(rel))
            fields(record, ("subject", "direction", "reason", "anchor"))
            texts(record, "reason anchor")
            same([record["subject"], record["direction"]], [subject, direction], "absence proof")
        outcomes = item["outcomes"]
        require(type(outcomes) is dict and outcomes, "missing terminal outcomes")
        for name, description in outcomes.items():
            string(name)
            string(description)
        if "response" not in ref["absent"]:
            fields(outcomes, ref["outcomes"])
        fields(item["fields"], ref["fields"])
        for slot, meta in item["fields"].items():
            group = grouped[slot]
            validate_field(meta, ref["fields"][slot], group)
            checks = meta["checks"]
            if checks:
                rule = next(iter(group.values()))
                key = "field-" + digest([slot, "profile"])[:24]
                rules[key] = dict(rule, constraint="profile", value=meta["profiles"], variants=checks)
                if "enum" in group:
                    rules[key]["members"] = parameter(group["enum"])
    return rules


def verify_profile(meta, variant, sample):
    from field_cases import matches
    from gate_checks import number
    value = sample["value"]
    types = meta["types"]
    require(sample["present"] == (variant != "omitted"), "wrong presence scenario")
    profiles = set(meta["profiles"])
    specific = {p for p in profiles if variant in PROFILES[p].split()}
    if specific & {"email", "phone", "username", "password", "url"} and "string" in types:
        require(type(value) is str and value, "specialist string sample required")
    if variant in ("address", "domain", "local-characters", "domain-case", "unicode-address"):
        require(type(value) is str and value.count("@") == 1 and all(value.split("@")) and not any(c.isspace() for c in value),
                "email components required")
        if variant == "unicode-address":
            require(not value.isascii(), "non-ASCII address required")
        if variant == "domain-case":
            require(any(c.isupper() for c in value.split("@")[1]), "upper-case domain required")
    if variant == "malformed" and "email" in profiles:
        require(not re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", value),
                "malformed probe looks like an ordinary address")
    if variant in ("precision", "scale", "rounding", "overflow") and specific & {"amount", "quantity"}:
        from decimal import Decimal, InvalidOperation
        try:
            n = Decimal(str(value))
            require(n.is_finite() and (variant == "overflow" or n.as_tuple().exponent < 0),
                    "numeric specialist sample")
        except InvalidOperation as exc:
            raise ValueError("invalid numeric specialist sample") from exc
    if variant == "overflow":
        from decimal import Decimal
        limits = sample["context"].get("range")
        require(isinstance(limits, list) and len(limits) == 2 and all(number(x) for x in limits)
                and limits[0] <= limits[1] and not Decimal(str(limits[0])) <= n <= Decimal(str(limits[1])),
                "overflow requires an exceeded range")
    if variant == "timezone":
        import datetime
        require(type(value) is str and ("T" in value or " " in value), "timezone timestamp")
        date = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        require(date.utcoffset() is not None, "timezone offset required")
    if variant in ("invalid-date", "valid-date", "leap-day"):
        import datetime
        require(type(value) is str, "calendar probe required")
        try:
            date = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            require(variant == "invalid-date", "invalid ISO calendar value")
        else:
            require(variant != "invalid-date", "valid calendar value in invalid-date")
            if variant == "leap-day":
                require((date.month, date.day) == (2, 29), "missing leap day")
    if variant == "unknown-member":
        require(meta.get("members") and digest(value) not in set(map(digest, meta["members"])),
                "unknown enum member required")
    if variant == "international":
        require(type(value) is str and value.startswith("+"), "international prefix required")
    if variant == "separators":
        require(type(value) is str and re.search(r"[ ()-]", value), "phone separator required")
    if variant == "mixed-case":
        require(any(c.isupper() for c in value) and any(c.islower() for c in value), "mixed case required")
    if variant in ("invalid-element", "order", "nested-element"):
        require(type(value) is list and value, "array sample required")
    if variant in ("missing-property", "unknown-property", "nested-property", "depth"):
        require(type(value) is dict, "object sample required")
    if variant == "nested-element":
        require(any(isinstance(v, (dict, list)) for v in value), "nested array sample required")
    if variant in ("nested-property", "depth"):
        require(any(isinstance(v, (dict, list)) for v in value.values()), "nested property required")
    if variant == "order":
        require(len(value) > 1, "array order needs at least two elements")
    if variant == "zero" and "string" in types:
        require(value in ("0", "0.0", "0.00"), "string zero required")
    elif variant in FIXED:
        same(value, FIXED[variant], "specialist literal " + variant)
    if variant in ("present", "wrong-kind"):
        valid = any(matches(value, t) for t in types)
        require((variant == "present") == valid, "wrong sample type")
        require(value is not None or types == ["null"], "use a distinct non-null sample")
    if variant in ("leading-space", "trailing-space"):
        require(type(value) is str and value.strip() and
                (value.startswith(" ") if variant == "leading-space" else value.endswith(" ")),
                "missing space boundary")
    if variant == "unicode-text":
        require(type(value) is str and not value.isascii(), "Unicode sample required")
    if variant in ("negative", "fractional"):
        from decimal import Decimal, InvalidOperation
        try:
            n = Decimal(str(value))
            require(n.is_finite() and (n < 0 if variant == "negative" else n != n.to_integral()),
                    "invalid numeric probe")
        except InvalidOperation as exc:
            raise ValueError("invalid decimal") from exc
    if variant == "repeated-element":
        require(type(value) is list and len(set(map(digest, value))) < len(value), "missing duplicate")
    if variant == "text-boolean":
        require(value in ("true", "false"), "string boolean required")
    if variant == "numeric-boolean":
        require(number(value) and value in (0, 1), "numeric boolean required")
    if variant == "preserve-spaces":
        require(type(value) is str and value and value != value.strip(), "space probe required")
    if variant not in BASE.split() + STRINGS.split():
        string(sample["context"].get("condition"))


def verify_contract_case(contracts, rule, variant, sample, expected):
    item = contracts[rule["subject"]]
    meta = item["fields"][rule["slot"]]
    state = expected["state"]
    require(type(state) is dict and state.get("readback") is not None, "missing API state readback")
    texts(state, "outcome message")
    require(state["outcome"] in item["outcomes"], "unknown terminal outcome")
    if rule["direction"] == "response":
        same(state["outcome"], rule["outcome"], "response status")
    if rule["constraint"] == "profile":
        verify_profile(dict(meta, members=rule.get("members")), variant, sample)
        if "shape" in rule and variant in ("unknown-property", "missing-property"):
            keys = set(sample["value"])
            shape = rule["shape"]
            if variant == "unknown-property":
                require(keys - set(shape["properties"]), "sample has no unknown key")
            else:
                require(set(shape["required"] or shape["properties"]) - keys, "missing-key sample")
    if expected.get("accepted") is False and expected.get("code", "").upper() in ("OK", "SUCCESS"):
        require(state.get("business_error") is True, "rejection with success code requires business_error")
    if variant == "malformed" and "email" in meta.get("profiles", []):
        require(not expected["accepted"], "malformed email must reject")
    if meta["security"] == "secret":
        require(sample["context"].get("synthetic") is True and
                state.get("leaked") is False and expected["normalized"] == "[redacted]",
                "use synthetic secret, redacted result and no-leak assertion")
        from assurance import no_echo
        no_echo(sample["value"], [state, expected.get("effects"), expected.get("code")])
        if variant == "no-echo":
            require(isinstance(sample["value"], str) and len(sample["value"].strip()) >= 6,
                    "secret no-echo probe needs a distinctive marker")
    if rule["constraint"] == "profile" and variant.startswith("priority"):
        conflicts = ids(sample["context"]["conflicts"], "competing rules")
        pair = ["pattern", "format"] if variant == "priority" else meta["conflicts"][variant[9:]]
        require(conflicts == set(pair), "wrong conflict combination")
        order = meta["order"]
        require(len(conflicts) >= 2 and conflicts <= set(order), "need two competing constraints")
        same(state["winner"], next(c for c in order if c in conflicts), "error priority")


def verify_trace(ctx, case, trace, result):
    rule = ctx.rules[case["rule"]]
    meta = ctx.contracts[rule["subject"]]["fields"][rule["slot"]]
    sample = ctx.examples[case["id"]]["input"]
    mode = "mutation" if rule["direction"] == "response" and not result["accepted"] else "live"
    wire = trace["wire"]
    same(wire, dict(direction=rule["direction"], outcome=result["state"]["outcome"],
                    location=meta["location"], path=meta["path"], mode=mode,
                    present=sample["present"], value=sample["value"]), "wire field readback")
    order = meta["order"] + ["profile"]
    previous = -1
    response_seen = False
    for event in trace["events"]:
        observed = ctx.rules.get(event["rule"])
        require(observed is not None and observed["subject"] == rule["subject"], "unknown validator hit")
        response_seen |= observed["direction"] == "response"
        require(not response_seen or observed["direction"] == "response", "event direction order")
        if observed["slot"] != rule["slot"]:
            continue
        rank = order.index(observed["constraint"])
        require(rank == previous + 1 or (observed["constraint"] == "profile" and previous >= 0
                and not event["accepted"]), "validation order mismatch")
        previous = rank
        require(type(event["accepted"]) is bool and event["field"] == rule["path"], "bad field event")
        if not event["accepted"] and event["rule"] != case["rule"]:
            require(not result["accepted"] and (rule["constraint"] == "profile" or
                    result["state"].get("rule_accepted") or result["state"].get("error_rules")),
                    "earlier rejection")
    if rule["constraint"] == "profile" and case["variant"].startswith("priority"):
        rejected = [ctx.rules[e["rule"]]["constraint"] for e in trace["events"]
                    if ctx.rules[e["rule"]]["slot"] == rule["slot"] and not e["accepted"]]
        require(rejected and rejected[0] == result["state"]["winner"], "priority event missing")


def summary(contracts, rules, rows, cell):
    lines = ["# API 契约", "", "字段与预期来自冻结的项目契约，实测结果见对应门禁报告。"]
    from collections import Counter
    counts = Counter(rules[r["rule"]]["slot"] for r in rows)
    grouped = group_fields(rules)
    for subject, item in sorted(contracts.items()):
        lines.extend(["", "## " + cell(subject), "", "| 协议 | 入口 | 用途 | 认证 | 权限 | 幂等 | 副作用 |",
                      "|---|---|---|---|---|---|---|",
                      "| " + " | ".join(cell(item[k]) for k in OP_TEXT.split()) + " |",
                      "", "### 结果与错误", "", "| 状态或终态 | 说明 |", "|---|---|"])
        for status, description in sorted(item["outcomes"].items()):
            lines.append("| " + cell(status) + " | " + cell(description) + " |")
        for direction, title in (("request", "请求字段"), ("response", "响应与输出字段")):
            lines += ["", "### " + title, ""]
            if direction in item["absent"]:
                lines += ["无此方向的字段，依据 " + cell(item["absent"][direction])]
                continue
            lines += ["| 字段 | 名称与含义 | 位置 | 状态 | 类型 | 必填条件 | 默认值 | 专项 | 用例数 |",
                      "|---|---|---|---|---|---|---|---|---|"]
            details = []
            for slot, meta in sorted(item["fields"].items(), key=lambda pair: pair[1]["path"]):
                if meta["direction"] != direction:
                    continue
                count = counts[slot]
                values = [meta["path"], meta["label"] + " · " + meta["description"], meta["location"],
                          meta["outcome"], meta["types"], meta["presence"], meta["default"], meta["profiles"], count]
                lines.append("| " + " | ".join(map(cell, values)) + " |")
                constraints = {k: r["value"] for k, r in grouped[slot].items() if k != "profile"}
                details.append([meta["path"], constraints, meta["checks"], meta["normalization"], meta["unit"],
                                meta["characters"], meta["precision"], meta["relations"], meta["business"],
                                meta["security"], meta["order"], meta["conflicts"], meta["error_policy"], meta["basis"]])
            labels = "路径 约束 场景与判定 归一化 单位 字符集 精度 关联条件 项目约束 敏感处理 校验顺序 冲突组合 错误策略 原始依据".split()
            for detail in details:
                lines.extend(["", "#### " + cell(detail[0]), "", "| 属性 | 契约 |", "|---|---|"])
                lines += ["| " + k + " | " + cell(v) + " |" for k, v in zip(labels, detail)]
    return lines + ["", "## 逐条规则与输入输出示例", ""]

def verify_output(rule, raw, sample, result):
    """Read a response field from the separate raw output, including missing vs null."""
    fields(raw, ["outcome", "mode", "document", "indices", "location"])
    same(raw["outcome"], result["state"]["outcome"], "raw response outcome")
    same(raw["mode"], "live" if result["accepted"] else "mutation", "raw response mode")
    same(raw["location"], rule["source"]["location"], "raw response location")
    envelope = raw["document"]
    require(type(envelope) is dict and not set(envelope) - {"value"}, "invalid response envelope")
    indices = raw["indices"]
    require(type(indices) is list, "array indices required")
    same(indices, sample.get("context", {}).get("indices", []), "frozen array coordinate")
    parts = rule["path"].split("/")[1:] if rule["path"].startswith("$/") else []
    if rule["source"]["kind"] == "openapi":
        tail = rule["path"].rsplit("/responses/" + rule["outcome"] + "/", 1)[1].split("/")
        # The document is the selected media body or the full header map.
        parts = tail[1:] if tail[0] == "header" else tail[2:]
    value = envelope
    present = True
    used = 0
    tokens = ["value"] + parts
    for i, part in enumerate(tokens):
        if part == "*" and isinstance(value, list):
            require(used < len(indices), "missing response array index")
            index = indices[used]
            require(type(index) is int and 0 <= index < len(value), "response array index out of range")
            used += 1
            value = value[index]
        else:
            require(type(value) is dict, "invalid response container")
            name = part.replace("~1", "/").replace("~0", "~")
            if name not in value:
                require(i == len(tokens)-1, "missing response parent")
                present, value = False, None
                break
            value = value[name]
    require(used == len(indices), "unused response indices")
    same([present, value], [sample["present"], sample["value"]], "raw response value")

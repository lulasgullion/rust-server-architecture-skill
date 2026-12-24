"""Recompute portable constraints independently of frozen verdicts and live traces."""
from fractions import Fraction
import re

from api_contracts import parameter
from field_cases import matches
from field_sources import LENGTHS
from gate_checks import digest, encode, fields, number, require, string
from gate_contracts import same


def length(value, source):
    if not isinstance(value, str):
        return len(value)
    spec = source.get("semantics", "codepoints")
    unit = spec.get("unit") if isinstance(spec, dict) else spec
    require(unit in ("codepoints", "bytes", "utf8", "utf16"), "unknown length unit")
    if unit == "utf16":
        return len(value.encode("utf-16-le")) // 2
    return len(value if unit == "codepoints" else value.encode("utf8"))


def portable(rule, present, value):
    """None means a native judgment is required. No execution of supplied code."""
    kind, cap = rule["constraint"], parameter(rule)
    if kind == "required":
        return present
    if kind == "noBody":
        return not present
    if not present or kind in ("default", "profile"):
        return True
    if kind in ("type", "container"):
        return any(matches(value, k) for k in (cap if isinstance(cap, list) else [cap]))
    if kind == "enum":
        return encode(value) in set(map(encode, cap))
    if kind == "const":
        return encode(value) == encode(cap)
    if kind in LENGTHS:
        target = str if kind.endswith("Length") else list if kind.endswith("Items") else dict
        if type(value) is not target:
            return True
        n = length(value, rule["source"])
        return n >= cap if kind.startswith("min") else n <= cap
    if kind in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"):
        if not number(value):
            return True
        n, limit = Fraction(str(value)), Fraction(str(cap))
        if kind == "multipleOf":
            return (n / limit).denominator == 1
        return {"minimum": n >= limit, "maximum": n <= limit,
                "exclusiveMinimum": n > limit, "exclusiveMaximum": n < limit}[kind]
    if kind == "uniqueItems":
        return type(value) is not list or len(set(map(encode, value))) == len(value)
    if kind == "additionalProperties":
        return type(value) is not dict or set(value) <= set(rule["shape"]["properties"])
    if kind == "pattern":
        spec = rule["source"]["semantics"]
        if type(value) is not str:
            return True
        if (re.fullmatch(r"\^?[a-zA-Z0-9 _-]+\$?", cap) and isinstance(spec, dict)
                and not spec["flags"] and spec["normalization"] in ("none", "identity")
                and spec["matching"] in ("fullmatch", "search")):
            fn = re.fullmatch if spec["matching"] == "fullmatch" else re.search
            return bool(fn(cap, value))
    return None


def evaluate(ctx, slot, present, value, native, indices=()):
    group = ctx.by_slot[slot]
    rule = next(iter(group.values()))
    meta = ctx.contracts[rule["subject"]]["fields"][slot]
    bad = set()
    if present and not any(t != "absent" and matches(value, t) for t in meta["types"]):
        bad.add(next((k for k in ("type", "container", "noBody") if k in group), "wire-type"))
    for kind, r in group.items():
        if kind == "profile":
            continue
        ok = portable(r, present, value)
        if ok is None:
            key = digest([slot, kind, list(indices), present, value])
            require(key in native and type(native[key]) is bool, "missing native predicate " + key)
            ok = native.pop(key)
        if not ok:
            bad.add(kind)
    return bad


def verify_sample(ctx, case, sample, row):
    rule = ctx.rules[case["rule"]]
    result = case["expected"]
    kind = rule["constraint"]
    native = dict(row["native"])
    bad = evaluate(ctx, rule["slot"], sample["present"], sample["value"], native)
    require(not native, "unexpected native predicates")
    require(not (bad and result["accepted"]), "accepted sample violates " + str(sorted(bad)))
    local = result["state"].get("rule_accepted", result["accepted"])
    if kind not in ("profile", "default"):
        same(local, kind not in bad, "local constraint decision")
    for event in row["events"]:
        other = ctx.rules[event["rule"]]
        if other["slot"] == rule["slot"] and other["constraint"] != "profile" and "wire-type" not in bad:
            same(event["accepted"], other["constraint"] not in bad, "event constraint decision")
    pair = row["control"]
    if result["accepted"]:
        require(pair is None, "positive case cannot replace a negative")
        return
    from runtime_evidence import exact_code
    exact_code(result["code"])
    priority = case["variant"].startswith("priority")
    if priority:
        same(sorted(bad), sorted(sample["context"]["conflicts"]), "simultaneous violations")
    elif not local:
        require(not sample["context"].get("conflicts"), "mixed negative")
        require(len(bad) <= 1 and (kind == "profile" or bad == {kind}), "non-isolated negative")
    fields(pair, ("positive", "rule", "peers", "code"))
    base = ctx.cases[pair["positive"]]
    before = ctx.examples[base["id"]]["input"]
    require(base["expected"]["accepted"] and base["environment"] == case["environment"]
            and ctx.rules[base["rule"]]["slot"] == rule["slot"], "missing positive control")
    same([pair["rule"], pair["code"]], [case["rule"], result["code"]], "negative attribution")
    require(encode([before["present"], before["value"]]) != encode([sample["present"], sample["value"]]),
            "unchanged target in negative")
    for data in (sample, before):
        peers = {k: v for k, v in data["context"].items() if k not in ("condition", "conflicts")}
        same(pair["peers"], digest(peers), "non-target input changed")


def descend(envelope, parts, indices=()):
    if not parts:
        yield "value" in envelope, envelope.get("value"), indices
        return
    if "value" not in envelope or envelope["value"] is None:
        return
    value = envelope["value"]
    part = parts[0].replace("~1", "/").replace("~0", "~")
    if part == "*" and type(value) is list:
        for i, child in enumerate(value):
            yield from descend({"value": child}, parts[1:], indices + (i,))
    else:
        require(type(value) is dict, "invalid response container")
        yield from descend({"value": value[part]} if part in value else {}, parts[1:], indices)


def header_probe(rule):
    if rule["source"]["kind"] != "openapi" or rule["direction"] != "response":
        return False
    tail = rule["path"].rsplit("/responses/" + rule["outcome"] + "/", 1)[-1]
    return tail.startswith("header/")


def validate_terminal(ctx, subject, outcome, emission, mutation=None, indices=()):
    fields(emission, ("document", "metadata"))
    body, meta = emission["document"], emission["metadata"]
    require(type(body) is dict and set(body) <= {"value"} and type(meta) is dict, "terminal envelope")
    item = ctx.contracts[subject]
    require(outcome in item["outcomes"], "unknown terminal outcome")
    if "response" in item["absent"]:
        require(not body and not meta, "unexpected output on absent response")
        return
    require(type(meta.get("native", {})) is dict, "terminal predicate map")
    native = dict(meta.get("native", {}))
    media = set()
    models = []
    for slot, spec in item["fields"].items():
        if spec["direction"] != "response" or spec["outcome"] != outcome:
            continue
        rule = next(iter(ctx.by_slot[slot].values()))
        path = spec["path"]
        selected = None
        if rule["source"]["kind"] == "openapi":
            status = meta.get("status", outcome)
            require(type(status) is str and re.fullmatch(r"[1-5][0-9]{2}", status), "HTTP status required")
            resolved = next((k for k in (status, status[0] + "XX", "default") if k in item["outcomes"]), None)
            same(resolved, outcome, "response status selection")
            tail = path.rsplit("/responses/" + outcome + "/", 1)[1].split("/")
            if tail[0] == "header":
                require(type(meta.get("headers")) is dict, "response headers required")
                doc, parts = {"value": meta["headers"]}, tail[1:]
            else:
                doc, parts = body, tail[2:]
                if len(tail) > 1:
                    selected = tail[1].replace("~1", "/").replace("~0", "~")
                    media.add(selected)
        else:
            require(path == "$" or path.startswith("$/"), "export native JSON pointer paths")
            doc, parts = body, path.split("/")[1:]
        models.append((slot, doc, parts, selected))
    require(models, "no model for terminal outcome")
    chosen = meta.get("media")
    if media:
        if chosen is None and len(media) == 1:
            chosen = next(iter(media))
        require(chosen in media, "missing or unknown media")
    for slot, doc, parts, selected in models:
        if selected and selected != chosen:
            require(mutation != slot, "mutation in inactive model")
            continue
        for present, value, coords in descend(doc, parts):
            bad = evaluate(ctx, slot, present, value, native, coords)
            if mutation == slot and coords == tuple(indices):
                continue
            require(not bad, "terminal model violation " + slot + str(sorted(bad)))
            if not parts and "noBody" not in ctx.by_slot[slot]:
                require(present, "missing response body")
    require(not native, "unexpected response predicates")


def field_terminal(ctx, case, sample, emission):
    rule = ctx.rules[case["rule"]]
    result = case["expected"]
    mutation = rule["direction"] == "response" and not result["accepted"]
    if rule["direction"] == "response" and rule["source"]["kind"] == "openapi":
        tail = rule["path"].rsplit("/responses/" + rule["outcome"] + "/", 1)[1].split("/")
        if tail[0] == "body" and len(tail) > 1:
            media = tail[1].replace("~1", "/").replace("~0", "~")
            same(emission["metadata"].get("media", media), media, "probe media")
    validate_terminal(ctx, rule["subject"], result["state"]["outcome"], emission,
                      rule["slot"] if mutation else None, sample["context"].get("indices", []))

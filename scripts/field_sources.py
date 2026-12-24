"""Extract a validation inventory from pinned JSON contracts and native exports."""

from gate_checks import count, digest, encode, fields, ids, number, read, require, string, texts
from gate_contracts import same

LENGTHS = {"minLength", "maxLength", "minItems", "maxItems", "minProperties", "maxProperties"}
BOUNDS = LENGTHS | {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"}
TYPES = {"string", "integer", "number", "boolean", "array", "object", "null"}
META = {"title", "description", "example", "examples", "$comment", "$schema", "$defs",
        "definitions", "deprecated", "externalDocs", "default"}
SUPPORTED = BOUNDS | {"required", "type", "pattern", "enum", "format", "const",
                      "uniqueItems", "multipleOf", "additionalProperties", "properties", "items"}


def pointer(key):
    return string(key).replace("~", "~0").replace("/", "~1")


def resolve(doc, node):
    seen = set()
    while type(node) is dict and "$ref" in node:
        ref = string(node["$ref"])
        require(set(node) <= {"$ref", "description", "summary"} and ref.startswith("#/")
                and ref not in seen, "unsupported reference, export native facts")
        seen.add(ref)
        node = doc
        for part in ref[2:].split("/"):
            node = node[part.replace("~1", "/").replace("~0", "~")]
    require(type(node) is dict, "expected a schema object")
    return node


def variants(kind, value):
    if kind in BOUNDS:
        require(count(value) if kind in LENGTHS else number(value), "invalid bound")
        return {name: {"below": "max" in kind.lower(), "at": "exclusive" not in kind,
                       "above": "min" in kind.lower()}[name]
                for name in ("below", "at", "above")
                if not (kind in LENGTHS and not value and name == "below")}
    if kind == "type":
        types = value if isinstance(value, list) else [value]
        require(types and len(types) == len(set(types)) and set(types) <= TYPES, "invalid type")
        result = {"is-" + t: True for t in types}
        if "null" not in types:
            result["null-value"] = False
        if not {"object", "string", "number", "array", "boolean"} <= set(types):
            result["wrong-type"] = False
        return result
    if kind == "enum":
        require(type(value) is list and value and len(set(map(encode, value))) == len(value),
                "invalid enum")
        return {**{f"member-{i}": True for i in range(len(value))}, "outside": False}
    if kind == "required":
        return {"present": True, "missing": False}
    if kind == "additionalProperties":
        return {"known": True, "unknown": False}
    if kind == "pattern":
        string(value)
        return {"match": True, "mismatch": False, "prefix": None, "suffix": None}
    if kind == "format":
        string(value)
    if kind == "multipleOf":
        require(number(value) and value > 0, "invalid multiple")
    return {"valid": True, "invalid": False}


def compatible(doc, node):
    """Normalize only losslessly representable OpenAPI 3.0 constraints."""
    if not str(doc.get("openapi", "")).startswith("3.0."):
        return node
    node = dict(node)
    nullable = node.pop("nullable", False)
    require(type(nullable) is bool, "nullable must be boolean")
    if nullable:
        require(type(node.get("type")) is str, "nullable needs explicit type or native facts")
        node["type"] = [node["type"], "null"]
    for bound in ("minimum", "maximum"):
        key = "exclusive" + bound.title()
        if key in node:
            exclusive = node.pop(key)
            require(type(exclusive) is bool, "3.0 exclusive flag must be boolean")
            if exclusive:
                require(bound in node, "missing exclusive boundary")
                node[key] = node.pop(bound)
    return node


def normalize(doc, node, depth=0):
    """Only fold compositions whose validation and field coordinates are preserved."""
    require(depth < 64, "recursive schema, export native facts")
    node = dict(compatible(doc, resolve(doc, node)))
    for key in ("oneOf", "anyOf"):
        if key not in node:
            continue
        parts = node.pop(key)
        require(isinstance(parts, list) and len(parts) >= 2 and "type" not in node,
                "ambiguous union, export native facts")
        names = []
        for child in parts:
            branch = normalize(doc, child, depth + 1)
            require(set(branch) == {"type"} and type(branch["type"]) is str,
                    "complex alternative needs native branch evidence")
            names.append(branch["type"])
        require(len(names) == len(set(names)) and not {"integer", "number"} <= set(names),
                "overlapping union, export native facts")
        node["type"] = names
    if "allOf" in node:
        parts = node.pop("allOf")
        require(type(parts) is list and parts, "empty allOf")
        for child in parts:
            sub = normalize(doc, child, depth + 1)
            require(not ({"additionalProperties"} & (set(node) | set(sub))),
                    "closed intersection requires native evidence")
            for name, value in sub.items():
                if name == "properties":
                    props = node.setdefault(name, {}).copy()
                    require(not props.keys() & value.keys(), "ambiguous property intersection")
                    node[name] = {**props, **value}
                elif name == "required":
                    node[name] = sorted(ids(node.get(name, []), name) | ids(value, name))
                elif name in node:
                    same(node[name], value, "ambiguous allOf " + name)
                else:
                    node[name] = value
    return node


def walk(doc, node, path, emit, depth=0):
    node = normalize(doc, node, depth)
    unsupported = set(node) - SUPPORTED - META
    require(not unsupported, f"export unsupported constraints as native facts: {sorted(unsupported)}")
    require(set(node) & SUPPORTED, f"unconstrained schema at {path}, export native facts")
    if not (set(node) & (SUPPORTED - {"required", "properties", "items", "additionalProperties", "uniqueItems"})
            or node.get("additionalProperties") is False or node.get("uniqueItems") is True):
        require(node.get("properties") or "items" in node,
                f"unconstrained field {path}, export explicit native facts")
        emit(path, "container", "array" if "items" in node else "object",
             {"present": True, "malformed": False})
    if "default" in node:
        emit(path, "default", node["default"], {"omitted": None, "supplied": None})
    if "properties" in node or "required" in node:
        require(node.get("properties") or "type" in node, "empty schema, provide source evidence")
    properties = node.get("properties", {})
    require(type(properties) is dict, "invalid properties")
    required = ids(node.get("required", []), "required")
    require(required <= properties.keys(), "required property without schema")
    for k in sorted(set(node) & SUPPORTED - {"properties", "required", "items"}):
        v = node[k]
        if k in ("uniqueItems", "additionalProperties"):
            require(type(v) is bool, "export typed maps as native facts")
            if v == (k == "additionalProperties"):
                continue
        emit(path, k, v, variants(k, v))
    for key, child in sorted(properties.items()):
        sub = path + "/" + pointer(key)
        if key in required:
            emit(sub, "required", True, variants("required", True))
        walk(doc, child, sub, emit, depth + 1)
    if "items" in node:
        walk(doc, node["items"], path + "/*", emit, depth + 1)


def openapi(doc, subject, emit, response=None):
    import re
    require(re.fullmatch(r"3\.[01]\.\d+", doc["openapi"]), "use OpenAPI 3.0/3.1 JSON or native facts")
    matches = [(url, verb, item, op) for url, item in doc["paths"].items()
               for verb, op in item.items()
               if verb in "get put post delete options head patch trace".split()
               and op.get("operationId") == subject]
    require(len(matches) == 1, f"missing or ambiguous operationId: {subject}")
    url, verb, item, op = matches[0]
    require("$ref" not in item, "resolve path references first")
    prefix = verb.upper() + " " + url
    security = op.get("security", doc.get("security", []))
    require(type(security) is list, "invalid security declaration")
    if security:
        require(all(isinstance(x, dict) for x in security), "invalid security alternatives")
        probes = {"alternative-" + str(i): True for i in range(len(security))}
        probes.update(anonymous={} in security, invalid=False)
        emit(prefix + "/security", "identity", security, probes)
    params = {}
    for group in (item, op):
        local = set()
        for raw in group.get("parameters", []):
            param = resolve(doc, raw)
            key = (string(param["in"]), string(param["name"]))
            require(key not in local, "duplicate parameter")
            local.add(key)
            params[key] = param
    for (loc, name), param in sorted(params.items()):
        path = prefix + "/" + loc + "/" + pointer(name)
        require(type(param.get("required", False)) is bool and
                (loc != "path" or param.get("required", True)), "invalid parameter required flag")
        if loc == "path" or param.get("required", False):
            emit(path, "required", True, variants("required", True))
        walk(doc, param["schema"], path, emit)
    if "requestBody" in op:
        body = resolve(doc, op["requestBody"])
        require(type(body.get("required", False)) is bool, "invalid request required flag")
        require(body["content"], "missing content")
        for media, item in sorted(body["content"].items()):
            path = prefix + "/body/" + pointer(media)
            if body.get("required", False):
                emit(path, "required", True, variants("required", True))
            walk(doc, item["schema"], path, emit)

    if response is None:
        return
    replies = op.get("responses")
    require(type(replies) is dict and replies, "missing OpenAPI responses")
    for status, item in sorted(replies.items()):
        require(re.fullmatch(r"default|[1-5](?:[0-9]{2}|XX)", status), "invalid response status")
        reply = resolve(doc, item)
        string(reply["description"])
        base = prefix + "/responses/" + status

        def output(path, kind, value, cases):
            response(path, kind, value, cases, status)

        headers = set()
        for name, raw in reply.get("headers", {}).items():
            require(name.lower() not in headers, "duplicate response header")
            headers.add(name.lower())
            header = resolve(doc, raw)
            path = base + "/header/" + pointer(name)
            require(type(header.get("required", False)) is bool, "invalid header required flag")
            if header.get("required", False):
                output(path, "required", True, variants("required", True))
            walk(doc, header["schema"], path, output)
        content = reply.get("content", {})
        require(type(content) is dict, "invalid response content")
        if content:
            require(status not in ("204", "205", "304") and not status.startswith("1") and verb != "head",
                    "body declared for bodyless response")
        if not content:
            if status not in ("204", "205", "304") and verb != "head" and not status.startswith("1"):
                basis = string(reply.get("x-no-body-basis"))
                require(re.fullmatch(r"\S+[:#]\S+", basis) and not re.search(
                        r"unknown|unconfirmed|todo|tbd|待确认", basis, re.I), "missing no-body anchor")
            output(base + "/body", "noBody", True, {"absent": True, "unexpected": False})
        for media, schema in sorted(content.items()):
            walk(doc, schema["schema"], base + "/body/" + pointer(media), output)


def inventory(policy, groups, proof):
    subjects = set(sum(groups.values(), [])) - set(groups["disable"])
    fields(policy, subjects)
    rules = {}
    for subject in sorted(subjects):
        sources = policy[subject]
        require(type(sources) is list and sources, f"missing field sources: {subject}")
        for source in sources:
            names = "kind location file sha256 environments semantics".split()
            if source["kind"] in ("schema", "native"):
                names += ["direction", "outcome"]
                require(source["direction"] in ("request", "response"), "unknown field direction")
                if source["direction"] == "request":
                    require(source["outcome"] == "", "request cannot specify response status")
                else:
                    string(source["outcome"])
            fields(source, names)
            texts(source, "location")
            if not isinstance(source["semantics"], dict):
                string(source["semantics"])
            else:
                require(source["semantics"], "empty semantics")
            require(ids(source["environments"], "environments"), "missing field environments")
            file = proof.add(source["file"])
            same(source["sha256"], proof.files[source["file"]], "field source hash")
            doc = read(file)
            kind = source["kind"]
            before = len(rules)

            def emit(path, constraint, value, cases, status=None):
                direction = "response" if status else source.get("direction", "request")
                outcome = status or source.get("outcome", "")
                slot = "slot-" + digest([subject, direction, outcome, source["location"], path])[:24]
                key = "field-" + digest([slot, constraint])[:24]
                require(key not in rules, f"duplicate/conflicting rule {subject} {path} {constraint}")
                if constraint in ("pattern", "format"):
                    semantics = source["semantics"]
                    require(type(semantics) is dict, "declare validation runtime")
                    names = "engine version flags matching unit normalization".split()
                    if "step" in semantics:
                        names.append("step")
                    if "format_mode" in semantics:
                        names.append("format_mode")
                    fields(semantics, names)
                    texts(semantics, "engine version matching unit normalization")
                    ids(semantics["flags"], "flags")
                    if constraint == "format":
                        require(semantics.get("format_mode", semantics["matching"]) == "assertion",
                                "unconfirmed format assertion, export native facts")
                    if constraint == "pattern":
                        require(semantics["matching"] != "assertion", "declare regex matching mode")
                if constraint in ("minLength", "maxLength"):
                    runtime = source["semantics"]
                    unit = runtime.get("unit") if isinstance(runtime, dict) else runtime
                    require(unit in ("bytes", "utf8", "utf16", "codepoints"), "unknown length unit")
                rules[key] = dict(subject=subject, path=path, direction=direction, outcome=outcome,
                                  slot=slot, constraint=constraint, value=value,
                                  variants=cases, source=source)

            if kind == "openapi":
                for path_item in doc["paths"].values():
                    for method, operation in path_item.items():
                        if method in "get put post delete options head patch trace".split():
                            require(string(operation.get("operationId")) in set(sum(groups.values(), [])),
                                    "unclassified OpenAPI operation")
            if kind == "schema":
                walk(doc, doc, "$", emit)
            elif kind == "openapi":
                openapi(doc, subject, emit, emit)
            elif kind == "none":
                require(len(sources) == 1, "mixed no-input declaration")
                same(doc, dict(subject=subject, inputs=[], schema=dict(
                    type="object", properties={}, additionalProperties=False)), "no-input proof")
                continue
            elif kind == "native":
                fields(doc, ("subject", "rules"))
                same(doc["subject"], subject, "native subject")
                require(type(doc["rules"]) is list, "native rule list required")
                for row in doc["rules"]:
                    fields(row, "path constraint value variants anchor".split())
                    texts(row, "path constraint anchor")
                    cases = row["variants"]
                    require(type(cases) is dict and all(type(v) is bool for v in cases.values())
                            and set(cases.values()) == {True, False}, "native positive/negative cases")
                    for name in cases:
                        string(name)
                    name = row["constraint"]
                    if source["direction"] == "response":
                        require(row["path"] == "$" or row["path"].startswith("$/"),
                                "native response needs JSON pointer")
                    if name not in SUPPORTED:
                        require(":" in row["anchor"] or "#" in row["anchor"], "native predicate anchor")
                    require(name not in ("profile", "noBody"), "reserved native constraint")
                    if name in SUPPORTED:
                        for variant, outcome in variants(name, row["value"]).items():
                            require(variant in cases and (outcome is None or outcome == cases[variant]),
                                    f"missing native branch: {variant}")
                    emit(row["path"], name, dict(parameter=row["value"], anchor=row["anchor"]), cases)
            else:
                raise ValueError("unknown field source")
            require(len(rules) > before, f"no extracted rules for {subject}")
    # Keep direct child names for exact closed-object and missing-key probes.
    children = {}
    for row in rules.values():
        parent, _, name = row["path"].rpartition("/")
        key = (row["subject"], row["direction"], row["outcome"], row["source"]["location"], parent)
        child = children.setdefault(key, dict(properties=set(), required=set()))
        name = name.replace("~1", "/").replace("~0", "~")
        child["properties"].add(name)
        if row["constraint"] == "required":
            child["required"].add(name)
    for row in rules.values():
        key = (row["subject"], row["direction"], row["outcome"], row["source"]["location"], row["path"])
        if key in children or row["constraint"] == "additionalProperties":
            row["shape"] = {k: sorted(v) for k, v in children.get(
                key, dict(properties=[], required=[])).items()}
    return rules


def branches(rules, subjects=None):
    return { (r["subject"], name, env, variant): outcome
             for name, r in sorted(rules.items()) if subjects is None or r["subject"] in subjects
             for env in sorted(r["source"]["environments"])
             for variant, outcome in sorted(r["variants"].items()) }


def requirement(key):
    return dict(zip(("subject", "rule", "environment", "variant"), key))


def identity(key):
    return "F-" + digest(key)[:24]

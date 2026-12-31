"""Wire coordinates, executable example checks and offline OpenAPI 3.1 exchange."""
import json
from acceptance_core import OPENAPI
import re

from contract_runtime import descend, portable
from field_sources import SUPPORTED, TYPES, openapi, pointer, variants
from gate_checks import encode, fields, ids, require, string, unique
from gate_contracts import same
from runtime_evidence import http_entry

VERBS = "get put post delete options head patch trace".split()
LOCATIONS = {"path", "query", "header", "cookie"}
MEDIA = "application/json"


def coordinates(item, meta):
    path = meta["path"]
    if path == "$" or path.startswith("$/"):
        parts = (["body", MEDIA] if http_entry(item) else ["value"]) + path.split("/")[1:]
    else:
        prefix = item["entry"]
        if meta["direction"] == "response":
            prefix += "/responses/" + meta["outcome"]
        require(path.startswith(prefix + "/"), "field outside operation " + path)
        parts = path[len(prefix)+1:].split("/")
    return [p.replace("~1", "/").replace("~0", "~") for p in parts]


def route(item):
    match = re.fullmatch(r"([A-Z]+) (/[^\s?#]*)", string(item["entry"]))
    require(match and match[1].lower() in VERBS, "provide an OpenAPI method and path")
    clean = re.sub(r"\{[^/{}]+\}", "", match[2])
    require(not set(clean) & set("{}"), "malformed path template")
    return match[1].lower(), match[2]


def check_wire(item):
    http = http_entry(item)
    seen = set()
    for slot, f in item["fields"].items():
        string(slot)
        side, status, at = f["direction"], f["outcome"], f["at"]
        require(side in ("request", "response") and
                (status in item["outcomes"] if side == "response" else status == ""), "field outcome")
        require(type(at) is list and at and all(string(p) for p in at), "invalid wire path")
        coord = side, status, tuple(at)
        require(coord not in seen, "duplicate field coordinate")
        seen.add(coord)
        if http:
            require(at[0] in (LOCATIONS | {"body", "security"} if side == "request" else {"header", "body"}),
                    "invalid HTTP field location")
            if at[0] == "security":
                require(len(at) == 1 and "identity" in f["constraints"], "invalid security field")
            elif "noBody" in f["constraints"]:
                require(at == ["body"] and side == "response", "invalid noBody")
            else:
                require(len(at) >= 2, "missing parameter or media")
                if at[0] == "body":
                    require(re.fullmatch(r"[^/\s]+/[^/\s]+", at[1]), "invalid media type")
        else:
            require(at[0] == "value", "use native value envelope")
        rules = f["constraints"]
        require(type(rules) is dict and rules, "missing field constraints")
        kinds = set(f["types"])
        require(type(f["types"]) is list and len(kinds) == len(f["types"]), "duplicate wire type")
        if "noBody" in rules:
            same(rules, {"noBody": True}, "bodyless rule")
            same(f["types"], ["absent"], "absent type")
        else:
            require(kinds and kinds <= TYPES, "invalid field types")
        if "type" in rules:
            t = rules["type"]
            same(sorted(t if type(t) is list else [t]), sorted(kinds), "declared type")
        for k, v in rules.items():
            if k in SUPPORTED:
                variants(k, v)
            if k in ("required", "uniqueItems"):
                require(v is True, "invalid presence constraint")
            if k == "additionalProperties":
                require(v is False, "expected closed object")
    for side, status, at in seen:
        if len(at) > (2 if http else 1):
            require((side, status, at[:-1]) in seen, "missing parent field")


def document_fields(item, side, outcome=""):
    return {k: v for k, v in item["fields"].items()
            if v["direction"] == side and v["outcome"] == outcome and v["at"] != ["security"]}


def check_examples(item, samples):
    http = http_entry(item)
    for name, scenario in item["scenarios"].items():
        example = samples[name]
        bad, native = [], dict(scenario["predicates"])
        for side in ("request", "response"):
            payload = example[side]
            require(type(payload) is dict, "example envelope")
            specs = document_fields(item, side, scenario["outcome"] if side == "response" else "")
            roots = {v["at"][0] for v in specs.values() if "noBody" not in v["constraints"]}
            require(payload.keys() <= roots, "undocumented example location")
            if http:
                for loc in payload:
                    names = {v["at"][1] for v in specs.values() if v["at"][0] == loc and len(v["at"]) > 1}
                    require(type(payload[loc]) is dict and payload[loc].keys() <= names, "undocumented wire field")
                    if loc == "body":
                        require(len(payload[loc]) == 1, "select one media type")
            for slot, f in specs.items():
                at = f["at"]
                if http and at[0] == "body" and len(at) > 1 and payload.get("body") and at[1] not in payload["body"]:
                    continue
                if http and at[0] == "body" and len(at) > 1 and side == "response":
                    require("body" in payload, "missing response body")
                doc = {"value": payload.get(at[0], {})} if http and len(at) > 1 else {"value": payload}
                parts = at[1:] if http and len(at) > 1 else at
                for present, value, indices in descend(doc, [pointer(p) for p in parts]):
                    if present and f["security"] == "secret":
                        require(value in ("<redacted>", "***"), "unmasked secret in example")
                    rules = f["constraints"]
                    checks = dict(rules)
                    if "noBody" not in rules:
                        checks.setdefault("type", f["types"])
                    for key, cap in checks.items():
                        path = slot + "/" + key + "".join("/" + str(i) for i in indices)
                        children = [g["at"][-1] for g in specs.values() if g["at"][:-1] == at]
                        rule = dict(constraint=key, value=cap, shape=dict(properties=children),
                                    source=dict(kind="wire", semantics=f["semantics"]))
                        ok = portable(rule, present, value)
                        if ok is None:
                            ok = native.pop(path, None)
                            require(type(ok) is bool, "missing independent native predicate " + path)
                        if not ok:
                            require(side == "request", "invalid response example " + path)
                            bad.append(path)
        require(not native, "unused native predicates")
        same(sorted(bad), sorted(scenario["violations"]), "request example violations " + name)


def schema(specs, at):
    here = next(f for f in specs.values() if f["at"] == at)
    rules = here["constraints"]
    result = {k: v for k, v in rules.items() if k in (SUPPORTED | {"default"}) - {"required", "items", "properties"}}
    kinds = here["types"]
    result.setdefault("type", kinds[0] if len(kinds) == 1 else kinds)
    result["description"] = here["description"]
    children = sorted((v["at"][-1], v) for v in specs.values() if v["at"][:-1] == at)
    for key, f in children:
        sub = schema(specs, at + [key])
        if key == "*" and "array" in kinds:
            result["items"] = sub
        else:
            require("object" in kinds, "invalid schema nesting")
            result.setdefault("properties", {})[key] = sub
            if "required" in f["constraints"]:
                result.setdefault("required", []).append(key)
    return result


def bind_fields(doc, op, item, samples, target, side, outcome=""):
    specs = document_fields(item, side, outcome)
    headers = set()
    for key, f in sorted(specs.items()):
        if "noBody" in f["constraints"]:
            target["x-no-body-basis"] = "contract#" + key
            continue
        if len(f["at"]) != 2:
            continue
        loc, name = f["at"]
        model = schema(specs, f["at"])
        examples = {k: {"value": s[side][loc][name]} for k, s in sorted(samples.items())
                    if (not outcome or item["scenarios"][k]["outcome"] == outcome)
                    and name in s[side].get(loc, {}) and (outcome or not item["scenarios"][k]["violations"])}
        data = dict(schema=model)
        if examples:
            data["examples"] = examples
        required = "required" in f["constraints"]
        if loc == "body":
            from gate_checks import digest
            component = "Schema_" + digest([op, side, outcome, name])[:24]
            doc["components"]["schemas"][component] = model
            data["schema"] = {"$ref": "#/components/schemas/" + component}
            node = target if outcome else target.setdefault("requestBody", dict(required=required))
            if not outcome:
                same(node["required"], required, "body required across media")
            node.setdefault("content", {})[name] = data
        else:
            data.update(required=required, description=f["description"])
            if loc == "header":
                require(name.lower() not in headers and name.lower() != "content-type" and
                        (outcome or name.lower() not in {"accept", "authorization"}), "reserved or duplicate header")
                headers.add(name.lower())
            if outcome:
                target.setdefault("headers", {})[name] = data
            else:
                data.update({"in": loc, "name": name})
                target.setdefault("parameters", []).append(data)


def published(row):
    return row["disposition"] == "enable" and not row["target"]["disabled"] and http_entry(row["target"])


def build(operations, version):
    doc = dict(openapi=OPENAPI, info=dict(title="API contract", version=string(version)),
               paths={}, components=dict(schemas={}, securitySchemes={}))
    paths = {}
    for op, row in sorted(operations.items()):
        item, samples = row["target"], row["examples"]
        if not published(row):
            continue
        verb, url = route(item)
        canonical = re.sub(r"\{[^{}]+\}", "{}", url)
        require(paths.setdefault(canonical, url) == url and verb not in doc["paths"].setdefault(url, {}),
                "conflicting HTTP routes")
        schemes = doc["components"]["securitySchemes"]
        for name, spec in item["schemes"].items():
            require(re.fullmatch(r"[a-zA-Z0-9._-]+", name), "invalid security scheme name")
            same(schemes.setdefault(name, spec), spec, "conflicting security schemes")
            kind = spec["type"]
            attrs = {"apiKey": {"name", "in"}, "http": {"scheme", "bearerFormat"}, "mutualTLS": set(),
                     "oauth2": {"flows"}, "openIdConnect": {"openIdConnectUrl"}}
            require(kind in attrs and spec.keys() <= attrs[kind] | {"type", "description"},
                    "unsupported OpenAPI security attributes")
            if kind == "apiKey":
                require(spec["in"] in ("cookie", "header", "query") and string(spec["name"]), "apiKey")
            elif kind == "http":
                string(spec["scheme"])
            elif kind == "openIdConnect":
                string(spec["openIdConnectUrl"])
            elif kind == "oauth2":
                flows = spec["flows"]
                require(type(flows) is dict and flows and flows.keys() <= {
                    "authorizationCode", "clientCredentials", "implicit", "password"}, "invalid OAuth flows")
                for flow, config in flows.items():
                    names = {"scopes"}
                    if flow != "implicit":
                        names.add("tokenUrl")
                    if flow in ("implicit", "authorizationCode"):
                        names.add("authorizationUrl")
                    require(names <= config.keys() <= names | {"refreshUrl"}, "OAuth flow endpoints")
                    for field in config.keys() - {"scopes"}:
                        string(config[field])
                    require(type(config["scopes"]) is dict and
                            all(type(v) is str for v in config["scopes"].values()), "OAuth scopes")
        security = next((f["constraints"]["identity"] for f in item["fields"].values()
                         if f["at"] == ["security"]), [])
        require(type(security) is list and all(type(x) is dict for x in security)
                and {k for req in security for k in req} == item["schemes"].keys(), "security scheme binding")
        for req in security:
            for scopes in req.values():
                ids(scopes, "security scopes")
        api = doc["paths"][url][verb] = dict(operationId=op, summary=item["summary"], security=security,
                                            description=item["authentication"] + " / " + item["permissions"],
                                            responses={})
        api["x-contract-scenarios"] = {k: dict(s, example=samples[k]) for k, s in item["scenarios"].items()}
        bind_fields(doc, op, item, samples, api, "request")
        params = {p["name"] for p in api.get("parameters", []) if p["in"] == "path" and p["required"]}
        same(sorted(params), sorted(re.findall(r"\{([^/{}]+)\}", url)), "path parameter binding")
        for code, text in sorted(item["outcomes"].items()):
            reply = api["responses"][code] = dict(description=text)
            bind_fields(doc, op, item, samples, reply, "response", code)
            if "content" not in reply:
                reply.setdefault("x-no-body-basis", "contract#absent-response")
    return doc if doc["paths"] else None


def roundtrip(doc, operations):
    """Re-extract independent field coordinates and constraints using the G03 parser."""
    wanted = {op for op, r in operations.items() if published(r)}
    found = [v["operationId"] for path in doc["paths"].values() for v in path.values()]
    same(sorted(found), sorted(wanted), "OpenAPI operation set")
    for op in sorted(wanted):
        item = operations[op]["target"]
        actual, expected = {}, {}

        def emit(path, key, value, probes, status=None):
            actual.setdefault(path, {})[key] = value

        openapi(doc, op, emit, emit)
        for f in item["fields"].values():
            path = item["entry"] + ("/responses/" + f["outcome"] if f["outcome"] else "")
            path += "/" + "/".join(map(pointer, f["at"]))
            caps = {k: v for k, v in f["constraints"].items() if k in SUPPORTED | {"identity", "noBody", "default"}}
            if not ("noBody" in caps or "identity" in caps):
                caps.setdefault("type", f["types"][0] if len(f["types"]) == 1 else f["types"])
            expected[path] = caps
        if "response" in item["absent"]:
            for code in item["outcomes"]:
                expected[item["entry"] + "/responses/" + code + "/body"] = {"noBody": True}
        same(actual, expected, "OpenAPI field round trip " + op)


def flow(value):
    # JSON flow collections are a YAML subset. Keep non-BMP characters intact.
    text = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)
    return (text.replace("\u0085", "\\u0085").replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029"))


def yaml_text(obj, level=0):
    """A deterministic YAML 1.2 subset. JSON flow sequences and quoted scalar keys."""
    lines = []
    for key, value in sorted(obj.items()):
        prefix = "  " * level + flow(key) + ":"
        if type(value) is dict and value:
            lines.extend([prefix + "\n", yaml_text(value, level + 1)])
        else:
            lines.append(prefix + " " + flow(value) + "\n")
    return "".join(lines)


def parse_yaml(text):
    decoder = json.JSONDecoder(object_pairs_hook=unique)
    stack = [{}]
    for line in text.splitlines():
        depth = len(line) - len(line.lstrip(" "))
        require(depth % 2 == 0 and depth // 2 < len(stack), "invalid YAML nesting")
        stack = stack[:depth // 2 + 1]
        key, end = decoder.raw_decode(line, depth)
        require(type(key) is str and key not in stack[-1] and line[end:end+1] == ":", "invalid YAML key")
        if end + 1 == len(line):
            stack[-1][key] = {}
            stack.append(stack[-1][key])
        else:
            value, last = decoder.raw_decode(line, end + 2)
            require(line[end+1] == " " and last == len(line), "invalid YAML value")
            stack[-1][key] = value
    encode(stack[0])
    return stack[0]

"""Field-level negative generation and a second pass over the serialized OpenAPI subset."""
import json
import re
from urllib.parse import parse_qsl, unquote

from gate_checks import digest, encode, fields, require, unique


def mutations(spec, value, prefix=""):
    kind = spec["type"]
    if value is None:
        return
    if prefix:
        yield prefix+"~type", {} if kind!="object" else False
        if not spec.get("nullable"):
            yield prefix+"~null",None
    if kind=="object":
        yield prefix+"*",dict(value,__unknown__=True)
        for key in spec["required"]:
            yield prefix+key,{k:v for k,v in value.items() if k!=key}
        for key,child in spec["properties"].items():
            if key in value:
                for label,v in mutations(child,value[key],prefix+key+"."):
                    yield label,dict(value,**{key:v})
    elif kind=="array" and value:
        for label,v in mutations(spec["items"],value[0],prefix+"0."):
            yield label,[v,*value[1:]]
    elif kind=="string":
        if spec.get("minLength",0)>0:
            yield prefix+"~short","x"*(spec["minLength"]-1)
        if "maxLength" in spec:
            yield prefix+"~long","x"*(spec["maxLength"]+1)
        if "enum" in spec:
            yield prefix+"~enum",max(spec["enum"],key=len)+"!"
    elif kind in ("integer","number"):
        if "minimum" in spec:
            yield prefix+"~low",spec["minimum"]-1
        if "maximum" in spec:
            yield prefix+"~high",spec["maximum"]+1


def generate(fid,req,successes,suite,conforms,limit):
    targets = set()
    def expected(spec,prefix):
        if spec["type"]=="object":
            for k,v in spec["properties"].items():
                expected(v,prefix+k+".")
        elif spec["type"]=="array":
            expected(spec["items"],prefix+"0.")
        else:
            targets.add(prefix+"~type")
    expected(req,"")
    seen = set()
    for origin,row in successes:
        for label,value in mutations(req,row["body"]):
            if label in seen:
                continue
            seen.add(label)
            require(not conforms(value,req),"D06 ineffective mutation "+label)
            key = fid+"-invalid-"+label
            require(key not in suite,"D06 duplicate generated case "+key)
            large = len(encode(value).encode())>limit
            suite[key] = dict(row,body=value,status=413 if large else 400,
                              code="PAYLOAD_TOO_LARGE" if large else "VALIDATION_ERROR",data=None,effects=[],
                              origin=origin,field=label,dynamic={},empty=row["method"]=="HEAD")
            if row.get("observe"):
                suite[key]["writes"] = []
    require(targets<=seen,"D06 supply populated success examples "+str(sorted(targets-seen)))


def parameters(route,item,schema):
    keys = re.findall(r"\{([a-zA-Z0-9_]+)\}",route)
    require(len(set(keys))==len(keys) and not re.search("[{}]",re.sub(r"\{\w+\}","",route)),"D03 path parameters")
    desc = (item or {}).get("parameters",{})
    require(set(desc)<={"path","query"} and set(desc.get("path",{}))<=set(keys),"D03 unknown parameters")
    params = []
    for kind,names in (("path",keys),("query",desc.get("query",{}))):
        for key in names:
            require(re.fullmatch("[a-zA-Z0-9_]+",key),"D03 parameter name")
            spec = desc.get(kind,{}).get(key,dict(type="string"))
            schema(spec)
            require(spec["type"] in ("string","integer","boolean","number"),"D03 scalar parameter expected")
            params.append({"in":kind,"name":key,"required":True,"schema":spec})
    return params


def valid_path(route,path,params,conforms):
    pattern = re.escape(route)
    for entry in params:
        if entry["in"]=="path":
            name = entry["name"]
            pattern = pattern.replace(re.escape("{"+name+"}"),"([^/?#]+)")
    match = re.fullmatch(pattern,path.split("?")[0])
    require(match and path.isascii() and not re.search(r"%(?![a-fA-F\d]{2})",path),"D03 concrete path")
    pairs = parse_qsl(path.partition("?")[2],keep_blank_values=True,strict_parsing=True)
    query = dict(pairs)
    names = {p["name"] for p in params if p["in"]=="query"}
    if set(query)!=names or len(pairs)!=len(query):
        return False
    values = iter(match.groups())
    for param in params:
        value = query[param["name"]] if param["in"]=="query" else unquote(next(values))
        spec = param["schema"]
        if spec["type"]!="string":
            try:
                value = json.loads(value)
            except ValueError:
                return False
        if not conforms(value,spec):
            return False
    return True


def verify(api,suite,mapping):
    from delivery_contract import conforms
    doc = json.loads(json.dumps(api,allow_nan=False),object_pairs_hook=unique)
    fields(doc,["openapi","info","paths","components"])
    require(doc["openapi"]=="3.0.3" and doc["info"]["version"] and doc["info"]["title"],"D07 OpenAPI header")
    operations = {}
    for route,methods in doc["paths"].items():
        for method,op in methods.items():
            fid = op["operationId"]
            require(fid not in operations and route.startswith("/") and method in
                    "get post put patch delete head options".split(),"D07 operation "+fid)
            params = op["parameters"]
            require({p["name"] for p in params if p["in"]=="path" and p["required"]}==
                    set(re.findall(r"\{(\w+)\}",route)),"D07 path binding "+fid)
            require(all(set(ref)<=set(doc["components"]["securitySchemes"]) for ref in op["security"]),
                    "D07 security scheme")
            operations[fid] = dict(method=method,path=route,statuses=sorted(op["responses"]),examples=[])
            for code,response in op["responses"].items():
                require(re.fullmatch("[245][0-9]{2}",code) and response["description"],"D07 response status")
                if "content" not in response:
                    require(method=="head" or code in ("204","205"),"D07 missing response")
                    continue
                entry = response["content"]["application/json"]
                for cid,v in entry["examples"].items():
                    row = suite[cid]
                    require(mapping[cid]["feature"]==fid and code==str(row["status"]) and
                            conforms(v["value"],entry["schema"]) and v["value"]["code"]==row["code"] and
                            digest(v["value"].get("data"))==digest(row["data"]),"D07 response "+cid)
                    operations[fid]["examples"].append(cid)
    require(set(operations)=={v["feature"] for v in mapping.values()},"D07 operation coverage")
    for cid,row in suite.items():
        op = operations[mapping[cid]["feature"]]
        if cid in ("C2","C404"):
            continue
        require(str(row["status"]) in op["statuses"] and row["method"].lower()==op["method"] and
                (row.get("empty") or cid in op["examples"]),"D07 missing example "+cid)
        if row["status"]<300 and row["body"] is not None:
            req = doc["paths"][op["path"]][op["method"]]["requestBody"]["content"]["application/json"]
            require(conforms(row["body"],req["schema"]) and req["examples"][cid]["value"]==row["body"],
                    "D07 request "+cid)
    return operations

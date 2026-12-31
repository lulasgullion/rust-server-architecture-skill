"""Freeze typed JSON examples, request boundaries, implementation scope and test oracles."""
import delivery_fields as checks
from acceptance_core import OPENAPI
import delivery_samples
import re

from delivery_runtime import HEALTH,probe
from delivery_build import allowed
from gate_checks import encode, fields, require, string


def obj(properties):
    return dict(type="object",properties=properties,required=list(properties),additionalProperties=False)


def draft(data):
    features = data["functional-requirements"]
    return dict(interfaces={k:dict(module="",request=obj({}),response=obj({}),anchors={},tests=[])
                            for k in features if k!="F1"},shared_files=[],
                cases={k:dict(path=features[c["feature"]]["path"],body=None,headers={},
                              code="OK" if c["kind"]=="success" else "",data=None)
                       for k,c in data["use-cases"].items() if k not in HEALTH})


def schema(spec,depth=0):
    require(depth<12 and type(spec) is dict,"D02 invalid schema")
    if depth:
        string(spec.get("description"))
    kind = spec["type"]
    allowed = {"object":{"properties","required","additionalProperties"},"array":{"items"},
               "string":{"minLength","maxLength"},"integer":{"minimum","maximum"},
               "number":{"minimum","maximum"},"boolean":set()}
    require(kind in allowed and set(spec)<=allowed[kind]|{"type","description","enum","nullable"} and
            type(spec.get("nullable",False)) is bool,"D02 unsupported schema rule")
    for bound in ("minLength","maxLength"):
        if bound in spec:
            require(type(spec[bound]) is int and 0<=spec[bound]<=1048576,"D02 invalid length")
    for bound in ("minimum","maximum"):
        if bound in spec:
            require(type(spec[bound]) is int or kind=="number" and type(spec[bound]) is float,"D02 invalid bound")
    if "enum" in spec:
        require(type(spec["enum"]) is list and spec["enum"] and
                len({encode(x) for x in spec["enum"]})==len(spec["enum"]),"D02 empty or duplicate enumeration")
        if kind not in ("object","array"):
            require(all(conforms(v,{k:x for k,x in spec.items() if k!="enum"}) and v is not None
                        for v in spec["enum"]),"D02 inconsistent enumeration")
    for low,high in (("minLength","maxLength"),("minimum","maximum")):
        if low in spec and high in spec:
            require(spec[low]<=spec[high],"D02 reversed range")
    if kind=="object":
        require(spec["additionalProperties"] is False and type(spec["properties"]) is dict and
                type(spec["required"]) is list and set(spec["required"])<=set(spec["properties"]) and
                len(spec["required"])==len(set(spec["required"])),"D02 object policy")
        for k,v in spec["properties"].items():
            require(re.fullmatch("[a-z][a-z0-9_]*",k),"D02 invalid field "+k)
            schema(v,depth+1)
    if kind=="array":
        schema(spec["items"],depth+1)


def conforms(value,spec):
    if value is None:
        return spec.get("nullable",False)
    if "enum" in spec and value not in spec["enum"]:
        return False
    kind = spec["type"]
    if kind=="object":
        return type(value) is dict and set(spec["required"])<=set(value)<=set(spec["properties"]) and all(
            conforms(v,spec["properties"][k]) for k,v in value.items())
    if kind=="array":
        return type(value) is list and all(conforms(v,spec["items"]) for v in value)
    if kind=="string":
        return type(value) is str and spec.get("minLength",0)<=len(value)<=spec.get("maxLength",len(value))
    if kind=="boolean":
        return type(value) is bool
    return (type(value) is int or kind=="number" and type(value) is float) and (
        spec.get("minimum",value)<=value<=spec.get("maximum",value))


def contract(data,plan,required=()):
    features = data["functional-requirements"]
    cases = data["use-cases"]
    fields(plan,{"interfaces","cases","shared_files"}|(set(plan)&{"batches","witnesses","operations","isolated_load","load_profile"}))
    witnesses = delivery_samples.descriptors(data,plan)
    limit = int(data["project-profile"]["constraints"].get("K_BODY_BYTES","4096"))
    app = "apps/"+data["project-profile"]["name"]+"/src/"
    fields(plan["interfaces"],set(features)-{"F1"})
    fields(plan["cases"],set(cases)-set(HEALTH))
    shared = plan["shared_files"]
    require(type(shared) is list and len(shared)==len(set(shared)),"D01 change budget")
    budget = set(shared).union(*(set(it["anchors"]) for it in plan["interfaces"].values()))
    expected = set(required)
    if any(f["effects"] or f["dependencies"] for f in features.values()):
        expected.add("acceptance/observer.py")
    if plan["interfaces"]:
        expected.add(app+"modules/mod.rs")
    require(expected<=budget,"D01 missing file budget "+str(sorted(expected-budget)))
    for path in budget:
        require(allowed(path),"D01 disallowed change "+path)
        require(not any(k in ("",".","..",".git","target") for k in string(path).split("/"))
                and not re.search(r"[\\:]",path),"D01 invalid change path")
    suite,paths,mapping = dict(HEALTH),{},{}
    security = {}
    modules,boundary = {},{}
    for fid,feature in features.items():
        method,route = feature["method"].lower(),feature["path"]
        require(method not in paths.setdefault(route,{}) and not route.startswith("//"),"D01 duplicate operation")
        item = plan["interfaces"].get(fid)
        if fid=="F1":
            req,res = None,obj({"status":dict(type="string",description="服务状态",enum=["ok"])})
        else:
            fields(item,{"module","request","response","anchors","tests"}|(set(item)&{"parameters","dynamic","red","writes"}))
            module = item["module"]
            require(re.fullmatch("[a-z][a-z0-9_]*",module) and item["tests"] and item["anchors"] and
                    type(item["tests"]) is list and type(item["anchors"]) is dict,"D01 complete "+fid)
            require(modules.setdefault(feature["module"],module)==module and
                    len(set(modules.values()))==len(modules),"D01 inconsistent module")
            require(all(string(k) for k in item["tests"]) and
                    all(string(v) for v in item["anchors"].values()),"D01 tests and anchors")
            req,res = item["request"],item["response"]
            if req is not None:
                schema(req)
                require(req["type"]=="object" and not req.get("nullable") and req["properties"],"D02 body requires fields")
            if res is not None:
                schema(res)
            prefix = app+"modules/"+module+"/"
            require({app+"bootstrap.rs",prefix+"http.rs"}<=set(item["anchors"]) and
                    prefix+"mod.rs" in budget,"D01 incomplete module entry "+fid)
        require(method!="head" or res is None,"D05 HEAD response must be empty")
        params = re.findall(r"\{([a-zA-Z0-9_]+)\}",route)
        if fid!="F1":
            pattern = re.escape(route)
            for key in params:
                pattern = pattern.replace(re.escape("{"+key+"}"),"[^/?#]+")
            require(not any(v["method"]==feature["method"] and re.fullmatch(pattern,v["path"])
                            for v in HEALTH.values()),"D03 reserved regression probe "+fid)
        operation = dict(operationId=fid,summary=feature["title"],description=feature["description"],
            parameters=checks.parameters(route,item,schema),
            responses={},security=[])
        paths[route][method] = operation
        if feature["protected"]:
            security["bearerAuth"] = dict(type="http",scheme="bearer")
            operation["security"] = [{"bearerAuth":[]}]
        if req:
            operation["requestBody"] = dict(required=True,content={"application/json":{"schema":req,"examples":{}}})
        successes = []
        tested = set()
        for cid,c in cases.items():
            if c["feature"]!=fid:
                continue
            empty = method=="head" or c["status"] in (204,205)
            if c["kind"]=="success":
                require(empty==(res is None),"D05 empty response mismatch")
            if cid in HEALTH:
                row = suite[cid]
            else:
                example = plan["cases"][cid]
                fields(example,{"body","code","data","headers","path"}|(set(example)&{"repeat_of"}))
                pattern = re.escape(route)
                for key in params:
                    pattern = pattern.replace(re.escape("{"+key+"}"),"[^/?#]+")
                require(re.fullmatch(pattern,example["path"].split("?")[0]) and
                        not re.search(r"[\s#{}]",example["path"]),"D03 concrete scenario path "+cid)
                require(checks.valid_path(route,example["path"],operation["parameters"],conforms)
                        or c["status"] in (400,422),"D03 invalid parameters "+cid)
                headers = example["headers"]
                require(type(headers) is dict and all(re.fullmatch("[A-Za-z][A-Za-z0-9-]+",k) and
                        re.fullmatch("TEST_[A-Z0-9_]+",v) for k,v in headers.items()),"D04 use TEST_ environment keys")
                names = {name.lower() for name in headers}
                require(len(names)==len(headers) and not names.intersection(
                    {"host","content-length","transfer-encoding","connection","content-type"}),"D04 header collision")
                if feature["protected"] and c["kind"]=="success":
                    require("authorization" in names,"D04 missing authorized test "+cid)
                if c["status"]==401:
                    require("authorization" not in names,"D04 missing anonymous example")
                row = suite[cid] = probe(feature["method"],example["path"],c["status"],example["code"],
                    example["data"],example["body"],headers=headers,feature=fid,effects=c["effects"],
                    dependencies=feature["dependencies"],observe=bool(feature["dependencies"] or feature["effects"]))
                if row["observe"]:
                    row["witnesses"] = {k:witnesses[k] for k in feature["dependencies"] or ["state"]}
                    writes = item.get("writes",{effect:list(row["witnesses"]) for effect in feature["effects"]}
                                      if len(row["witnesses"])==1 else {})
                    fields(writes,feature["effects"])
                    require(all(isinstance(keys,list) and keys and set(keys)<=set(row["witnesses"])
                                for keys in writes.values()),"D01 effect mapping "+fid)
                    row["writes"] = sorted({d for effect in c["effects"] for d in writes[effect]})
                row["empty"] = empty
                if c["kind"]=="success" and item.get("dynamic"):
                    dynamic = item["dynamic"]
                    require(type(row["data"]) is dict and type(dynamic) is dict and set(dynamic)<=set(row["data"])
                            and set(dynamic.values())<={"uuid","positive"},"D05 dynamic matcher")
                    row.update(dynamic=dynamic,response_schema=res)
                    from delivery_runtime import match_data
                    require(match_data(row,row["data"]),"D05 invalid dynamic sample")
                fingerprint = encode([row["body"],row["path"],{k.lower():v for k,v in headers.items()},
                                      cid if row["observe"] else None])
                if "repeat_of" in example:
                    origin = example["repeat_of"]
                    require(row["observe"] and origin!=cid and cases[origin]["feature"]==fid and
                            "repeat_of" not in plan["cases"][origin] and
                            all(example[k]==plan["cases"][origin][k] for k in ("body","path","headers")),
                            "D03 invalid repeat "+cid)
                    row["repeat_of"] = origin
                require(fingerprint not in tested,"D03 duplicate test "+cid)
                tested.add(fingerprint)
            if c["kind"]=="success":
                require((conforms(row["body"],req) if req else row["body"] is None) and
                        (conforms(row["data"],res) if res else row["data"] is None) and row["code"]=="OK","D05 invalid success example "+cid)
                require(row["body"] is None or len(encode(row["body"]).encode())<=limit,"D05 oversized success "+cid)
                successes.append((cid,row))
            else:
                require(row["data"] is None and string(row["code"])!="OK","D05 invalid rejection "+cid)
        require(successes,"D05 missing success "+fid)
        if operation["parameters"]:
            values = []
            for cid,row in successes:
                parsed = {}
                require(checks.valid_path(route,row["path"],operation["parameters"],conforms,parsed),"D03 "+cid)
                values.append((cid,parsed))
            for param in operation["parameters"]:
                key = param["in"]+"/"+param["name"]
                boundary.setdefault(fid,{}).update(checks.boundaries(param["schema"],
                    [(cid,parsed[key]) for cid,parsed in values],key))
        if req:
            boundary.setdefault(fid,{}).update(checks.boundaries(req,[(cid,row["body"]) for cid,row in successes]))

            checks.generate(fid,req,successes,suite,conforms,limit)
        for cid,row in suite.items():
            if row.get("feature","F1")!=fid:
                continue
            mapping[cid] = dict(feature=fid,module=feature["module"],batch=feature["batch"],
                                criterion=cases[cid]["expected"] if cid in cases else "拒绝非法字段且无副作用")
            if row["path"].split("?")[0]!=route and not params or row["method"]!=feature["method"]:
                continue
            if req and row["status"]<300:
                operation["requestBody"]["content"]["application/json"]["examples"][cid] = {"value":row["body"]}
            if row.get("empty"):
                row["code"] = None
                operation["responses"][str(row["status"])] = dict(description="无响应体")
                continue
            props = dict(code=dict(type="string"),message=dict(type="string"),request_id=dict(type="string"))
            example = dict(code=row["code"],message="OK" if row["status"]<300 else row["code"],
                           request_id="00000000-0000-4000-8000-000000000000")
            if row["status"]<300:
                props["data"],example["data"] = res,row["data"]
            response = operation["responses"].setdefault(str(row["status"]),dict(
                description=feature["outputs"] if row["status"]<300 else "拒绝请求",
                content={"application/json":dict(schema=obj(props),examples={})}))
            response["content"]["application/json"]["examples"][cid] = {"value":example}
    for operations in paths.values():
        for op in operations.values():
            for param in op["parameters"]:
                param["schema"] = checks.schema31(param["schema"])
            for desc in [*op["responses"].values(),op.get("requestBody",{})]:
                for media in desc.get("content",{}).values():
                    media["schema"] = checks.schema31(media["schema"])
    api = dict(openapi=OPENAPI,info=dict(title=data["project-profile"]["name"],version="1.0.0"),
               paths=paths,components=dict(securitySchemes=security))
    require(set(cases)<=set(mapping)==set(suite),"D06 incomplete coverage")
    isolated = plan.get("isolated_load",{})
    fields(isolated,[fid for fid,v in features.items() if v["effects"] or v["dependencies"]])
    for fid,cid in isolated.items():
        selected = cid if isinstance(cid,list) else [cid]
        require(len(selected)==len(set(selected)) and set(selected)=={
            k for k,v in suite.items() if v.get("feature")==fid and v["status"]<300},
            "D05 explicitly isolate every load success "+fid)
        for k in selected:
            suite[k]["isolated_load"] = True
    delivery_samples.workload(suite,dict(data["capacity-plan"],load_profile=plan.get("load_profile",{})))
    import delivery_recovery
    delivery_recovery.targets(plan,suite)
    from delivery_batches import schedule
    return dict(suite=suite,boundaries=boundary,openapi=api,mapping=mapping,modules=modules,
                operations=checks.verify(api,suite,mapping),schedule=schedule(data,plan))

"""Per-method work products used by both the live run and the independent replay."""
from gate_checks import digest, require
import delivery_fields
import seven_worker


def execute(stage,results,suite,data,raw,app):
    from delivery_model import assist
    refs = assist(stage)
    from acceptance_core import application
    rows = {}
    source = digest([stage,data,raw,suite,results])
    for name,method in refs.items():
        calls = results.get("observations",{})
        if name=="end-to-end-testing":
            require(set(calls)==set(suite),"missing end-to-end cases")
            result = {k:dict(expected=suite[k]["status"],observed=v["status"],
                             request_id=v["request_id"],elapsed_ns=v["elapsed_ns"]) for k,v in calls.items()}
            require(all(v["expected"]==v["observed"] for v in result.values()),"unexpected response")
        elif name=="observability-validation":
            events = raw["runtime"]["events"]
            ids = {k:v["request_id"] for k,v in calls.items()}
            result = {k:dict(event=events.index("request_id="+rid+" status="+str(calls[k]["status"])),
                             request_id=rid,elapsed_ns=calls[k]["elapsed_ns"]) for k,rid in ids.items()}
            require(len(set(ids.values()))==len(suite),"missing log correlation")
        elif name=="openapi-spec-generation":
            result = delivery_fields.verify(results["openapi"],suite,results["mapping"])
        elif name=="api-to-testcase-generator":
            result = {}
            for cid,row in results["mapping"].items():
                group = result.setdefault(row["feature"],dict(success=[],rejection=[],fields={}))
                spec = suite[cid]
                group["success" if spec["status"]<300 else "rejection"].append(cid)
                if "field" in spec:
                    group["fields"][spec["field"]] = dict(case=cid,source=spec["origin"],oracle=spec["code"])
            require(all(x["success"] and x["rejection"] for x in result.values()),"missing test partition")
        elif name=="batch-code-implementation":
            changes = results["changes"]
            result = {k:dict(batch=v["batch"],positions=v["files"],tests=sorted(set(v["tests"])&set(changes["tests"])),
                             changed={p:changes["changes"][p]["after"] for p in v["files"]})
                      for k,v in changes["implementation"].items()}
            require(all(v["tests"] and v["changed"] for v in result.values()),"unlinked batch task")
        elif name=="pilot-test-driven-development":
            result = {k[:-4]:dict(before=v["status"],after=calls[k[:-4]]["status"],
                                   requests=[v["request_id"],calls[k[:-4]]["request_id"]])
                      for k,v in results["before"].items() if k.endswith("-red")}
            require(all(v["before"]>=400 and v["after"]<300 and len(set(v["requests"]))==2
                        for v in result.values()),"missing red to green transition")
        elif name=="regression-impact-analysis":
            prior = set(results["regression"]["prior"])
            require(prior<=set(calls) and set(calls)==set(suite),"lost cumulative scenario")
            result = dict(repeated=sorted(prior),added=sorted(set(calls)-prior),by_feature={})
            for cid in calls:
                result["by_feature"].setdefault(suite[cid].get("feature","F1"),[]).append(cid)
        elif name=="dependency-integration-testing":
            links = {}
            for cid,call in raw["runtime"]["calls"].items():
                for dep,spec in suite[cid].get("witnesses",{}).items():
                    a,b,c = (call["independent"][k][dep] for k in ("before","after","cleanup"))
                    require(a==c,"unrestored dependency "+dep)
                    links.setdefault(dep,{})[cid] = dict(identity=b["identity"],version=b["version"],
                        adapter=spec["kind"],changed=a["sha256"]!=b["sha256"],restored=c["sha256"])
            require(set(data["external-dependencies"])<=set(links),"unobserved dependency")
            result = dict(inventory=sorted(data["external-dependencies"]),readbacks=links)
        elif name=="release-readiness-review":
            result = dict(handoff=results["handoff"],native_tests=len(results["tests"]),
                          quality=sorted(results["quality"]),regression=len(calls),production=False)
            require(result["native_tests"] and calls and result["quality"],"missing delivery evidence")
        elif name=="deployment-validation":
            run = raw["runtime"]
            result = {}
            for kind,row in (("initial",run),("restart",run["restart"])):
                health = row["ready_after"]
                require(row["binary"]==run["binary"] and row["closed"] and row["exit"]==0 and
                        row["calls"]["C1"]["response"]["status"]==health["status"]==200,
                        "S09 missing readiness or release")
                result[kind] = dict(binary=row["binary"],listener=row["listener"],run=row["id"],
                                    last_probe=health["headers"]["X-Request-Id"],shutdown_ns=row["shutdown_ns"])
        elif name=="test-design-techniques":
            result = {}
            for fid in data["functional-requirements"]:
                rows_for_feature = {k:v for k,v in suite.items() if v.get("feature","F1")==fid}
                classes = {k:("success" if v["status"]<300 else "mutation" if v.get("field") else "rejection")
                           for k,v in rows_for_feature.items()}
                require({"success","rejection"}<=set(classes.values()),"D08 missing explicit control "+fid)
                result[fid] = dict(classes=classes,boundaries=results["boundaries"].get(fid,{}),
                    decisions={k:dict(identity=sorted(v.get("headers",{})),status=v["status"],
                                      effects=v.get("effects",[])) for k,v in rows_for_feature.items()})
        elif name=="property-based-testing":
            result = delivery_fields.property_checks(results["openapi"],suite,results["mapping"])
        elif name=="architecture-conformance-review":
            result = {}
            for fid,task in results["changes"]["implementation"].items():
                entry = "apps/"+app+"/src/"
                paths = task["files"]
                require(entry+"bootstrap.rs" in paths and entry+"modules/"+task["directory"]+"/http.rs" in paths
                        and all(paths.values()),"I11 missing module dispatch "+fid)
                result[fid] = dict(module=task["module"],anchors=paths,batch=task["batch"])
        elif name=="pilot-code-review":
            result = {}
            for fid,task in results["changes"]["implementation"].items():
                actual = {cid:calls[cid]["status"] for cid,row in suite.items() if row.get("feature")==fid}
                require(task["tests"] and set(task["tests"])<=set(results["changes"]["tests"]) and
                        any(v<300 for v in actual.values()) and any(v>=400 for v in actual.values()),
                        "I11 implementation needs both controls "+fid)
                result[fid] = dict(tests=task["tests"],cases=actual,rollback=task["recovery"])
        elif name in ("load-testing","performance-testing"):
            import delivery_samples as samples
            calculated = samples.analyze(suite,results["load-plan"],raw["runtime"]["windows"],
                                         {v["request_id"] for v in calls.values()})
            require(calculated==results["performance"],"V10 inconsistent load receipts")
            if name=="load-testing":
                result = dict(targets=calculated["load"]["targets"],windows=calculated["windows"])
            else:
                result = calculated["by_case"]
        elif name=="reproducible-build-verification":
            build = raw["build"]
            require(build["binary"]==raw["runtime"]["binary"]==results["reproduction"]["accepted"] and
                    build["source"]==digest(results["source-manifest"]),"H10 rebuild mismatch")
            result = dict(root=build["root"],source=build["source"],binary=build["binary"],
                          commands=sorted(build["logs"]),previous=results["reproduction"])
        elif name=="rollback-rehearsal":
            result = dict(recovery=results["recovery"],fallback=results["handoff"]["rollback"])
            require(result["fallback"]["binary"] and
                    (not result["recovery"]["applicable"] or result["recovery"]["proof"]),
                    "H10 no rollback evidence")
        elif name=="documentation":
            result = dict(application=app,command="cargo run --locked -p "+app,config=results["handoff"]["config"],
                          cases={cid:[v["method"],v["path"],v["status"]] for cid,v in suite.items()},
                          rollback=results["handoff"]["rollback"])
        else:
            raise ValueError("unsupported method "+name)
        require(result,"empty method "+name)
        proof = application(stage,name,method["sha256"],
                            {k:digest(v) for k,v in method["sections"].items()},source,result)
        rows[name] = dict(proof,result=result)
    return rows


def jobs(stage,results,ctx,raw,suite):
    payload = dict(results=results,suite=suite,data=ctx.data,raw=raw,app=ctx.app)
    rows = execute(stage,**payload)
    seven_worker.replay(stage,payload,rows)
    return rows

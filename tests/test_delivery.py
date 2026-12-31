"""Regression tests for the gated delivery path. Only isolated synthetic inputs."""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import uuid

from scripts import new_project
import delivery
import delivery_build as rust
import delivery_contract as design
import delivery_runtime as live
import delivery_model as model
import requirements as rq


def contract_example():
    data = rq.model.draft(dict(name="sample-api",owner="author",mode="personal",revision="1",
                              scope="skeleton",destination="sample"))
    data["functional-requirements"]["F2"] = dict(data["functional-requirements"]["F1"],
        method="POST",path="/v1/size",module="M2",title="检查大小")
    for source,target in (("C1","C3"),("C2","C4")):
        data["use-cases"][target] = dict(data["use-cases"][source],feature="F2",
                                         status=200 if target=="C3" else 400)
    plan = design.draft(data)
    plan["shared_files"] = ["apps/sample-api/src/modules/mod.rs","apps/sample-api/src/modules/size/mod.rs"]
    plan["interfaces"]["F2"].update(module="size",tests=["checks_size"],
        anchors={"apps/sample-api/src/bootstrap.rs":"size::routes","apps/sample-api/src/modules/size/http.rs":"fn size"},
        request=design.obj({"value":dict(type="string",minLength=1,description="输入")}),
        response=design.obj({"size":dict(type="integer",minimum=1,description="长度")}))
    plan["cases"]["C3"].update(body={"value":"x"},data={"size":1})
    plan["cases"]["C4"].update(body={"value":""},code="VALIDATION_ERROR")
    return data,plan


def observation(suite):
    calls = {}
    for i,(key,spec) in enumerate(sorted(suite.items())):
        rid = str(uuid.uuid4())
        body = dict(code=spec["code"],message="OK",request_id=rid)
        if spec["status"]<300:
            body["data"] = spec["data"]
        headers = {"Allow":"GET,HEAD","X-Request-Id":rid,"Content-Type":"application/json","Cache-Control":"no-store"}
        calls[key] = dict(sequence=i,started_ns=i*1000+1,ended_ns=i*1000+500,request=rq.digest(spec),response=dict(headers=headers,status=spec["status"],
                            body=json.dumps(body),elapsed_ns=123))
    reject = dict(status=1,diagnostic="cannot bind")
    return dict(id=uuid.uuid4().hex,pid=10,listener="Listening on 127.0.0.1:10000",exit=0,closed=True,
                invalid=reject,conflict=reject,binary=rq.sha(b"sample"),calls=calls)


class Delivery(unittest.TestCase):
    def test_all_methods_have_pinned_sections(self):
        for stage in "34567":
            self.assertEqual(list(model.assist(stage)),model.METHODS[stage])

    def test_real_responses_need_matching_header_body_method_and_cleanup(self):
        raw = observation(live.HEALTH)
        live.validate(raw,b"sample",live.HEALTH)
        for change in [lambda x:x.update(binary="wrong"),lambda x:x.update(closed=False),
                       lambda x:x.update(exit=2),lambda x:x["invalid"].update(status=0),
                       lambda x:x["calls"].pop("C404"),lambda x:x["calls"]["C1"]["response"].update(status=500),
                       lambda x:x["calls"]["C1"]["response"]["headers"].update({"X-Request-Id":"wrong"}),
                       lambda x:x["calls"]["C2"]["response"]["headers"].update(Allow="POST")]:
            bad = copy.deepcopy(raw)
            change(bad)
            with self.assertRaises(ValueError):
                live.validate(bad,b"sample",live.HEALTH)

    def test_contract_is_typed_and_complete(self):
        data,plan = contract_example()
        verified = design.contract(data,plan)
        self.assertEqual(set(verified["openapi"]["paths"]),{"/health","/v1/size"})
        self.assertIn("F2-invalid-value",verified["suite"])
        self.assertIn("F2-invalid-*",verified["suite"])
        for change in [lambda p:p["cases"].pop("C4"),lambda p:p["cases"]["C3"].update(data={"size":False}),
                       lambda p:p["cases"]["C3"].update(path="/wrong"),
                       lambda p:p["cases"]["C3"].update(headers={"Authorization":"plaintext"}),
                       lambda p:p["cases"]["C3"].update(body={"value":""}),
                       lambda p:p["cases"]["C4"].update(data={}),
                       lambda p:p["interfaces"]["F2"].update(tests=[])]:
            bad = copy.deepcopy(plan)
            change(bad)
            with self.assertRaises(ValueError):
                design.contract(data,bad)

    def test_rejects_unexecutable_design_before_freezing(self):
        data,plan = contract_example()
        with self.assertRaisesRegex(ValueError,"measure"):
            design.contract(data,plan,["acceptance/measure.py"])
        data["functional-requirements"]["F2"]["method"]="HEAD"
        with self.assertRaisesRegex(ValueError,"D05"):
            design.contract(data,plan)
        data,plan = contract_example()
        data["use-cases"]["C4"]["status"]=401
        plan["cases"]["C4"]["headers"]={"authorization":"TEST_TOKEN"}
        with self.assertRaisesRegex(ValueError,"D04"):
            design.contract(data,plan)
        plan["cases"]["C4"].update(headers={},body={"value":"x"})
        with self.assertRaisesRegex(ValueError,"D03"):
            design.contract(data,plan)
        plan["interfaces"]["F2"]["anchors"]={"sample":"fn test"}
        with self.assertRaisesRegex(ValueError,"D01"):
            design.contract(data,plan)

    def test_state_and_dependency_match_run_and_restore(self):
        suite = {"C1":dict(live.HEALTH["C1"],observe=True,effects=["write"],dependencies=["D1"])}
        raw = observation(suite)
        event = raw["calls"]["C1"]
        rid = event["response"]["headers"]["X-Request-Id"]
        for key in ("before","after","cleanup"):
            event[key] = dict(action=key,run=raw["id"],case="C1",instance="local",isolated=True,
                dependencies={"D1":dict(real=True,version="1",identity="tmp")},state=int(key=="after"),
                effects=["write"],request_id=rid,verified=True)
        live.validate(raw,b"sample",suite)
        for key,change in (("after",dict(run="other")),("after",dict(state=0)),("cleanup",dict(state=1)),
                           ("before",dict(isolated=False)),("after",dict(effects=[])),
                           ("after",dict(dependencies={})),("after",dict(request_id="other"))):
            bad = copy.deepcopy(raw)
            bad["calls"]["C1"][key].update(change)
            with self.assertRaises(ValueError):
                live.validate(bad,b"sample",suite)

    def test_export_rejects_private_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            (root/"main.rs").write_bytes(b"fn main() {}")
            self.assertEqual(rust.archive(rust.export(root)),rust.archive(rust.export(root)))
            (root/".env").touch()
            with self.assertRaisesRegex(ValueError,"I01"):
                rust.export(root)

    def test_history_cannot_skip_or_gain_extra_stages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            (root/"history").mkdir()
            ctx=SimpleNamespace(root=root,order="37")
            for k in ("4","7"):
                path=root/"history"/(k+".json")
                path.write_bytes(b"{}")
                with self.assertRaisesRegex(ValueError,"N18"):
                    delivery.accepted(ctx)
                path.unlink()

    def test_signatures_are_bound_to_stage_and_key_order(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat,PrivateFormat,NoEncryption
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp).resolve()
            root=home/"plan"
            root.mkdir()
            policy=home/"policy"
            m=dict(mode="enterprise",scope="skeleton",owner="author",destination=str(home/"app"))
            cfg=dict(mandate_sha256=rq.digest(m))
            files={"evidence":b"verified"}
            statement=rq.statement(m,files)["baseline_sha256"]
            for role in ("collector","reviewer"):
                key=Ed25519PrivateKey.generate()
                cfg[role]=dict(id=role,public_key=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex())
                (home/role).write_text(key.private_bytes(Encoding.Raw,PrivateFormat.Raw,NoEncryption()).hex())
            rq.write(policy,cfg)
            pin=rq.digest(cfg)
            for role in ("collector","reviewer"):
                rq.authorize(root,m,files,policy,pin,SimpleNamespace(role=role,key=home/role,statement=statement),stage="3")
            rq.authorize(root,m,files,policy,pin,stage="3")
            for path in root.glob("stage-3-*.json"):
                (root/path.name.replace("stage-3","stage-7")).write_bytes(path.read_bytes())
            with self.assertRaisesRegex(ValueError,"changed statement"):
                rq.authorize(root,m,files,policy,pin,stage="7")

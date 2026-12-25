"""Offline protocol fixture for the synthetic worker only."""
import json
import runpy
import sys

request = json.load(sys.stdin)
action = request["action"]


def measure(row):
    check = row["check"]
    if check == "isolation":
        return dict(isolated=True, ready=True)
    if check == "settings":
        return dict(encoding="utf8")
    if check in ("before", "after", "restored"):
        return request["snapshot"]
    if check == "baseline":
        return dict(restored=True, pending=[])
    if check == "residue":
        return dict(remaining=[], unexpected_writes=[], unexpected_ddl=[], outbound=[])
    if check == "instance":
        return dict(id="store-1", version="v2", mode="isolated", config=dict(encoding="utf8"))
    value = runpy.run_path("src/task/main.py")["handle"]()
    if check in ("module", "route"):
        return dict(id="store-1", version="v2", mode="isolated", calls=1, result=value)
    schema = dict(columns=dict(value=dict(type="integer", nullable=False, default=0)),
                  constraints=dict(nonnegative="value >= 0"), relations={}, indexes=dict(idx="value"))
    if check == "table":
        return schema
    if check in schema:
        return schema[check][row["subject"]]
    ok = check != "reject"
    if action == "inject_faults":
        return dict(fault=check, accepted=ok, unknown=ok, commits=int(ok))
    if action == "verify_recovery":
        return dict(resolved=True, pending=[], commits=int(ok))
    return dict(result=value, query=check)


print(json.dumps({k: measure(r) for k, r in request["probes"].items()}))

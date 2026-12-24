"""Bind a native run to the test engine's independent discovery and completion export."""

import re

from gate_checks import fields, ids, passed, read, require, string
from gate_contracts import same


def check_plan(spec, commands):
    fields(spec["tests"], commands)
    fields(spec["checks"], commands)
    for gate, suites in spec["tests"].items():
        fields(suites, commands[gate])
        fields(spec["checks"][gate], suites)
        for name, tests in suites.items():
            require(ids(tests, name), "empty native discovery")
            rules = spec["checks"][gate][name]
            fields(rules, tests)
            for policy in rules.values():
                fields(policy, ("rerun", "required"))
                string(policy["rerun"])
                require(ids(policy["required"], "required native checks"), "missing native checks")


def pinned(proof, pin):
    fields(pin, ("file", "sha256"))
    value = read(proof.add(pin["file"]))
    same(proof.files[pin["file"]], pin["sha256"], "native engine export pin")
    return value


def engine(proof, pin, suite, name, run, version, command, selected, rules):
    """A launcher exit code, test name or command string alone cannot establish execution."""
    data = pinned(proof, pin)
    expected = dict(run_id=run, version=version, command=command, suite=name,
                    runner=suite["runner"], workspace=suite["workspace"])
    fields(data, [*expected, "selected", "events"])
    same({k: data[k] for k in expected}, expected, "native engine identity or command")
    require(ids(data["selected"], "engine selection") == set(selected), "native selection mismatch")
    fields(data["events"], selected)
    images = {}
    for test, status in selected.items():
        event = data["events"][test]
        fields(event, "before loaded after started finished status checks".split())
        image = string(event["before"])
        require(re.fullmatch("[a-f0-9]{64}", image), "native test image digest")
        same(event["after"], image, "native image changed")
        same(event["status"], status, "native engine result")
        images[test] = image
        if status != "PASS":
            same(event["checks"], {}, "ignored native checks")
            require(event["loaded"] in (None, image) and event["started"] is False
                    and event["finished"] is False, "ignored test reported execution")
            continue
        same(event["loaded"], image, "native loaded image")
        passed(event["started"] is True and event["finished"] is True, "incomplete native execution")
        fields(event["checks"], rules[test]["required"])
        for key, check in event["checks"].items():
            raw = pinned(proof, check)
            same(raw, dict(run_id=run, suite=name, test=test, image=image, check=key,
                           status="PASS"), "native assertion receipt")
    return images

"""Independent discovery, oracle, event and mutation evidence for backend protocols."""
from gate_checks import digest, encode, fields, ids, read, require, string, texts
from gate_contracts import hash_value, same


def pinned(ref, proof):
    fields(ref, ("file", "sha256"))
    path = proof.add(ref["file"])
    same(proof.files[ref["file"]], ref["sha256"], "independent evidence pin")
    return read(path)


def reconcile(contracts, rules, review, proof, sources):
    """The independent exporter inventories slots even when the schema yields no rule."""
    from api_contracts import group_fields, parameter
    groups = group_fields(rules)
    fields(review, contracts)
    for subject, item in contracts.items():
        audit = review[subject]
        fields(audit, "reviewer contract export".split())
        string(audit["reviewer"])
        same(audit["contract"], digest(item), "independent API review " + subject)
        observed = pinned(audit["export"], proof)
        require(audit["export"]["sha256"] not in {s["sha256"] for s in sources[subject]},
                "independent discovery export required")
        fields(observed, "subject registration binding serialization outcomes fields absent".split())
        texts(observed, "registration binding serialization")
        same(observed["subject"], subject, "discovery operation")
        same(ids_list(observed["outcomes"]), sorted(item["outcomes"]), "terminal inventory")
        same(ids_list(observed["absent"]), sorted(item["absent"]), "absent directions")
        fields(observed["fields"], item["fields"])
        for slot, meta in item["fields"].items():
            row = observed["fields"][slot]
            group = groups[slot]
            constraints = {name: parameter(rule) for name, rule in group.items() if name != "profile"}
            names = "direction outcome location path types profiles unit".split()
            fields(row, names + ["constraints", "anchor", "aliases", "environments"])
            string(row["anchor"])
            ids(row["aliases"], "wire aliases")
            same({k: row[k] for k in names}, {k: meta[k] for k in names}, "native field " + slot)
            same(row["constraints"], constraints, "native constraints " + slot)
            for rule in group.values():
                same(ids_list(row["environments"]), sorted(rule["source"]["environments"]),
                     "native environments")
                sem = rule["source"]["semantics"]
                if isinstance(sem, dict) and "unit" in sem:
                    same(row["unit"], sem["unit"], "measurement unit")
            from api_contracts import inferred
            for alias in row["aliases"]:
                _, required = inferred({"alias": dict(path=alias)})
                require(set(required) <= set(meta["profiles"]), "alias profile missing " + alias)


def ids_list(items):
    return sorted(ids(items, "discovery"))


def no_echo(marker, obj):
    # Empty or short synthetic inputs are unsuitable as substring canaries.
    if isinstance(marker, str) and marker.strip():
        if isinstance(obj, dict):
            for key, value in obj.items():
                no_echo(marker, key)
                no_echo(marker, value)
        elif isinstance(obj, list):
            if all(type(v) is str for v in obj):
                no_echo(marker, "".join(obj))
            for value in obj:
                no_echo(marker, value)
        elif isinstance(obj, str):
            require(marker != obj and (len(marker) < 6 or marker not in obj), "secret echo")


def validate_chain(rules, contracts, case, events, result):
    """An ordered slice of one attempt. No cross-attempt stitching or silent slot skips."""
    target = rules[case["rule"]]
    require(type(events) is list and events, "missing validator events")
    seen = set()
    progress = {}
    rejected = []
    response = False
    collect = result["state"].get("error_rules")
    local = result["state"].get("rule_accepted", result["accepted"])
    for event in events:
        fields(event, "rule field accepted normalized".split())
        key = event["rule"]
        rule = rules.get(key)
        require(rule and key not in seen and rule["subject"] == target["subject"], "unknown or repeated event")
        seen.add(key)
        response |= rule["direction"] == "response"
        require(not response or rule["direction"] == "response", "response before request")
        if rule["direction"] == "response":
            same(rule["outcome"], result["state"]["outcome"], "event terminal")
        require(type(event["accepted"]) is bool and event["field"] == rule["path"], "event coordinate")
        slot = rule["slot"]
        meta = contracts[rule["subject"]]["fields"][slot]
        order = meta["order"] + ["profile"]
        index = order.index(rule["constraint"])
        prior = progress.get(slot, -1)
        require(index > prior, "event order")
        if rejected and collect is None:
            require(rule["constraint"] == "profile" and slot == target["slot"]
                    and key == case["rule"] and not event["accepted"]
                    and rules[rejected[0]]["slot"] == slot, "event after rejection")
        if index != prior + 1:
            require(rejected and rule["constraint"] == "profile", "missing prerequisite event")
        progress[slot] = index
        if not event["accepted"]:
            rejected.append(key)
    require(case["rule"] in seen, "missing validator hit")
    require(bool(rejected) == (not result["accepted"]), "inconsistent event decision")
    if not rejected:
        for slot, index in progress.items():
            count = len(contracts[target["subject"]]["fields"][slot]["order"])
            require(index >= count - 1, "missing final validator event")
    if collect is not None:
        same(collect, rejected, "ordered error set")
    if rejected and not local and target["constraint"] != "profile" and collect is None:
        same(rejected[0], case["rule"], "first rejection")
    if rejected and case["variant"].startswith("priority"):
        same(rules[rejected[0]]["constraint"], result["state"]["winner"], "priority event")
    hit = next(e for e in events if e["rule"] == case["rule"])
    same(hit, dict(rule=case["rule"], field=result["field"], accepted=local,
                   normalized=result["normalized"]), "validator decision")


def outcomes(ctx, judgments, proof):
    """Bind every input to an independent native judgment before freezing the cases."""
    from api_contracts import verify_output
    if not ctx.cases:
        fields(judgments, [])
        return {}
    report = pinned(judgments, proof)
    fields(report, ("engine", "version", "source", "observations"))
    texts(report, "engine version source")
    rows = report["observations"]
    fields(rows, ctx.cases)
    for key, case in ctx.cases.items():
        row = rows[key]
        rule = ctx.rules[case["rule"]]
        sample = ctx.examples[key]["input"]
        verdict = case["expected"]
        fields(row, "input branch predicate matched decision events output native control".split())
        string(row["predicate"])
        same(row["input"], digest(sample), "oracle input")
        same(row["branch"], ctx.examples[key]["branch"], "oracle branch")
        require(row["matched"] is True, "native sample does not exercise declared scenario")
        same(row["decision"], verdict, "independent result tuple")
        validate_chain(ctx.rules, ctx.contracts, case, row["events"], verdict)
        from contract_runtime import verify_sample, field_terminal, header_probe
        require(type(row["native"]) is dict, "native predicate map")
        verify_sample(ctx, case, sample, row)
        output = row["output"]
        field_terminal(ctx, case, sample, output)
        fields(output, ("document", "metadata"))
        require(isinstance(output["metadata"], dict), "terminal metadata")
        envelope = output["document"]
        require(type(envelope) is dict and set(envelope) <= {"value"}, "terminal document")
        if rule["direction"] == "response":
            if header_probe(rule):
                envelope = {"value": output["metadata"]["headers"]}
            verify_output(rule, dict(document=envelope, indices=sample["context"].get("indices", []),
                          mode="live" if verdict["accepted"] else "mutation",
                          outcome=rule["outcome"], location=rule["source"]["location"]), sample, verdict)
        meta = ctx.contracts[rule["subject"]]["fields"][rule["slot"]]
        if meta["security"] == "secret":
            no_echo(sample["value"], output)
    return rows


def check_emission(ctx, key, raw):
    sample = ctx.examples[key]["input"]
    rule = ctx.rules[ctx.cases[key]["rule"]]
    expected = ctx.judgments[key]["output"]
    same(raw["emission"], expected, "full terminal output")
    from contract_runtime import field_terminal, header_probe
    field_terminal(ctx, ctx.cases[key], sample, raw["emission"])
    same(raw["control"], ctx.judgments[key]["control"], "live control attribution")
    if "output" in raw:
        doc = {"value": expected["metadata"]["headers"]} if header_probe(rule) else expected["document"]
        same(raw["output"]["document"], doc, "full response document")
    meta = ctx.contracts[rule["subject"]]["fields"][rule["slot"]]
    if meta["security"] == "secret":
        no_echo(sample["value"], [raw["emission"], raw["actual"], raw["logs"]])


def check_control(item, rule, proof, invocations):
    """Read two independent execution records and require different builds."""
    seen = set()
    for side in ("original", "mutant"):
        ref = item["executions"][side]
        obs = pinned(ref, proof)
        fields(obs, "run_id version case input_sha256 rule artifact invocation observed".split())
        for key in ("run_id", "version", "case", "input_sha256"):
            same(obs[key], item[key], "control " + key)
        same(obs["rule"], rule, "mutated rule")
        hash_value(obs["artifact"])
        string(obs["invocation"])
        require(obs["artifact"] not in seen and obs["invocation"] not in seen, "reused mutation execution")
        require(obs["invocation"] not in invocations, "reused mutation invocation across rules")
        invocations[obs["invocation"]] = dict(obs, side=side, changed=[] if side == "original" else [rule])
        seen.update([obs["artifact"], obs["invocation"]])
        same(obs["observed"], item[side], "control observation")

"""Common invariants for locally replayed and independently signed acceptance."""
from gate_checks import digest, require, string


OPENAPI = "3.1.0"


def application(stage, name, skill, sections, source, result):
    """Pin the exact method, its input and its product, including on replay."""
    require(sections and result and all(sections.values()), "empty method application "+name)
    body = dict(stage=stage, name=name, skill_sha256=skill, methods=sections,
                input_sha256=source, output_sha256=digest(result))
    return dict(body, task=digest(body))


def cumulative(prior, current, required, label):
    old, actual, expected = map(list, (prior, current, required))
    for items in old, actual, expected:
        require(len(items)==len(set(items)), label+" duplicate test")
    before, after = set(old), set(actual)
    require(before<=after and after==set(expected), label+" missing or unexpected cumulative tests")
    return dict(prior=sorted(before), current=sorted(after), added=sorted(after-before),
                coverage=digest(sorted(after)))


def restoration(failure, cause, repair, restored, evidence):
    for v in (cause, repair, restored, evidence):
        string(v)
    require(cause.strip()!=repair.strip(), "recovery must distinguish cause and repair")
    return dict(failure=digest(failure), cause=cause, repair=repair, restored=restored, evidence=evidence)


def record(mode, stage, jobs, expected, evidence, previous, recoveries, regression):
    require(mode in ("personal","enterprise") and evidence and previous, "incomplete acceptance bindings")
    require(set(jobs)==set(expected) and jobs, "missing or extra helper "+stage)
    tasks = {}
    for name,item in jobs.items():
        proof = {k:item[k] for k in ("stage","name","skill_sha256","methods","input_sha256","output_sha256")}
        require(item["stage"]==stage and item["name"]==name and item["methods"] and
                item["task"]==digest(proof), "unbound method "+name)
        tasks[name] = item["task"]
    body = dict(schema=1, mode=mode, stage=stage, previous=previous, evidence=evidence,
                tasks=tasks, recoveries=recoveries, regression=regression, release_authorized=False)
    return dict(body, receipt=digest(body))

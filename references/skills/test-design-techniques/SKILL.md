---
name: test-design-techniques
description: 由每条约束生成等价类、上下界、决策表与状态迁移，保留单条变体。
---

# test-design-techniques

Offline selection adapted from https://github.com/aks-builds/quality-skills/tree/dbe5dcc80cf4c457152379b38038e26ab992737f/skills/test-design-techniques/SKILL.md by aks-builds. MIT (see bundled LICENSE). Examples and links abridged for protocol-neutral, offline use.

## Equivalence partitioning

Partition the input domain into classes where every value within a class is expected to behave the same. Pick one representative per class.

## Boundary value analysis

Bugs cluster at boundaries: 0, 1, max, max+1, just-above, just-below. For every numeric / ordered input, test:

- Just below the lower bound (invalid).
- At the lower bound (valid).
- Just above the lower bound.
- Just below the upper bound.
- At the upper bound.
- Just above the upper bound (invalid).

## Decision tables

For features driven by combinations of conditions, list every relevant combination and the expected outcome.

## State-transition testing

For stateful objects / workflows, model the states and the transitions between them. Test each transition at least once; for high-risk flows, test invalid transitions too.

## Combining techniques

Real testing combines techniques:

- **Equivalence + boundary** — pick representatives per partition; for partitions with edges, test the boundaries.
- **Decision table + boundary** — for each row's numeric conditions, test the boundaries.
- **Pairwise + boundary** — at each pair of values, also test boundary values within.
- **State transition + decision table** — for transitions guarded by conditions, table out the conditions.
- **Example-based + property-based** — examples for known cases; properties for the rest.

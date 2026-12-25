---
name: architecture-conformance-review
description: 复核实际模块、调用与设计依赖，检查架构边界和实现偏差。仅在分批重构 G09 的授权工程内使用。
---

# Architecture Conformance Review

## Check the dependency graph

Inspect imports, construction and runtime dispatch. Compare the observed adjacency list with the allowed dependencies, including isolated modules. Explain shared infrastructure and forbid accidental dependencies on legacy handlers.

## Resolve design drift

Check changed symbols against the authorized task and target contracts. Inspect for unimplemented branches, fallback and debug bypasses. Record the finding and its evidence. Return unresolved design changes to design review.

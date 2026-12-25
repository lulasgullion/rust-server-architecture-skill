---
name: regression-impact-analysis
description: 沿反向依赖计算影响闭包，逐批重跑累计测试与属性反例。仅在分批重构 G09 的授权工程内使用。
---

# Regression Impact Analysis

## Follow consumers

Start with owners of changed and removed paths. Walk transitive consumers and collect operations, fields, scenarios and shared infrastructure users. Retain impacted future work separately until its delivery wave.

## Replay accepted history

Union the current tests with every previously accepted case. Use a new run ID against the new source. Recheck oracles, cleanup, property seeds and historical failures. Account for missing cases individually and block regressions.

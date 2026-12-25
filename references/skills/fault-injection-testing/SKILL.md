---
name: fault-injection-testing
description: 在独立授权的隔离环境验证故障、重试及恢复。用于 G10 真实依赖与历史数据验收。
---

# Fault Injection Testing

## Contain injected faults

明确影响范围与停止条件。仅对授权的隔离资源验证拒绝、超时、受理后断连、重试、重复投递和重启，保存实际注入位置与时序。

## Confirm recovery

先查权威终态再决定重试。核查每个关联键的提交次数、未决状态和补偿，恢复依赖并独立读回环境和数据。

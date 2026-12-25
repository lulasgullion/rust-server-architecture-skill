---
name: concurrency-testing
description: 受控并行操作的竞争、去重及最终一致性验收。
---

# Concurrency Testing

## Observe contention

在独立快照上并发执行同键操作，保留并发区间和每次提交的结果，独立读取最终记录，检查更新丢失。

## Verify idempotent effects

复用同一请求键重试，分别记录返回值和权威提交次数。区分重复请求、重复确认和不可逆重复提交。

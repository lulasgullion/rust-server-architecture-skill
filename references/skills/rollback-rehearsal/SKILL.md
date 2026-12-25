---
name: rollback-rehearsal
description: 按触发条件实测停止、恢复、回切及替代恢复路径。
---

# Rollback Rehearsal

## Execute the recovery plan

逐步记录触发者、执行指令、时间、前后条件、时限及失败动作。停止候选写入后对账，恢复旧端再放量。

## Exercise restoration

从恢复点实际恢复，按表和键读回。不可逆迁移走事先批准的替代路径，并用旧端请求和累计回归确认可继续服务。

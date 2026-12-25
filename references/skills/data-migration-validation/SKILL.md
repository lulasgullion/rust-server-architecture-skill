---
name: data-migration-validation
description: 验证历史快照、结构变化、逐记录对账及回退。用于 G10 真实依赖与历史数据验收。
---

# Data Migration Validation

## Preserve representative history

按状态和历史异常分层取样，保留脱敏关联键、空值和归属。核准快照摘要，先在隔离位置验证能否恢复。

## Reconcile every key

独立读取迁移前后及恢复状态，逐键逐列比较新增、删除、修改与总数。验证失败中断、补数重入和回退。禁止把未采集的数据解释为空。

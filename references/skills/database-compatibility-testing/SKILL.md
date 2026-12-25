---
name: database-compatibility-testing
description: 核对表结构、字段、索引、约束、事务与新旧系统读写组合。用于 G10 真实依赖与历史数据验收。
---

# Database Compatibility Testing

## Inspect the schema

从实际连接导出表列、类型、空值、默认值、索引、唯一性和关系。逐表对照基线并检查读回，记录字段精度、时间、编码等边界。

## Exercise transactions

在隔离快照上验证提交、回滚、并发和新旧四种读写组合。检查另一连接的可见状态、关联记录和未预期写入。没有数据库时用依赖清单证明范围。

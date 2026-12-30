---
name: rust-workspace-engineering
description: 按 Cargo 元数据验证新建 Rust 工作区的成员、路径和交付边界。
---

# rust-workspace-engineering

## Check members

从锁定元数据读取成员，核对根目录、版本、目标类型和路径。必须覆盖应用、四个共享库与 xtask，保留独立的 Infra 成员。

## Inventory files

按所属 crate 清点文件和上级目录，记录生成依据、逐文件摘要与可执行的验收条件，禁止把工作树其他文件带入交付。

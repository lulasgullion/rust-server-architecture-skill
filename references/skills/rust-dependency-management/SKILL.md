---
name: rust-dependency-management
description: 审查 Cargo 工作区的依赖来源、锁定版本、功能开关及用途。
---

# rust-dependency-management

## Resolve packages

把完整解析图按包名和版本与锁文件逐项核对，保留来源、校验值和直接使用者。仅接受已固定的注册表和登记的本地成员。

## Audit features

逐 crate 记录普通、开发、构建及条件依赖的声明范围、默认开关、显式特性与解析结果，标出同名多版本。

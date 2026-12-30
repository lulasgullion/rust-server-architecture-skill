---
name: rust-service-foundation
description: 为 Rust 服务建立 HTTP、生命周期、诊断、校验和按需资源的基础验收依据。
---

# rust-service-foundation

## Trace the service

沿入口、路由、协议、校验和关闭函数核查调用点，把响应结构、拒绝场景和诊断边界绑定到代码和测试。

## Plan resources

从每项功能的依赖清单反查使用模块，逐项保留前提、失败路径、恢复和探针。未接入的资源保持关闭。

---
name: middleware-integration-testing
description: 验证缓存、消息和对象存储的真实行为及恢复。用于 G10 真实依赖与历史数据验收。
---

# Middleware Integration Testing

## Check cache boundaries

用隔离键验证往返、过期、失效及跨实例读回。无缓存时结合清单和调用路径核实不存在对应写入。

## Trace delivery and storage

消息按关联键核对发送、顺序、重复消费、重投和重启。对象按路径、权限、内容、删除后读取与残留验证。无对应组件时核实没有隐式访问。

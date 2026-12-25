---
name: deployment-validation
description: 在隔离环境逐实例核对部署、依赖、配置与服务探活。
---

# Deployment Validation

## Inspect the deployed instance

从部署端回读每个实例实际加载的制品摘要、配置、开关和依赖版本。记录启停命令与隔离条件。

## Check live endpoints

执行独立的存活、就绪和权限探测。恢复后通过真实入口重做检查，不能用启动成功推断可用。

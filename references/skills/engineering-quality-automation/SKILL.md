---
name: engineering-quality-automation
description: 在新建工程内验证可执行检查、持续集成入口、异常清理和恢复证据。
---

# engineering-quality-automation

## Check automation

编译检查交付的十个脚本，核验 CI 引用和 Cargo 的架构、格式、静态检查与测试结果。

## Verify recovery

核对失败记录的顺序和摘要链，复验委托、目标和恢复点。阻断未处理的失败，不覆盖用户已有文件。

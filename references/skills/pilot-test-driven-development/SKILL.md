---
name: pilot-test-driven-development
description: 在已冻结测试契约的迁移试点中，以逐任务的失败、通过和重构记录驱动最小实现。
---

# pilot-test-driven-development

## Expose a specific failure

每个开发任务从冻结套件选出能证伪实现的用例，运行于旧版或尚未完成的候选。记录失败值、用例、源码修订和判据。命令缺失、连接错误或准备失败不能充当有效断言失败。

## Implement and repeat

在最小替换边界内实现功能。保持用例输入和判据摘要不变，复跑并独立读回。保持接口稳定，重构后再跑相同用例及影响范围。三次原始记录均应能从独立采集历史取回，最后一次对应交付源码。

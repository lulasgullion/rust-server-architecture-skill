---
name: endurance-testing
description: 验证长时间运行、时钟连续性与降压恢复。
---

# Endurance Testing

## Sustain traffic

用约定时间和持续负载观察完整窗口，保留全部失败样本，禁止删减末段。分段比较延迟及内存增长。

## Verify cooldown

在降压后再次采样，核对连接、排队和在途工作恢复到预算范围，未完成的操作逐个追踪。

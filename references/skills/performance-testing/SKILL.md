---
name: performance-testing
description: 在同一流量与数据快照下比较新旧性能并复算尾延迟。
---

# Performance Testing

## Match performance inputs

按操作、版本和档位固定输入分布及快照。分别计时两个实现，排除预热混入，标出不可比条件及获批限制。

## Recompute latency

按完成时间归属和独立请求编号排重，保留超时。用原始样本的最近秩复算分位数，避免平均多个窗口的分位数。

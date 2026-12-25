---
name: behavior-equivalence-testing
description: 对照行为场景、状态、异步终态、幂等和外部副作用。
---

# behavior-equivalence-testing

仅在授权的独立环境操作。将每个方法关联到具体测试、源码行和观察结果。

## Check state transitions

从行为场景核对起始状态、请求、受理、中间状态、到期读回和错误路径。不可将受理当作最终完成。

## Verify effects

独立观察实际提交、通知及调用顺序，对并发重试和未知终态按关联键对账。未观测不能记为零。

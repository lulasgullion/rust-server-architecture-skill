---
name: async-workflow-testing
description: 验证异步受理、消息投递、确认、回调和限时恢复，定位丢失或重复的执行。
---

# async-workflow-testing

仅在授权的独立环境操作。将每个方法关联到具体测试、源码行和观察结果。

## Follow asynchronous delivery

按唯一关联标识复核入队、事件、消费、回调及确认的顺序、次数与负载。在同步场景验证没有隐含投递，并记录适用边界。

## Check bounded recovery

在隔离环境按批准计划执行超时、重试、中断和恢复，核对窗口内终态、提交次数、幂等和并发后的权威读回。

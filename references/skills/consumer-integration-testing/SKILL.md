---
name: consumer-integration-testing
description: 在隔离环境确认实际调用方源码、构建和版本，验证原始调用与正式配置。
---

# consumer-integration-testing

仅在授权的独立环境操作。将每个方法关联到具体测试、源码行和观察结果。

## Identify deployed consumers

从部署清单、依赖声明及运行记录核对每个调用方、版本、身份和正式入口。逐项核查源码位置、配置摘要与实载程序，不能只引用测试脚本。

## Check runtime integrity

复核调用时和结束时的程序及配置。将代理变更、临时改包、固定身份和额外参数与独立捕获比对。保留疑点和复测。

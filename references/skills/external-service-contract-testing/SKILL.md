---
name: external-service-contract-testing
description: 核验外部服务、SDK、协议与回调的真实终态。用于 G10 真实依赖与历史数据验收。
---

# External Service Contract Testing

## Check the remote contract

核对版本、认证、实际请求、响应、拒绝和错误映射。仅在授权环境发出请求，用远端回执交叉核对。无外部调用时确认网络隔离。

## Read the terminal result

验证重复回调与超时后查询。以权威结果区分受理、未知、完成和失败，独立核对外部副作用次数。若没有回调，复核调用约定。

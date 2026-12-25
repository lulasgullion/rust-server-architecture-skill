---
name: consumer-driven-contract-testing
description: 核对客户端实际依赖的字段、错误和服务端契约，覆盖未声明的消费行为。
---

# consumer-driven-contract-testing

仅在授权的独立环境操作。将每个方法关联到具体测试、源码行和观察结果。

## Extract client dependencies

从调用点和解析代码提取入口、请求、响应、错误约定及身份，关联到目标契约和冻结用例。记录消费方版本和文件位置。

## Verify on the wire

捕获调用者实际发送和收到的消息。用相同输入核对服务端观测和调用方解析行为，保留类型、空值、默认值、约束和错误顺序。

---
name: api-compatibility-testing
description: 校验接口版本、入参、错误语义和已批准变化，追溯契约与历史用例。
---

# api-compatibility-testing

仅在授权的独立环境操作。将每个方法关联到具体测试、源码行和观察结果。

## Match endpoints

从已核准的旧入口追到新操作。检查协议、身份、参数必填性、默认值与实际请求。停用入口要核对拒绝和无副作用。

## Compare rejections

复查成功和拒绝的状态、错误码、字段路径、错误顺序与权限。允许的变更必须精确匹配批准对象和范围。

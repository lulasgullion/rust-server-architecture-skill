---
name: response-diff-analysis
description: 对结构化响应做可复算的字段差分，严格处理类型、空值和动态字段。
---

# response-diff-analysis

仅在授权的独立环境操作。将每个方法关联到具体测试、源码行和观察结果。

## Preserve structure

逐层比较键、数组顺序、数值类型和空值。保留缺失和显式空值的区别。保留条数和排序一致但归属不同的反例。

## Constrain normalization

只有冻结路径允许时间或数值误差、无序集合或稳定映射。保存双方原值及转换结果，测试阈值外样本和重复项。

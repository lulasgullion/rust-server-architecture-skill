# ADR-002：Entity 与 Repository 强制分文件

将表映射和仓储操作分开，便于独立检查数据库结构、查询和类型转换。

ORM 映射使用应用模块 store/infra 下独立的 entity/<table>.rs，仓储使用 entity 目录外的独立文件。单表/小示例也不例外；不在仓储文件内联 Entity。Repository 的 struct 与 impl 默认同文件，ORM 模型不作为模块公开 API。

模板没有数据库依赖，因此不添加空 Entity/Repository 或 ORM 依赖。A010 通过 syn AST 识别映射与仓储声明，使用正反例及实际 CLI 验证。暂不做宏展开和完整名称解析，其他 ORM/生成方式须补充检查，不能改名规避规则。基础库依赖方向保持不变。

A010 也检查 SQLx 整表映射。将所有 `FromRow` 类型都视为整表会误报查询投影，故采用 `*Entity` 配合 SQLx 解码签名的约定。测试将同一表映射从实体文件移入仓储，并保留可用的投影与标量读取。具体覆盖范围见 [Harness 文档](../harness.md)。

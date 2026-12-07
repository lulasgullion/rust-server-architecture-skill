# ADR-001：字段验证归属于 DTO

状态：采纳，2026-11-09，依据用户对统一开发架构的明确要求。

字段声明和规则集中在 http/dto.rs；采用 garde，Normalize 同文件显式处理允许归一化的字段。共享 validation 提供执行和错误工具，web 提供 ValidatedJson/Query/Form，Controller 仅做协议转换和调用。

替代方案是 TOML 全局字段规则表或 Controller 手动验证；本模板不采用，以避免字段与规则分离及接口漏调用。运行时策略只在明确需要时扩展，DTO 保留绑定，核心不变量不可放宽。字段规则修改需重新编译。

Service 与领域构造器仍保护权限和业务不变量。SKU HTTP 输入继续允许去首尾空白；Sku::parse 现在只接受规范化值，非 HTTP 调用方应显式提供规范化输入。字段错误由共享提取器输出 VALIDATION_FAILED 与路径，不回显原始值。

依赖：app/validation 新增 garde，web 使用原矩阵已允许的 validation；不改变基础库依赖方向。A009 检查 DTO 字段规则声明，不证明路由接入或规则语义；保留正反例、嵌套/敏感错误测试及实际 HTTP 检查。

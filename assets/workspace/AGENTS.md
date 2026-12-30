# Rust 服务端项目约束

本仓库采用 Rust workspace + 应用模块架构。开发时使用 rust-server-architecture Skill（如可用）；离线也必须遵守本文件、docs/architecture.md 和 architecture.toml。

新建项目按[七个阶段的产出与门禁](docs/new-service.md)执行。仅建骨架时完成第 1、2、3、7 阶段。开发实际用例时增加第 4 至 6 阶段，覆盖模块设计、实现和真实行为验收。[行为规则](docs/behavior.md)和[交付要求](docs/delivery.md)随仓库维护。工程检查入口为本仓库的 `cargo xtask verify`，进程启动和依赖联调结果单独记录。

- 先读取 docs/01-requirements/ 下的需求基线和 docs/02-engineering/ 下的建设报告与追溯矩阵，按阶段任务编号记录证据。
- 先定位职责归属再修改。基础库不引用应用模块。
- 模块根只私有声明子模块、显式重导出；外部只能调用根部导出的 API。
- service 编排；store/infra 负责持久化；http 负责协议；types/error 不携带 HTTP/ORM。
- Entity 与 Repository 必须分文件，包括单表/最小示例；映射放在 store/infra 下的 entity/<table>.rs，仓储放在 entity 目录外独立文件，禁止内联混放。struct 与其 impl 默认同文件，ORM 模型不对外导出；无持久化需求不创建空占位层。
- 明确验证、权限、事务与资源边界；不机械添加 trait/Arc/层。
- 请求 DTO 放在 http/dto.rs，使用 Request 后缀；字段规则用 garde 注解就地声明，归一化在同文件的 Normalize 中。JSON/Query/Form 使用 Validated*，禁止 Controller 散写规则。
- DTO 不查询数据库或缓存；Service 与领域构造器保护状态、权限和核心不变量。敏感字段不 trim；默认不把字段规则拆到 TOML。
- 不能为检查通过修改检查器、扩大豁免或删掉有效测试。架构改变同步更新契约、ADR 和反例测试。
- 代码变更运行 cargo xtask verify。涉及外部依赖还需真实集成测试；未跑的如实记录。
- 模板只注册健康检查。按实际需求添加模块和依赖。
- 交付不因项目规模推迟边界：config 纯配置；领域与存储 record 分离；固定响应定义 DTO；纯 API 不嵌入前端。通用 web 不包含应用认证策略。新增持久化从首个版本使用迁移版本/校验和/锁/失败状态，安全诊断保留操作与分类。可选外部组件缺省关闭、完整配置启用、非法配置失败；可靠审计必须有持久恢复和明确一致性边界。

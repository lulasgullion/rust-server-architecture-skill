# 架构契约

## 目录和职责

```
Cargo.toml
architecture.toml              # 项目明确登记的 crate、依赖与布局
.cargo/config.toml             # cargo xtask 统一入口
crates/
  server-runtime/src/          # 配置加载/启动校验/生命周期/任务关闭/遥测装配
  server-web/src/              # Axum extractor、middleware、统一 HTTP 映射
  server-validation/src/       # 协议无关的归一化、规则、嵌套错误路径
  server-infra/src/            # DB/Redis 连接和 SLS 等技术适配
apps/
  demo-server/src/
    main.rs
    bootstrap.rs              # 组合根：显式构造依赖
    http.rs                   # 路由和 HTTP 公共装配
    modules/
      mod.rs
      catalog/
        mod.rs                # 私有声明 + 选择性 pub use
        types.rs
        service.rs
        error.rs
        http/mod.rs           # Controller、路由和协议错误映射
        http/dto.rs           # 字段规则及显式归一化
        # queries.rs/store.rs/infra/ 按需要增加，禁止空层占位
    # workflows/              # 跨业务用例，存在实际需要再建
xtask/                        # 开发检查工具，不是线上框架依赖
```

一个业务模块不必具备全部文件；复杂文件可以改成同名目录，例如 service/mod.rs。当前检查器要求业务模块根为 modules/<name>/mod.rs，根部只做声明和显式重导出；具体逻辑放子模块。禁止 application/infrastructure 作为层目录名，本项目统一 service/infra。

基础库不会引用应用或具体业务。默认内部依赖矩阵：

| 调用方 | 可依赖基础库 |
|---|---|
| server-validation | 无 |
| server-infra | 无；需要通用验证时通过明确架构调整增加 |
| server-web | server-validation |
| server-runtime | 无；在 app/bootstrap 组合其余能力 |
| app | 四个基础库 |
| xtask | 仅检查工具依赖，不被生产代码引用 |

`architecture.toml` 是项目的显式依赖清单，所有 direct dependencies（含 dev/build/optional/target）均登记。新依赖不必向用户逐个请示：确认确有任务需要，检查影响，正常更新契约；若改变上表的架构边界，则同时记录 ADR。不得通过依赖别名隐藏真实包名。

## 业务模块的公开 API

独立新服务默认由 app 装配版本路由、响应信封和请求 ID。server-web 管理媒体类型、提取失败与结构化错误码，server-validation 提供 HTTP、配置和供应商适配可共用的严格 JSON 解析。由应用决定认证、授权和业务错误语义。

```rust
mod error;
mod service;
mod store;
mod types;
mod http;

pub use error::CatalogError;
pub use service::CatalogService;
pub use types::{ItemId, ItemSummary};
pub(crate) use http::router;
```

允许调用者使用模块根导出的类型与方法；不导出 store/infra、数据库行模型或连接包装。模块 API 的 DTO 与 HTTP 入参 DTO 分开；不能让数据库字段直接决定返回字段。HTTP 路由导出是协议装配入口，不应被业务 service 调用。

Entity 与 Repository **必须分文件**，即使仅一张表或示例代码也不能混放。采用 store/mysql/entity/<table>.rs 与 store/mysql/<name>_repository.rs；其他后端可替换 mysql，适配器位于 infra 时保持同样边界。entity/mod.rs 只负责模块声明，表映射放在独立文件顶层，禁止在仓储中内联 entity 模块。Entity 负责字段、主键及关系；Repository 负责查询、写入和业务模型转换。ORM Entity 保持在所属业务模块的私有持久化实现内。

SQLx 的整表记录及其行解码同样放在独立的实体文件。聚合统计、联表投影和单列结果可以留在其查询的仓储中。接入时用一组项目实际采用的整表映射与合法投影验证 A010，具体可识别的写法见 Harness 文档。

Repository 的 struct 与其 impl 默认同文件；无需为结构体和方法拆成两个文件，也不因此强制引入 trait。确有多个实现或调用隔离需要时再定义 trait。没有持久化功能的模块不创建空 Entity/Repository 占位。

跨模块方式按需求选择：
- 直接依赖另一模块的公开业务能力，最简单且可追踪。
- 多个模块协作时由 workflows 编排；避免 AService 与 BService 相互持有。
- 需要隔离调用方与实现或可替换提供方时，由调用方定义最小 trait，在组合根适配。避免接口放进 common 的循环依赖。
- 可异步的副作用使用事件。必须可靠送达时使用事务 outbox 等持久机制，不能仅靠内存 channel。
- 真正复用、独立发布或需要编译隔离后才抽业务 crate；Cargo 不允许循环 crate 依赖。普通 mod 的逻辑循环不会自动被 Cargo 阻止，仍需评审。

同一 MySQL 事务跨模块时，由工作流持有事务，调用支持该事务的内部业务操作；禁止每个模块另开连接却宣称原子性。Redis/MySQL/SLS 不共享本地事务，需要明确一致性和失败语义。

## Rust 写法

强业务值使用私有字段和受控构造器；不要用可绕过验证的 public 字段或派生 Deserialize 直接构造该类型。请求 DTO 的字段规则和归一化集中在 http/dto.rs，经统一提取器执行后再转换为业务输入；领域构造器仍检查任何调用入口都必须满足的核心不变量。运行时策略仅在明确需要时引入，并在核心不变量内收紧。

错误以 Result 和有类型 enum 表达；模块错误不实现 IntoResponse，HTTP 边界集中映射。程序启动故障与业务错误分开处理。panic 边界是兜底，不代替 Result，也不能捕获 abort 或所有后台任务失败。

资源池通常可克隆共享；Service 生命周期由装配决定；请求身份/追踪上下文逐次传入。Arc 只解决共享所有权，不提供内部可变数据的自动线程安全。不要在 async 执行器中直接运行昂贵密码哈希或阻塞驱动。

模板中的 infra 只给出可验证的池参数类型，没有实现 DB/Redis/SLS 客户端；实际项目按任务添加。这是架构样板，不是完整上线服务。



交付边界：config.rs 是可显式导出的纯配置契约；不能把连接池、适配器或工厂塞入配置。types.rs 保持领域模型，HTTP DTO 与持久化 record 分离。固定 JSON 输出声明响应 DTO；纯 API 不承载前端页面或静态资源。通用 web 库不认识登录、OAuth 或具体业务码，应用通过策略/renderer/observer 装配。仓储提供通用业务写入参数，演示数据由 seed/fixture 拥有。新增持久化功能从首个版本就使用带校验和、互斥锁及失败标记的迁移流程。详见 Skill 的 references/delivery.md。

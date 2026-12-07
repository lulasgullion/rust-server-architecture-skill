---
name: rust-server-architecture
description: 从空目录开发独立 Rust API 服务，自带 Cargo workspace 模板、HTTP 契约、安全规则、技术方案和可执行架构检查。也用于开发或评审已采用这套架构的服务。
metadata:
  version: "1.2.0"
  stage: "implementation"
---

# Rust 服务端开发

本 Skill 随包提供从零开发 Rust 服务所需的模板、规则与检查器。按用户的新业务需求实现，所有源码、配置、文档与检查都归新项目所有。

## 开始工作

**新建服务**。以用户指定的目标目录和业务需求为输入。未给路径时使用当前空项目目录；当前目录已有其他项目时，按新服务名另建子目录，或使用用户指定的位置。无需打开、复制或搜索其他业务仓库。

1. 阅读[新服务开发约定](assets/workspace/docs/new-service.md)和[架构边界](references/architecture.md)。明确第一项真实用例的调用方、公开接口、权限、数据与副作用，沿用用户指定的技术约束。
2. 使用本 Skill 的 [new_project.py](scripts/new_project.py) 创建具名 workspace。调用方式为 `python <Skill目录>/scripts/new_project.py <目标目录> --name <crate-name>`。初始化器自带模板并保留锁文件，支持空目录和只有 `.git` 的目录。目标已有业务内容时按下方维护流程增量接入。Python 仅用于初始化，新项目独立使用 Cargo 构建、测试和运行。
3. 将示例 `catalog` 替换为需求中的业务模块、DTO、路由、测试与接口说明。第一项用例贯通 HTTP、Service 以及实际需要的基础设施。业务交付前检查对外路由清单，执行正常请求、输入拒绝和适用的权限、幂等或故障场景，再运行 `cargo xtask verify`。

**维护已有服务**。先读目标项目的 AGENTS.md、workspace、架构契约与相关模块。如需接入检查或迁移，参照 [Harness 接入](references/harness.md)。对照[行为要求](references/behavior.md)核实改动涉及的安全、持久化与外部依赖边界。

## 必须保持的边界

- 四个基础库职责分别为 runtime、web、validation、infra；业务在 app 内按能力划分。依赖方向见参考文档和项目 `architecture.toml`。
- 子模块默认私有，通过模块根部显式重导出对外能力。禁止跨业务模块访问 store/infra/ORM 实体；禁止把整个实现模块公开以绕过边界。
- service 编排用例；store/infra 承担持久化适配；http 承担协议。types/error 保持业务语义，不携带 HTTP 状态码、ORM 实体或持久化序列化；配置放 config，Redis/数据库记录和 codec 放 store/infra。
- 交付默认采用完整边界，不以模块少、项目小、示例为理由推迟分离。阅读 [交付要求](references/delivery.md)，对当前范围落实可执行检查、故障语义和真实依赖验证。没有需求的能力不创建空实现。
- Entity 与 Repository 强制分文件，包括单表和最小示例；ORM 映射置于业务模块 store/infra 下的 entity/<table>.rs，仓储在 entity 目录外独立文件中。struct 与其 impl 默认同文件；具体布局和检查边界见架构与 Harness 文档。
- 使用具体 struct、函数和 enum；只有真实替换、插件或调用隔离需求才引入 trait。不能机械地为每个 struct 生成 trait、Box<dyn Trait> 或 Arc。
- 通过构造函数装配依赖，业务服务只接收所需资源。采用事务时显式传递同一事务。跨多个提交点的用例按项目约定定义部分完成、结果未知和重试后的可见状态。
- 字段长度、格式、字符集合、范围、嵌套和跨字段规则集中在对应请求 DTO；模板采用 garde 注解。归一化放在同文件的 Normalize 实现，JSON/Query/Form 使用统一 Validated* 入口，Controller 不散写规则。细节见 [行为要求](references/behavior.md)。
- 纯 API 不内嵌页面、JS/CSS 或静态托管；示例客户端独立到 examples。固定响应使用显式 Response DTO。框架 web 库只承载通用协议能力，业务错误/认证协议由所属模块映射，安全策略由应用装配。
- 默认不将字段规则拆到 TOML 或全局规则表；只有明确的运行时策略需求才引入配置，DTO 保留规则绑定。密码、签名、token 不默认 trim/改写；Service 与受控领域构造器仍保护权限、业务状态及非 HTTP 调用的核心不变量。
- 不为通过检查而删测试、扩大 allowlist、移动代码到不扫描的位置，或改弱检查器。用户明确要求修改架构时，可同步修改契约及检查并记录 ADR，无需额外制造审批流程。

## 验证与交付

代码变更运行项目入口 `cargo xtask verify`；纯说明文字变更只需检查相关说明与链接。模板已包含 Cargo.lock，应保留并提交；仅在缺少锁文件时先运行 `cargo generate-lockfile`。不要以未运行、跳过或缺少 MySQL/Redis 的检查冒充成功。

检查失败先修复实际实现。确有架构调整时记录原因、影响、替代方案和验证证据，更新对应测试；不添加无期限、全目录豁免。检查器能力和局限见 Harness 文档。

完成时说明修改、实际通过的检查、未执行项及原因。部署、数据库破坏性操作、向外部发送数据等继续遵守当前任务授权；Skill 不提供额外权限。

维护本 Skill 自身时，检查受影响的模板、离线文档和反例测试，在干净模板上验证后同步目标安装目录。交付要求包含分发包时，仅打包 Skill 源文件与模板，排除凭据、运行数据和构建产物。


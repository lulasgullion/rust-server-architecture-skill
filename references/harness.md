# Harness 接入与边界

## 三层职责

Skill 指导决策；AGENTS.md 提供项目入口；可执行检查与测试提供反馈。Skill/AGENTS 都不是权限隔离或防篡改机制。仓库提交约束要由受保护 CI、必要状态检查、契约/检查器的代码审查共同维持；本技能不自动修改远程保护规则。

新项目使用 [new_project.py](../scripts/new_project.py) 按[模板清单](../assets/workspace-files.txt)生成工程。清单包含 Cargo 配置、锁文件、通用源码、文档和架构测试。模板目录中的本地配置、额外模块和构建产物不会随工程分发。先按[第一阶段门禁](new-requirements.md)完成分析与验收。只建骨架时在 Skill 根目录执行以下命令。

```powershell
python -B scripts/requirements.py assist
python -B scripts/requirements.py prepare ../plan --project ../example-api --name example-api --scope skeleton
python -B scripts/requirements.py build ../plan
python -B scripts/requirements.py check ../plan
python -B scripts/new_project.py ../example-api --name example-api --requirements ../plan
Set-Location ../example-api
cargo xtask verify
```

目标已有项目文件时，先核对已有工程的目录和契约，只迁入需要的文件。

日常入口：
- `cargo xtask architecture`：检查架构，失败退出非零。
- `cargo xtask verify`：架构 → fmt --check → clippy --workspace --all-targets --all-features --locked -D warnings → test --workspace --all-features --locked。
- `cargo test -p xtask --locked`：检查器自身测试。
- 若改动涉及外部依赖，运行对应集成测试，记录未执行项和原因。

verify 的测试阶段使用 target/verification（若指定 CARGO_TARGET_DIR，则位于该目录下），防止 Windows 覆盖正在运行的 xtask.exe。Cargo 项目本身只需要 Rust、rustfmt、clippy；不需要 Python 或 Node。

## 检查器确实检查什么

| 编号 | 约束 |
|---|---|
| A001 | 所有 workspace crate 必须登记，名称和目录匹配；框架不能依赖 app/xtask |
| A002 | 直接依赖按真实包名检查 allowlist，包含别名及 dev/build/target/optional；内部路径必须指向登记的 crate |
| A003 | 每个 crate 继承 workspace lints；unsafe_code 在根为 forbid |
| A004 | app 应用模块根固定 modules/<name>/mod.rs；根部仅私有 mod 与明确 pub use；禁止公开实现模块 |
| A005 | 模块公开接口 不导出 store/infra/persistence，也不能通配重导出 |
| A006 | service/queries/types/error/config/audit 源码不可直接引用 HTTP/ORM/Redis 适配依赖，含直接依赖重命名 |
| A007 | types/error/config/audit 不能直接引用 store/infra/service/queries/http/bootstrap（模块纯度） |
| A008 | 禁止旧层目录 application/infrastructure，禁止 path 属性或 include! 绕开源码布局 |
| A009 | Request 字段规则声明；HTTP async 输入禁止裸 Json/Query/Form/Request/Bytes/String 等，检查同文件 use/type 别名和 Result/Option 包装 |
| A010 | 已识别的 SeaORM 和 SQLx 整表映射位于应用模块 store/infra 下独立的 entity/<table>.rs，仓储位于 entity 目录外 |

A009 除注解外检查 HTTP 函数参数，已有真实 CLI 反例把 ValidatedJson 改为 Json 并要求失败。具有 Next 参数的标准中间件可接收 Request；这不是允许控制器自行解析输入。规则不展开宏或解析跨文件别名，注解合理性、skip 理由、自定义 extractor、动态路由和中间件仍需评审及行为测试。其他 DTO 布局或验证库须扩展契约和测试，不得改名规避。

A011 禁止 API HTTP 源码中 Html/静态文件服务/嵌入资源以及 json! 或 Value 固定响应；测试模块不受响应限制。A012 禁止领域 types 层携带 serde 序列化，转换记录放适配层。检查仍是约定检查，不是 Rust 全量名称解析。

A010 检查 SeaORM 的 `DeriveEntityModel`、`DeriveEntity`、`DeriveModel`（含嵌套 `cfg_attr`），以及显式 `EntityTrait`、`ModelTrait` 实现。仓储声明与实现按 `*Repository` 识别。

对采用 `*Entity` 表类型名的 SQLx 项目，A010 识别派生或显式实现的 `sqlx::FromRow`，以及固有方法 `from_row(&AnyRow)`、`from_row(&PgRow)`、`from_row(&MySqlRow)`、`from_row(&SqliteRow)`。支持 SQLx 限定路径、Cargo 依赖改名和当前模块直接导入的符号（含分组及 `as`）。CLI 反例验证同一份映射移入仓储的内联模块会被拒绝。局部查询投影可派生 `FromRow`，仓储可读取标量并调用实体解码器。

SQLx 允许同一种解码方式服务于整表和投影。类型名在这里是识别约定，实际用途由项目契约决定。纯字段结构体、其他实体命名、通配导入、跨模块重导出和类型别名需要评审。项目采用这些布局或生成映射时，用自己的真实正反例扩展检查。

使用 Cargo metadata 与 syn AST，不以注释或字符串命中作为违规。扫描 app/src 和基础库/src 下的 Rust 文件（包含 cfg 源码）；各 target 的编译与测试由 Cargo 执行。默认测试矩阵是所有兼容 feature 的组合；若项目存在互斥 features，要将 verify 改为明确且覆盖完整的矩阵，并给出回归测试，不能简单删除 all-features。

**局限**：AST 检查不展开宏、不完成 Rust 名称解析、不证明应用模块不存在逻辑循环、不追踪所有间接 re-export/type alias。第三方传递依赖安全、公开签名中的间接泄漏、动态行为、事务和授权正确性还需要编译隔离、评审与测试。宏生成模块公开接口、随意增加外部源 target 或重命名层以规避检查均违反契约；有实际需求时应扩展检查覆盖。跨模块访问私有实现首先由 Rust 编译器拒绝。需要更强边界时将相关模块拆为独立 crate，而不是无限堆文本扫描。

## 接入已有 Harness / CI

现有 Harness 只需在服务端子目录运行同一个命令，原样传递退出状态。例如在已经使用 Node 的 Harness 中：
```js
import { spawnSync } from "node:child_process";
const result = spawnSync("cargo", ["xtask", "verify"], {
  cwd: "path/to/rust-workspace",
  stdio: "inherit",
  shell: false,
});
if (result.error) throw result.error;
process.exit(result.status ?? 1);
```

若已有检查流程按项目类型或目录分派任务，通过其扩展接口注册 Rust 工作区。保留原有检查，确保任何一步失败时整体返回非零退出码。

提交 Cargo.lock。在 CI 中安装与项目匹配的 Rust 工具链、rustfmt 和 Clippy，再执行上述命令。按托管平台的约定设置必需检查。模板不执行部署或发布。

## 合法架构变更

没有通用 skip 开关或整目录豁免。新库/依赖与边界变化需体现于 architecture.toml；改变边界时在 docs/decisions/ 写 ADR（背景、决定、受影响依赖、替代方案、验证），并更新检查器反例测试。用户已明确授权架构调整时继续实施，无须重复审批。

旧项目先盘点现状并给出可验证的迁移批次。不能直接把现状全部加入永久白名单后声称治理完成。若当前任务只改小功能，不要擅自迁移整个代码库。

## 依据

- [Rust visibility and privacy](https://doc.rust-lang.org/reference/visibility-and-privacy.html)
- [Cargo metadata](https://doc.rust-lang.org/cargo/commands/cargo-metadata.html)
- [syn Visit](https://docs.rs/syn/latest/syn/visit/index.html)
- [Skills](https://learn.chatgpt.com/docs/build-skills)
- [AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md)


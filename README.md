# rust-server-architecture

当前版本 **1.10.0** 支持任意技术栈的存量后端重构、迁移和阶段验收，也保留独立 Rust API 的开发与评审能力。随包提供 Cargo workspace、可运行的 Axum 示例、接口约定和架构检查器。生成的项目拥有自己的源码、文档、锁文件和检查器，可以独立构建、提交和运行 CI。

重构委托默认采用[个人自动化模式](references/automation.md)。Codex 负责开发、采集、复算、恢复与累计回归，最后在干净目录复建和重跑上线准备包。企业严格验收在相同技术检查基础上增加独立签署和审批。

Rust 模板仅提供健康检查，项目自行添加应用模块和存储。检查器采用[记录格式 16](references/refactor-cli.md#记录格式-16)。使用原检查器复验历史封存，新任务另建记录目录和策略目录。

## 安装与调用

在 GitHub 的 **Code** 菜单复制本仓库的克隆地址。在 PowerShell 中将仓库克隆到个人 Skill 目录：

```powershell
$repoUrl = Read-Host '粘贴本仓库的 Git 克隆地址'
$skillPath = Join-Path $HOME '.agents/skills/rust-server-architecture'
git clone $repoUrl $skillPath
```

在 Codex 打开目标工作目录，输入 `$rust-server-architecture` 和项目需求。若当前会话还未显示新安装的 Skill，开启新会话。也可以在提示中直接指定已克隆的 [SKILL.md](SKILL.md) 的绝对路径。

> 使用 $rust-server-architecture，在目标目录创建 example-api。请验证健康检查和路由拒绝，并运行 cargo xtask verify。

已有服务可直接要求“使用 $rust-server-architecture 评审当前项目的请求校验和模块边界”。维护时先读该项目的 `AGENTS.md`、`architecture.toml` 和相关模块。生成项目之后，日常检查和 CI 都使用项目仓库内的版本。升级已安装的 Skill 时，已有项目的检查器需要按该项目的变更流程单独更新。

## 重构已有后端

打开目标仓库后只需说一句。

> 使用 $rust-server-architecture 重构当前项目。

完整重构分为 **11 个阶段**，最后交付上线准备包。检查器共用 15 道门，G00–G02 用于确认委托、基线和操作范围，第一阶段以 G03 的分析报告为成果，第四阶段由 G06、G07 共同验收，第十一阶段以 G14 收件为终点。每门依次封存计划、中验、终验和收件。只委托分析、方案、契约或试点时，完成对应终点的收件即可。暂停和失败会保留原计划分母与恢复条件。

适用于同栈重构、跨语言替换、同步接口、消息、批处理、调度、数据管道及混合服务。各项目使用自己的构建和验收工具。只有使用本仓库 Rust 模板的工程才强制 Cargo 门禁。

### 第一阶段交付项目分析报告

> 使用 $rust-server-architecture 分析当前后端，交付带四类图的项目分析报告。

[第一阶段](references/analysis.md)覆盖 G00–G03。Skill 读取固定版本的架构分析和文档编写方法，扫描源码，核对真实入口、调用方、模块边界、数据路径与故障语义。最终交付 `evidence/project-analysis.md`，内含架构图、模块依赖图、调用链图、数据流图及各项结论的依据。支持 Mermaid 的 Markdown 阅读器可直接展示。

检查器在 G03 复核原始清单、操作全集、辅助方法的应用记录与独立复核结果，重新生成并比对报告。未通过即阻断 G04。仅委托分析时以 G03 收件为终点。

### 第二阶段交付项目重构设计与实施方案

> 使用 $rust-server-architecture 为当前后端制定重构方案，交付到每个模块、批次和开发任务，暂不实施。

[第二阶段 G04](references/refactoring-plan.md)读取已通过的 G03 分析，强制应用架构和文档两份辅助 Skill。交付 `evidence/refactoring-plan.md`、结构化模型和追溯表。八类图展示架构变化、目标架构、模块依赖、调用链、数据流、迁移关系、实施顺序和回退流程。

每个原模块、操作与规则都要能追到具体实施文件、任务、验收标准和恢复动作。检查器核对批次顺序、依赖、任务覆盖与独立复核，重新生成并比对全部内容。仅方案使用 `--task plan`，在 G04 完成收件。继续重构须先通过 G04。

### 第三阶段交付项目 API 接口与行为契约规范

> 使用 $rust-server-architecture 冻结当前项目的接口与行为契约，交付完整规范、八类图、OpenAPI、新旧对照与覆盖率报告。

[第三阶段 G05](references/api-contract.md)从 G03 源码、字段规则和 G04 批次任务追到每个操作与用例。逐一核对请求、响应、校验顺序、正反报文、状态变化和副作用。生成 `evidence/api-contract.md`、追溯矩阵、新旧接口对照表和十项覆盖率报告。HTTP 同时交付 OpenAPI JSON 与 YAML。检查器回读文件并核对受控范围、差异审批和独立复核。仅契约使用 `--task contract`，在 G05 完成收件。

### 第四阶段交付项目测试设计与验收规范

> 使用 $rust-server-architecture 设计并复核当前项目的测试用例，交付测试规范、可执行脚本、工作簿和覆盖率报告。

[第四阶段 G06–G07](references/test-design.md)从已验收的分析、方案与接口契约构造测试，逐项绑定目标模块、开发任务、字段、场景和环境。G06 生成脱敏数据、独立判据、执行脚本、Excel 用例表与双向索引。G07 复核属性试验、变异和工具自检，交付 `evidence/test-design.md` 及八类图。仅测试设计与复核用 `--task tests`，在 G07 完成收件。实际系统运行状态由后续门禁核实。

### 第五阶段交付项目工程建设与试点开发验证报告

> 使用 $rust-server-architecture 完成当前项目的重构试点，交付可运行的工程、复验脚本、测试结果和试点报告。

[第五阶段 G08](references/pilot.md)从已验收的前四阶段选定可撤销的真实操作。逐任务完成测试驱动开发、工程构建、独立读回和回退演练。检查器核对五个 Skill 的应用、源码行和符号、接口、字段、场景、冻结测试资产及实际制品。仅试点使用 `--task pilot`，在 G08 核验试点包并收件。主报告为 `evidence/pilot/pilot-report.md`，可运行交付包为 `evidence/pilot-kit.zip`。试点不授予发布资格。

### 第六阶段交付项目分批重构开发与实施验证报告

> 使用 $rust-server-architecture 按方案完成全部批次开发，交付工程源码、运行脚本、每批验收记录和累计回归报告。

[第六阶段 G09](references/implementation.md)从试点和设计批次开始，逐批核实任务、源码差异、模块、接口、字段、行为、原生验证、恢复及全部历史回归。八个辅助 Skill 逐批应用，二十项检查强制验收。仅至本阶段使用 `--task batch`，在 G09 核验末批工程包并收件。主报告为 evidence/implementation/implementation-report.md，完整工程和脚本随 evidence/implementation-kit.zip 交接。

### 第七阶段交付项目真实依赖、存储与历史数据集成验证报告

> 使用 $rust-server-architecture 在授权的隔离环境验证重构工程的真实依赖、历史数据、故障恢复和累计回归。

[第七阶段 G10](references/integration.md)使用九个辅助 Skill。检查器按前六阶段的验收结果复核 25 项指标，交付 30 章、8 图的报告、配套文件及可复跑工程。仅到本阶段时选 `--task dependencies`。报告为 `evidence/integration/integration-report.md`，工程包为 `evidence/integration-kit.zip`。

[第八阶段 G11](references/comparison.md)使用十个辅助 Skill，对照旧端与候选的逐例观测和逐条记录。交付 32 章、8 图的报告、共 40 份文件及 22 个脚本。30 项检查全部满足后才能收件。仅到差分验收时选 `--task compare`。

[第九阶段 G12](references/consumer.md)使用十一个辅助 Skill，按调用方版本和身份复核实际请求、操作链、逐记录状态及独立终态。交付 34 章、8 图的报告、共 45 份材料及 25 个脚本。35 项检查满足后方可收件。仅到此阶段选 `--task integration`。

[第十阶段 G13](references/quality.md)强制使用十二个辅助 Skill，对照候选和旧端负载，逐窗重算原始样本、资源和独立读回。交付 36 章八图、共 50 份标准文件和 30 个可执行脚本。40 项检查通过后方可收件。仅到此阶段选 `--task quality`。

[第十一阶段 G14](references/release.md)使用十三个辅助 Skill，双目录复建候选，在隔离环境实测流量、在途操作、故障回退和恢复点。切换前与回退后各重跑一轮累计回归。按 45 项检查验收 38 章八图、共 55 份文件及 35 个可执行脚本。

**上线前先看什么？** 打开 `evidence/release-kit.zip`，从包内 README.md 进入验收报告第 38 章。清单分九组列出候选制品、环境配置、依赖与迁移、健康与监控、流量交接、回退、回归、风险及复验脚本。自动化工具可读取 `evidence/release/release-readiness.json` 的 `materials`。检查器核对材料和包摘要，不执行生产发布。

### 请求、响应和字段专项

> 使用 $rust-server-architecture 为当前后端生成接口契约和请求、响应字段文档。

也可以直接要求“重构当前项目”。[通用 API 契约](references/api-contracts.md)适用于 HTTP、RPC、消息、批处理及其他后端操作。自动生成操作说明、请求字段表、各状态响应字段表、规则明细和用例预期。没有输入或输出须提供独立依据。

用 `python -B scripts/refactor.py profiles` 查看 14 类专项。检查器根据声明的类型、枚举和格式推导必测场景，并保留密码字段保护。UUID 只推导标识符格式。资源引用、名称、十进制数、整数等专项由项目在受控字段契约中按需指定。报告按字段、状态和方向展示分母、通过率和缺失 ID。真实响应与隔离变异分开统计。

检查器从独立来源重新提取字段规则，核对接口文档、正反例、边界值和运行轨迹。例如，字符串字段的必填、类型、长度、格式和正则按实际声明分别验收。一个请求返回 400 不能证明它命中了长度上限。没有验证器事件就保留缺口。

支持 OpenAPI 3.0、3.1 JSON 与 JSON Schema 的常用约束。RPC、队列、应用代码、数据库和复杂条件可以通过原生导出接入。**必须提供可信来源、独立预期和真实采集结果**。检查器不会从任意源码自动推断全部项目规则。

[字段操作指南](references/field-rules.md)包含生成命令、来源格式、用例模板、命中事件与覆盖率算法。[辅助 Skill 清单](references/assistants.json)包含六份上游辅助参考及许可和三份本仓库的工程开发 Skill。检查器离线运行。

### 验收与升级

- 对带版本的 HTTP 统一校验具体 2xx，并在实测输出中核对。冻结字段用例时拒绝区间、通配和多值错误码。
- 终验对冻结清单保存缺行和未执行历史，拒绝只提交最后一次成功。原生补跑核对独立子编号、冻结命令、引擎实际选择、程序镜像和关键断言回执。
- 按[运行证据](references/runtime-evidence.md)冻结 execution.checks，首轮与补跑均提供独立 engine 原件。普通用例预期放在 `case_oracles.json` 中。

一句“重构当前项目”即可启动。默认执行 G00–G14，交付材料后结束，不操作生产环境。团队首次使用请先读[八项运行门禁与采集格式](references/runtime-evidence.md)和[交付验收规则](references/acceptance.md)。

- 先冻结工作区、原生测试全集和成功路径。每轮核实实际进程、构建产物、分发入口、执行前后指纹、操作终态和副作用。
- 字段必须有精确预期和实际命中。失败需要根因、修复和同条件复验。忽略项逐名补跑，保留首次结果。
- report 和可选导出 bundle 中的 operation_coverage 分别列出文档、实现、可达、成功、等价的覆盖及差集。缺少可信采集、独立复核或运行时证据时禁止放行。

- G03–G06 复算每个样本的基础约束和专项条件，核对正反对照，冻结普通用例与字段用例的输出模型。
- G07–G14 逐项对账变异子运行、原始尝试、候选、真实输出和独立读回。失败或失效的记录不计通过。
- 各门收件按[78 个交付角色](references/deliverables.json)逐字段校验。运行 `preview` 查看可复算的部分与待复核 ID。可用 `bundle` 导出已验收正文和当前缺口，延期仅限事先登记的未来工作。

### 自动化检查

默认使用**个人自动化模式**，Python 3.10+ 标准库即可运行检查器。直接委托 Codex「重构当前项目」，由它执行 11 个阶段、15 道门的开发及验证，自动复算证据、收件和恢复，不要求个人配置密钥或审批。真实依赖、调用方、独立读回、累计回归和干净环境复验仍须通过。完整任务止于上线准备。

要求组织独立签署时选**企业严格验收模式**，用 `start ../strict-v1 --mode enterprise` 新建委托，安装 `cryptography`，按[执行手册](references/automation.md)配置独立身份、资源证明和签名。复验时传相同的 `--mode enterprise` 可拒绝个人记录。格式 15 保持严格模式，已有委托不自动转换。

在项目目录中，Skill 负责调用检查器。以下是维护人员独立复验用的 PowerShell 例子。

```powershell
$gate = Join-Path $skillPath 'scripts/refactor.py'
python -B $gate start ../review-v1
python -B $gate workflow ../review-v1 discover
python -B $gate workflow ../review-v1 preflight
python -B $gate workflow ../review-v1 status
python -B $gate catalog
python -B $gate report ../review-v1
```

启动生成记录目录和独立的 `review-v1.policy` 目录，默认任务 full。首次 report 尚未收件，预期退出 1。部署流水线须从受控来源提供 `--policy` 和预期任务，禁止从待验材料反推。初始计划、环境指标、验证结果和交付证据须来自该项目。不得将记录和规则文件打包后一起当成可信输入。涉及敏感材料时使用授权位置的脱敏快照。

- [11 个阶段与 15 道检查门](references/backend-refactor.md)规定各门如何规划、验证、处理异常和回收。
- [操作手册](references/refactor-cli.md)说明受控输入、按阶段执行、报告格式和旧记录迁移。
- [78 项收件字段](references/deliverables.json)由检查器直接加载。
- 在 Skill 仓库执行 `python -B -m unittest discover -s tests -v` 检查通用门禁，另在模板及新建工程运行 `cargo xtask verify`。测试夹具使用合成数据，禁止用于验收。

检查器能验证内容结构、引用、实测数据和受控计划的一致性，采集来源与授权仍需由项目方或受控 CI 保证。

## 从零运行 Rust 服务

使用[七阶段自动执行手册](references/new-automation.md)和 `python -B scripts/new_service.py ../plan --project ../sample-api --name sample-api --brief ../brief.txt` 启动。Codex 逐步完成需求、契约与开发任务，执行 `python -B scripts/new_service.py ../plan` 自动续跑。各阶段保留可复核的原件，逐批回归，最终解包重建。默认个人自动化，企业模式额外核验独立双签。

按[新建项目七阶段及门禁](assets/workspace/docs/new-service.md)确定交付范围。只建骨架时先确定范围、生成工程并实测启动，再做最终验收。包含实际接口时，在最终验收前完成模块与契约设计、用例实现、行为与依赖验证。生成后的工程在 `docs/new-service.md` 中保留相同清单和启动验证示例。

需要 Git、Python 3 和 Rust 工具链，Windows 上还需要可用的 Rust 链接器。在采用 rustup 的环境中，用 `rustup component add rustfmt clippy` 安装两个检查组件。新建 Rust 服务时用 Python 3.11+ 做需求分析、初始化和证据追溯，生成后工程门禁独立运行。首次构建需能取得锁文件指定的 Cargo 依赖，或使用已经备齐的本地缓存。

在准备存放新项目的目录运行以下 PowerShell 命令。若使用自己的克隆位置，将 `$skillPath` 改为该目录。每条命令成功后再执行下一条。

```powershell
$skillPath = Join-Path $HOME '.agents/skills/rust-server-architecture'
$plan = Join-Path $skillPath 'scripts/requirements.py'
$record = '../example-planning'
python -B $plan assist
python -B $plan prepare $record --project ./example-api --name example-api --scope skeleton
python -B $plan build $record
python -B $plan check $record
$engineering = Join-Path $skillPath 'scripts/engineering.py'
python -B $engineering assist
python -B (Join-Path $skillPath 'scripts/new_project.py') ./example-api --name example-api --requirements $record
python -B $engineering check $record
python -B $plan trace $record --through 2
$delivery = Join-Path $skillPath 'scripts/delivery.py'
python -B $delivery assist
python -B $delivery run $record
python -B $delivery check $record --through 7
python -B $plan trace $record --through 7
Set-Location ./example-api
cargo xtask architecture
cargo test --locked -p example-api
cargo run --locked -p example-api
```

上例只建骨架。按[后五阶段执行与恢复手册](references/new-delivery.md)在项目外保留原生记录、逐阶段报告和回执。个人模式自动执行到委托终点，企业模式额外要求每阶段独立双签。第七阶段在干净目录重建并比较制品，实际复跑所有适用场景，最终交付 stage-7/project.zip。功能项目由 Codex 补全设计、代码、测试及所需的独立观察器，任何阶段缺证据都会阻断。实际功能使用 [service 需求分析与企业审批流程](references/new-requirements.md)。[工程初始化与框架验收](references/new-engineering.md)复验 N01–N20，并执行 E01–E25。十个辅助 Skill 从源码、需求和 Cargo 记录生成 25 章报告、8 类图、25 份 JSON、10 个脚本及 CI 入口，独立构建两次并比较可执行文件。企业模式在初始化前另行签收工程候选。更新模板须同步[模板清单](assets/workspace-files.txt)和固定摘要。初始化目标应位于 Skill 模板之外，可以是新目录、空目录或只含 `.git` 的目录。包名使用小写字母开头，可含数字及分隔单词的连字符。若已有项目文件，按已有服务流程增量接入。

默认地址为 `127.0.0.1:8090`，可用 `SERVICE_BIND_ADDR` 配置。在另一个终端执行[启动验证示例](assets/workspace/docs/new-service.md#验证启动基线)，核对 HTTP 200、405、404、响应码和请求 ID。随后在服务终端按 Ctrl+C 停止。只交付工程骨架时，在生成的项目根目录执行 `cargo xtask verify` 完成最终检查。

## 添加应用模块与运行门禁

1. 模板仅注册健康检查。按需在 `src/modules/mod.rs` 声明模块，在 `bootstrap.rs` 装配依赖和路由，再将路由交给 `http::router`。
2. HTTP 负责协议，DTO 声明字段规则，Service 负责权限和用例编排。需要持久化时，将表映射与 Repository 分文件。依赖关系登记在项目的 `architecture.toml`。
3. 在生成的 workspace 根目录运行下列命令。完整门禁遇错即停，全部通过时输出 `PASS: verify`。

| 命令 | 何时使用 |
| --- | --- |
| `cargo xtask architecture` | 开发期间快速检查 crate 依赖、模块公开面、DTO 和持久化布局 |
| `cargo test -p xtask --locked` | 修改检查器后运行其单元测试与架构正反例 |
| `cargo xtask verify` | 代码交付与 CI。依次运行架构检查、rustfmt、Clippy（所有 target 和 feature，警告视为错误）、工作区测试 |

健康检查仅验证进程能响应 HTTP 请求。新增接口应分别覆盖成功和拒绝路径。涉及权限、幂等、故障恢复或外部依赖时，按用例补充行为测试与真实联调，并记录实际结果。

## 在哪里查细节

| 内容 | 入口 |
| --- | --- |
| Skill 调用流程与适用范围 | [SKILL.md](SKILL.md) |
| 接口格式、技术选择、验收场景 | [新服务开发约定](assets/workspace/docs/new-service.md) |
| 模块、依赖与持久化边界 | [架构契约](references/architecture.md) |
| 输入、权限、并发和故障处理 | [行为要求](references/behavior.md) |
| 检查器覆盖范围、局限及 CI 接入 | [Harness](references/harness.md) |
| 交付时需要提供的验证证据 | [交付要求](references/delivery.md) |

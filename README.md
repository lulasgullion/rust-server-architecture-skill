# rust-server-architecture

**1.3.0** 支持任意技术栈的存量后端重构、迁移和阶段验收，也保留独立 Rust API 的开发与评审能力。随包提供 Cargo workspace、可运行的 Axum 示例、接口约定和架构检查器。生成的项目拥有自己的源码、文档、锁文件和检查器，可以独立构建、提交和运行 CI。

## 安装与调用

在 GitHub 的 **Code** 菜单复制本仓库的克隆地址。在 PowerShell 中将仓库克隆到个人 Skill 目录：

```powershell
$repoUrl = Read-Host '粘贴本仓库的 Git 克隆地址'
$skillPath = Join-Path $HOME '.agents/skills/rust-server-architecture'
git clone $repoUrl $skillPath
```

在 Codex 打开目标工作目录，输入 `$rust-server-architecture` 和业务需求。若当前会话还未显示新安装的 Skill，开启新会话。也可以在提示中直接指定已克隆的 [SKILL.md](SKILL.md) 的绝对路径。

> 使用 $rust-server-architecture，在目标目录创建 inventory-api。第一项用例是校验商品编号。请给出调用方式，从真实路由验证一个成功请求和一个拒绝请求，并运行 cargo xtask verify。

已有服务可直接要求“使用 $rust-server-architecture 评审当前项目的请求校验和模块边界”。维护时先读该项目的 `AGENTS.md`、`architecture.toml` 和相关模块。生成项目之后，日常检查和 CI 都使用业务仓库内的版本。升级已安装的 Skill 时，已有项目的检查器需要按该项目的变更流程单独更新。

## 重构已有后端

在业务仓库打开 Codex，说明本次允许的范围与交付终点。例如：

> 使用 $rust-server-architecture 分析这个消息消费服务，从实际注册和调用方还原入口、状态与副作用，做分批替换方案。只到 G04，按 G16 回收，不改业务代码，不发布。

> 使用 $rust-server-architecture 继续当前批次，先复核上次记录。按真实协议、依赖、消费方和项目原生工具做验证，做到 G14 就绪演练，列出阻断项和恢复方式。

按[17 阶段执行规范](references/backend-refactor.md)选择委托终点。每门都有计划、实施、中验、终验、必交物和失败处置。G00–G15 依范围推进，G16 负责每次停止后的回收。全流程共 75 项交付物，允许多人共用带不同定位标记的文件。G14 就绪与 G15 实际发布分开授权。

通用检查器只需 Python 3.10+。以下示例沿用安装步骤中的 `$skillPath`。

```powershell
$gate = Join-Path $skillPath 'scripts/refactor.py'
python -B $gate catalog
python -B $gate init ./reviews/worker-v1 --through G04 --scope worker-v1 --source 'Python MQ' --target 'Go worker'
python -B $gate report ./reviews/worker-v1
```

新记录尚未验收，首次 report 预期退出 1。按[逐步操作与 JSON 示例](references/refactor-cli.md)填写并依次封存 plan、interim、final、collect。最后用 report 的退出码和独立保存的摘要验收。工具检查证据与断言，不执行部署，也不替代目标项目原生测试。采用本 Rust 模板重构时加 `--rust-workspace`。在 Skill 仓库根目录运行 `python -B -m unittest discover -s tests -v` 回归检查器，测试数据均为隔离夹具。

## 从零运行 Rust 服务

需要 Git、Python 3 和 Rust 工具链，Windows 上还需要可用的 Rust 链接器。在采用 rustup 的环境中，用 `rustup component add rustfmt clippy` 安装两个检查组件。新建 Rust 服务时 Python 用于初始化，生成后工程门禁独立运行。首次构建需能取得锁文件指定的 Cargo 依赖，或使用已经备齐的本地缓存。

在准备存放业务仓库的目录运行以下 PowerShell 命令。若使用自己的克隆位置，将 `$skillPath` 改为该目录：

```powershell
$skillPath = Join-Path $HOME '.agents/skills/rust-server-architecture'
python (Join-Path $skillPath 'scripts/new_project.py') ./inventory-api --name inventory-api
Set-Location ./inventory-api
cargo xtask verify
cargo run --locked -p inventory-api
```

初始化目标应位于 Skill 模板之外，可以是新目录、空目录或只含 `.git` 的目录。包名使用小写字母开头，可含数字及分隔单词的连字符。若已有业务文件，按已有服务流程增量接入。

默认地址为 `127.0.0.1:8090`，可用 `SERVICE_BIND_ADDR` 配置。在另一个终端执行以下命令（PowerShell 7）：

```powershell
$url = 'http://127.0.0.1:8090/v1/catalog/sku/validate'
foreach ($sku in 'A-12', 'abc') {
    $body = @{ sku = $sku } | ConvertTo-Json -Compress
    $r = Invoke-WebRequest -Uri $url -Method Post -ContentType 'application/json' -Body $body -SkipHttpErrorCheck
    [PSCustomObject]@{ Status = $r.StatusCode; RequestId = $r.Headers['X-Request-Id']; Body = $r.Content }
}
```

`A-12` 应返回 HTTP 200、`code=OK` 和 `data.sku=A-12`。`abc` 应返回 HTTP 400 和 `code=VALIDATION_ERROR`。每个响应的正文 `request_id` 应与该响应的 `X-Request-Id` 一致。在服务终端按 Ctrl+C 停止。

## 业务开发与门禁

1. 先写清第一项用例的调用方、权限、状态变化及重试语义。用实际业务模块、路由和测试替换示例 `catalog`。
2. HTTP 负责协议，DTO 声明字段规则，Service 负责权限和业务编排。需要持久化时，将表映射与 Repository 分文件。依赖关系登记在业务项目的 `architecture.toml`。
3. 在业务 workspace 根目录运行下列命令。完整门禁遇错即停，全部通过时输出 `PASS: verify`。

| 命令 | 何时使用 |
| --- | --- |
| `cargo xtask architecture` | 开发期间快速检查 crate 依赖、模块公开面、DTO 和持久化布局 |
| `cargo test -p xtask --locked` | 修改检查器后运行其单元测试与架构正反例 |
| `cargo xtask verify` | 代码交付与 CI。依次运行架构检查、rustfmt、Clippy（所有 target 和 feature，警告视为错误）、工作区测试 |

业务验收至少覆盖一个成功请求和一个真实拒绝结果。涉及权限、幂等、故障恢复或外部依赖时，按用例补充行为测试与真实联调，并记录实际结果。模板提供 SKU 校验示例，登录、OAuth、MySQL、Redis 和 SLS 由业务项目按需实现。

## 在哪里查细节

| 内容 | 入口 |
| --- | --- |
| Skill 调用流程与适用范围 | [SKILL.md](SKILL.md) |
| 接口格式、技术选择、验收场景 | [新服务开发约定](assets/workspace/docs/new-service.md) |
| 模块、依赖与持久化边界 | [架构契约](references/architecture.md) |
| 输入、权限、并发和故障处理 | [行为要求](references/behavior.md) |
| 检查器覆盖范围、局限及 CI 接入 | [Harness](references/harness.md) |
| 交付时需要提供的验证证据 | [交付要求](references/delivery.md) |

# 新服务开发约定

## 新建项目的七个阶段

先确定交付范围。只建工程骨架时执行 **1 → 2 → 3 → 7**，保留空的模块入口。委托包含实际用例时执行 **1 → 2 → 3 → 4 → 5 → 6 → 7**。多个用例可以分批重复第 4 至 6 阶段，每批保留前面已通过的回归用例。已有工程从实际缺口接入，避免重复初始化。

门禁是进入下一阶段前必须满足的条件。Codex 负责执行和核对，产出可以保存在现有文档、源码、测试及运行记录中。表中列出的命令只检查各自覆盖的内容。

| 阶段 | 主要产出 | 通过条件 |
|---|---|---|
| 1. 需求分析与建设规划 | docs/01-requirements/ 中的 20 章报告、8 类图和 17 份 JSON | 在项目外核验 N01–N20，涵盖来源、模块、功能、正反用例、验收标准、质量目标、容量、风险和双向追溯。个人模式自动复算，企业模式还要独立双签。 |
| 2. 工程初始化与基础框架建设 | 独立 Cargo 工作区、应用、四库、架构契约、10 个脚本及 CI。docs/02-engineering/ 包含 25 章报告、8 类图和 25 份 JSON | 复验 N01–N20 并执行 E01–E25。核对 10 个辅助方法、模板和逐文件清单，执行锁定解析、架构与测试，两次独立构建比较可执行文件，企业模式另验双签。 |
| 3. 验证启动基线 | 可启动的服务、初始路由清单、健康和错误响应记录 | 运行 `cargo xtask architecture` 和应用包测试。启动实际进程，按下文核对 200、405、404 与请求 ID，确认未注册测试路由。 |
| 4. 设计模块与契约 | 模块职责和依赖、接口字段表、请求响应示例、错误和测试矩阵 | 每个操作都能追到调用方、模块和用例。明确必填、可空、边界、权限、状态与副作用。涉及写入或异步时，先确定幂等、提交点、超时和恢复判据。 |
| 5. 实现用例 | 路由、DTO、Service、装配代码、按需提供的存储适配器与迁移、对应测试 | 使用真实入口贯通用例，执行 `cargo xtask architecture` 和应用包测试。核对 DTO 校验、模块公开面与分层。涉及持久化时 Entity 和 Repository 分文件。 |
| 6. 验证行为与依赖 | 逐接口的成功和拒绝记录、字段覆盖差集、独立读回及适用的联调与恢复记录 | 每个新增接口至少实测一次成功和一次拒绝，逐项核对第 4 阶段的预期。验证拒绝时无非预期写入。涉及认证、存储或外部服务时验证真实依赖及故障恢复，单列替身结果。 |
| 7. 验收交付 | 源码与锁文件、启动和配置说明、路由与接口文档、测试结果、适用的迁移与回退说明 | 在最终工作区运行 `cargo xtask verify`，核对路由、文档与已验收范围一致，列出未执行项和原因。必测缺口未解决时保留阻断，骨架通过只能交付骨架。 |

**追溯。** 开工前阅读 docs/01-requirements/requirements-report.md 和 traceability-matrix.json。按 reverse 中对应阶段编号保存实现位置、测试与验收原件。用 Skill 的 requirements.py link 和 trace 归档并核对。没有 Skill 时保留编号和原件供复查。计划不作实测结论，不改写已封存材料。

**工程复验。** 用第二阶段 traceability-matrix.json 的 forward、reverse 和 shared 定位模块边界、资源与公共基线。在项目根运行 `python scripts/verify.py` 或 `cargo xtask verify`。原始候选终验使用 Skill 中的 `engineering.py check <记录目录>`。重新构建与失败恢复需要原记录。技术验收不代表已实测运行中的服务。

**失败处理。** 保存失败命令、输入、实际结果和原因。修复后先按相同条件复测，再重跑受影响的检查。没有对应需求的组件写明不适用即可。对需要但暂时不可用的依赖，记录缺口和恢复条件。

### 验证启动基线

在项目根目录运行 `cargo test --locked -p <应用包名>`，再用 `cargo run --locked -p <应用包名>` 启动。默认监听 `127.0.0.1:8090`，可用 `SERVICE_BIND_ADDR` 指定监听地址。另开终端按实际监听地址执行下面的 PowerShell 7 示例。其他环境可以用等价的 HTTP 客户端核对同一组断言。

```powershell
$base = 'http://127.0.0.1:8090'
$checks = @(
    @{ Method = 'GET';  Path = '/health';   Status = 200; Code = 'OK' }
    @{ Method = 'POST'; Path = '/health';   Status = 405; Code = 'METHOD_NOT_ALLOWED' }
    @{ Method = 'POST'; Path = '/v1/probe'; Status = 404; Code = 'NOT_FOUND' }
)
foreach ($check in $checks) {
    $response = Invoke-WebRequest -Uri ($base + $check.Path) -Method $check.Method -SkipHttpErrorCheck -MaximumRedirection 0 -TimeoutSec 10 -ErrorAction Stop
    $body = $response.Content | ConvertFrom-Json -ErrorAction Stop
    $id = [string]($response.Headers['X-Request-Id'] -join ',')
    if ($response.StatusCode -ne $check.Status -or $body.code -cne $check.Code -or
        [string]::IsNullOrWhiteSpace($id) -or $body.request_id -cne $id -or
        ($check.Status -eq 405 -and ($response.Headers['Allow'] -join ',') -notmatch '\bGET\b') -or
        ($check.Status -eq 200 -and $body.data.status -cne 'ok')) {
        throw "Unexpected response for $($check.Method) $($check.Path) (HTTP $($response.StatusCode))"
    }
    [PSCustomObject]@{ Method = $check.Method; Path = $check.Path; Status = $response.StatusCode; Code = $body.code; RequestId = $id }
}
```

验证完成后停止本次启动的进程。`/v1/probe` 是模板测试专用路径。后续新增接口还要单独验证实际路由及其行为。

### 最终门禁的边界

`cargo xtask verify` 依次执行[架构检查](harness.md)、格式检查、Clippy 和工作区测试。任一步失败即停止。它只会运行项目已有的检查。启动实测、用例覆盖、依赖联调和文档一致性由 Codex 另行核对。交付时按阶段写明结论、证据位置、未执行项及下一步。

## 验证与扩展

- `GET /health` 返回 HTTP 200 和 `data.status=ok`，仅表示进程能响应请求。其他路径默认返回 404，向 `/health` 发送 POST 返回 405。
- `src/modules/mod.rs` 初始为空。需要扩展时，在 `src/modules/<name>/mod.rs` 声明私有子模块并导出接口，在 `bootstrap.rs` 装配路由，交给 `http::router` 统一处理请求 ID、请求体上限和错误响应。
- 添加请求 DTO 时，将应用包中 `garde`、`server-validation` 从开发依赖移至常规依赖。根据需要接入基础库，并同步维护 `architecture.toml` 和锁文件。

## 接口与代码契约

| 事项 | 开发约定 |
|---|---|
| 对外资源 | 默认在 `/v1` 下设计资源，按语义选用 HTTP 方法。逐接口记录调用方、路径、认证、请求字段、状态码和响应示例。字段使用 snake_case，说明单位、时区、可空性和默认值。 |
| 请求 | HTTP 层使用 `*Request`、garde、同文件的 Normalize 和 `Validated*`。默认 JSON 接口接收对象，拒绝重复键、未知字段和类型错误。入口设置字节上限，公共解析器限制深度和集合大小。每个新 DTO 都验证未知字段与字段权限。 |
| 响应 | 成功 JSON 使用 `code/message/data/request_id`，其中 data 是响应 DTO。失败 JSON 使用 `code/message/request_id`，公开稳定错误码。服务端生成请求 ID，响应头 `X-Request-Id` 与正文一致。含敏感数据的响应使用 `Cache-Control: no-store`。流式、文件或无正文端点按各自的协议声明。 |
| 状态码 | 创建资源可返回 201。异步操作在任务持久化后返回 202。格式或字段错误用 400，身份缺失或无效用 401，已识别身份但无权限用 403，幂等冲突用 409，限流用 429，依赖暂不可用用 503。可计算等待时间时，在接口契约中声明 `Retry-After`。 |
| 调用边界 | HTTP 将 DTO 转换成领域输入。Service 接收调用者上下文，按契约验证权限、归属和状态。HTTP 和后台入口走同一操作。对外仅从模块根导出应用接口与装配入口。实体、框架提取器和连接句柄留在其所属层。 |

## 按项目选择依赖

| 能力 | 设计与验收 |
|---|---|
| 关系型持久化 | 数据库、驱动、表结构与事务边界由项目决定。记录并发更新策略、提交点、回滚与恢复办法，在目标版本上验证。 |
| 数据库升级 | 迁移具有版本、不可变校验和、互斥锁及失败状态。保留已有数据与计数，测试从上版升级。新旧写入者无法并存时说明切换顺序、在途操作处理和回滚条件。 |
| 写接口和异步外发 | 对可重试的写操作定义幂等键的身份作用域、输入摘要、保留期和并发行为。相同输入重放原结果，相同键换输入返回冲突，重放前复核权限。任务与受理结果先持久化，Worker 通过版本或状态取得执行权。外部调用结果未知时，按接口的幂等约定或独立读回结果恢复。 |
| 缓存与队列 | 明确权威数据源、过期策略与故障行为。测试缓存失效、消息重投、依赖中断与恢复。 |
| 策略、密钥和可观测性 | 启动时校验配置，机密由受保护的配置或秘密来源注入。日志按字段允许清单保留请求 ID、操作、结果分类和耗时，过滤凭据及敏感正文。可靠审计按一致性要求设置持久恢复。 |
| 网络与服务边界 | 对外使用 TLS。仅从已配置的可信代理解释转发头，对身份、幂等和来源等单值头拒绝重复或冲突值。明确浏览器来源策略、超时、并发预算与外部响应大小。禁止无凭据或依赖故障时获得受保护权限。 |

新增接口至少验证一个成功请求和一个真实拒绝结果。在使用数据库、缓存或外部服务时，再验证所选方案的失败与恢复路径，分别记录实际依赖联调和测试替身的执行结果。详细规则见[架构契约](architecture.md)、[行为规则](behavior.md)和[交付要求](delivery.md)。

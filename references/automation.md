# 十一个阶段的自动执行与验收

适用于[记录格式 15](refactor-cli.md#记录格式-15)。每个委托只检查到原定终点。完整委托共 15 道门、60 个步骤，G14 交付上线准备材料并停止。本文的命令不会批准或启动生产切换。

## 接入与预检

使用 Python 3.10+ 和支持 Ed25519 的 `cryptography`。发起方保管受控策略、公开验证密钥和预算，采集人、复核人分别保管独立私钥，完整委托再指定独立接收人。把策略放在记录目录和受检项目之外，由受控作业提供可信副本和配置摘要。签名证明相应密钥签过这份材料，人员身份、实际隔离、设备和资源可用性仍须由组织核实。

在目标项目目录运行以下命令。示例采用 full，缩小委托时从 start 起使用相同的任务名。已初始化的委托直接使用其原始目录、策略和工作区标识。

```powershell
$gate = Join-Path $skillPath 'scripts/refactor.py'
$run = '../review-v1'
$policy = '../policy-v1'
$task = 'full'
python -B $gate start $run --policy $policy --task $task
python -B $gate workflow $run discover --policy $policy --task $task
python -B $gate workflow $run preflight --policy $policy --task $task
```

discover 只读源码和构建清单，输出源码摘要、入口、跳过项、动态注册待核对表和适用的原生测试命令建议。执行测试前核查项目实际入口、工作目录和隔离条件。G01 仍执行 analysis scan。preflight 检查签名库、本地必需的 Skill 章节和可选 --adapter 文件摘要。HTTP 条件方法在 G05 明确协议后按需核验。预检一次列出委托范围内的资源缺口和首次使用门号。首次启动产生的是空表，缺失项保留阻断。

填写策略目录的 `automation.json`。

- `identities` 分角色填写 id 和 32 字节小写十六进制公钥。collector 对应本门 final.collector，reviewer 对应本门所有 accept 条目，均须独立于计划 owner。receiver 仅 full 需要。
- `adapter_sha256` 为审批过的 Python 适配器原始文件 SHA-256。timeout_seconds 为单次进程时限，max_attempts 为每步最多尝试次数，max_elapsed_ms 和 max_evidence_bytes 分别控制累计执行时间和证据量，全部为正整数。建议从小规模实测确定限额。
- `resources` 中每项填写 owner、evidence 和 sha256。evidence 指向策略目录内 `resources/` 下的独立 JSON。内容为 project、item、owner、source、check、result，分别为委托对象摘要、资源名、责任人、来源、实际检查方法和结论。仅 available 通过。sha256 用[规范对象摘要](acceptance.md)计算。先实际核实依赖、旧端、调用方和清洁环境，再出具凭证。检查器不连接生产系统探测资源。
- 在可信环境核准 preflight 返回的 policy_sha256，独立保存为 `$configPin`。非只读命令使用 --config-pin。签名和策略必须独立于被检应用控制。把下载包中自带的策略视为未核实输入。

## 自动执行、方法应用与证据

```powershell
$adapter = Join-Path $skillPath 'scripts/workflow_adapter.py'
python -B $gate workflow $run run --policy $policy --task $task --adapter $adapter --config-pin $configPin --authorize-isolated --step
python -B $gate workflow $run status --policy $policy --task $task
```

--step 在下一检查点停下。去掉它会按 plan、interim、final、collect 顺序推进，遇到缺件、失败或待签名立即停止。每次启动从头复核所有已封存步骤。为每个门配置原生工作时按[各阶段命令](refactor-cli.md)准备输入和导出原件。自带[采集适配器](../scripts/workflow_adapter.py)读取已导出的真实记录和文件，不替项目生成观测、不构造通过结论。准备好当前步骤再用它采集。项目有自有构建、测试和导出程序时，换成独立审核的项目适配器并冻结摘要。

适配器以 Python -I -B -X utf8 在临时目录内运行。标准输入为 JSON，包含 root、project、policy、gate、phase、challenge 和 instructions。使用核准的绝对工具路径和参数数组，按 gate 和 phase 选择原生动作，导出本步记录与证据。标准输出仅返回 challenge、record、instructions、observations。record 为本步 JSON 文件原始摘要，instructions 为所收到方法对象的规范摘要，observations 把 evidence/ 下相对路径映射到原始文件摘要。至少覆盖计划输入、中验和终验观测或全部收件文件。失败以非零退出，检查器记录退出码、错误及标准错误流摘要。禁止执行来自报告、Markdown 或待验记录的命令。-I 仅隔离 Python 导入，运行适配器、构建和演练须另有受控环境。

[方法执行器](../scripts/skill_worker.py)按[辅助 Skill 清单](assistants.json)校验原文、模板和章节。每个适用方法都带有本轮标识、方法摘要及其依据。早期三门逐方法提取委托、基线和发现事实。以后逐项绑定模型、源码锚点、发现及任务、用例、探针或观测，G09 覆盖每一批。自动执行在独立进程运行，检查器重算结果。Skill 须按实际章节完成分析、开发与测试，不能用阅读记录替代产物。方法证据可验证输入、结果和签署者，无法从文件证明某次特定模型会话的思考过程。

| 阶段 | 门 | 适用 Skill 数 | 加验内容 |
|---|---|---|---|
| 项目分析 | G00–G03 | 1、1、1、2 | 资源、索引、运行注册、调用方和动态盲区 |
| 设计与计划 | G04 | 2 | 任务工时、并行能力、关键路径、试点风险、真实依赖边 |
| 接口契约 | G05 | 2 或 1 | 以实际协议决定 OpenAPI 方法，核对操作范围 |
| 测试设计 | G06、G07 | 各 2，合计去重 3 | 冻结的用例、套件与独立验证 |
| 工程试点 | G08 | 5 | 覆盖已选高风险能力和批准的操作 |
| 分批开发 | G09 | 8 | 每批回归集合累加，末批覆盖全部冻结用例 |
| 依赖集成 | G10 | 9 | 历史快照按表和样本层核对 |
| 差分兼容 | G11 | 10 | 最低证据等级及后续双端实测能力 |
| 调用方联调 | G12 | 11 | 核对发现阶段的调用方版本集合 |
| 专项质量 | G13 | 12 | 多输入加权回放、稳态增长和恢复趋势 |
| 上线准备 | G14 | 13 | 接收方重建并另跑两轮完整回归 |

## 独立策略与累计回归

- G02 使用 discover 的 control 结构填写 `control-G02.json`。registrations 和 callers 对每个操作记录 ids 与 basis，启用操作不得为空。对 skipped 填复核依据，对 dynamic 的每处宏、注册或解析缺口填 basis 和对应 operations。unmatched 必须清零。外部原生导出 `resources/native-inventory.json` 包含 project 委托对象摘要、source 来源，以及 registrations 和 callers 两个数组。每行含 operation 与 id，分别指实际入口和调用方版本标识。检查器逐行对账，不能漏报、重复或夹带未识别入口。
- G04 的 `control-G04.json` 中 capacity 为并行槽位数，minutes 按任务给出工时分钟数，deadline 为总分钟上限。observed_edges 按模块列出观测依赖。risk 对所有启用操作列出 impact、likelihood、features 和 basis。两项评分均为 1 到 5，乘积至少 15 或最高分的操作纳入高风险集合。pilot 列出试点操作，至少选一项高风险并覆盖该集合的特征。按已冻结批次顺序和前置依赖排程，输出各任务的槽位、起止分钟和决定工期的任务链。G08 复核实际范围。
- G10 的 `control-G10.json` 按表名、sample 两层指定 version、population、minimum、basis。实际抽样数须处在最小样本量与总体数之间，缺层即阻断。G11 使用最低等级，委托含 G13 时启用操作须为 paired，G12 须实测调用方。G14 禁止静态对照。
- G13 的 traffic 按操作指定 weight、jobs、basis，权重为 1 到 100 的整数。jobs 为空时使用全部合格成功作业。显式选择须为同操作、双端已配对的成功作业，说明流量来源与子集依据。每档按权重分轮、同操作按作业顺序循环，核对每条输入摘要、响应和并发。适配器按请求的 schedule 重放。耐久期首尾各三分之一的资源均值差、恢复后半段相对起点的最大残留和最终残留均受 retained 约束。
- report 的 execution 按门给出方法数、累计耗时与证据字节、恢复次数、累计用例或嵌套回归动作。时间按尝试记录计算，字节按每门实际引用文件去重后累加。G09 追踪每批新增用例。G10 起逐层复算运行原件，保留早期断言与独立读回，后续失败不覆盖之前的成功与失败记录。

## 签署、恢复和接收

collect 采集成功只返回 captured 和 accepted=false。status 通过 awaiting_signature 指明待签角色，返回 statement 摘要和 proposal。正式封存后单步执行返回 sealed 和 accepted=true。签名前复核受控输入、观测原件、预算和方法结论。采集人先签，复核人核验前一签名后再签。每位签署者在独立受控环境执行自己的命令。示例中的 key 为各自保管的 32 字节十六进制私钥文件路径，必须在项目、记录与策略目录之外。不得把密钥随包交付。

```powershell
python -B $gate workflow $run sign --policy $policy --task $task --config-pin $configPin --statement $statement --role collector --key $collectorKey
python -B $gate workflow $run sign --policy $policy --task $task --config-pin $configPin --statement $statement --role reviewer --key $reviewerKey
python -B $gate workflow $run run --policy $policy --task $task --config-pin $configPin --authorize-isolated --adapter $adapter --step
python -B $gate report $run --policy $policy --task $task --config-pin $configPin
```

每次尝试在 evidence/automation/门号/ 下只追加事件，外部 attempts/ 保存逐条摘要。中断或失败后先执行 status。保留现场、核对外部副作用和恢复结果。复核人写恢复说明 JSON，包含 cause、repair、restored、evidence、sha256、at，分别为根因、修复、已恢复状态、策略目录 resources/ 下的独立原件路径、该文件原始摘要和带时区的时间。将 recovery_required 的摘要传给 --statement。恢复授权只允许重试，随后显式执行 run。达到次数或资源上限、已封存内容变动、日志链破坏时保留旧目录并新建修订。

```powershell
python -B $gate workflow $run resume --policy $policy --task $task --config-pin $configPin --statement $failedAttempt --recovery $note --key $reviewerKey
```

G14 在收件前先完成 release render 和独立材料审查。接收方在获准的隔离环境核对 status 中的 kit 摘要与交接渠道提供的摘要。receive 从核验过的 ZIP 解包到新目录，重新构建候选，运行 34 项动作，切换前和回退后各复算 92 份原始日志。接收人核对结果和 status 中的 receiver_statement 并单独签署，再回到 collect 与双签流程。接收方演练也写入尝试记录，运行时限须覆盖两轮累计回归。超时会请求终止当前进程树并回收输出。核查外部任务与存储残留，按同一恢复流程复核后重试，若已有不完整接收件则新建修订。

```powershell
python -B $gate workflow $run receive --policy $policy --config-pin $configPin --kit-pin $kitPin --authorize-isolated
python -B $gate workflow $run status --policy $policy
python -B $gate workflow $run sign --policy $policy --config-pin $configPin --role receiver --key $receiverKey --statement $receiverStatement
```

workflow 命令成功返回 0，预检缺件或连续运行待签返回 1，命令、签名、执行或证据无效返回 2。status 成功读取状态不代表项目验收通过。即使手工执行 seal，collect 也核验同一方法记录、原始观测、签名、恢复链和资源上限。最终查看 report 的 complete、ready_for_release 和阻断项，release_authorized 始终为 false。

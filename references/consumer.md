# 第九阶段 · 项目真实调用方联调与端到端操作验收

G12 要求 [G11 差分与兼容性](comparison.md)完成收件，沿用 G09 末批候选。按[运行证据](runtime-evidence.md)、[字段要求](field-rules.md)和[独立复核](acceptance.md)共同执行。仅到本阶段取 `--task integration`，完整重构沿用 full。记录格式见[操作手册](refactor-cli.md)，旧目录按原版本复验。完成 G12 后才可进入 G13。

## 十一个辅助 Skill

`python -B scripts/refactor.py assist G12` 读取以下十一份本地锁定资料。所有协议强制应用二十二段方法。逐段关联真实步骤、调用端源文件行、候选源码锚点和独立发现。检查器核对章节摘要、步骤类别、调用位置、任务归属、非空行与重复发现。无异步等适用样本时，通过冻结矩阵用例核对边界，在 finding 和 limitations 写明缺口。Codex 须对照原始证据复核结论的真实性、独立性与场景覆盖，企业模式另需独立签署。

| 辅助 Skill | 两段方法的用法 |
|---|---|
| [consumer-integration-testing](skills/consumer-integration-testing/SKILL.md) | inventory 清点实际部署的调用方、版本及正式入口，integrity 核对原始制品与运行配置。 |
| [end-to-end-testing](skills/end-to-end-testing/SKILL.md) | journey 串联起点、各步和终态，terminal 通过第二读者确认最终结果。 |
| [consumer-driven-contract-testing](skills/consumer-driven-contract-testing/SKILL.md) | usage 从调用点和解析逻辑提取实际字段依赖，wire 核查原始通信。 |
| [async-workflow-testing](skills/async-workflow-testing/SKILL.md) | events 追踪消息、事件与回调顺序，recovery 核实窗口内恢复及重复处理。 |
| [api-compatibility-testing](skills/api-compatibility-testing/SKILL.md) | endpoint 验证入口及协议，rejection 复核失败和停用操作。 |
| [behavior-equivalence-testing](skills/behavior-equivalence-testing/SKILL.md) | transition 追踪状态演变，effects 核实写入及外发。 |
| [data-migration-validation](skills/data-migration-validation/SKILL.md) | snapshot 固定初始记录，balance 按记录键、归属及列核对。 |
| [fault-injection-testing](skills/fault-injection-testing/SKILL.md) | inject 在隔离环境触发已批准的故障，recover 独立核实恢复。 |
| [regression-impact-analysis](skills/regression-impact-analysis/SKILL.md) | impact 分析各版本影响，history 复跑历次用例并集。 |
| [api-to-testcase-generator](skills/api-to-testcase-generator/SKILL.md) | contract 将使用字段关联到契约用例，execute 按原方式实际发送。 |
| [property-based-testing](skills/property-based-testing/SKILL.md) | property 核对前期冻结属性，regression 检查种子、序列、失败样本及累计回归。 |

## 从上游收件到候选验收

以下 PowerShell 命令分步执行。$cli 指向 scripts/refactor.py，$run 是记录目录，$policy 是外部受控目录，示例以仅到 G12 为准。沿用开始时相同的任务及策略，任何失败都先保留原始记录。

```powershell
$options = @('--task', 'integration', '--policy', $policy)
python -B $cli assist G12
python -B $cli consumer $run scope @options
```

1. 从发布清单、调用方版本登记、实际访问记录和 G03 入口交叉核实所有消费者。不得仅从已成功的请求推导分母。按 G04 任务、G05 契约、G06/G07 用例、G08 试点、G09 各批、G10 探针和 G11 差分建立追溯。复核声明的正式身份、权限、入口、可达性、环境开关与停用项。
2. 在策略目录按 consumer-scope.template.json 建立 consumer-scope.json。填写 authorization、isolation、limitations、restoration、timeout 秒和与 G11 一致的 environment。profiles 以稳定配置编号为键，每条含 consumer、version、role、identity、environment、source、artifact、config、operations。不同版本或身份分别登记。operations 按实际使用的操作编号填写调用位置 line 和 marker，操作并集与契约相等。必要时合并同一客户端多文件的脱敏调用摘录并保留原文件位置。此处复核已知调用点和声明，未声明的调用方必须通过独立清单发现。
3. 在 evidence/consumers/配置编号/ 提供 source.txt、artifact.bin、config.json，分别填三个原始文件的 SHA-256。配置须为非空 JSON 对象。提供实际交付制品，禁止用自制替身代替正式调用方。检查器在计划、执行及收件核对，执行器不自动下载程序。制品、输入、日志、台账、配置及历史记录均可能进入交接包，必须先审查权限、脱敏并隔离凭据。
4. mode 取 consumer 时，在 evidence 下提供 consumer-driver.py 和独立的 consumer-reader.py，用 driver 和 reader 固定摘要。两者不能是相同的语法树。history 为 null。mode 取 equivalent-replay 时仅提供 consumer-history.json 及其 history 摘要，driver 和 reader 均为 null。等效回放不执行调用程序，仍须复跑 G11，不得凭回放通过 G14。
5. 系统按每组配置及其操作展开 G11 里全部相关 case。每一项包含测试数据、身份、步骤、原判定和验收标准。额外业务流程写入 flows，按链名提供 profile 和有序 cases 列表，至少两步。允许同一用例在不同序号出现。自定义操作链不能抵扣独立测试。

```powershell
python -B $cli consumer $run cases @options
```

6. 按输出的 jobs、flows 和 consumer-oracles.template.json 在独立目录核准 consumer-oracles.json。逐步固定实际请求 request、权限 permission、是否异步 async、事件 events、效果 effects、执行后完整快照 snapshot、window_ms、故障 fault、恢复 recovery 和依据 basis。窗口为正整数，不超过上游时限。snapshot 按 G10 的表、记录键、owner、sample 和所有列 values 填写。异步要求先 accepted，再 submitted 和 ack，最终 completed 或 rejected。每个事件包含 kind、value。callback 之后必须确认。同步操作不能冒充消息流程。超时、重试、幂等、并发与恢复风险须有对应事件及故障恢复结果。恢复至少核对 restored 为真及 pending 为空。
7. 常规响应沿用 G11 预期。permission 取 allowed 或 denied。特定身份合法拒绝原成功场景时，denial 提供经独立批准的 scenario、response、approval 和 reviewer，绑定 G05 非成功场景、错误码和输出类型。拒绝不得产生写入或副作用，不能替换 G11 全量回归。每个启用操作保留真实成功路径。通常 denial 为 null。修改正式调用契约须返回 G00/G05 重新确认。
8. 计划封存后准备脚本和 consumer-model.template.json。外部见证人独立采集原生测试、入口、调用方原始请求和读回。中验检查代理、固定身份、临时改包及补参。consumer_workarounds 必须为零。原生行 consumer 填配置键，journey 填对应冻结用例号。额外多步流程另有逐步证据。

```powershell
python -B $cli workflow $run run --step @options  # G12 plan
python -B $cli consumer $run prepare @options
python -B $cli workflow $run run --step @options  # G12 interim
```

9. 审阅程序、凭据注入、主机隔离和恢复预案后，在授权环境使用从末批构建的新候选目录 $candidate、唯一编号 $runId 和不存在的输出目录。脚本实际执行项目代码，检查器只做离线复算。不能对生产系统执行写入试验。

```powershell
python -B "$run/scripts/consumer/run_all.py" --project $candidate --run-id $runId --output "$run/evidence/consumer-runs" --authorize-isolated
```

10. 收集独立调用和终态证据，在 evidence/consumer-model.json 填写 methods、limitations 和 defects。每个缺陷包含 job、run_id、evidence、cause、fix、retest、status。原失败对照写入 evidence/consumer-failures/ 下的 JSON，含 job、run_id、input_sha256 和 response。核对原失败输入与新运行实际输出，状态必须为 closed。保留中断尝试、未执行项和原始证据。原生终验 missing_terminal_reads、incomplete_journeys 必须为零。
11. 填写 G12/final.json 和外部 witness-G12-final.json 后运行 check。复核步骤、窗口、事件、逐条记录、外发行为、程序来源、独立读者及全部回归。由见证人根据独立采集结果核准 receipt 并写入外部 consumer-witness.json。单纯抄录检查器输出不足以证明独立性。

```powershell
python -B $cli consumer $run check @options
python -B $cli workflow $run run --step @options  # G12 final
python -B $cli consumer $run render @options
python -B $cli preview $run G12 @options
```

12. 独立核对 consumer-matrix、journey-results、enabled-vs-tested、terminal-evidence、consumer-report，完成角色来源、accept-G12.json（仅企业模式） 与 collect。执行 `python -B $cli workflow $run run --step @options`。G12 交付 evidence/consumer-kit.zip。包内保留前期工程和脚本。按 README.md 在新目录解包、构建、复跑并重新见证。

## 运行协议和验收边界

适配器在输出目录下的 work 中，通过标准输入输出交换 UTF-8 JSON 对象，禁止重复键和非有限数字。输入含 action、run_id、version、project、clients、snapshot、jobs、flows。调用端资产路径由执行器提供。脚本只向调用方发送执行所需输入，独立预期留给验证器。jobs 按步骤键包含 case、profile、operation、input、journey、ordinal、correlation 等。不要只按 JSON 对象键顺序执行，按 flows 中每条有序步骤链执行。在各链开始前恢复初始快照。摘要使用 UTF-8 编码的 `json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)` 取 SHA-256。

| 动作 | 实测返回值 |
|---|---|
| prepare_environment | ready、isolated 为真，version 为本轮候选。 |
| verify_environment | 独立读取环境、时区、时钟、权限、会话、开关、故障和观察窗口。 |
| prepare_snapshot | 实际初始快照。 |
| run_consumers | profiles 为每组配置实际载入的 consumer、version、role、identity、environment、artifact、config，reachable 为实际可达操作，proxies 为未授权代理列表，须为空。 |
| run_journeys | 按步骤键给出实际调用结果。保留原始输入摘要及实际通信，字段约束探针需指明是在调用端还是服务端验证。 |
| verify_terminal_states | 只读的第二程序返回 reader、run_id、rows。通过原始关联编号访问权威结果源。禁止再次执行写操作取证。 |
| inject_faults | 按需要故障试验的步骤返回 fault、recovery 和 correlation。恢复、停止本轮调用服务并释放目录，供 G11 全量复跑。 |
| cleanup | 实测 remaining、writes、outbound 为空列表，restored 为恢复快照，artifacts、configurations 分别为各组复测摘要。清理本次工作区。 |

两侧步骤数据都必须有 profile、identity、permission、request、response、events、correlation、flow、sequence、ordinal、previous。correlation 为运行号与步骤键组成的数组摘要，flow 为运行号与 flows 中链键组成的数组摘要。sequence 从零开始，全局不可重复，单链必须递增。ordinal 从零开始，previous 为前一步关联编号，首步为 null。程序另给 elapsed_ms、input_sha256、artifact、config、workarounds。读者另给 before、snapshot、effects、state 和 forbidden_effects。相邻快照必须连续。state 为 completed 表示已读到预期终态，操作是否被拒绝由最后一个事件区分。不得提交只有受理、仅排队或调用方看不到的完成结果。

历史文件含 run_id、inputs、results。inputs 为 profiles、展开作业、独立判据、环境构成的四元素数组摘要。results 包含上表全部观测，沿用独立原运行号，禁止与本轮混用。回放、单步或完整执行均不能修改原始记录。失败时核实 cleanup 和各层恢复结果，再按预案处置。

累计回归入口重新执行 G11 的 21 个动作及 G10 的 18 个步骤，范围包含 G06/G07 冻结套件、属性序列、G08 试点及 G09 每个批次。检查器在本轮时间区间内重新复算所有原始日志、见证和候选结果。原始协议外部的真实执行、来源完整性及是否有未声明副作用，必须由独立复核者确认。

## 四十五份标准化文件

位于 evidence/consumer。主报告计入总数。原始模型、运行日志、独立策略、适配器和交接包单独管理。收件逐字节重算报告、附件和运行包。

| 序号 | 文件 | 主要内容 |
|---|---|---|
| 1 | `consumer-integration-report.md` | 34章八图主报告 |
| 2 | `consumer-scope.json` | 范围和授权 |
| 3 | `consumer-baseline.json` | 上游封存基线 |
| 4 | `consumer-plan.json` | 完整执行计划 |
| 5 | `consumer-inventory.json` | 调用方清单 |
| 6 | `consumer-versions.json` | 版本登记 |
| 7 | `consumer-compatibility.json` | 兼容矩阵 |
| 8 | `consumer-source-manifest.json` | 调用端源码锚点 |
| 9 | `consumer-artifact-manifest.json` | 制品摘要 |
| 10 | `consumer-configuration.json` | 配置摘要 |
| 11 | `consumer-environment.json` | 运行环境 |
| 12 | `consumer-runtime-modes.json` | 真实或回放模式 |
| 13 | `consumer-module-mapping.json` | 模块映射 |
| 14 | `consumer-api-mapping.json` | 接口映射 |
| 15 | `consumer-request-fields.json` | 请求字段与判据 |
| 16 | `consumer-response-fields.json` | 响应字段与判据 |
| 17 | `consumer-identities.json` | 身份和角色 |
| 18 | `consumer-permissions.json` | 授权判定 |
| 19 | `journey-inventory.json` | 操作链清单 |
| 20 | `journey-steps.json` | 操作顺序与关联编号 |
| 21 | `journey-inputs.json` | 输入数据 |
| 22 | `journey-expectations.json` | 逐步预期及验收标准 |
| 23 | `journey-results.json` | 实际调用结果 |
| 24 | `journey-intermediate-states.json` | 中间状态 |
| 25 | `journey-terminal-states.json` | 最终状态 |
| 26 | `consumer-messages.json` | 消息清单 |
| 27 | `consumer-events.json` | 事件序列 |
| 28 | `consumer-callbacks.json` | 回调确认 |
| 29 | `consumer-async-tasks.json` | 异步任务 |
| 30 | `consumer-retries.json` | 重试及并发 |
| 31 | `consumer-snapshots.json` | 快照 |
| 32 | `consumer-reconciliation.json` | 逐记录对账 |
| 33 | `consumer-side-effects.json` | 副作用 |
| 34 | `consumer-readbacks.json` | 独立终态读取 |
| 35 | `consumer-faults.json` | 故障记录 |
| 36 | `consumer-recovery.json` | 恢复结果 |
| 37 | `consumer-workarounds.json` | 绕行检查 |
| 38 | `reachable-operations.json` | 可达操作 |
| 39 | `enabled-vs-tested.json` | 启用与验收对照 |
| 40 | `consumer-defects.json` | 缺陷 |
| 41 | `consumer-retest.json` | 修复及复测 |
| 42 | `consumer-regression.md` | 累计回归 |
| 43 | `consumer-trace.json` | 双向追溯 |
| 44 | `consumer-coverage.json` | 覆盖率及明细 |
| 45 | `consumer-acceptance.json` | 兼容结论与限制 |

## 二十五个可执行脚本

位于 scripts/consumer。用 Python 3.10 或更高版本执行。前 24 个单步入口按下列顺序执行，参数与总入口相同。单步失败由执行者运行 cleanup.py 并核查残留。建议使用 run_all.py，失败时自动尝试清理。

| 顺序 | 文件 | 作用 |
|---|---|---|
| 1 | `prepare_environment.py` | 隔离准备 |
| 2 | `verify_environment.py` | 环境实测 |
| 3 | `discover_consumers.py` | 调用方清点 |
| 4 | `analyze_consumer_sources.py` | 调用点分析 |
| 5 | `verify_consumer_artifacts.py` | 制品核验 |
| 6 | `verify_consumer_config.py` | 配置核验 |
| 7 | `verify_contracts.py` | 契约关联 |
| 8 | `verify_permissions.py` | 角色与授权判据 |
| 9 | `prepare_snapshot.py` | 初始快照 |
| 10 | `run_consumers.py` | 启动调用程序 |
| 11 | `run_journeys.py` | 逐链执行 |
| 12 | `verify_requests.py` | 核对请求 |
| 13 | `verify_responses.py` | 核对响应 |
| 14 | `verify_async_tasks.py` | 异步终态 |
| 15 | `verify_messages.py` | 消息事件 |
| 16 | `verify_callbacks.py` | 回调确认 |
| 17 | `verify_retries.py` | 重试与幂等 |
| 18 | `verify_terminal_states.py` | 独立终态 |
| 19 | `reconcile_data.py` | 逐记录及列值核对 |
| 20 | `verify_side_effects.py` | 副作用 |
| 21 | `detect_workarounds.py` | 临时修改 |
| 22 | `inject_faults.py` | 故障及恢复 |
| 23 | `run_regression.py` | 完整累计回归 |
| 24 | `cleanup.py` | 清理及最终读回 |
| 25 | `run_all.py` | 全流程执行 |

## 主报告八类图

1. 调用方与服务端整体架构图
2. 调用方、模块、接口及字段映射图
3. 联调环境部署拓扑图
4. 端到端操作流程图
5. 调用方与服务端交互时序图
6. 数据流与状态变化图
7. 异步任务、消息与回调链路图
8. 前八阶段至联调验收完整追溯图

## 三十五项强制检查

前 31 项按冻结分母逐标识验收，所有适用项必须覆盖，空分母明确标记为不适用，不得推断为 100%。最后四项上限为零。数据缺失、过期、原件替换、方法漂移、重复或错误配对会提前阻断。未通过收件时报告与交接包将验收状态标为 UNKNOWN。

1. 真实调用方清单覆盖率
2. 调用方版本覆盖率
3. 调用方源码分析覆盖率
4. 调用方制品一致性验证覆盖率
5. 调用方配置一致性验证覆盖率
6. 调用方与模块映射覆盖率
7. 调用方与接口映射覆盖率
8. 请求字段联调覆盖率
9. 响应字段联调覆盖率
10. 字段校验规则联调覆盖率
11. 身份与角色覆盖率
12. 权限场景覆盖率
13. 关键操作链覆盖率
14. 操作步骤执行覆盖率
15. 正常操作场景通过率
16. 异常与拒绝场景通过率
17. 同步操作验证覆盖率
18. 异步任务终态验证覆盖率
19. 消息及事件验证覆盖率
20. 回调确认验证覆盖率
21. 超时与重试验证覆盖率
22. 幂等及重复执行验证覆盖率
23. 并发操作验证覆盖率
24. 数据表及记录对账覆盖率
25. 数据字段一致性验证覆盖率
26. 副作用验证覆盖率
27. 操作终态独立读回覆盖率
28. 正式启用操作验收覆盖率
29. 实际可达入口验收覆盖率
30. 累计回归执行及通过率
31. 前八阶段双向追溯覆盖率
32. 未批准的调用方修改或绕行
33. 未完成操作链及缺失终态读回
34. 未解决阻断缺陷
35. 非预期数据变化及副作用

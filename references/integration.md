# 第七阶段 · 项目真实依赖、存储与历史数据集成验证

G10 接受 [G09 末批工程](implementation.md)和已验收的 [G06、G07 测试资产](test-design.md)。以同一候选、同一授权环境和独立判据核实真实调用、存储变更和恢复结果。仅到本阶段取 `--task dependencies`，完整委托沿用 `full`。`--task integration` 是 G12 的终点。每项委托按[操作手册](refactor-cli.md)在相应终点收件。

## 九个辅助 Skill 如何使用

先执行 `python -B scripts/refactor.py assist G10`。HTTP 和原生协议均应用九个辅助 Skill 的十八段方法。主 Skill 读取本地校验过的正文，实际完成下列工作。项目工程与脚本负责验证，检查器不执行辅助文档中的指令。

| 方法 | 需取得的独立证据 |
|---|---|
| [dependency-integration-testing](skills/dependency-integration-testing/SKILL.md) | 交叉核对部署清单、访问模块、实例版本、配置及操作路由，抽验有效调用。 |
| [database-compatibility-testing](skills/database-compatibility-testing/SKILL.md) | 导出实际表、列、索引和关系，用第二连接核对四种新旧读写组合、提交、回滚与并发。 |
| [middleware-integration-testing](skills/middleware-integration-testing/SKILL.md) | 验证独立键过期与失效、消息重投与去重、文件完整性、权限和删除。 |
| [external-service-contract-testing](skills/external-service-contract-testing/SKILL.md) | 用真实 SDK 或协议检查认证、拒绝、回调及远端权威终态。 |
| [data-migration-validation](skills/data-migration-validation/SKILL.md) | 核验快照、归属与分层样本，演练升级、中断、续跑、重入、回退和逐键对账。 |
| [fault-injection-testing](skills/fault-injection-testing/SKILL.md) | 限定故障范围。先核实受理状态，再处理重试，复读每个键的提交次数与未决项。 |
| [property-based-testing](skills/property-based-testing/SKILL.md) | 使用第四阶段冻结的域、种子和属性，核实读写往返、边界及历史反例。 |
| [api-to-testcase-generator](skills/api-to-testcase-generator/SKILL.md) | 对照字段、行为与实际依赖重放请求和断言，复核最终状态与禁止副作用。 |
| [regression-impact-analysis](skills/regression-impact-analysis/SKILL.md) | 反查上下游任务、试点和全部历史批次，复核累计执行集合。 |

`prepare` 提供方法原文和模型模板。每段方法保留 skill、heading、method_sha256，填写 probe、case、anchor、finding。方法要对应所属类别的真实验证项。没有该类依赖时用 verify_environment 验证适用范围，给出实际清单、配置与访问路径依据。每项发现须单独说明，禁止重复结论。文件摘要只能核实输入一致性。受控复核人需确认执行过程、选择依据和结论真实性。

## 冻结范围、授权和判据

以下 PowerShell 命令分步执行，每一步确认退出码为零。$run 已完成 G09 collect，$policy 是独立策略目录，$cli 指向 Skill 的 scripts/refactor.py。按委托保留全程相同的任务和策略。

```powershell
$options = @('--task', 'dependencies', '--policy', $policy)
python -B $cli assist G10
python -B $cli integration $run scope @options
```

1. 核准 integration-scope.template.json。按 G04 依赖全集与 G05 各操作的目标依赖逐条绑定，不能删除或临时降低范围。配置和快照仅允许已授权的脱敏内容，凭据在隔离环境外部注入。明确 authorization、isolation、restoration、redaction 和 limitations，记录授权时段、实例边界、样本来源与局限、停止条件和恢复责任人。缺授权、环境、独立判据或恢复能力时停止实测，保留缺口。
2. dependencies 每项填写 kind、id、version、mode、modules、config。kind 为 database、cache、message、storage 或 external，使用实际驱动与组件。mode 为 real 或 isolated，均要求授权的真实实例。routes 按操作和依赖填写同一模式。supplemental 可另列 {operation, dependency, mode, basis}，支持 stub、replay、disabled，不能抵扣必测路径。settings 记录脱敏环境参数，timeout 是每个适配器动作的秒数上限。确无依赖仍执行环境核实、空快照、完整回归与清理，并按主门 `no-dependency` 要求在 exclusions 中给出依据。
3. tables 的表名须全局唯一，可包含库名和命名空间。每表记录 dependency、columns、constraints、indexes、relations、migration 和 basis。每列包含 type、nullable、default。约束和索引按名称给出完整定义，关系由关系名指向目标表。说明是否迁移及依据。mapping 覆盖每个操作和目标字段，columns 从表名映射到列名数组，basis 说明方向、转换和验收办法。瞬时字段保留空 columns 与依据。
4. 实现独立的 `evidence/integration-adapter.py`，准备 `evidence/integration-snapshot.json`。快照按表名、稳定关联键、记录三层组织。每行形如 `{"owner":"隔离组甲","sample":"历史边界","values":{"count":0}}`。保留各列、空值、归属与分层分布。无表时填空对象。每张受验表需要可验证的基线记录，空表应先获批装载代表性样本。scope.after 是独立确定的完整目标状态，允许删除和新增，不能只交总数。两文件原字节 SHA-256 分别写入 adapter_sha256、snapshot_sha256。由独立人员在 $policy 下冻结 integration-scope.json。
5. 运行 `python -B $cli integration $run cases @options`。在 integration-oracles.template.json 中为每个稳定编号填写 input、criterion 和未固定的 expected。将核准结果写到 $policy 下的 integration-oracles.json。固定项必须与冻结范围一致。module 和 route 实测至少含 id、version、mode 和正整数 calls。其他动作提交真实键值读回、错误码、状态变化等可复算数据，不接受单个成功标志。具体输入明确连接别名、受控样本和操作顺序，不含凭据。
6. 每个依赖均验证 reject、timeout、disconnect-after-accept、repeat、restart。注入的 expected 为 {fault, accepted, unknown, commits}，恢复为 {resolved, commits, pending}。受理后断连必须记录不确定状态，已拒绝的请求不得落库。恢复须已确认、无未决项，独立累计提交数不得减少或超过一次。实际执行在隔离范围内使用不同关联键，禁止用重试掩盖未知状态。

## 从计划到收件

按[运行证据规范](runtime-evidence.md)准备 G10 plan。候选版本严格等于末批版本。G06 矩阵去掉 gate 全量搬入 cases，保留原始编号和预期，包含全部字段用例。运行下列命令。

```powershell
python -B $cli workflow $run run --step @options  # G10 plan
python -B $cli integration $run prepare @options
```

prepare 生成执行计划 evidence/integration-plan.json、integration-model.template.json 和 19 个脚本。在独立场次完成中验和原生运行见证，封存 G10 interim。先测试单组件读回，核实隔离条件再进入终验。中验不得复用终验运行号。按 G09 最后一批的 run_batch.py 从空目录 unpack 并 build。$candidate 指向该工程，$runId 为预约的 G10 终验运行号。

```powershell
python -B $cli workflow $run run --step @options  # G10 interim
python -B "$run/scripts/integration/run_all.py" --project $candidate --run-id $runId --output "$run/evidence/integration-runs" --authorize-isolated
```

显式启动前审查适配器、工程、运行器和资源权限，确认处于授权隔离环境。开关只确认操作意图，操作系统、网络和数据库权限由执行环境控制。运行器复核冻结配置、候选源码、工程制品和 G06/G07 资产。每个动作使用同一场次，记录起止时间、版本、配置指纹和原始结果。适配器从候选工程目录启动，通过 UTF-8 标准输入读取 {action, run_id, version, environment, probes, snapshot}，probes 不传 expected、criterion。只向标准输出写以编号为键的实际观测 JSON。服务启动、临时资源管理和停止由适配器负责。错误诊断写到标准错误，禁止输出令牌和原始敏感数据。

run_regression 直接调用 G09 末批运行器，在同一环境重跑 G06 冻结套件、G07 属性计划和全部累计用例。复算断言、清理、种子样本、用例全集与原生输出。不可由集成适配器替代测试判定。空类别产生空结果，保留时间记录。出现错误停止后续验证，仍尝试 rollback、restore_snapshot、cleanup。清理失败立即按预案处置，记录缺陷并更换独立场次，禁止覆盖失败证据。单步重放使用下表同名脚本和相同参数，写入不同的复验目录。

| 用途 | scripts/integration/ 下的入口 |
|---|---|
| 完整运行 | run_all.py |
| 环境与隔离数据 | prepare_environment.py、verify_environment.py、prepare_snapshot.py |
| 依赖与实物 | verify_dependencies.py、verify_database.py、verify_cache.py、verify_messages.py、verify_storage.py、verify_external_services.py |
| 兼容、迁移与累计测试 | verify_compatibility.py、verify_migration.py、run_regression.py |
| 对账与故障恢复 | reconcile_data.py、inject_faults.py、verify_recovery.py |
| 恢复基线 | rollback.py、restore_snapshot.py、cleanup.py |

按模板形成 evidence/integration-model.json。checks 每行写明 verification、关联 G06 用例 case 和末批源文件 anchor，使用相对路径与 #L行号。源码必须与用例任务相交，操作和模块须匹配。补齐十八项方法记录、limitations 与 defects。缺陷以编号记录 probe、failure、cause、fix、retest 和 status。只接受已 closed 且复测值与本次实测一致的缺陷。按主门填写 final.json 和外部 witness-G10-final.json，原始行的 instances 仅包括该操作应有的依赖，逐一提供独立回执。保留[字段事件链](field-rules.md)。

```powershell
python -B $cli integration $run check @options
```

check 给出待核对 receipt 和 25 项复算值，不代表批准。与运行见证一致的独立观测者比对原始采集记录、动作顺序、脱敏状态、环境读回和文件摘要，独立提交 $policy/integration-witness.json。不可用执行方自填内容代签。检查器只读复算，不能证明项目适配器实际连接的对象或外部操作语义。

```powershell
python -B $cli workflow $run run --step @options  # G10 final
python -B $cli integration $run render @options
python -B $cli preview $run G10 @options
```

完成 dependency-results、snapshot-manifest、data-reconciliation、fault-timeline、integration-report 五个角色的独立复核，补齐 collect 和受控 accept-G10.json（仅企业模式），封存 G10 collect。渲染结果逐字节复算，少图、错行、文件被替换、漏用例或修改清单均不得通过。仅执行至 G10 时，交付 `evidence/integration-kit.zip`，内含 G09 完整工程材料、G06/G07 套件和 G10 原始记录、报告、脚本与说明。按包内 README.md 在新目录解包、构建、复测与清理。交接包保留所有批准后的脱敏快照，分发前复核权限。未通过 G10 的报告和验收值不计入已通过结果。

## 报告与配套文件

主报告按三十章组织，包含真实依赖集成架构图、模块、接口与基础设施依赖关系图、验证环境及实际部署拓扑图、数据库实体关系及数据模型图、跨系统数据流与状态变化图、外部服务调用与消息交互时序图、历史数据迁移、对账与回退流程图、故障注入、异常处理与恢复流程图。核对每个模块、操作、依赖、表、列和接口字段的验收依据、执行位置与实测。

`evidence/integration/` 内共 35 份交付文件。

| 类别 | 由检查器统一派生的文件 |
|---|---|
| 主报告与基线 | integration-report.md、integration-scope.json、integration-baseline.json |
| 依赖与环境 | dependency-inventory.json、dependency-version-map.json、dependency-mode-matrix.json、environment-manifest.json、configuration-verification.json、isolation-verification.json |
| 存储与读写 | storage-inventory.json、database-schema.json、database-compatibility.json、field-mapping.json、transaction-verification.json |
| 中间件及外部服务 | cache-verification.json、message-verification.json、object-storage-verification.json、external-service-verification.json |
| 历史与迁移 | snapshot-manifest.json、historical-data-coverage.json、migration-plan.json、migration-results.json、data-reconciliation.json、data-differences.json |
| 故障与恢复 | fault-injection-plan.json、fault-timeline.json、recovery-verification.json、rollback-verification.json |
| 回归与追溯 | test-execution.json、regression-report.md、defect-register.json、integration-trace.json |
| 覆盖与结论 | integration-coverage.json、integration-coverage.md、integration-acceptance.json |

integration-trace.json 引用 G03 至 G09 的封存摘要和各批见证。沿 upstream.cases 从每条 G06 用例查看来源、设计任务、契约字段与行为、G08 试点、G09 各批执行及工程文件，再按 probes 查 G10 观测。upstream.reverse 提供反向用例索引，reverse 按依赖、操作、模块、表、列提供验证项，column_fields 按存储列反查接口字段和回归用例。

## 二十五项强制验收

前 22 项从冻结全集重算，必须逐项匹配，非空分母要求 100%。无适用对象记 null，报告注明不适用。后三项上限为零。失败、未执行或证据被修改时由主门给出阻断或失效原因，不能用手填的百分比替代。

1. 真实依赖清单覆盖率
2. 必需真实依赖验证覆盖率
3. 依赖版本一致率
4. 环境配置验证覆盖率
5. 模块依赖验证覆盖率
6. 接口依赖验证覆盖率
7. 数据库表结构验证覆盖率
8. 数据库字段验证覆盖率
9. 数据约束验证覆盖率
10. 新旧数据读写兼容覆盖率
11. 事务一致性验证覆盖率
12. 缓存验证覆盖率
13. 消息系统验证覆盖率
14. 文件与对象存储验证覆盖率
15. 外部服务验证覆盖率
16. 历史数据样本覆盖率
17. 数据迁移验证覆盖率
18. 数据对账覆盖率
19. 故障场景验证覆盖率
20. 回退与恢复验证覆盖率
21. 必测用例执行及通过率
22. 前六阶段双向追溯覆盖率
23. 未解决数据差异
24. 非预期写入及残留资源
25. 未解决阻断缺陷

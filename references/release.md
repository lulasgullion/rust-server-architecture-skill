# 第十一阶段 · 上线准备与隔离演练

收件前执行[接收方独立复验](automation.md)。在空目录重新构建、重跑演练并复核前后两组累计回归。个人模式由 Codex 在已授权隔离环境调用 `workflow $run run --step --authorize-isolated` 自动核对准备包摘要并复验。企业模式另由接收人独立核准包摘要、执行 receive 并签署。

G14 使用 full 任务，位于[专项质量验收](quality.md)之后。沿用[原生检查及独立见证](runtime-evidence.md)、[阶段卡](backend-refactor.md#g14)和[收件规则](acceptance.md)。仅在授权、可隔离且可以恢复的环境运行实际制品。禁止把演练运行号、脚本或就绪报告视为生产授权。G14 收件是完整重构的终点。

## 从冻结到交接

1. 在 G04 冻结工程命令和三项上限。limits.G14 的 recovery_seconds 和 rpo_seconds 用 s，lost_units 用 count，比较方向均为 <=。真实可容忍的丢失量和恢复点分别核定。G06 矩阵的 G14 全量原样执行。终验沿用项目原生命令与工程剖面，Rust 模板须包含 cargo xtask verify。保留每个目标的原始状态、退出码及隔离复跑历史。
2. 核实 G09 最终组合与 G13 已签收版本、环境。G09 仅模拟、G11 静态参照、G12 等效回放、存在待定操作或缺失 G13 收件均阻断。命令示例使用 PowerShell，$cli 指向 scripts/refactor.py，$run 为记录目录，$policy 是独立受控目录。每次使用同一委托参数。

```powershell
$options = @('--task','full','--policy',$policy)
python -B $cli assist G14
python -B $cli release $run scope @options
```

3. 按 release-scope.template.json 准备外部 release-scope.json。依据部署清单与运行平台核对每个实例、资源预算、开关、可达入口、迁移、租约和所有在途工作。将执行器与独立采集器分别置于 evidence/release-driver.py 和 evidence/release-reader.py，在策略中固定两者原始 SHA-256。由独立方核验执行身份、样本脱敏、隔离、恢复权限和时钟。不得提交凭据。无独立读回条件或不能执行原生程序时保留阻断。
4. 封存 G14 plan，再 prepare。审核输出的 26 段方法、输入和脚本。中验使用规定的反例、真实样本及已核准的切换故障预演记录，保存差异和现场。正式演练必须在中验后另开一轮。$candidate 是从最后一批签收源码构建且与记录、输出目录隔离的实际工程副本。运行脚本前确认授权范围与终止手段。

```powershell
python -B $cli workflow $run run --step @options  # G14 plan
python -B $cli release $run prepare @options
python -B $cli workflow $run run --step @options  # G14 interim
python -B "$run/scripts/release/run_all.py" --project $candidate --output "$run/evidence/release-runs" --run-id $runId --authorize-isolated
```

5. 汇总入口串行执行 34 项动作。每个单项入口参数相同，须按序执行，先校验前序结果。整轮使用新运行号和新目录，异常立即停止，汇总入口在 finally 尝试清理。中止后先按现场恢复手册确认唯一写入方再处理残留，记录失败，发起新修订。不能覆盖、跳过或删改历史失败记录。终验对原始事件重新计算，脚本零退出本身不足以证明通过。
6. 填写 evidence/release-model.json，使用 prepare 给出的模板。每段方法必须对应固定动作、实际执行的启用操作步骤、该任务拥有的非空源码行 path#L行号、具体且互异的发现和 action.results 的规范 JSON 摘要。limitations 写明适用范围与局限。摘要算法是 SHA-256，JSON 按键排序，保留非 ASCII 字符，使用 Python 默认分隔符，禁止 NaN。
7. 完成 G14/final.json 和独立 witness-G14-final.json。measurements 从 calculate_recovery_metrics 的结果逐值取得。独立方以原始受控采集核对运行号、计划、观察人、候选版本和文件摘要，形成 release-witness.json。check 供复核摘要和覆盖，不代签。final 同时核对外部见证、原生执行、字段证据、既往失败补跑和实际入口差集。render 依赖终验封存。

```powershell
python -B $cli release $run check @options
python -B $cli workflow $run run --step @options  # G14 final
python -B $cli release $run render @options
python -B $cli preview $run G14 @options
python -B $cli workflow $run run --step --authorize-isolated @options  # G14 collect
python -B $cli report $run @options
```

8. render 输出 evidence/release/ 下的 55 份文件及 evidence/release-kit.zip。按外部 accept-G14.json（仅企业模式） 独立核对 release-manifest、readiness、rollback-runbook、rehearsal-results、final-checks、release-report 六个角色的来源与内容。封存 collect 时逐字节复建报告、附件和准备包，检查清单路径和实物。缺少独立证据、未收件或有阻断项均不得判为就绪。

## 最终交付的上线准备材料

交付《项目发布候选制品终验、系统切换与回退演练报告》、上线准备包及独立保管的验收摘要。从包内 README.md 进入报告第 38 章。机器可读清单位于 `evidence/release/release-readiness.json` 的 `materials`，所有路径相对于解压根目录。以下九组索引复用既有文件。

| 准备事项 | 发布方可以核对的材料 |
|---|---|
| 候选版本与构建 | 源码和制品清单、候选版本、两次复建的一致性 |
| 部署环境与配置 | 部署方案、拓扑、配置清单和环境差异 |
| 依赖与数据迁移 | 依赖就绪检查、数据切换步骤、恢复与逐记录对账 |
| 健康、权限与监控 | 探活结果、权限、告警和资源预算 |
| 流量与在途交接 | 切换顺序、消息与任务归属、在途操作和写入责任 |
| 停止条件与回退 | 停止阈值、回退手册、替代恢复方案、恢复时间和数据损失 |
| 回归与验收 | 测试矩阵、切换前与回退后两轮结果、覆盖率和追溯表 |
| 风险与阻断 | 风险清单、例外、尚未消除的阻断及其影响 |
| 实物与复验脚本 | 源码、制品、依赖、配置、实例、开关、构建入口和隔离复验入口 |

`release render` 只生成待验收材料。完成 G14 收件后用 `report` 核对 `release_kit.path`、`release_kit.sha256` 和 `ready_for_release`。需要复验时，在干净目录按包内 README.md 核对并重建。发布方仍须确认生产环境差异、密钥引用、审批及变更窗口、值守与告警接收人、回退权限。重构在此结束，不接管生产流量。

## 适配器与证据格式

- 输入为 UTF-8 JSON，执行程序从标准输入读取，标准输出只有一个含 result 的 JSON 对象。工作目录是全新输出下的 work，项目与输入制品仅供读取。请求含 action、run_id、version、project、legacy、base、environment、snapshot、targets、settings、faults、alternatives、inflight、steps。执行器实际完成部署、探测、切换、故障和恢复。输出应来自真实系统，严禁按预期直接回填。具体字段和校验见 [invoke、validate 和 derive](../scripts/release_runner.py)。
- READS 中的独立读者返回 reader、run_id 和 data，其他动作直接返回结果。读者身份与采集人、观察人、回退负责人及计划负责人分离。独立见证方须另外确认物理来源和权限边界，代码摘要与语法树不同只能排除相同程序。检查器离线复算，不执行项目程序。运行授权标志本身不能提供系统隔离。
- instances 为实例到部署目标的映射。budget 使用 G13 六项资源名及单位，不能宽于批准上限。逐实例核对存活、就绪、身份允许与拒绝、日志标识 digest([run_id, 实例])、度量增量、告警触发与解除时刻。配置、功能开关、实例快照、依赖和环境须完全一致。源码、原生构建入口、配置、依赖和最终制品均来自 G09 最终批次。两次重建以不同运行号在不同空目录进行。
- 切换依次为 baseline、split、fence、takeover，分别表示旧端独占、部分流量、双方停写、候选接管。回退按 stop、drain、restore、resume 停写、排空、恢复、重启旧入口。每步冻结执行人、命令、前提、秒数上限、唯一写入方、候选百分比、非空期望和失败处置。步骤事件键为 digest([run_id, 阶段英文名, 步骤 id])。以带时区的起止时刻核验顺序和时限。每个入口实测两端计数复算占比，拒绝无流量或重复计数导致的错档。
- inflight 逐笔列出操作、最终执行方和预期副作用，至少覆盖每个启用操作。关联键为 digest([run_id, 受理编号])。独立读回受理时刻、提交时间、重试、生效次数及副作用。执行方须唯一且只生效一次。messages 与 tasks 分别登记流和任务的 before、after 游标，核验移交时无双主，回切旧端游标不倒退。无消息、后台任务、替代恢复或历史缺陷的集合必须在 exclusions 中逐项写明 basis 和独立 reviewer。空集不计作通过。
- migrations 按表说明 action 和 reversible。不可逆项必须在 alternatives 按相同 ID 列出 action 和 expected 并实测。migrated、restored 使用 G10 的表、主键、归属、样本和列约定。原始记录不能遗漏，迁移和恢复后按每个字段对照。permitted_losses 事前固定被允许损失的具体事件，默认空，实测丢失必须是该集合的子集。故障前 reconcile_inflight 的读者额外返回 checkpoint 和 checkpoint_sha256，分别是快照时间和原始恢复点文件的 SHA-256，verify_restoration.data 从实际恢复介质读回同一时间和摘要。旧端只允许在 fence 开始前提交，候选从 takeover 开始才能提交。恢复点不得早于演练快照或晚于触发。恢复点前已提交的事件不得丢失。RTO 由触发至独立健康复验计算，RPO 由恢复点至触发计算，提交键差集复算损失量。
- faults 逐项填写 action 和 expected。必须包含 partial 半程切换、control_lost 控制面失联、redelivery 重复投递、legacy_rejoin 旧端重连、ack_lost 已受理无回执。每项核对时刻、唯一标识、观察值、执行方、提交次数与悬挂集合，再执行回退。任何未关闭风险均阻断。
- before 与 after 两轮分别使用原运行号加 -before、-after。每轮重跑 G13 的 29 项动作及其嵌套的 63 份 G12、G11、G10 原始记录，包括 G06 测试和属性、G09 各批次累计集合。先在恢复入口核验旧端实际响应及状态，再对隔离副本重跑全量双端矩阵。逐项关联 G13 缺陷与本次两轮步骤，保留调用方版本、操作链、字段、场景、原始轨迹和读回。release-trace.json 双向索引连接 G03–G13，第四阶段同时包括 G06 与 G07。详细证据与上游包一起交接。

## 十三个必需辅助 Skill 与方法

1. `release-engineering` 对应 manifest / verify_artifact、enabled / verify_consumers
2. `reproducible-build-verification` 对应 clean / build_candidate、reproduce / build_candidate
3. `deployment-validation` 对应 deploy / deploy_candidate、health / verify_health
4. `release-readiness-review` 对应 blockers / evaluate_readiness、limits / calculate_recovery_metrics
5. `cutover-rehearsal` 对应 traffic / verify_traffic、transfer / rehearse_cutover
6. `rollback-rehearsal` 对应 rollback / rehearse_rollback、fallback / verify_restoration
7. `observability-validation` 对应 signals / verify_observability、resources / verify_resources
8. `inflight-operation-reconciliation` 对应 ledger / reconcile_inflight、once / reconcile_data
9. `fault-injection-testing` 对应 inject / inject_cutover_faults、recover / verify_restoration
10. `database-compatibility-testing` 对应 schema / verify_database_cutover、transaction / revalidate_quality
11. `data-migration-validation` 对应 snapshot / prepare_snapshot、balance / reconcile_data
12. `property-based-testing` 对应 property / run_final_regression、seeds / run_post_rollback_regression
13. `regression-impact-analysis` 对应 impact / verify_modules、history / run_post_rollback_regression

## 三十八章

1. 项目最终验收概述
2. 前十阶段输入及验收基线
3. 发布范围及验收标准
4. 发布候选版本清单
5. 工程源码及制品完整性
6. 辅助Skill使用及方法应用记录
7. 干净环境构建及复现验证
8. 部署环境及基础设施
9. 配置及环境差异分析
10. 依赖及中间件就绪验证
11. 服务部署及启动验证
12. 健康检查及运行状态
13. 身份、权限及安全配置
14. 日志、监控及告警验证
15. 模块级最终验收
16. 接口级最终验收
17. 字段级最终验收
18. 真实调用方最终验收
19. 累计回归及历史缺陷复测
20. 性能、安全性及稳定性复核
21. 新旧系统共存及兼容验证
22. 系统切换总体方案
23. 流量及入口切换验证
24. 数据库迁移及读写接管
25. 消息及后台任务接管
26. 在途操作处理及最终归属
27. 切换异常及故障注入验证
28. 回退触发条件与决策机制
29. 回退操作手册
30. 不可逆变更及替代恢复方案
31. 实际回退演练结果
32. 数据恢复及逐记录对账
33. RTO、RPO及数据损失复算
34. 回退后系统功能及运行复验
35. 前十阶段双向追溯
36. 最终验收覆盖率
37. 风险、例外及发布阻断事项
38. 上线准备清单与验收结论

## 八类图

1. 最终发布部署架构图
2. 候选制品构建与发布流程图
3. 新旧系统共存及依赖拓扑图
4. 流量切换及系统接管流程图
5. 在途操作与任务交接时序图
6. 数据迁移与恢复数据流图
7. 故障回退与恢复时间线图
8. 前十阶段至发布终验双向追溯图

## 五十五份标准化文件

1. `release-readiness-report.md`
2. `release-scope.json`
3. `release-plan.json`
4. `release-baseline.json`
5. `release-manifest.json`
6. `source-manifest.json`
7. `artifact-manifest.json`
8. `dependency-manifest.json`
9. `configuration-manifest.json`
10. `build-reproducibility.json`
11. `deployment-plan.json`
12. `deployment-topology.json`
13. `deployment-results.json`
14. `environment-comparison.json`
15. `configuration-diff.json`
16. `dependency-readiness.json`
17. `health-check-results.json`
18. `security-readiness.json`
19. `observability-results.json`
20. `resource-readiness.json`
21. `module-final-acceptance.json`
22. `api-final-acceptance.json`
23. `field-final-acceptance.json`
24. `consumer-final-acceptance.json`
25. `final-test-matrix.json`
26. `final-regression-results.json`
27. `historical-defect-retest.json`
28. `quality-revalidation.json`
29. `enabled-vs-verified.json`
30. `version-coexistence.json`
31. `cutover-plan.json`
32. `cutover-steps.json`
33. `cutover-events.jsonl`
34. `traffic-switch-results.json`
35. `database-cutover.json`
36. `message-handover.json`
37. `task-handover.json`
38. `inflight-operations.json`
39. `execution-ownership.json`
40. `cutover-fault-results.json`
41. `rollback-runbook.md`
42. `rollback-plan.json`
43. `rollback-triggers.json`
44. `rollback-events.jsonl`
45. `rollback-results.json`
46. `data-restoration.json`
47. `record-reconciliation.json`
48. `recovery-metrics.json`
49. `post-rollback-regression.json`
50. `alternative-recovery.json`
51. `release-trace.json`
52. `release-coverage.json`
53. `release-risks.json`
54. `release-blockers.json`
55. `release-readiness.json`

## 三十五个可执行脚本

1. `prepare_environment.py`
2. `verify_environment.py`
3. `verify_source.py`
4. `build_candidate.py`
5. `verify_artifact.py`
6. `verify_dependencies.py`
7. `verify_configuration.py`
8. `deploy_candidate.py`
9. `verify_health.py`
10. `verify_security.py`
11. `verify_observability.py`
12. `verify_resources.py`
13. `verify_modules.py`
14. `verify_apis.py`
15. `verify_fields.py`
16. `verify_consumers.py`
17. `run_final_regression.py`
18. `revalidate_quality.py`
19. `verify_coexistence.py`
20. `prepare_snapshot.py`
21. `rehearse_cutover.py`
22. `verify_traffic.py`
23. `verify_database_cutover.py`
24. `verify_message_handover.py`
25. `verify_task_handover.py`
26. `reconcile_inflight.py`
27. `inject_cutover_faults.py`
28. `rehearse_rollback.py`
29. `verify_restoration.py`
30. `reconcile_data.py`
31. `calculate_recovery_metrics.py`
32. `run_post_rollback_regression.py`
33. `evaluate_readiness.py`
34. `cleanup.py`
35. `run_all.py`

## 四十五项强制检查

1. 发布候选清单完整率
2. 工程源码一致性
3. 构建制品一致性
4. 干净环境构建复现率
5. 配置及功能开关一致性
6. 依赖版本一致性
7. 部署环境验证覆盖率
8. 实例部署及启动成功率
9. 健康检查通过率
10. 身份及权限验证覆盖率
11. 日志、监控及告警验证覆盖率
12. 资源预算达标率
13. 辅助Skill实际应用覆盖率
14. 模块最终验收覆盖率
15. 接口最终验收覆盖率
16. 字段最终验收覆盖率
17. 行为场景最终验收覆盖率
18. 真实调用方最终验收覆盖率
19. 关键操作链最终验收覆盖率
20. 工程原生测试通过率
21. 累计回归执行及通过率
22. 历史缺陷复测覆盖率
23. 专项质量复验达标率
24. 正式启用操作验收覆盖率
25. 实际可达入口验收覆盖率
26. 新旧版本共存验证覆盖率
27. 流量切换步骤验证覆盖率
28. 数据库迁移及接管覆盖率
29. 消息及消费游标交接覆盖率
30. 定时任务及后台任务接管覆盖率
31. 在途操作最终状态确认率
32. 切换故障场景验证覆盖率
33. 回退操作执行及验证覆盖率
34. 不可逆变更替代恢复验证覆盖率
35. 恢复后数据逐记录对账覆盖率
36. 回退后累计回归通过率
37. 前十阶段双向追溯覆盖率
38. 恢复时间RTO
39. 恢复点RPO及数据损失数量
40. 无归属在途操作数量
41. 非预期重复执行数量
42. 未解释数据差异及副作用数量
43. 未执行、失效及缺失必测项数量
44. 未解决发布阻断问题数量
45. 未恢复资源及演练残留数量

第 1–37 项按独立冻结的适用分母逐项回收，缺失、重复、超范围、旧轮次、失败和无效结果不能通过。第 38、39 项按 G04 三项上限验收。第 40–45 项必须为零。前置证据不足时报告 UNKNOWN，保留原始失败及恢复条件。

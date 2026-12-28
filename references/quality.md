# 第十阶段 · 项目性能、安全性、稳定性与专项质量验收

按[自动执行与验收](automation.md)配置 traffic 的作业子集、来源与权重，按 schedule 执行各档负载。检查器逐样本复算，并校验耐久期资源增长、恢复期稳定性与最终残留。

G13 在 [G12 实际调用方验收](consumer.md)收件后，复用 G09 候选、G10 实例和快照，按 G11 同一输入做双端负载对照。仅到本阶段使用 quality 任务，完整流程保持 full。遵循[运行证据](runtime-evidence.md)、[独立收件](acceptance.md)和[操作手册](refactor-cli.md)。执行器会运行真实代码，限于获得授权、可停止和恢复的隔离环境。先核实脱敏、预算、停止权限和外发隔离，禁止对生产流量做实验。缺少授权旧制品、实际调用程序或必要数据时记录缺口，保留阻断。

完整重构须继续[第十一阶段终验与演练](release.md)，两轮重新采集本阶段和上游原始证据。

## 运行次序

示例为 PowerShell。$cli 指向 scripts/refactor.py，$run 是记录根目录，$policy 是由独立复核方管理的目录。检查器离线核实内容，运行工具由项目方实际执行。每个阶段须按原任务参数操作。

```powershell
$options = @('--policy', $policy, '--task', 'quality')
python -B $cli assist G13
python -B $cli quality $run scope @options
```

1. 在 G04 的 limits.G13 中冻结 duration_seconds 和 samples 下限，quality_metric 及适用的额外硬指标。质量主指标按单位唯一映射，ms 对应 p99_ms，req/s 对应 throughput，% 对应 error_pct，bytes 对应 memory_bytes，count 对应 connections。延迟、错误、资源设上限，吞吐设下限。其余可用指标为 p50_ms、p95_ms、max_ms、timeout_pct、cpu_pct、handles、queue、tasks。修改目标需新建修订并重验。G13 计划原样引用。G06 指定给 G13 的用例必须保留，并在中验和终验提供本次原生运行证据。
2. 核对 quality-scope.template.json。填写授权、隔离、恢复、异常停止、目标来源、实际部署及数据规模，在外部策略目录保存 quality-scope.json。driver、reader 分别为 evidence/quality-driver.py 和 evidence/quality-reader.py 的 SHA-256。独立读者只能按关联键从权威数据源读回，核实两份脚本不是同一实现。评审者应检查适配器的真实进程身份、时钟、监控源、原始请求和采集完整性。
3. 按启用操作核准 per_api、ceilings、retained、max_p99_delta_ms，分别限制逐接口和全局 P99、错误率、超时率、资源峰值、恢复后的净增量及逐窗口相对旧端的 P99 增量。百分比使用 0 到 100。interval 为资源采样间隔，单位秒。timeout 为单次适配器时限，须大于全程计划时长。没有统一的性能阈值，不得按测试结果倒推。
4. bands 依次为 cold、warmup、一个或多个 load、peak、endurance、recovery。各档 seconds 是 interval 的正整数倍，repeats 为每档加权序列的重复数，parallel 为实际重叠峰值，min_rps 为成功吞吐下限。耐久档至少覆盖两个采样间隔。每轮依次调度权重至少为 1、2 直到最大权重的操作，同一权重轮按操作名排序，每个操作轮流使用已选的成功用例。双端必须具备 paired 对照。保持同一流量、同一快照与相同的总体环境。升压前核对错误、资源和实际结果，达到停止条件立即停压，保留失败、未执行尾项和清理回执。负载分布按并发组和采样间隔中较小的分段数核对，低频场景仍须按计划投递。
5. scenarios 使用稳定编号，每个启用操作至少覆盖 security、concurrency、idempotency、transaction 和 fault 各一次，按实际风险增加场景。为各项填写输入 input、逐次结果 results、提交次数 commits、完整独立快照 snapshot、副作用 effects、时限 deadline_ms、故障 fault 和判据依据 basis。非故障项的 fault 可为空。security 输入包含 identity 和其他归属的 owner，预期为单次 denied，禁止写入。idempotency 复用同一 key 顺序操作，concurrency 用同一对象并发操作。无提交必须保持初始快照。事务、故障及恢复按实际资源设置。按 G10 的表、记录键、owner、sample 和 values 给出完整状态。不得遗漏未授权成功、重复不可逆操作、无解释损失或外发。

```powershell
python -B $cli workflow $run run --step @options  # G13 plan
python -B $cli quality $run prepare @options
python -B $cli workflow $run run --step @options  # G13 interim
python -B "$run/scripts/quality/run_all.py" --project $candidate --run-id $runId --output "$run/evidence/quality-runs" --authorize-isolated
```

6. 中验在完成首批正反例后封存，missing_windows 必须为零。候选从末批重新构建，使用新的短路径、空闲资源和唯一运行号。程序在不存在的输出目录逐项记录，任何失败保留原件并尝试清理，核对恢复结果后决定是否复跑。不可修改旧目录重用通过记录。
7. 使用 quality-model.template.json 创建 evidence/quality-model.json。每段方法指定 job 为实际运行步骤、anchor 为本操作的交付文件及行号（如 src/main.rs#L20）、observation 为指定动作 results 的规范 JSON 摘要、finding 为不重复的实测发现。limitations 写明压测设备、采样精度、时间范围及不能证明的结论。defects 按编号登记 job、evidence、cause、fix、status 和 retest。原始失败 evidence 位于 evidence/quality-failures/，JSON 含 job、run_id、input_sha256、environment 和 response。保留跨轮失败及未执行台账。绑定同一输入、环境、本轮 run_retest 的对应结果和修复依据。未关闭的缺陷阻断。
8. 由独立采集方填写 final.json、原生见证与实测 detail。使用 recalculate_metrics 的 measurements 和 detail 核对独立结果，按每窗最差值验收。全局分位数按原始样本最近秩另算。提前停止或样本不足为 PARTIAL。终验 unauthorized_success、duplicates、unexplained_losses 均须为零。外部 quality-witness.json 必须与独立采集核准的 receipt 一致。不得以检查器输出自行签收。

```powershell
python -B $cli quality $run check @options
python -B $cli workflow $run run --step @options  # G13 final
python -B $cli quality $run render @options
python -B $cli preview $run G13 @options
python -B $cli workflow $run run --step @options  # G13 collect
```

9. 终验后渲染，独立审核 quality-plan、load-results、fault-results、resource-series、ledger、retest 和 quality-report。确认原始来源及 accept-G13.json（仅企业模式），补齐 collect.json 后收件。检查器对标准文件和交接包重新生成并逐字节比较。未收件时总报告保留 UNKNOWN。技术检查通过不授权上线。仅到此阶段时交付 evidence/quality-kit.zip。复验时在干净副本重新构建、执行并读回。

## 执行及读回协议

- 程序在输出目录 work 下运行，标准输入输出交换单个 UTF-8 JSON 对象。规范摘要按 Python 的 json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False) 编码 UTF-8 再取 SHA-256。禁止重复键、非有限数字、真实密钥和未脱敏数据。
- 请求包含 action、run_id、project、version、versions、legacy、snapshot、environment、bands、interval、targets、stop、limits、ceilings 和 jobs。prepare_environment 返回 ready、isolated 布尔真和 version。verify_environment 返回实际环境。prepare_snapshot 返回从初始资源实读的快照。cleanup 返回 restored 和空数组 remaining、writes、outbound，清除本次 work 下所有临时资源。
- run_baseline 与 run_load_test 分别实测 legacy 和 candidate，执行全部档位。结果包含 run_id、side、origin（带时区）、version、environment、snapshot（摘要）、windows、complete 和 stop。正常结束为 true 与 completed。每个窗口按冻结顺序提供 name、samples 和 resources。压力、耐久等分析动作共用这轮连续观测，避免重新启动造成断窗。
- samples 每项为 id、operation、input_sha256、start_us、elapsed_us、status 和 response。id 为 [运行号, 端名, 从零开始的档序号, 档内从零开始的样本序号] 的规范摘要。操作名和输入必须与 schedule 的对应位置匹配，targets 仅供查看每个操作的首个输入。窗口内相对起点和持续时间用整数微秒，按发起顺序或调度位置还原。ok 必须与相应端的完整响应一致。error 和 timeout 的 response 为 null，均计入失败分母并保留延迟。采集真实分布，记录过程中若发生跨窗或超时保留失败原件，不能丢弃异常样本。
- resources 的 offset 以秒计，从零到档末按 interval 采样。逐点记录 cpu_pct、memory_bytes、connections、handles、queue、tasks。逐个说明指标的采集范围、单位、时钟和实例归属，禁止用固定值补点。连接和排队须明确测量对象。
- 五类实验动作的 jobs 包含 operation、kind、input、fault。按场景号返回 id（[运行号, 场景号] 的摘要）、input_sha256、results、intervals（每次相对于场景起点的开始与完成微秒数组）、overlap_us、injected、recovery_ms。并发重叠由最早结束与最晚开始复算。事务和实验的操作快照必须独立恢复。记录必要的原始时间和错误原因。
- verify_recovery、reconcile_data 由独立 reader 通过工作目录或受控台账按关联键查询。返回 reader、run_id、rows。前者覆盖故障，逐条含 id、restored、pending 和 residual。后者覆盖所有实验，含 id、before、snapshot、effects、commits 和 unexpected。未决和残留为空。不得重发写请求。读者、复核者与执行者的实际独立性由项目方核实。
- run_regression 调用 G12 总入口，以本轮运行号重新执行 G12 的 24 个动作、G11 的 21 个动作和 G10 的 18 个步骤。审查嵌套日志中的冻结用例、属性样本、批次历史、原始双端结果、操作链与独立读回。单独验收每个模块、接口、字段、操作链和场景。操作步骤计时包括本地校验，报告单列启用接口的双端压力计时。

## 十二个辅助 Skill 和二十四段方法

- [performance-testing](skills/performance-testing/SKILL.md) 使用 baseline、latency。
- [load-testing](skills/load-testing/SKILL.md) 使用 load、stress。
- [capacity-planning](skills/capacity-planning/SKILL.md) 使用 capacity、headroom。
- [concurrency-testing](skills/concurrency-testing/SKILL.md) 使用 contention、idempotent。
- [security-acceptance-testing](skills/security-acceptance-testing/SKILL.md) 使用 permission、isolation。
- [endurance-testing](skills/endurance-testing/SKILL.md) 使用 soak、cooldown。
- [resource-profiling](skills/resource-profiling/SKILL.md) 使用 budget、leak。
- [fault-injection-testing](skills/fault-injection-testing/SKILL.md) 使用 inject、recover。
- [database-compatibility-testing](skills/database-compatibility-testing/SKILL.md) 使用 schema、transaction。
- [data-migration-validation](skills/data-migration-validation/SKILL.md) 使用 snapshot、balance。
- [property-based-testing](skills/property-based-testing/SKILL.md) 使用 property、seeds。
- [regression-impact-analysis](skills/regression-impact-analysis/SKILL.md) 使用 impact、history。

## 五十份标准文件

位于 evidence/quality，含主报告及 49 份附件。原始执行回执、策略和交接包另计。

1. `quality-acceptance-report.md`
2. `quality-scope.json`
3. `quality-plan.json`
4. `quality-baseline.json`
5. `quality-targets.json`
6. `quality-environment.json`
7. `quality-deployment.json`
8. `quality-tools.json`
9. `quality-test-data.json`
10. `quality-traffic-model.json`
11. `performance-baseline.json`
12. `performance-comparison.json`
13. `module-performance.json`
14. `api-performance.json`
15. `field-boundary-results.json`
16. `load-test-results.json`
17. `stress-test-results.json`
18. `capacity-assessment.json`
19. `latency-distribution.json`
20. `throughput-analysis.json`
21. `security-acceptance.json`
22. `permission-matrix.json`
23. `data-isolation-results.json`
24. `concurrency-results.json`
25. `idempotency-results.json`
26. `transaction-consistency.json`
27. `data-reconciliation.json`
28. `record-reconciliation.json`
29. `field-consistency.json`
30. `operation-ledger.json`
31. `endurance-results.json`
32. `resource-series.json`
33. `cpu-analysis.json`
34. `memory-analysis.json`
35. `connection-pool-analysis.json`
36. `resource-leak-analysis.json`
37. `fault-injection-matrix.json`
38. `fault-injection-results.json`
39. `recovery-results.json`
40. `recovery-reconciliation.json`
41. `quality-raw-samples.jsonl`
42. `quality-windows.json`
43. `quality-metric-recalculation.json`
44. `quality-defects.json`
45. `root-cause-analysis.md`
46. `quality-retest.json`
47. `quality-regression.md`
48. `quality-trace.json`
49. `quality-coverage.json`
50. `quality-acceptance.json`

## 三十个可执行脚本

使用 Python 3.10 或更新版本。以下为 scripts/quality 下的单步执行顺序。每个单步入口均使用总入口的参数，失败后执行 cleanup.py，核实残留。优先运行带自动清理的 run_all.py。

1. `prepare_environment.py`
2. `verify_environment.py`
3. `verify_candidate.py`
4. `prepare_test_data.py`
5. `prepare_snapshot.py`
6. `verify_quality_targets.py`
7. `run_baseline.py`
8. `run_load_test.py`
9. `compare_performance.py`
10. `run_stress_test.py`
11. `assess_capacity.py`
12. `run_endurance_test.py`
13. `collect_resources.py`
14. `analyze_resource_leaks.py`
15. `run_security_acceptance.py`
16. `verify_permissions.py`
17. `run_concurrency.py`
18. `verify_idempotency.py`
19. `verify_transactions.py`
20. `inject_faults.py`
21. `verify_recovery.py`
22. `reconcile_data.py`
23. `recalculate_metrics.py`
24. `run_regression.py`
25. `run_module_performance.py`
26. `run_api_performance.py`
27. `run_field_boundaries.py`
28. `run_retest.py`
29. `cleanup.py`
30. `run_all.py`

## 八类图

1. 专项测试环境部署架构图
2. 测试流量及负载模型图
3. 新旧系统性能对比图
4. 性能与容量变化图
5. 资源使用与耐久性趋势图
6. 并发操作与事务一致性时序图
7. 故障注入及恢复流程图
8. 前九阶段至专项验收双向追溯图

## 四十项强制验收

前 33 项按冻结标识逐项复核，适用项均须完成，不适用单列。最后七项允许上限均为零。缺件、越界、来源不符或追溯断裂直接阻断。

1. 专项测试计划完整率
2. 质量目标定义覆盖率
3. 测试环境一致性
4. 候选制品一致性
5. 辅助Skill实际应用覆盖率
6. 模块专项测试覆盖率
7. 接口专项测试覆盖率
8. 字段专项测试覆盖率
9. 关键操作链专项覆盖率
10. 新旧系统性能对比覆盖率
11. 身份与权限场景覆盖率
12. 数据隔离验证覆盖率
13. 输入边界验证覆盖率
14. 并发场景覆盖率
15. 幂等场景覆盖率
16. 事务一致性验证覆盖率
17. 数据表及记录对账覆盖率
18. 数据字段一致性覆盖率
19. 负载档位执行覆盖率
20. 性能指标达标率
21. 吞吐量目标达标率
22. 响应时间目标达标率
23. 错误率及超时率达标率
24. 容量目标验证覆盖率
25. 耐久测试时长达标率
26. 资源采样完整率
27. 资源预算达标率
28. 故障注入场景覆盖率
29. 故障恢复验证覆盖率
30. 原始样本及窗口复算一致率
31. 缺陷根因及修复复测覆盖率
32. 累计回归执行及通过率
33. 前九阶段双向追溯覆盖率
34. 未授权成功数量
35. 非预期重复操作数量
36. 未解释数据丢失及差异数量
37. 未解决资源泄漏数量
38. 缺失窗口及未完成测试数量
39. 未解决阻断缺陷数量
40. 未恢复资源及非预期副作用数量

# 第八阶段 · 项目新旧系统差分测试与兼容性验证

G11 以 [G10 收件](integration.md)为前提。检验同样输入、上下文和初始数据下，新旧系统的可观测结果是否相容。验收通过后才能进入 G12。仅委托到本阶段时选 `--task compare`，在 G11 收件后结束。全程保留相同任务和独立策略目录。记录格式见[操作手册](refactor-cli.md)，旧任务按原提交复验。

## 十个辅助 Skill 的实际工作

执行 `python -B scripts/refactor.py assist G11`，HTTP 和非 HTTP 都要读取十份本地方法及其依赖。检查器逐段绑定正文、章节、来源与文件摘要。二十项分别填写作业键、用例、末批源码行和不同的发现。必须能在该用例的任务文件中定位非空行。只有 Skill 名称、统一套话或不相关作业都会被拒收。

| Skill | 方法与现场证据 |
|---|---|
| [differential-testing](skills/differential-testing/SKILL.md) | pair 核对独立双端版本、作业和输入，isolate 核对快照、隔离与恢复。 |
| [api-compatibility-testing](skills/api-compatibility-testing/SKILL.md) | endpoint 核对路由、请求、身份及停用接口，rejection 核对失败状态和错误优先级。 |
| [response-diff-analysis](skills/response-diff-analysis/SKILL.md) | structure 逐键比较结构、重复元素和空值，normalize 复核动态字段的边界及超限反例。 |
| [behavior-equivalence-testing](skills/behavior-equivalence-testing/SKILL.md) | transition 核对受理到终态的变化，effects 核查写入、外发、顺序与重复提交。 |
| [database-compatibility-testing](skills/database-compatibility-testing/SKILL.md) | schema 对照真实表和列，transaction 核对提交、回滚、并发及新旧读写。 |
| [data-migration-validation](skills/data-migration-validation/SKILL.md) | snapshot 确认历史样本与归属，balance 按表、记录键、列对账。 |
| [fault-injection-testing](skills/fault-injection-testing/SKILL.md) | inject 受控施加故障，recover 回读恢复与清理结果。 |
| [regression-impact-analysis](skills/regression-impact-analysis/SKILL.md) | impact 追踪受影响文件与消费方，history 重跑此前已接收批次的用例并集。 |
| [api-to-testcase-generator](skills/api-to-testcase-generator/SKILL.md) | contract 复核契约状态和字段用例，execute 在两端执行相同输入。 |
| [property-based-testing](skills/property-based-testing/SKILL.md) | property 选择属性与覆盖边界，regression 固定种子、试验序列及回归样本。 |

每一方法均须关联可核验观测。某类专项在封存范围为空时，复核环境探针和上游清单，在发现与限制中说明缺口。不得因没有样本推断系统等价。检查器复核结构、摘要、归属和观测一致性，方法运用是否充分及外部身份真实性由独立复核者判定。

## 执行顺序

以下 PowerShell 命令分步运行，遇非零退出先保留证据并排查。$cli 指向 scripts/refactor.py，$run 为本次记录目录，$policy 在其外由独立复核者管理。以下以仅到 G11 为例。

```powershell
$options = @('--task', 'compare', '--policy', $policy)
python -B $cli assist G11
python -B $cli comparison $run scope @options
```

1. 核对 G03 来源、G04 模块与最低等级、G05 路由及批准变更、G06/G07 冻结用例和判定、G08 试点、G09 全部批次及 G10 探针。G10 未收件不能生成范围。以 comparison-scope.template.json 填写独立 comparison-scope.json。范围、授权、隔离、恢复预案、限制、观察窗口和超时均在执行前冻结。
2. 逐操作填写 levels，公共探针使用 shared。等级从低到高为 static、replay、paired。各操作不得低于 G04 下限，未声明时要求 paired。G11 plan.mode 写所有操作和公共探针中的最低等级，报告逐项列出证据等级。静态只支持结构判定，回放仅支持已存样本，两者都不得声称实际运行了旧端。任何静态范围均阻断 G14。
3. 只把本次获准运行的旧端适配器和独立制品放入 evidence/comparison-legacy.py、comparison-legacy.bin。分别以文件 SHA-256 填 legacy_adapter、legacy_artifact。离线范围将独立静态或历史观测放入 evidence/comparison-history.json，填 history 摘要。混合等级两个来源都要提供，互不替代。未启用的值为 null。旧端版本必须区别于 G09 末批候选。
4. 在 evidence/comparison-context.py 实现候选端有效配置读取，填 context_reader 摘要。冻结环境、时区、时钟、身份、权限、开关、故障和 window_ms。确认凭据不入包，使用受控会话和脱敏副本。指定执行账户、隔离主机、数据范围、出站限制与恢复责任人。没有授权不得运行旧系统。

```powershell
python -B $cli workflow $run run --step @options  # G11 plan
python -B $cli comparison $run prepare @options
```

5. 逐项复核 evidence/comparison-plan.json 和 scripts/comparison 下的脚本。作业从冻结资产推导，禁止用执行成功的行倒推分母。以 comparison-model.template.json 建立 evidence/comparison-model.json。按[原生运行要求](runtime-evidence.md)完成代表用例、中验见证和中验记录。
6. $candidate 指向从 G09 末批独立解包并构建的候选工程，使用新目录、全新运行号 $runId。G11 的输出目录事先不能存在。程序实际执行适配器和工程命令，必须先审阅源码。检查器收件时仅离线复算。

```powershell
python -B $cli workflow $run run --step @options  # G11 interim
python -B "$run/scripts/comparison/run_all.py" --project $candidate --run-id $runId --output "$run/evidence/comparison-runs" --authorize-isolated
```

7. 完成 G11/final.json 和外部 witness-G11-final.json。原始行的 level 按操作填写。reference 与独立 source.value 保留旧端原值，实际值与候选观测相符。成功终态还须独立原始响应与副作用读回。保留原生补跑和失败记录。模型中逐项写入方法应用、限制、差异根因、处置和复测。
8. 运行 check，复核所有原始观测、计量分母及文件摘要。复核人从独立采集结果确认后，将 receipt 保存在策略目录的 comparison-witness.json。不得以检查器输出替代独立见证。任一失败须更换运行编号，保留失败尝试，不能改写旧记录。

```powershell
python -B $cli comparison $run check @options
python -B $cli workflow $run run --step @options  # G11 final
python -B $cli comparison $run render @options
python -B $cli preview $run G11 @options
```

9. 完成 comparison-plan、paired-results、diff-register、compatibility-verdict、comparison-report 五项角色及其独立 source、accept-G11.json（仅企业模式） 和 collect。运行 `python -B $cli workflow $run run --step @options`。仅到 G11 时交付 evidence/comparison-kit.zip，继承 G10 工程与测试资产。按包内 README.md 在空目录复跑，复跑结果需要新的见证。

## 适配器与证据协议

所有适配器均由 Python 隔离模式启动，通过标准输入和输出各传一个 UTF-8 JSON 对象。运行日志由执行器独占创建。每份记录包含 action、run_id、version、plan、started、ended、results。禁止重复键、非有限数、时间倒序、跨批混用和同名覆盖。

候选端读取器在候选工程目录运行。接收 read_context 动作、version、run_id，返回 version、run_id、context。必须从实际配置读出，运行前后各取一次，包含观察窗口，均与冻结值逐项比较。G10 适配器及用例通过 COMPARISON_CONTEXT 接收同一上下文，依照冻结窗口观察，记录终态。每轮 G10 重放 18 步，重验原生套件、试点、各批用例、属性样本、探针、故障恢复和清理。

旧端工作目录为输出目录下单独的 legacy。输入含 action、run_id、artifact 绝对路径、baseline、version、context、snapshot 和 jobs。仅 run_legacy 携带 paired 作业。其余动作按下表独立测量并返回。

| 动作 | 旧端必须返回的事实 |
|---|---|
| prepare_environment | isolated、ready 均为 true。 |
| verify_environment | 实测 context 全部字段。 |
| prepare_snapshot、restore_snapshot | 从数据源完整读回快照。 |
| verify_baseline | baseline、version、artifact 文件摘要。 |
| run_legacy | reader、run_id、baseline、version、context 和 rows。采集者独立于见证、负责人及收集者。 |
| cleanup | remaining、unexpected_writes、outbound 均为空数组，临时目录也必须为空。 |

rows 按作业完整覆盖。每行包含 level、input_sha256 和原始 value。历史文件使用同一外层格式，运行编号必须独立，并且仅含非 paired 作业。摘要按 Python `json.dumps(input, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()` 计算 SHA-256。case/ 后接 G06 编号，值为独立 observed。property/ 后接操作编号，值为包含 input、trial、observed 的完整序列。probe/ 后接 G10 编号，值为独立读回。对照过程拒绝缺行、重复行、输入替换、跨场次和不符合计划的等级。运行失败仍尝试恢复和清理，必须核查各自日志并处理残留。

## 差异判定与复测

- 比较器按 JSON Pointer 逐层遍历。对象键顺序不影响结果，数组默认有序，缺失、null、数字类型、布尔与重复次数分别保留。记录同主键、同归属、同列逐项比较，初始、业务执行后与恢复后三轮均需核对。
- rules 和 approvals 的外层键为完整作业编号，内层为明确的 /emission 或 /response 下的响应字段路径。例 `/emission/header/X-Time`。禁止根节点豁免、重叠路径及屏蔽身份、权限、归属、密钥、状态或副作用。规则必须在 G05 的字段 normalization 声明对应 `dynamic:numeric ` 等前缀并附用途。规则含 kind、reason。numeric 与 seconds 增加非负 limit，时间必须有时区。unordered 保持重复次数，identity 使用一对一 mapping。
- approvals 含 change、reviewer、reason、legacy、candidate。关联的 G05 决策必须命中同一操作、字段和任务。双方按 present 与实际 value 精确匹配，缺失只填 present=false。未命中或多用均不接受。resolutions 以实际差异编号关联 reason 与 retest，后者是本轮完整候选观测。
- defects 按缺陷编号填写 job、classification、prior_run、evidence、legacy、candidate、cause、fix、retest、status。classification 取 implementation、baseline 或 environment。evidence 指向 evidence/comparison-failures/ 下保留的旧失败对，含 run_id、job、input_sha256、legacy、candidate。必须能重现原偏差。复测 retest 同时保存本轮 legacy 和 candidate，状态为 closed。验收前解决全部未决项，保留原失败链。

## 四十份标准化文件

全部位于 evidence/comparison。主报告计入总数。计划、原始记录、模型和可执行包在目录外另行封存，不能用副本抵扣。收件时逐字节复算全部文件及交接包。

| 序号 | 文件 | 核对内容 |
|---|---|---|
| 1 | `comparison-report.md` | 32章主报告 |
| 2 | `comparison-scope.json` | 范围与授权 |
| 3 | `comparison-baseline.json` | 上游封存及输入 |
| 4 | `comparison-plan.json` | 完整作业 |
| 5 | `comparison-levels.json` | 逐操作最低和实际等级 |
| 6 | `version-manifest.json` | 版本及制品 |
| 7 | `environment-comparison.json` | 双端环境 |
| 8 | `configuration-comparison.json` | 配置与路由 |
| 9 | `snapshot-comparison.json` | 三时点快照 |
| 10 | `module-mapping.json` | 模块验收 |
| 11 | `api-mapping.json` | 接口映射 |
| 12 | `field-mapping.json` | 字段坐标 |
| 13 | `behavior-mapping.json` | 行为场景 |
| 14 | `comparison-rules.json` | 判据和变更 |
| 15 | `normalization-rules.json` | 动态值规则 |
| 16 | `test-case-manifest.json` | 用例清单 |
| 17 | `test-data-manifest.json` | 测试输入 |
| 18 | `legacy-results.json` | 旧端原值 |
| 19 | `candidate-results.json` | 候选原值 |
| 20 | `paired-results.json` | 配对摘要 |
| 21 | `request-differences.json` | 请求输入与判定 |
| 22 | `response-differences.json` | 响应结构 |
| 23 | `field-differences.json` | 字段结果 |
| 24 | `validation-differences.json` | 校验约束 |
| 25 | `error-differences.json` | 异常拒绝 |
| 26 | `permission-differences.json` | 权限行为 |
| 27 | `database-differences.json` | 表和记录列 |
| 28 | `middleware-differences.json` | 中间件 |
| 29 | `external-service-differences.json` | 外部服务 |
| 30 | `state-differences.json` | 状态转移 |
| 31 | `side-effect-differences.json` | 副作用 |
| 32 | `fault-differences.json` | 故障与恢复 |
| 33 | `diff-register.json` | 全部偏差 |
| 34 | `approved-differences.json` | 审批与复测 |
| 35 | `defect-register.json` | 缺陷历史 |
| 36 | `regression-report.md` | 累计回归 |
| 37 | `comparison-trace.json` | 双向追溯 |
| 38 | `comparison-coverage.json` | 各项明细与分母 |
| 39 | `comparison-coverage.md` | 覆盖摘要 |
| 40 | `compatibility-verdict.json` | 兼容性结论与限制 |

## 二十二个执行脚本

使用 Python 3.10 或更高版本。前 21 个入口按列出的顺序执行，每个均采用与总入口相同的参数。单步执行者在失败时负责运行最后两个恢复动作。建议直接使用总入口。必须在新目录运行，避免将脚本目录与工程目录混用。

| 顺序 | scripts/comparison 下的文件 | 职责 |
|---|---|---|
| 1 | `prepare_environment.py` | 准备隔离环境 |
| 2 | `verify_environment.py` | 核查实测配置 |
| 3 | `prepare_snapshot.py` | 恢复初始快照 |
| 4 | `verify_baseline.py` | 比对版本与制品 |
| 5 | `run_legacy.py` | 采集独立旧端 |
| 6 | `run_candidate.py` | 复跑候选与全部集成步骤 |
| 7 | `replay_history.py` | 核对静态或历史归档 |
| 8 | `run_paired_tests.py` | 逐项配对 |
| 9 | `normalize_results.py` | 逐路径判定 |
| 10 | `compare_api.py` | 接口对照 |
| 11 | `compare_fields.py` | 字段对照 |
| 12 | `compare_validation.py` | 约束对照 |
| 13 | `compare_database.py` | 数据库对账 |
| 14 | `compare_middleware.py` | 中间件比较 |
| 15 | `compare_external_services.py` | 外部服务验证 |
| 16 | `compare_states.py` | 行为终态 |
| 17 | `compare_side_effects.py` | 副作用对照 |
| 18 | `compare_faults.py` | 故障与恢复 |
| 19 | `run_regression.py` | 累计回归验收 |
| 20 | `restore_snapshot.py` | 恢复快照 |
| 21 | `cleanup.py` | 清理复核 |
| 22 | `run_all.py` | 全流程调度及失败恢复 |

## 八类图

1. 新旧系统架构对照图
2. 新旧模块、接口及字段映射图
3. 双端差分验证环境部署拓扑图
4. 双端测试执行与差分比较流程图
5. 新旧系统调用链与交互时序对照图
6. 新旧系统数据流与状态变化对照图
7. 差异分类、根因分析、修复与复测流程图
8. 前七阶段至差分验收的完整追溯图

## 三十项验收检查

前 26 项按冻结集合与已验集合精确匹配，不允许漏项或替代项。分母为零时显示不适用。第 27 至 30 项上限为零。配对偏差、候选重放不一致或原始记录不完整可提前阻断，未完成收件时验收值保持 UNKNOWN。通过差分检查不授予发布权。

1. 新旧模块映射覆盖率
2. 新旧接口映射覆盖率
3. 新旧字段映射覆盖率
4. 行为场景映射覆盖率
5. 最低验证等级满足率
6. 双端版本及制品核验覆盖率
7. 环境配置一致性验证覆盖率
8. 初始数据快照一致性验证覆盖率
9. 必测用例执行覆盖率
10. 双端输入配对覆盖率
11. 接口响应差分验证覆盖率
12. 请求字段差分验证覆盖率
13. 响应字段差分验证覆盖率
14. 字段约束与校验规则差分覆盖率
15. 错误码及异常行为差分覆盖率
16. 权限与访问控制差分覆盖率
17. 数据库表及记录差分覆盖率
18. 数据库字段差分覆盖率
19. 缓存、消息及文件差分覆盖率
20. 外部服务及SDK差分覆盖率
21. 状态转换差分覆盖率
22. 副作用差分覆盖率
23. 异步最终状态差分覆盖率
24. 并发、幂等及故障恢复差分覆盖率
25. 累计回归执行及通过率
26. 前七阶段双向追溯覆盖率
27. 未配对必测用例
28. 未批准差异
29. 未解决阻断差异
30. 未解决数据错误及非预期副作用

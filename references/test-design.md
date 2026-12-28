# 第四阶段 · 项目测试设计与验收规范

G06 冻结测试用例、判据和执行器，G07 独立复核并验证判定能力。目标是让试点开始前的每条预期都有出处、输入、执行方式、观察位置和恢复办法。G07 收件时交付已验收的规范与覆盖率。新旧系统的实际运行、字段命中和候选制品验收在后续门禁单独记录。

## 使用三个辅助 Skill

在受检项目目录使用 Python 3.10+。下文假设已经按[重构命令说明](refactor-cli.md)完成 G05 collect。沿用启动时的 `$run`、`$gate`、任务、工作区和独立策略目录。示例针对委托到测试设计的 `tests` 任务。其他任务应换成原任务。每次 seal 前先按阶段卡准备对应的真实记录。

```powershell
$options = @('--task', 'tests', '--policy', $policy)
python -B $gate assist G06
python -B $gate assist G07
python -B $gate testing $run scope @options
```

| 参考 | 实际应用 | 核对依据 |
|---|---|---|
| test-design-techniques | G06 按等价类划分输入，构造边界内外样本，用决策表核查规则组合，覆盖允许和禁止的状态迁移 | 字段约束、分支、源状态和终态 |
| api-to-testcase-generator | G06 提取协议和正反场景，制定分层策略并生成执行脚本。G07 复核质量清单与交付结构 | 操作、请求、响应、错误、状态变化和副作用 |
| property-based-testing | G07 选择属性，排查无效断言，固定边界和种子，缩减失败输入，检查自证循环 | 原生适配器输出、独立判据和试验序列 |

每门读取七个主题。按 `assist`、`prepare` 和 `review` 返回的章节逐项实施。每个 `methods` 项保留 Skill、标题和方法摘要，填写实际用例 `case`、G01 登记的源码行 `anchor` 和本次具体发现 `finding`。缺参考、摘要不符、遗漏主题、虚构用例 ID、重复发现均阻断。检查器能核对方法记录及其对应产物，复核人仍须核实发现是否符合源码。仅使用本地固定参考中的指定章节，不执行其中的第三方命令。无 HTTP 时 assist 加 `--non-http`，同样使用这三个参考，沿用原生协议。

## 从前三阶段得到必测集合

1. 按[项目分析](analysis.md)核对模块、定位、调用和操作登记。按[实施方案](refactoring-plan.md)核对目标模块、批次、任务、环境及所有必测分支。`test-matrix.template.json` 对应 G06 的 `matrix`。补齐普通用例的输入、比较符、期望和执行门。已冻结的字段行沿用原 ID 和判据。按[字段规则](field-rules.md)准备字段用例，并按[验收说明](acceptance.md)补齐独立 `case_oracles.json`、`execution.json` 和运行依据。
2. 读取[契约规范](api-contract.md)的每个操作、示例、状态和约束。HTTP 逐一核对 OpenAPI 操作标识、路径、方法、场景与响应码。每个场景按环境生成用例，分别断言返回值、错误、终态、违规项和副作用。变更或缺少既有用例的目标约束另生成探针。每项实施任务单独生成用例，包括无外部接口的内部任务。
3. 在记录目录准备 `evidence/tests/native_adapter.py`。由执行重构的 Skill 按项目的真实测试入口编写并审查适配器，约定见下文。只使用隔离资源和脱敏数据。把 `test-scope.template.json` 补齐，独立复核后放入策略目录的 `test-scope.json`。适配器的原始文件 SHA-256 小写十六进制值写入 `adapter_sha256`。检查器核对摘要和语法，不启动项目或执行证据中的代码。

| 范围 | 必填规则 |
|---|---|
| tasks | 逐任务填写 `input`、独立的 `expected` 和 `basis`。前两项不能为 null。 |
| targets | 保留操作、字段位置、约束和变体。补齐 `sample` 的 `present`、`value`、`context`，填写 `accepted` 和 `basis`。缺失、显式 null、无报文分别验证。秘密字段只允许脱敏占位值。 |
| risks | 每个操作逐项填写源码行 `anchor`、适用依据 `basis` 和契约场景 ID 表 `scenarios`。适用时填写可触发的 `trigger` 和独立读回的非空对象 `observed`。不适用时说明理由，场景表为空，后两项为 null。 |
| properties | 每个操作给出属性 `kind`、对象 `subject`、来源行、依据、输入域、边界、整数种子 `seed`、随机次数 `count`、固定回归样本 `regressions` 和正整数秒 `deadline`。仅 invariant 设置非空 `invariant`。 |

风险逐项覆盖授权、幂等、并发、顺序、超时、重试、事务、回滚、依赖、恢复、兼容性、禁止迁移。配置认证、存在依赖、已有批准的差异时，对应的授权、依赖、兼容性不能标为不适用。其余适用性以源码和独立评审为准。对有副作用的操作明确并发屏障、故障时刻、重试次数、读回窗口及禁止的写入。若缺少相应契约场景，退回 G05 补充。

属性域 `domain` 支持 `integer`、`text` 和整数数组 `list`。`min < max`，整数上下界绝对值不超过 10¹²，长度在 0 到 4096 之间。先跑固定样本和两个端点，再跑 2 到 1000 次随机试验。生成和复验使用同版 Python，保留种子和输入序列。

## G06 生成与验收

```powershell
python -B $gate workflow $run run --step @options  # G06 plan
python -B $gate testing $run prepare @options
```

将 `test.template.json` 完成到 `evidence/test-model.json`。保留 `inputs`、所有 ID 及每例的 `binding`、`input` 和 `oracle`。按门禁主题填写方法记录。每个用例写明标题 `title`、层级 `level`、前置 `setup`、身份 `identity`、有序无重复动作 `steps`、观察点 `observe`、正整数秒 `deadline`、具体验收标准 `acceptance`、清理与复位 `cleanup` 和依据 `basis`。层级从 unit、integration、contract、system、acceptance 中选择。对每类操作走查输入构造、观察和失败路径。

```powershell
python -B $gate testing $run check @options
python -B $gate workflow $run run --step @options  # G06 interim
python -B $gate workflow $run run --step @options  # G06 final
python -B $gate testing $run build @options
python -B $gate preview $run G06 @options
# 据预览完成 cases、trace-map、fixtures、oracles、test-plan、test-suite 六项收件记录
python -B $gate workflow $run run --step --project . @options  # G06 collect
```

## G07 独立验证与交接

```powershell
python -B $gate workflow $run run --step @options  # G07 plan
python -B $gate testing $run review @options
$runner = Join-Path $run 'evidence/tests/run_tests.py'
python -B $runner self-test
python -B $runner verify --version $version --run-id $runId --output "$run/evidence/test-validation.json"
```

独立从源码、调用者或权威契约核查所有用例。填写 `test-review.template.json` 为 `evidence/test-review.json`，保留套件摘要和 G06 封存值。逐例写来源行、独立依据与发现，并完成 G07 方法记录。`$version`、`$runId` 与 G07 final 一致。`self-test` 离线验证比较器。`verify` 对每个用例检查正确输入、空观察和逐项改错后的拒绝原因，调用适配器验证每个操作的属性。属性不成立时保留原值、缩减反例与日志。先判断契约、测试或实现哪一方有误，再把确认过的反例纳入新修订的固定样本。

按[重构命令说明](refactor-cli.md)独立实施 positive 与八种错误输入实验，保留输入、日志和拒绝原因。存在冻结字段用例时仍须提交 `field-controls.json` 和 `mutation-runs.json`，按[字段规则](field-rules.md)验证原生检查和隔离变异。改错观察结果只能证明比较器的检出能力，源码变异另计。

```powershell
python -B $gate workflow $run run --step @options  # G07 interim
python -B $gate workflow $run run --step @options  # G07 final
python -B $gate testing $run render @options
python -B $gate preview $run G07 @options
# 完成 case-audit、tool-selftest、frozen-manifest、gaps、test-design 五项收件记录
python -B $gate workflow $run run --step --project . @options  # G07 collect
python -B $gate report $run @options
```

收件复扫同一工作区。显式指定工作区标识时沿用相同的 `--workspace-id`。可用 bundle 导出本次验收的正文和覆盖率。任何来源、执行器或判据变化都要保留旧版，建立修订并复验受影响的记录。生成命令和运行器拒绝覆盖已有文件。

## 可执行脚本与项目适配器

在已授权的隔离环境执行 `python -B $runner execute --output "$run/evidence/observed.json"`。可重复使用 `--case ID` 选择用例。只有 execute 允许选跑。脚本退出码 0 表示所选检查通过，1 表示出现断言差异，2 表示输入、适配器、清理或验证异常。保留失败和未执行项，不把选跑结果算作全量验收。

适配器通过标准输入接收单个 UTF-8 JSON，标准输出只写一个 JSON，诊断写到标准错误。运行器每次以隔离的 Python 进程调用适配器，检查文件摘要并限制执行时间。适配器负责准备现场、调用项目原生测试、从独立位置读回、在失败时也清理资源。禁止读取判据并回显预期。Python 的隔离模式不能限制系统资源访问，运行前仍需审查适配器并配置隔离环境。

| action | 输入 | 必须返回 |
|---|---|---|
| case | `id`、去掉验收说明的 `case`、`input` | `{"observed":{...},"cleanup":true}`。observed 与判据 values 同键。result 按 eq、set、<= 或 >= 比较，其余严格相等。 |
| property | `operation`、`kind`、`subject`、`input` | roundtrip 返回 encoded 与 decoded。idempotence 返回 once 与 twice。oracle 返回 reference 与 candidate。invariant 返回 observed。 |

## 标准化文件与拒收条件

所有交付文件位于记录的 `evidence/`。由模型和独立策略生成，勿手工修改生成结果。

| 类别 | 文件 |
|---|---|
| 主报告与复核 | `test-design.md`、`test-audit.md`、`tool-selftest.md`、`mutation-report.md` |
| 用例与数据 | `test-cases.xlsx`、`test-cases.json`、`test-data.json`、`test-oracles.json` |
| 追溯与覆盖 | `test-trace.json`、`test-coverage.json`、`test-coverage.md` |
| 环境与计划 | `test-environment.md`、`test-execution-plan.md` |
| 执行与冻结 | `tests/run_tests.py`、`tests/native_adapter.py`、`tests/suite.json`、`test-manifest.json` |
| 复验输入 | `test-model.json`、`test-review.json`、`test-validation.json` |

正文共 25 章，包含总体架构、测试分层、模块覆盖、接口与用例映射、执行流程、交互时序、状态转换与异常、跨阶段追溯八图。逐例索引连接来源、实施任务、契约、场景、规则和判据。16 个设计覆盖维度按集合复算，零分母列为不适用。分母以独立清单和前三阶段收件为准。漏项、额外项、替换脚本、错误版本、未检出变异、重复或缺失的试验、修改图表或工作簿都会阻断相应收件。覆盖率只说明已设计哪些测试。缺少真实环境时，实际运行结果仍标为未验证。

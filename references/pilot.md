# 第五阶段 · 项目工程建设与试点开发验证

G08 用最小可回退的实现检验 G04 的架构假设。先完成 G07 收件。沿用项目工具链，原地替换时保护旧实现，并行迁移时使用单独的构建单元。只收 runtime 真实试点。通过后仅允许在已验证的依赖、行为和恢复条件内继续同类开发。

检查器只读项目证据，不运行记录里的命令。执行重构的 Skill 负责实现源码、执行原生程序、采集原件和复验。使用 Python 3.10+，下文沿用[重构命令](refactor-cli.md)定义的 `$gate`、`$run` 和独立策略目录 `$policy`。仅试点用 `pilot`。完整委托保持原任务，所有步骤传同一任务和策略。

## 五项必需参考

先执行 `python -B $gate assist G08`。非 HTTP 加 `--non-http`。检查器从已核验的参考读取 11 个主题。按主题记录具体发现、任务、源码行和用例。每项方法有固定摘要，不能用重复结论或无关用例替代。

| 方法 | 工程工作与验证依据 |
|---|---|
| [pilot-project-engineering](skills/pilot-project-engineering/SKILL.md) | 筛选候选，干净构建，核查入口与恢复读回 |
| [pilot-test-driven-development](skills/pilot-test-driven-development/SKILL.md) | 先复现可定位的断言失败，完成最小实现，再重构复跑 |
| [pilot-code-review](skills/pilot-code-review/SKILL.md) | 沿代码和依赖边界审查，复核真实结果、风险与复用限制 |
| [api-to-testcase-generator](skills/api-to-testcase-generator/SKILL.md) | 对照契约核验成功、拒绝和错误，参数化执行已冻结用例 |
| [property-based-testing](skills/property-based-testing/SKILL.md) | 复用固定反例、边界和种子，对新实现重跑属性试验 |

## 选择、实现和冻结

1. 从[项目分析](analysis.md)取源码定位与原有行为，从[实施方案](refactoring-plan.md)取目标模块、依赖、文件和批次，核对[接口契约](api-contract.md)及[第四阶段测试](test-design.md)的字段、场景、判据与清理步骤。确认构建、隔离资源、读回和回退权限。先跑旧版基准，保留失败和忽略项。
2. 在 G08/plan.json 草案填入所选真实入口的 `cases`。从 G06 的 matrix 复制对应行，去掉 gate。包含所有指定给 G08 的行、每个入选启用操作的成功行，存在冻结字段用例时带上至少一条。检查器另外收取入选操作在 G06 的全部环境、字段、场景和适用风险用例，以及入选任务的专用用例。两类执行分别统计。
3. 建立受控范围。`pilot scope` 按计划行推导操作和文件。填写 `pilot-scope.template.json` 后由独立维护方冻结为策略目录里的 `pilot-scope.json`。为每项操作记录技术假设、代表性、风险、隔离、覆盖、撤销和复用条件。未入选部分保留在 remaining。基线 `baseline` 填命令、原修订、实际结果和证据目录下的日志路径。
4. 逐任务用同一条冻结用例驱动实现。在写功能前记录 red 实际失败值，最小实现通过记 green，整理实现后复跑记 refactor。各步从真实测试历史保留带时区时间、唯一运行号、源码归档摘要与 observed 对象。比较器从冻结判据复算结果，缺字段、执行器故障或改期望均不算有效失败。最后一步必须对应交付源码。模板在 prepare 时生成，先保存原始历史。
5. 由 Skill 编写实际工程及其原生构建、启动、检查、停止、回退入口。锁定工具链与依赖，提供环境模板和必要的数据初始化或迁移工具。仅将审查后的 UTF-8 源文件、脚本、配置模板、锁文件等导出到独立干净目录 `$export`。每个文件应有可定位的有效行，声明在 `files` 中，值为负责该文件的 G04 任务 ID 数组。清单须包含任务目标文件。二进制制品、依赖缓存、真实凭据和运行数据单独保管。目录与清单必须完全相同，不能含链接。路径为相对路径，用 / 分隔。

```powershell
$options = @('--task', 'pilot', '--policy', $policy)
python -B $gate pilot $run scope @options
# 完成范围审批和实际开发，再打包
python -B $gate pilot $run package --project $export @options
```

`commands` 逐动作填写参数数组，原生程序放首位。可用 `{python}` 代表当前解释器。启动入口应在服务就绪后返回，关闭所启进程的继承管道，stop 独立停止并核实资源释放。`timeout` 为正整数秒。`rejected` 给出故意缺配置时的精确正退出码和可识别的项目诊断。`artifact` 为清洁构建后可校验的制品相对路径。解释型服务使用实际加载并接受身份核验的分发文件。

在独立环境用同套命令构建候选，按[运行证据](runtime-evidence.md)准备 G08.json、build-G08.json。将 `evidence/pilot-source.zip` 用作构建来源，源摘要取 package 返回的 source。其余五类指纹使用实际制品、配置、依赖、实例和开关原件。版本等于六项组成摘要。计划中的 commands 仍为 G04 冻结的工程检查表，与启动器的六项生命周期动作分别核对。构建不可复现或来源发生变化时，保留旧记录并新建修订。

## 逐项实现复核

```powershell
python -B $gate seal $run G08 plan @options
python -B $gate pilot $run prepare @options
# 完成模型和历史记录
python -B $gate pilot $run check @options
```

把 `pilot.template.json` 填为 `evidence/pilot-model.json`。保留 inputs、方法信息与文件摘要。每个文件、任务、模块、接口、字段和场景都有 implementation、acceptance、anchor 和 case。源码行写成 `src/entry.rs#L12`。文件还要给出该行实际出现的 symbol。用例必须命中该文件对应任务。字段和场景按同一个操作的 slot 或 scenario 校验，模块对照设计依赖并写明 reuse 和 limits。

对配置、启动、身份、校验、存储、事务、诊断、错误、超时、资源预算、关闭、隔离分别给出适用性、依据、代码位置、测试与验证方法。配置、启动、关闭和隔离不可省略。依赖关系由原生工具或独立审查者从实际构建采集，写入 checks，逐项比较 G04 允许的依赖。静态检查无法独立判断业务语义，仍须由独立复核者审查源码与原始日志。

把 `pilot-history.template.json` 对照前述历史填为 `evidence/pilot-history.json`。每项任务使用同一 case，按顺序记录三次观察。缺少历史时保持阻断。

## 显式运行

`evidence/run_pilot.py` 读取同目录的 `pilot-launch.json`，只在调用时执行受控命令。先复核参数、适配器、源码和目标环境，仅在已获授权的隔离实例运行。每次都使用新的干净目录和运行号。中验先按原有流程运行代表性成功、反例与适用字段，保存独立 witness 后封存 interim。终验示例如下。`$id` 必须与 G08 final 一致。每步检查退出码，失败时保留现场、停止后续验证并按预案清理。

```powershell
$runner = Join-Path $run 'evidence/run_pilot.py'
$clean = './pilot-clean'
python -B $runner unpack --project $clean
$argsForPilot = @('--project', $clean, '--run-id', $id)
python -B $runner build @argsForPilot --output "$run/evidence/pilot-build.json"
python -B $runner reject-config @argsForPilot --output "$run/evidence/pilot-reject-config.json"
python -B $runner start @argsForPilot --output "$run/evidence/pilot-start.json"
python -B $runner check @argsForPilot --output "$run/evidence/pilot-check.json"
python -B $runner test @argsForPilot --output "$run/evidence/pilot-execution.json"
python -B $runner stop @argsForPilot --output "$run/evidence/pilot-stop.json"
python -B $runner rollback @argsForPilot --output "$run/evidence/pilot-rollback.json"
```

工程和适配器可读取 `PILOT_PROJECT`、`PILOT_RUN_ID`、`PILOT_VERSION`。入口运行时核对代码清单、制品及 G06/G07 资产摘要。test 调用第四阶段验证过的执行器和适配器，复验逐例清理回执、输出、属性序列及各独立判据。G08 原生 runs 的同编号结果和报文还须与套件一致。套件中的局部字段探针和模拟故障只计其实际层级，不能代替独立进程分发、真实字段命中与终态读回。

## 独立证据与强制收件

- 逐阶段提供运行见证、原生命令、工程测试发现、失败回收及实际字段命中，详见[八项门禁](runtime-evidence.md)。保留各次尝试和诊断日志。未补跑的必测项不接受。
- 将 `pilot-checks.template.json` 填为 `evidence/pilot-checks.json`。actions 指向本轮六份命令日志。dependencies 采集实际依赖表。修正全部阻断发现后 findings 为空，limitations 写明残留限制和未验证假设。
- 记录恢复点、触发条件、执行步骤和清理结果。独立观察者在演练前、发生变化后、恢复后分别写 readbacks 对应原件。各含 phase（before、changed、restored）、observer、at、run_id、version 和 state。需同一见证人、同一运行、按时间递增，state 与 rollback 下同名状态逐值一致，变更必须可观测，恢复后等于基线，pending 为空。
- 独立策略 `pilot-witness.json` 记录 observer、run_id、version 和 files。observer 与 witness-G08-final 一致，独立于执行与采集。files 用证据相对路径映射原始文件 SHA-256，覆盖模型、开发历史、执行结果、checks、六份命令日志及三份恢复原件。只有独立可信渠道能证明采集来源，文件摘要用于检查内容变化。

```powershell
python -B $gate seal $run G08 final @options
python -B $gate pilot $run render @options
python -B $gate preview $run G08 @options
# 完成六项交付、独立复核和批准
python -B $gate seal $run G08 collect @options
python -B $gate report $run @options
```

收件同时核对 build-recipe、artifact-id、pilot-results、engineering-checks、rollback-check、pilot-report。报告共 25 章，八图分别展示工程架构、模块依赖、代码结构、操作调用链、数据流、接口时序、运行拓扑和恢复流程。依据交付快照、注册表、契约和观察记录绘制，图中设计路径的实际覆盖以运行证据为准。

### 标准交付

`evidence/pilot/` 下的 20 份文件由检查器逐字节重建。设计覆盖率仍保存在上一级目录。

| 内容 | 文件 |
|---|---|
| 报告、选择与基线 | pilot-report.md、pilot-scope.json、pilot-selection.json、engineering-baseline.json |
| 文件、模块、操作与字段 | implementation-manifest.json、module-implementation.json、api-implementation.json、field-implementation.json |
| 基础能力和质量 | infrastructure-checks.json、architecture-conformance.json、code-quality-report.md |
| 构建及运行 | build-manifest.json、runtime-manifest.json |
| 测试与契约 | test-execution.json、test-coverage.md、contract-verification.json |
| 追溯与复用 | pilot-trace.json、rollback-report.md、reuse-guide.md、pilot-acceptance.json |

`evidence/pilot-kit.zip` 附 README、启动器、配置、源码包、G06/G07 测试资产、20 份交付和试点复验记录。按 README 在空目录复跑，保留原始归档。仅完成试点时，G16 runnable 的 startup 交付此 ZIP，同时交 documents、source、dependencies。仍需按[交接说明](acceptance.md)对照完整记录目录、独立策略及实物做干净副本验收。受阻时交资料和接续包，禁止把试点通过扩大为全量完成或发布就绪。

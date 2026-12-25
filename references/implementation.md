# 第六阶段 · 项目分批重构开发与实施验证

G08 收件后，以 G04 的有序批次为实施单位。按每批任务编写能构建和启动的实际工程，直至全部目标操作、原生入口、字段、行为与公共设施完成。只做至本阶段时用 `--task batch`，之后照常执行 G16。完整委托继续 G10–G14，G15 另需授权。任务选择、策略路径和四阶段封存见[操作手册](refactor-cli.md)。

## 执行八个辅助 Skill

运行 `python -B scripts/refactor.py assist G09`，按输出阅读并执行八项资料的十六段方法。每批都重新给出应用记录。脚本按固定摘要读取本地正文，模型中的方法名、章节、摘要、当前任务、文件行、冻结用例、复核发现缺一不可。禁止批间照抄结论。检查器复核方法输入与产物，人的独立审阅由受控见证负责。

| 方法来源 | 本批必须完成的工作 |
|---|---|
| [batch-implementation-planning](skills/batch-implementation-planning/SKILL.md) | 核对依赖和文件授权，明确验收与恢复检查点。 |
| [batch-code-implementation](skills/batch-code-implementation/SKILL.md) | 修改实际处理路径，复查差异，构建并演练恢复。 |
| [pilot-test-driven-development](skills/pilot-test-driven-development/SKILL.md) | 每个任务先观察断言失败，再完成最小实现和重构复测。 |
| [pilot-code-review](skills/pilot-code-review/SKILL.md) | 复查代码符号、日志、终态和试点能力的复用边界。 |
| [architecture-conformance-review](skills/architecture-conformance-review/SKILL.md) | 以构建和依赖分析结果核对模块、入口与实际调用步骤，解决设计偏差。 |
| [api-to-testcase-generator](skills/api-to-testcase-generator/SKILL.md) | 逐请求、响应、错误与行为核对冻结判据并运行独立适配器。 |
| [property-based-testing](skills/property-based-testing/SKILL.md) | 重跑属性样本、边界、历史反例，核查种子和判定结果。 |
| [regression-impact-analysis](skills/regression-impact-analysis/SKILL.md) | 沿反向依赖找使用者，累计重跑历史用例。 |

## 实施顺序

以下 PowerShell 片段假定记录目录为 $run，外部受控目录为 $policy。为演示单阶段终点使用 batch，完整委托保留原来的 full。所有命令在失败时停止。记录目录和策略目录保持独立。

```powershell
$cli = 'scripts/refactor.py'
$options = @('--task', 'batch', '--policy', $policy)
python -B $cli assist G09
python -B $cli implementation $run scope @options
```

1. 由独立维护方核准 implementation-scope.template.json 中每批的变更、制品相对路径、配置拒绝码和诊断、超时、命令数组，以及 configuration、dependencies、instances、flags 四项实物摘要。交给受控目录的 implementation-scope.json。第一批从 G08 源码开始，后续批次按前一批的完整文件表递推。files 用 UTF-8 相对路径映射任务数组，覆盖源码、工程配置、构建锁、脚本和测试。变更集 changes 用路径映射 A、M、D 或 R:旧路径。重命名要求字节相同，改名又改内容分列 D 与 A。模板仅预填可推导的新增项。每批的批次号等于 G04 waves 的 id，建议使用英数字、下划线和短横线。特殊 ID 按摘要生成目录，使用 package 输出的实际路径。
2. 每批从当前任务的冻结用例开始。保留 red、green、refactor 三次按时间递增的独立运行，失败必须是有效断言失败，接入故障无效。按任务写实际源码，复用已核验的试点基础设施，执行原生工具与检查。每次改动共享模块均重测现有消费者。按授权核查目录中无密钥、缓存和构建产物。
3. 运行 package。revision 为空字符串时使用无链接的干净源码导出，含全部未提交改动。需要按 Git 取证时提供完整提交 ID，--project 指向对应仓库。只读导出该提交全部常规文件，记录提交与 blob ID。工作树修改不包含在提交模式内。以逐文件真实字节核对差异，实际使用的提交与工作区归属另由见证方确认。归档统一按普通文件交付，命令请显式指定解释器。禁止把未授权目录作为输入。

```powershell
$wave = 'W1'
python -B $cli implementation $run package --batch $wave --project $source @options
$dir = Join-Path $run "evidence/implementation/batches/$wave"
```

4. 从同一份源码进行独立干净构建，将实际可分发制品原字节作为 $dir/artifact.bin，解释型项目可用实际载入的代码包。每批同时放入 configuration.bin、dependencies.bin、instances.bin、flags.bin 四份脱敏快照，原字节摘要须等于对应的受控指纹。命令以源码目录为工作目录，{python} 指当前解释器。运行下列准备命令，保留返回的 composition 和 version。

```powershell
python -B $cli implementation $run prepare --batch $wave @options
```

5. 逐项填写四个模板，去除文件名中的 .template 后保存于本批目录。model.json 对每个文件声明实际符号、摘要和 path#L行号，任务主文件与设计一致。模块、操作、字段和场景分别绑定实现、验收、位置和对应测试。十二项公共能力逐一陈述适用性、依据与验证。history.json 只收当前任务的三次观测，source 使用各次源码包 SHA-256。observation.json 填运行号、结束时间、独立复核人、复核意见、试点复用、实测调用链、偏差、缺陷。calls 的调用步骤以所属模块的实现锚点和对应操作或任务用例佐证。flows 逐条核对 G04 的数据来源、去向、载荷，填写实现行和场景、风险或字段用例。permissions 逐操作保留冻结权限规则、实现行、验证依据与用例。G06 有授权风险时使用对应授权用例，其余操作保留行为场景依据。defects 以缺陷号为键，逐项填 task、case、failure、cause、fix、retest、status。保留失败实测并对照新结果，须闭环为 closed。checks.json 复核构建依赖表和质量检查，填写已演练的恢复步骤、终态及限制。时间采用带时区的 ISO 8601。
6. 仅在审阅命令和适配器后于隔离环境显式运行。示例中的 $work 必须为全新路径，$runId 每批唯一。启动后和验证后分别由独立观察者采集初始和变更状态，恢复后再次读回。保留未执行、失败及补跑的原始记录。

```powershell
$runner = Join-Path $dir 'run_batch.py'
python -B $runner unpack --project $work
if ($LASTEXITCODE) { throw '解包失败' }
function Invoke-BatchAction([string]$action) {
    $name = if ($action -eq 'test') { 'execution.json' } else { "action-$action.json" }
    python -B $runner $action --project $work --run-id $runId --output (Join-Path $dir $name)
    if ($LASTEXITCODE) { throw "执行失败 $action" }
}
Invoke-BatchAction build
Invoke-BatchAction reject-config
try {
    Invoke-BatchAction start
    # 独立采集 before
    Invoke-BatchAction check
    Invoke-BatchAction test
    # 独立采集 changed
} finally {
    try { Invoke-BatchAction stop } finally { Invoke-BatchAction rollback }
}
# 独立采集 restored
```

7. 三份 restore-before.json、restore-changed.json、restore-restored.json 都需有 phase、observer、at、run_id、version、state。必须真实发生变更，恢复值等于初始值且无未清项。核对配置反例、命令输出、实际制品、所有用例原始响应和清理、属性样本、原生结果及恢复读数。
8. check 输出待核对的 receipt。独立观察方须从自己的原件重算每个文件的 SHA-256、批次号、观察人、运行号、版本与前批摘要，再将核对过的对象写入策略目录 batch-W1.json。禁止把命令输出直接用作独立见证。完成本批收件后再执行下一批。已收件批次拒绝覆盖。失败保留原件，修复后用新修订重新封存。

```powershell
python -B $cli implementation $run check --batch $wave @options
python -B $cli implementation $run seal --batch $wave @options
python -B $cli implementation $run status @options
```

9. 最后一批完成后，以该批的六项指纹填写 G09 plan 和独立构建清单，按[运行证据](runtime-evidence.md)封存 plan、interim、final。plan 重新复算每批输入、见证和全部交付物。final 核对原生矩阵对应的结果、响应和终态。运行 `python -B $cli implementation $run render @options`，再用 preview 补齐独立收件，封存 collect。G16 交接的 source 等于末批源码，startup 等于 evidence/implementation-kit.zip，在全新目录按包中 README.md 逐批重跑。simulation 仅能进入下一层验证。

## 二十项强制验收

从首批起重跑 G08 已验收用例及其属性测试，即使试点操作的正式交付在后续批次。每批按截至当前的 G04 任务、交付操作及关联的 G06 用例重算。保留尚未排期交付的受影响操作，后续自动纳入。末批须覆盖全部设计、契约及冻结用例。按标识集合比对，前十七项有分母时要求 100%，空分母列为不适用。后三项上限为零。校验失败立即阻断，不能手填汇总值绕过。

| 维度 | 依据 |
|---|---|
| 开发批次完成率、开发任务完成率 | 计划顺序、任务分配、独立见证和父摘要。 |
| 目标模块实现覆盖率、目标接口实现覆盖率 | 模块与操作全集、依赖、入口与源码定位。 |
| 请求字段实现覆盖率、响应字段实现覆盖率、字段约束实现覆盖率 | 按方向、操作、槽位和约束逐一核对代码和测试。 |
| 行为场景实现覆盖率、状态转换实现覆盖率、副作用实现覆盖率、权限规则实现覆盖率 | 按场景比对初末状态、副作用和授权风险测试。 |
| 计划源码文件覆盖率 | 已交付任务文件和经授权的额外文件。 |
| 冻结必测用例执行率、必测用例通过率 | 独立判据、清理结果、属性试验和原生复测。 |
| 受影响操作回归覆盖率、历史批次回归覆盖率 | 文件归属、反向依赖闭包、已交付操作、历史批次与用例组合。 |
| 开发任务追溯覆盖率 | G03 来源、G04 设计、G05 契约、G06–G07 用例与复核、G08 试点及实际实现的正反索引。 |
| 架构违规项、未解决阻断缺陷、未授权变更及遗漏项 | 构建依赖与调用链、质量发现、失败复测与逐文件授权差集。 |

## 交付目录

主报告包含三十章和八类图，依次覆盖工程架构、模块依赖、批次进度、目录映射、调用链、数据与状态、影响与回归、前五阶段至代码的追溯。由同一份证据生成表格与 Mermaid 源码。收件按字节重建比对。证据目录为 evidence/implementation/。

- implementation-report.md、implementation-scope.json、implementation-baseline.json、batch-plan.json。
- batch-progress.json、task-manifest.json、module-implementation.json、api-implementation.json、field-implementation.json。
- behavior-implementation.json、source-manifest.json、git-change-map.json、dependency-graph.json、impact-analysis.json。
- architecture-conformance.json、code-review.md、code-quality-report.md、tdd-history.json、test-execution.json。
- regression-report.md、defect-register.json、contract-verification.json、build-manifest.json、runtime-manifest.json。
- rollback-report.md、implementation-trace.json、implementation-coverage.json、implementation-coverage.md。
- remaining-tasks.json、implementation-acceptance.json。

每批在 batches/批次号/ 独立保留九份收件。另保存 source.zip、artifact.bin、origin.json、run_batch.py、batch-launch.json、四份实施记录、execution.json、命令日志和恢复读回。工程与脚本始终和 G06、G07 冻结资产一起交付。

- batch-report.md、batch-manifest.json、tasks.json、changes.json、test-results.json。
- regression.json、defects.json、rollback.json、acceptance.json。

本工具仅复算提交的证据。对源码语义、运行时真实依赖、制品来源和历史完整性须由受控构建及独立观察确认。通用检查器只识别部分常见的未实现标记，项目原生静态分析、测试发现和逐文件代码审查仍然必需。

# 通用后端重构检查器

同时执行[运行证据规范](runtime-evidence.md)。八项门禁随委托阶段默认启用，旧版记录保留并按新修订重新取证。

必须同时执行[内容验收与执行对账](acceptance.md)和[独立证据与发布资格](assurance.md)，按该页补全来源复核、独立判定、实测事件与回收字段。

## 记录格式 13

新建记录在 `project.json` 和独立的 `mandate.json` 中写入 `"version": "13"`。这个值标识记录格式。Skill 版本、辅助资料目录和各阶段实测的程序版本各自独立。

| 位置 | 当前格式 |
|---|---|
| G00–G03 分析 | 计划绑定必需辅助 Skill 原文与方法。G01 封存源码索引。G03 新增 project-analysis，核对模型、统一报告、四类图和独立复核。 |
| G04 方案 | 必需的设计方法参与封存。final 验证结构化模型。collect 强制复核八类图、任务、追溯表和独立验收。 |
| G05 规范 | 强制应用适用方法，封存行为范围和模型，重算八图、双格式 HTTP 定义、对照、覆盖率与追溯。 |
| G06–G07 测试 | 冻结独立风险和属性计划，验收 test-suite 与 test-design。 |
| G08 试点 | 逐文件绑定实现和判据，核验冻结套件、测试驱动开发、工程质量、恢复读回、统一报告和可运行交接包。 |
| G09 分批开发 | 独立封存每批实施记录，按二十个维度核验累计回归、工程和恢复证据。 |
| G10 实物集成 | 九个辅助 Skill、全矩阵和累计回归、隔离读回及恢复均参与封存。二十五项检查全部通过方可收件。 |
| G11 差分兼容 | 十个辅助 Skill、旧端制品或归档、双端上下文和累计回归共同参与封存。三十项检查全部通过方可收件。 |
| G12 调用方联调 | 十一个辅助 Skill、调用方资产、独立读回和嵌套累计回归参加封存。三十五项检查全部满足方可收件。 |
| G13 专项质量 | 十二个辅助 Skill、双端负载、独立读回、逐窗复算与前九阶段累计回归。四十项检查和七个交付角色共同验收。 |
| G14 发布终验 | 十三个辅助 Skill、复建、隔离切换、回退与恢复点复算。四十五项检查和六个交付角色共同验收。 |
| G16 回收 | 交接包 analysis_report、refactoring_plan、api_contract、test_design、pilot_report、implementation_report、integration_report、comparison_report、consumer_report、quality_report 分别保存已验收的分析、方案、接口、测试规范、试点、分批实施、集成、差分、联调及专项质量报告全文，未通过或不在范围时为 null。 |
| G03 字段契约 | `preconditions` 记录操作前置条件。按类型、枚举及明确声明的格式提取场景，额外类别由受控契约的 `profiles` 指定。 |
| G05 拒绝用例 | 成功码下的应用拒绝须有 `state.application_error=true` 和实际读回。 |
| G06 普通用例 | 从独立策略目录的 `case_oracles.json` 读取期望终态和输出。 |
| G10、G13 收件 | `data-reconciliation.correlation_keys` 列出关联键，`ledger.reconciliation` 记录逐键核对结果。 |
| 报告和交接包 | `operation_coverage` 逐层列出启用操作的覆盖与缺口。 |

历史记录使用生成时的检查器和配套文档复验，原版可从标签 `v1.9.1` 取得。阶段卡和交付要求参与封存摘要计算，直接修改旧版版本号或字段会使证据失效。切换到当前格式时保留旧目录，另建记录与策略目录，按原始来源复核并重新封存。

记录格式与专项清单分别管理。复验旧的格式 2、3、4、5、6、7、8、9 和 10 记录时，使用生成记录时的提交。迁移到当前清单时重新执行 discover 和 expand，按独立来源为资源引用补充 reference，清单外的专项通过 native 逐项保留原有分支与判据。不得直接删减历史用例。

## 一句话委托和自动执行

> 使用 $rust-server-architecture 重构当前项目。

Skill 负责发现、规划、调用门禁、复验、回收。默认任务为 full，目标是完成 G14 就绪评估并在 G16 收件。没有实际发布授权不得选 rollout。用户无需知道门号、脚本或版本号。检查器读取证据、创建模板、保留已识别的失败记录并封存，不执行记录里的命令，不启动被检服务，不批准发布。

以下是供 Skill 和维护人员复验的操作说明。Python 3.10+，仅标准库。在目标工作区使用 PowerShell，`$skillPath` 是已安装目录。

```powershell
$gate = Join-Path $skillPath 'scripts/refactor.py'
$run = './review-v1'
python -B $gate start $run
python -B $gate catalog
python -B $gate report $run
```

**先执行[项目分析与四类图验收](analysis.md)。** G01 plan 之前用 `analysis $run scan`。G03 final 之后用 `analysis $run prepare` 和 `analysis $run render`。在源项目外运行时，scan、render、seal G01 plan、seal G03 collect 都须指定同一 `--project`。若启动时显式指定工作区标识，也传入相同的 `--workspace-id`。

**G04 按[方案验收](refactoring-plan.md)执行。** 先在受控策略中冻结目标组件及依赖、变更根和操作映射。G04 plan 后执行 `design $run prepare`，中验和终验前执行 `design $run check`，final 后执行 `design $run render`。G04 collect 也使用与启动相同的源目录和工作区标识。

**G05 按[契约验收](api-contract.md)执行。** 先运行 assist G05、contract $run scope 和 diff。冻结受控范围后执行 prepare 和 check，final 后执行 render。收件复扫同一源码目录，G16 交接已验收的正文和覆盖率。

**G06、G07 按[测试设计与验收规范](test-design.md)执行。** 先运行 assist G06、testing $run scope，封存计划后执行 prepare、check 和 build。G07 运行 assist G07、testing $run review，完成独立验证后执行 render。两门收件均复扫源码。

**G08 按[工程建设与试点开发验证](pilot.md)执行。** 在 G07 收件后运行 assist G08、pilot $run scope 和 package。计划封存后 prepare 和 check，实测终验后 render。收件核验原生运行、源码包、启动器和第四阶段全套测试资产。

**G09 按[分批重构开发与实施验证](implementation.md)执行。** 先运行 assist G09、implementation $run scope。按已冻结批次循环 package、prepare、check、seal，使用 status 复核进度。全部完成后执行 G09 plan 至 final，再 render 和 collect。每个命令保留当前任务与策略参数。

**G10 按[真实依赖集成验证](integration.md)执行。** 命令为 `integration $run scope|cases|prepare|check|render`，逐项执行。任务名 dependencies 对应 G10，任务名 integration 对应 G12。

**G11 按[新旧系统差分测试与兼容性验证](comparison.md)执行。** 依次执行 `comparison $run scope|prepare|check|render`。仅到 G11 选择 compare，完成后执行 G16。

**G12 按[真实调用方联调与端到端操作验收](consumer.md)执行。** 依次执行 `consumer $run scope|cases|prepare|check|render`。仅到 G12 选择 integration，完成后执行 G16。

**G14 按[发布终验与回退演练](release.md)执行。** 使用 full，依次执行 `release $run scope|prepare|check|render`。切换前与回退后分别复跑 G13 全套资产。

**G13 按[专项质量验收](quality.md)执行。** 依次执行 `quality $run scope|prepare|check|render`。仅到 G13 选择 quality，完成后执行 G16。

**必读[字段验收与自动生成](field-rules.md)。** G03 前先用 `fields $run discover` 并按[通用 API 契约](api-contracts.md)复核外部 api.json，按需 `fields $run expand`，然后 `fields $run extract`，G04 计划前使用 `fields $run examples`，G05 计划前使用 `fields $run render`。fields 也带相同 --task 和 --policy。辅助参考通过 `assist G06` 等命令读取，非 HTTP 加 --non-http。

首次报告应为未完成。start 只接收空目录或新路径。默认扫描当前项目根目录常见的构建清单，推测技术栈，以清单摘要作为发现提示。未知时标为 backend，不能用这个提示证明源码、配置或生产版本一致。自动检测本模板的 Cargo、architecture.toml 和 xtask。Skill 在启动前需要读项目指令和真实结构，必要时显式传 `--project`、`--source`、`--target`、`--scope`、`--baseline`、`--environment`、`--revision`、`--rust-workspace`。基线应优先用可复查的源码与工作树快照。目标默认沿用源栈，环境默认隔离。非本模板项目不强制 Rust、HTTP、存储类型或目录结构。

| 用户要求 | --task | 终点 |
|---|---|---|
| 现状调查、仅方案、仅契约 | analysis、plan、contract | G03、G04、G05 |
| 用例复核、试点、批次 | tests、pilot、batch | G07、G08、G09 |
| 依赖验收、差分、联调、质量专项 | dependencies、compare、integration、quality | G10、G11、G12、G13 |
| 完整重构、迁移、就绪 | full，默认 | G14 |
| 明确委托并授权实际灰度 | rollout | G15 |

以上每条路线都追加 G16。非默认任务在 start、seal、report 上都带同一个 `--task`。任务必须来自用户的实际委托。一个工作目录对应一个范围修订和候选组合。继续时先使用既有策略和摘要 report。调整范围必须新建修订，保留原委托、差集、替代原因和原始失败。不能将短任务的完成解释为全量通过。

## 执行顺序与独立策略

start 生成记录目录和旁边的 `<目录名>.policy`。可用 `--policy` 指定其他外部目录，所有涉及记录的命令保持一致。策略由委托方、受控项目仓库或 CI 保管。**CI 必须从可信配置传入任务及策略目录，不得使用待验包附带的策略副本**。首次建立的文件是待补齐的计划框架，按下表逐门核实，再冻结并保护。默认相邻目录便于单机独立存放，不提供操作系统权限隔离。无法确认外部来源时只报告本地检查，不宣布具备真实发布授权。

| 策略文件 | 何时定稿 | 来源与强制校验 |
|---|---|---|
| test-scope.json | G06 计划前 | 适配器摘要、任务数据与预期、目标字段探针、行为风险和属性计划，见[第四阶段](test-design.md)。 |
| case_oracles.json | G06 | 对照普通用例的冻结输入、预期输出和独立复核人，详见[验收说明](acceptance.md)。 |
| execution.json | G06 | 冻结工作区、入口、成功路径和原生测试发现清单。 |
| pilot-scope.json | G08 plan 前 | 独立审核操作、文件清单、旧基线、生命周期命令、实载制品路径和配置反例。 |
| pilot-witness.json | G08 final 前 | 独立审核实现、执行、开发历史、命令日志与回退读回。 |
| implementation-scope.json | 首批开发前 | 独立核准逐批文件、变更、构建、命令与恢复范围。 |
| batch-批次号.json | 各批 seal 前 | 由独立采集方核对运行、版本、父摘要与所有原始证据。 |
| build-Gxx.json | G08、G09 | 核对构建实物与实际入口。 |
| witness-Gxx-阶段.json | G08–G15 | 每次中验、终验均由独立观察者提供原件摘要和完整尝试清单。 |
| mandate.json | 启动 | 与 project.json 逐字段匹配，委托终点另与调用参数核对。包含范围、修订、基线、环境和交付等级。 |
| G02.json | 盘点完成、执行 G02 计划封存前 | sources 是来源到 ID 数组的映射。operations 为 enable、retain、later、disable、pending 五类互斥清单。多来源并集必须与完整处置集合相等，项目计划必须一致。别名消歧证据附在来源快照。 |
| fields.json | G03 计划前 | 除停用操作外的全部原始规则来源、摘要、位置、验证语义和环境。 |
| api.json | G03 计划前 | 独立核实操作、输入输出、终态、字段类型与专项场景，每一缺失方向都要有证据。 |
| G04.json | 复核批次方案后、冻结用例前 | 固定变更依赖图、最少分支与变体、比较等级、依赖清单、原生工程命令和指标，不允许到执行门临时降级。 |
| contract-scope.json | G05 计划前 | 全集、旧版与目标行为、场景、状态、副作用和逐项差异审批，见[第三阶段](api-contract.md)。 |
| oracles.json | G05 计划前 | 受控参照按用例 ID 提供分支、输入和预期的组合摘要。 |
| G08.json、G09.json | 对应试点、候选产生后，开始该轮验收前 | 由受控构建产出六项实际指纹。冻结后换构建要开新记录。 |
| G15.json | 计划实际发布前 | 独立匹配实际授权、有效期和档位。无此文件或缺任何必要条件时禁止发布。 |

每门先按[阶段卡](backend-refactor.md)制定方案，准备输入快照与独立判据，依次执行四步。中间的工作不能跳过。

```powershell
# 填 G00/plan.json，先验证并封存计划
python -B $gate seal $run G00 plan
# 首条路径与反例完成，填 interim.json
python -B $gate seal $run G00 interim
# 对冻结集合独立全量复核，填 final.json
python -B $gate seal $run G00 final
# 按角色核实实物、收件与未完成项，填 collect.json
python -B $gate seal $run G00 collect
```

其余门依此顺序。每一步重算全部上游，seal 成功只证明该步。计划封存自动生成三张草稿和 `deliveries.template.json`，空值无法通过。扩大范围、修改共享能力或从故障恢复时重复中验，分批留存原始记录。每门按最终批准的冻结版本验收。

## 记录格式

UTF-8 JSON。路径均为当前记录目录下的 `evidence/相对路径`，用正斜线。禁止跨目录、绝对路径、符号链接、目录联接、重复 JSON 键、非有限数、空文件、占位结论。不要归档原始敏感信息。机密原件留在受控系统，用本地脱敏快照提供复验依据。换行转换会改变文件摘要。

### 计划与断言

按生成的字段填写 owner、scope、environment、version、inputs、method、budget、stop_action、cases、exclusions。inputs 指向输入快照，附工具版本、参数、计划依据、截止时间和关联的旧结论。exclusions 是客观不存在的能力 ID 到依据文件的映射，不能排除必测键。缺凭据、时间短或没有环境均按受阻处理。

每个 cases 项含 id、subject、rule、environment、variant、input、op、expected。id 是稳定且唯一的执行编号，subject 是操作或受验对象。environment 是该执行键所在的具体环境，顶层 environment 是总体交付环境。支持 eq 严格 JSON 相等、set 唯一字符串集合双向比较、>= 或 <= 有限数字。不能用 null 代表采集完成，空值断言可用带键对象。

```json
{"id":"C-7","subject":"job.run","rule":"deduplicate","environment":"replica-b",
 "variant":"redelivery","input":"batch-42","op":"eq","expected":{"writes":1}}
```

G04.json 的 graph.components 记录组件到直接依赖组件数组，changed 列变更根，operations 为每个已发现操作到组件数组。求所有直接和间接使用者的闭包，G09 计划的 affected 必须把受影响操作完整列出。requirements 对每一条适用分支填写 subject、rule、environment、variant。其对象集合恰好覆盖启用、停用及所有受影响操作。comparison 为每个相应操作指定最低 static、replay 或 paired。dependencies 为必需依赖 ID 数组，确无外部依赖时留空并保留依据。

G06 顶层 cases 验收用例设计。另填 matrix，每行在上例基础上增加 gate，取 G08 至 G14。其复合键必须与 G04 逐条相等。停用操作的每种身份或变体都用 eq 和 `{"rejected":true,"effects":[]}`，同时记录拒绝行为及无副作用读回。保留底层逻辑的正向测试另列。矩阵行在指定门必须出现，在 G09、G10、G11、G12、G14 还须全量原样出现，去掉 gate 即为对应 cases 项。一个执行门允许多个环境。重复、改预期、换 ID、少测均阻断。矩阵更新保留旧 ID 与修订关系，建立新范围并按受影响集合重跑。

### 观测、原始记录与独立导出

interim 允许只保留本轮抽查的非空 runs 子集，必须写 counterexample。final 独立复算全部，用新的 run_id、独立的 evidence 文件和不同的 independent_method。每行 runs 填 id、status、actual、evidence。允许 PASS、FAIL、BLOCKED、PARTIAL、NOT_RUN、SKIPPED、STALE，缺项保留在原分母。只有所有应通过的项实际满足断言才能封存。counts 是本门缺陷数量，须逐项有来源并为整数 0。运行编号跨门唯一。

at、verified_at 分别为采集和本轮复验时间，ISO 8601 带时区。复验不得早于采集或前一复验。旧证据复用时 reuse 填含 basis 文件、reviewer、version、inputs（计划输入文件 SHA-256）的对象，其他时候为 null。不能复用历史灰度替代实际观察。

**行内 evidence** 指向采集端的 JSON，以用例 ID 为键。每项最少含 run_id、version、environment、variant、actual，必须对应实测。运行实证门的附加字段见下表。字段用例附加 trace_id，响应方向还须包含[原始 output 和取值路径](api-contracts.md)。独立工具按实际输入导出，禁止从预期自动填充观测。

```json
{"C-7":{"run_id":"check-21","version":"build-8","environment":"replica-b",
        "variant":"redelivery","actual":{"writes":1}}}
```

**顶层 evidence** 指向独立汇总 JSON。含 run_id、version、environment、counts、values（ID 到实测值）。阶段记录有 mode、measurements、checkpoint、reachable、mapped_operations、rejected 时一并提供这些字段。工程门终验还要提供 commands，每项含 command、exit_code、executed、failed、ignored。不能添加无关字段。验证器核对原始值、导出和阶段卡。原生格式不一致时，由项目的采集脚本转换，保留原始日志、转换命令、版本与对应关系。缺少可信采集能力时保持受阻，禁止伪造适配结果。

### 各门专项数据

- G02–G04 的 mapped_operations 等于发现全集，G05–G06 等于 enable 与 disable 的并集。待定操作不能进入 G14。
- G07 终验 rejected 至少含 missing、duplicate、wrong-version、empty-observation、wrong-value、extra-effect、out-of-order、early-stop。detail 文件以这八项及 positive 为键，每项有 input 文件、expected、actual、log 文件。反例要求按对应码拒绝，positive 要求 accepted。log 以同名键记录 input_sha256 与 reason，必须对应真实输入与命中原因。
- G08、G09 的 composition 和对应策略文件包含 source、artifact、configuration、dependencies、instances、flags 六个小写 SHA-256 指纹。分别摘要源码及本地变更、制品字节、实际配置、依赖清单、实例和开关快照。即使某类为空也要摘要真实空清单。version 为 composition 的标准 JSON 摘要，可用下列命令生成。G09 到 G15 使用同一候选和总体环境。
- G08、G09、G14 的 commands 与 G04 同名门的命令表完全一致，至少有 tests，使用本 Rust 模板须含 cargo xtask verify。终验逐条记录 exit_code、executed、failed、ignored、log。log 指向结构化原生结果，含 command、run_id、version、exit_code、results。results 为实际测试或检查目标 ID 到状态的非空映射，所有值必须为 PASS，执行数由条目数重算，退出码、失败和忽略数必须为 0。未执行或被过滤的必测项不可当作命中。
- G08 采用 runtime。G09 允许 runtime 或 simulation，模拟结果不够发布就绪。
- G10 采用 real-dependency。原始行增加 mode、instances，后者仅包括当前操作冻结的依赖，按依赖 ID 记录 id、version、receipt。receipt 文件按用例 ID、依赖 ID 两级索引到 id、version、run_id、mode。无依赖时用 no-dependency，instances 为空对象，exclusions.dependencies 须附依据。
- G11 的 mode 满足所有操作最低等级。原始行增加 level、reference、source。独立来源文件按用例 ID 给出 level、input、value。reference 与独立 value 必须为旧端原值，按用例等级与原始双端观测核对。归一化及审批单独复算。static 不够 G14。禁止擅自启动不允许访问的旧端。
- G12 的 mode 取 consumer 或 equivalent-replay。原始行增加 journey、consumer、terminal 布尔真、readback、forbidden_effects 空数组。独立读回文件按用例 ID 记录 journey、run_id、state 为 completed、value、forbidden_effects 空数组。仅受理、入队或模拟未完成不得冒充终态。等效回放不够 G14。
- G12、G14、G15 终验 reachable 为实际可达 ID，按环境与身份拆分操作。重算计划与可达双向差、计划漏测、禁用误开。对消息、任务和数据管道同样按真实调度与订阅核验。

```powershell
python -c "import hashlib,json,sys; d=json.load(open(sys.argv[1],encoding='utf-8-sig')); print(hashlib.sha256(json.dumps(d,sort_keys=True,ensure_ascii=False).encode()).hexdigest())" ./review-v1.policy/G09.json
```

### 质量、就绪与灰度

G04 的 limits 为每个适用门保存指标名到 op、unit、target 的映射，各门计划原样引用，终验 measurements 填同名实测值。时长单位 s，样本与损失单位 count，流量单位 %。其余指标由项目定义，阈值来自服务等级约定、运行基线或批准的质量目标。不得为缩短运行而修改原计划。

1. G13 采用 runtime。必须包含 duration_seconds、samples 下限及 quality_metric 上限或下限。detail 包含 complete 布尔真、stop 为 completed、target_source、units 和 windows。每个窗口有 start、end、samples、metrics，时段连续，样本正整数。metrics 覆盖除时长和样本外全部硬指标，每窗单验，汇总填各指标最差窗口值。全局分位数按原始样本另算。提前终止保持 PARTIAL，保留失败和未执行尾项。
2. G14 采用 rehearsal。必须有 recovery_seconds、rpo_seconds 和 lost_units 上限及实测。核对同一组合上的全部必测键、原生命令、启用清单、依赖实证和回退结果。就绪通过不构成发布授权。
3. G15 采用 live。外部 G15.json 包含 approval、starts、expires、bands。approval 与计划 authorization 文件完全一致，字段为 approved 布尔真、authority、reference、scope、version、environment、traffic_percent。先核对真实授权、有效期和动作边界。bands 至少包括中验与终档，按样本 samples、时长 duration_seconds、流量百分比 traffic_percent 逐档定标。首档等于 checkpoint，末档等于三个登记目标，流量递增。中验和终验 detail 文件均含 bands，前者只记首档，后者保留原首档并完整列出所有档位。实测行含 start、end、eligible、served、version、decision、breaches。按 served / eligible 重算百分比，核对样本、时长、授权时间与候选。通过要求 decision 为 continue 且 breaches 为空。越线时按预案停止并保留事实，禁止将演练写成真实运行。

### 收件与 G16

每门按 [87 项收件字段](deliverables.json) 审查原件。复制本门 deliveries.template.json 到 collect.json 指定的 evidence 路径。文件顶层以角色名为键，anchor 与角色同名。每项必含 gate、scope、version、cases（本门全部执行编号）、source（独立材料路径）、content。运行 `python -B $gate preview $run G00`，按该门角色的 checks 填 content。@ 项逐值复算，# 项逐 ID 覆盖，其余按类型查验。每个角色同时核对独立 source 记录和外部 accept-Gxx.json。不适用的项目事实写明客观依据、验证方法及适用边界，不能删角色或字段。角色可共享报告，原始操作语义需人工或项目原生工具核验。

collect.json 填 receiver、reproduce、next_action。blockers 必须与 open_items 的阻断集合精确一致，G16 可带阻断交接，但不授予就绪。open_items 每项含 id、owner、impact、resume、gate、obligations、due、blocking。提前停止时 G16 按原目标保留所有未通过门，每门用门号作为未完成事项 ID，给出恢复步骤。G16 自身收件完成不会让原任务变成成功。recovered 索引由工具生成，失败草稿、引用文件、缺件及未执行项也纳入摘要。禁止覆盖旧记录，重新验证请另建版本。

G16 采用 clean-copy。终验 detail 文件含 kind、files、revision、receiver 和 verification 文件路径。files 为下列角色到实际独立文件的映射。收件类型由委托自动确定，受阻时收资料与恢复包。

| 等级 | 最低实物清单 |
|---|---|
| documents，至 G07 | documents |
| runnable，G08–G13 | 上述及 source、dependencies、startup。仅 G08 时 startup 交 pilot-kit.zip，仅 G09 时交 implementation-kit.zip，仅 G10 时交 integration-kit.zip，仅 G11 时交 comparison-kit.zip，仅 G12 时交 consumer-kit.zip，G13 起交 quality-kit.zip |
| release，G14–G15 | 上述及 artifact、restore。制品须与 G09 摘要一致 |

先按[交接包格式](acceptance.md)用 `bundle` 导出 documents，完成干净副本读回。verification 含 hashes（各角色实物的 SHA-256）、revision、clean_copy 布尔真、checks。checks 按相同角色逐项记录 method、exit_code 为 0、observed 为正整数和 log 文件。按等级在干净环境实际复算资料、重建启动、核验候选与恢复流程。接收人与 collect 一致。报告输出 scope_complete、ready_for_release、rollout_observed，分别表达委托完成、候选就绪、真实发布观察。只在对应声明和 report 退出码均满足时接受。

```powershell
python -B $gate report ./clean-copy --task full --policy $trustedPolicy --pin $trustedDigest
if ($LASTEXITCODE -ne 0) { throw '任务未达标或归档失效' }
```

0 代表本次命令通过，1 为报告不完整或 pin 不符，2 为命令、策略、记录或封存无效。成功摘要要从目录外的受控记录获得。摘要用于检测变化，不能证明来源身份。禁止让同一个不受信任的包同时决定规则、输入和结论。旧记录按[版本说明](#记录格式-13)处理。

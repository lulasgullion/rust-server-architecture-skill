# 内容验收与执行对账

同时执行[运行证据规范](runtime-evidence.md)。八项门禁随委托阶段默认启用，旧版记录保留并按新修订重新取证。

适用于 HTTP、RPC、消息、定时、批处理和其他后端。委托范围内所有规则默认生效。按[操作手册](refactor-cli.md)创建新修订。旧版封存、失败尝试与证据保留在原位置。复用原始观测前核对版本和来源，禁止直接改旧记录的版本号。

## 十项强制规则

| 序号 | 执行点 | 自动阻断条件 |
|---|---|---|
| 1 | G03–G05 字段 | 专项或基础样本的接受结论与同一字段上可计算的约束冲突，或缺少原生规则判据 |
| 2 | G05–G14 终态 | 普通用例、请求成功或失败路径、响应探针的实际返回不满足对应终态模型，或与独立预期不符 |
| 3 | 各门收件 | 把门、交付角色、操作、普通用例、字段坐标、规则、指标、候选要素或未知 ID 当成可延期义务 |
| 4 | 原始记录 | 文件内多行、缺行、重复键、跨轮混用，或依赖回执、差分、终态读回无法逐例关联 |
| 5 | 各门收件及 G16 | 交付字段缺失、类型不符、引用与实测不符、覆盖对象缺失、复核与原件不一致或交接文档失真 |
| 6 | G16 资格 | 未决项和阻断项不一致，旧项被遗漏，或有未完成事项仍申请就绪 |
| 7 | G03 来源 | 组合模式有歧义、原生事实缺少锚点、无体依据未确认、长度单位不明 |
| 8 | G07 变异 | 跨规则复用调用、对照双方制品相同、变更对象不符、子运行或制品清单不完整 |
| 9 | G05–G14 反例 | 同环境正例缺失、目标未改变、其他输入变动、单项反例混入其他失败、冲突优先级缺证 |
| 10 | G00–G16 批次 | 历史调用被重用，或修订、候选、环境、样本、判据、运行和封存链不一致 |

可计算事实由检查器复算。实际含义、来源真实性、原生验证器的正确性和复核人身份依赖项目方控制的采集与审批渠道。生产流水线必须保护策略、原始采集和摘要，禁止让被验程序自行批准。无法取得证据时报告受阻。

## G00 与 G03 的输入

`history.json` 在独立策略端按过去的 run_id 登记，初次使用为 `{}`。每项含 revision、version、cases 和 seal。cases 以用例 ID 映射到历史结果，seal 为旧封存摘要。失败和重试保留各自编号。旧记录进入 case_history，eligible 为假，禁止抵扣本轮义务。更换候选或范围后另开修订并重算。历史与未来登记表纳入首门摘要。

`future.json` 仅登记尚未立项的义务。键必须以 `future/` 开头，值是说明。延期时另按[独立复核规范](assurance.md)提交 deferred.json。无延期时两表均为空对象。当前工作未通过则交接阻断事项和恢复条件，不允许重命名成交付范围外的任务。

OpenAPI 3.0/3.1 支持本地引用、无冲突 allOf、仅含互斥简单类型的 oneOf 和 anyOf。无法保真展开的条件、递归、带类型的动态映射及自定义验证器使用[原生导出](field-rules.md)，逐路径登记约束、定位、参数和正反分支，另取独立发现清单。响应路径用 `$` 或 `$/...`，数组项为 `*`。普通 HTTP 响应省略 content 时，x-no-body-basis 必须可定位，例如 `handler:42`。长度单位限 codepoints、bytes、utf8、utf16。正则和格式声明使用完整运行时对象。

## G05 与 G06 的输入

1. 每个字段样本按[判定报告](assurance.md)记录。每行额外带 native 和 control。检查器复算类型、必填、枚举、常量、精确数值界限、倍数、长度、集合唯一性、闭合对象、简单字面模式等。未内置的原生条件由独立引擎报告。在 native 以 `digest([slot, constraint, [], present, value])` 为键，值为该条件的布尔实测，缺失和多余均阻断。没有此类条件时填 `{}`。overflow 样本另在 context.range 填判据中的数值下界与上界。
2. 接受时 control 为 null。拒绝时填 positive、rule、peers、code。positive 指向同坐标同环境的已接受用例，rule 是本次目标规则 ID，code 是准确的错误码。保持其余字段和运行前提不变，放入 input.context，peers 为去除场景标签 condition 与冲突说明 conflicts 后的 context 摘要。只改变目标的存在性或值。优先级组合使用独立分支，不能替代单项反例。
3. G06 的外部 `case_oracles.json` 按普通矩阵用例 ID 建表，范围为有操作契约的非字段用例。每行含 case_sha256、outcome、emission、basis、reviewer，摘要覆盖包括 gate 的完整矩阵行。无适用行时填 `{}`。停用探针仍按 G06 矩阵验证不可达及副作用。
4. emission 含 document 和 metadata。无体用空对象，有体用 `{"value": ...}`，显式 null 不能代替无体。声明无响应时两项均为空对象。多种媒体必须用 metadata.media 指定所选模型。状态段或 default 在 metadata.status 记录实际三位状态码字符串，按具体码、区间、默认的顺序匹配。声明响应头时在 metadata.headers 放完整映射。原生响应条件在 metadata.native 记录，键公式中的空数组替换成实际索引数组。验证所有数组元素和必需子字段。负向响应变异只隔离被测坐标，其他位置继续检查。

摘要函数为 scripts/gate_checks.py 中的 digest。对象按键排序，以标准库 json.dumps 的默认分隔符、ensure_ascii=False、allow_nan=False 编码为 UTF-8 后计算小写 SHA-256。文件摘要直接使用原始字节。

## G07 到 G14 的运行证据

- 每个实际可拒绝的字段对照独立执行 original 和 mutant。保留[执行记录](assurance.md)以及 `evidence/mutation-runs.json`。后者含 run_id、version、invocations、artifacts。invocations 按唯一子调用 ID 收录原始执行行和 side、changed。原版 changed 为空数组，变体仅列对应规则 ID。artifacts 按制品摘要映射到 changed。批次可共享原始制品，调用编号不能共享。
- G08–G14 每条原始记录带 `binding = digest([revision, version, run_id, id, input, environment, variant])`。前者为项目修订，version 和 run_id 取当前观测，其余取计划行。各次调用导出独立日志，原始键集与本文件负责的用例集合一致。多余尝试先定位、保留、归类后在新修订重跑，不准删除失败记录换取通过。
- 普通契约用例记录 outcome 和 emission。字段用例记录 emission、control、trace_id、chain_sha256，响应探针额外记录 output。original、变异、实际返回和独立读回分开保留。只有符合冻结义务并独立复验的执行才能计入通过。

## 各门的 87 项交付验收

G14 的[发布终验与演练报告](release.md)按两轮原始证据、独立账本、恢复指标和 45 项检查强制验收。收件复建全部 55 份文件与交接包。

G13 的 [专项质量报告](quality.md)将冻结计划与实测原件关联，逐步复算全部统计和窗口。收件时逐字节核验 50 份材料及独立交接包。

G09 增加 [implementation-report](implementation.md)。按 G04 全部批次独立复验，末批覆盖完整冻结全集。仅至 G09 的 G16 可运行包核对 implementation-kit.zip 的完整摘要。

G10 增加 [integration-report](integration.md)。重放实物观测、历史样本、恢复、全部冻结用例与独立见证。逐字节复算 35 份材料和包含 19 个脚本的 integration-kit.zip。G10 收件后的 G16 可运行和发布包使用该包的完整摘要。

G11 增加 [comparison-report](comparison.md)。逐例重算旧端参照、候选回归、差异、批准变化、记录归属和反向索引。独立复核 30 项检查、40 份文件、22 个脚本及 comparison-kit.zip。

G12 增加 [consumer-report](consumer.md)。按独立范围复算调用方、原始制品、身份、顺序、逐键读回、累计回归与 35 项指标。逐字节核对 45 份文件及含 25 个脚本的 consumer-kit.zip。

G08 增加 [pilot-report](pilot.md)。按独立范围复算所有试点资产。G16 对 pilot 委托的 startup 按完整 pilot-kit.zip 摘要核对，在空目录展开并启动。

G00–G03 按[项目分析与四类图验收](analysis.md)执行。原有 15 个分析角色之外，G03 的 project-analysis 强制关联两份辅助 Skill 的方法、G01 索引、逐操作模型、报告摘要与独立复核。G16 交接包必须包含已通过的报告原文。

G04 必须按[第二阶段方案验收](refactoring-plan.md)交付 refactoring-plan。按已封存模型中的目标模块核对 architecture.responsibilities，按批次 ID 核对 waves.wave、entry 和 exit。独立复核具体设计、任务可行性、验收和回退。缺少模型、八类图、追溯关系或独立材料均阻断，G16 只回收验收通过的全文。

G05 按[第三阶段规范](api-contract.md)收取 api-contract。正文、图、OpenAPI、对照、覆盖率与追溯矩阵都须可从独立范围和封存模型复算。复核人确认原生行为与每项批准的变化。收件复扫源码。

G06 与 G07 按[第四阶段验收](test-design.md)收取 test-suite 和 test-design，合计十一项交付。分别重建执行资产和最终规范，核实上游摘要、原生适配器、逐用例复核、比较器变异与属性试验。G16 仅交接已通过的规范正文与设计覆盖率。

用 `python -B scripts/refactor.py catalog` 查看各门分工。每门的 plan、interim、final 依次封存后，先填 collect.json 的收件人、复现动作、下一步、未决项和阻断集合，再用 `python -B scripts/refactor.py preview <记录目录> G00` 查看本门事实，门号换成当前门。非默认任务带原来的 --task 和受控 --policy。preview 不会写文件、签字或封存。

[交付规则表](deliverables.json)的每个 checks 键对应 content 的一个必填字段。fields 给出全量字段，requirement 给出验收要求。具体取值见 [deliveries.py](../scripts/deliveries.py)。

| 规则 | 必须交付 |
|---|---|
| @ 开头 | 使用计划、矩阵、原始实测、受控输入、前序封存或回收表逐值复算。值和类型严格一致 |
| # 开头 | 按 preview 返回的每个 ID 分别填写 finding 与 basis，缺项、多项和重复项均失败 |
| rows、list | 逐行提供 id、finding、basis。rows 至少一行，list 在确实没有事项时可为空。结论和依据不得相同 |
| text、hash | 有实际含义的文本，或对应材料的小写 SHA-256。占位文字不合格 |
| boolean、number、zero | 布尔值、正数、必须为空的未解决项数组 |

每一角色的 source 指向交付物之外的原始复核记录。以角色名为键，每项含 run_id、anchor、observations。run_id 与本门 final 一致，anchor 定位原始证据，observations 覆盖全部非 @ 内容并保留原值。受控 `accept-Gxx.json` 逐角色给 reviewer、basis、source_sha256、content_sha256。复核人独立于计划 owner，前一摘要取 source 文件字节，后一摘要取完整交付条目对象，含 gate、scope、version、cases、source、content。仅在确认原件后批准。缺角色、缺字段、错误版本或事后替换均阻断。

## G16 实物回收

1. G16 终验前用 `python -B scripts/refactor.py bundle <记录目录>` 生成 JSON，按 UTF-8 保存为 documents。包含项目、前序门索引、已收件角色的完整内容、用例历史和已冻结的 API 文档。G16 自身五项在 collect 时独立验收，避免循环引用。中途停止也要提交已完成部分与缺件清单。
2. 在干净目录重新打开 documents，解析后逐值对照。checks.documents.log 指向本次真实读回的 JSON，含 revision、file、contents、roles、run_id。分别填交接修订、文件字节摘要、解析对象摘要、前序已收件角色总数和 G16 终验运行号。其余文件按[交付等级](refactor-cli.md)实测。
3. 封存 collect 后重跑 report，核实摘要、全部未决项和 ready_for_release。即使 G16 收件成功，任何阻断项或失效门仍禁止就绪。G14 不授予上线权限。

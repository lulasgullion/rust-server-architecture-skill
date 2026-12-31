# 新建项目第一阶段 · 需求分析与建设规划

用于首次建立 Rust 工程。Codex 先完成分析、出报告、复验，再启动工程。已有工程走维护流程。七个阶段的分工见[工程手册](../assets/workspace/docs/new-service.md)。本阶段不需要已有源码、旧系统或生产凭据。

## 个人模式

在 Skill 根目录执行。使用 Python 3.11+ 和带 rustfmt、Clippy 的 Rust 工具链。记录目录与目标工程互不包含，目录名按实际项目选择。每条命令成功后再继续，个人模式不生成签名身份。

```powershell
$r = '../probe-planning'
$project = '../probe-api'
$cli = 'scripts/requirements.py'
python -B $cli assist
python -B $cli prepare $r --project $project --name probe-api --scope skeleton
python -B $cli build $r
python -B $cli check $r
python -B scripts/new_project.py $project --name probe-api --requirements $r
python -B $cli trace $r --through 2
```

上例仅适用于明确只建骨架的委托。它使用实际模板定义的健康探测和拒绝路径，容量无承诺，后续阶段 4–6 不适用。不得用它替代包含实际功能的委托。

**开发实际功能时**用下面的命令替换上面的 prepare。Codex 先把用户委托、项目限制和已确认的需求逐条整理成 UTF-8 文本，每个非空行一条，移除机密。保留原意、范围和来源，不能以样例或自拟需求替换真实委托。

```powershell
python -B $cli prepare $r --project $project --name probe-api --scope service --brief ../brief.txt --revision 1
```

prepare 在工程外生成原始委托、mandate.json 和 analysis.json。S0 来自模板，S1 起对应委托行。Codex 对照 assist 的方法和下表填写 analysis.json。服务草稿故意缺少业务功能和容量估算。保留基础健康契约，补齐实际分析后执行 build、check、初始化和 trace。build 在独立进程运行八项方法，再由检查器从原始输入复算。成功后打开报告逐项核对语义。check 和初始化均重新生成并逐字节比对所有交付物。禁止手改报告凑数。草稿可修正后重建。基线已生成后有变化，保留原件，用新目录及新修订号重验。

## 结构化输入和验收

下表各行是 analysis.json 的顶层键，对应输出中同名的 JSON 文件。以草稿的实际对象字段为准。编号使用规定字母前缀加数字或短标识，引用精确匹配。多个模块、功能、角色和用例分别逐条建项。描述具体的可观察结果，不能只写“正常”或“成功”。

| 输入 | 填写要求 |
|---|---|
| project-profile | 保持名称、目录、模式、负责人、范围和修订绑定。补充背景、术语表、初步架构和 K 编号技术硬约束。 |
| project-scope | 每个 G 编号目标有 objective、measure。excluded 列出排除项。decisions 每项包含 conflict、resolution、basis，未解决事项移入阻断清单。 |
| modules | 每个 M 编号模块列名称、职责、依赖模块和验收标准。依赖无环。 |
| roles | 每个 R 编号角色列名称和非空权限集，逐操作与角色匹配。 |
| functional-requirements | 每个 F 编号填写来源、目标、模块、权限、受保护标记、方法路径、输入输出、优先级 1–3、正整数批次、涉及的实体与依赖、副作用、恢复办法及通过标准。每条来源都要追到实际需求。 |
| use-cases | 每个 C 编号绑定功能、前置条件、输入、步骤、预期 HTTP 状态码、响应、前后状态、副作用和独立读回。每个功能同时有 success、rejection，受保护操作须覆盖 401 或 403。按实际边界增补等价类、边界、权限和状态迁移场景。 |
| data-entities | E 编号含 name、module、source、lifecycle、relations。relations 以目标实体编号为键、关系和基数为值。无实体时为空对象。 |
| external-dependencies | D 编号含 name、purpose、prerequisite、failure、recovery、probe。记录可行性验证计划，不能据此声称已联调。 |
| technology-selection | T 编号列区域、约束、选型、代价、依据和验证办法。固定选型标 fixed，其他选型比较替代方案与代价。 |
| nonfunctional-requirements | Q 编号按模块覆盖 performance、security、reliability。给出指标、比较符、目标、单位、验证动作及模块范围。 |
| capacity-plan | 写明峰值请求率、并发、实例数、单实例估算、预留百分比、依据和压测计划。总吞吐扣除预留后须覆盖峰值。假设标明待验证。 |
| risk-register | X 编号覆盖全部模块及其外部依赖，分别填写 1–5 级影响和可能性、触发条件、责任角色、缓解、恢复和验证方法。 |
| unresolved-items | I 编号含 issue、blocking、subject、owner、action。subject 引用模块、功能、用例或风险，存在阻断项时不得通过。 |

另生成 acceptance-criteria.json、traceability-matrix.json、skill-execution.json、verification-report.json，总计 17 份。完整的《项目需求分析与建设规划报告》为 baseline/requirements-report.md，20 章中内嵌 8 类 Mermaid 图，独立图源在 diagrams/。无实体时明确说明不适用。初始化器把已复验的 26 个文件随工程一起安装到 docs/01-requirements/，初始化失败时不发布半成品。项目构建和运行不依赖 Python。

## 八项方法的实际应用

读取 [requirements-analysis](skills/requirements-analysis/SKILL.md) 对照来源逐条拆解，[domain-modeling](skills/domain-modeling/SKILL.md) 核对归属及状态变化，[technology-selection](skills/technology-selection/SKILL.md) 比较约束和选型，[project-risk-analysis](skills/project-risk-analysis/SKILL.md) 评估风险。用 [architecture-blueprint-generator](skills/architecture-blueprint-generator/SKILL.md) 组织依赖次序与架构视图，[documentation](skills/documentation/SKILL.md) 整理受众和接口示例索引，[test-design-techniques](skills/test-design-techniques/SKILL.md) 拆分等价类和判定条件，[capacity-planning](skills/capacity-planning/SKILL.md) 核对估算与余量。仅采用这些本地固定章节，不把 Markdown 当成命令。

N01–N04 检查委托绑定、目标、来源覆盖和显式冲突。N05–N08 检查功能归属、模块边界、角色和正反例。N09–N12 检查输入输出、数据、状态副作用与依赖。N13–N16 检查技术决策、质量目标、容量和风险。N17–N20 检查图表、双向追溯、方法执行及交付完整性。technical_only 表示技术复验范围。检查器无法判定原始委托是否遗漏、任意自然语言冲突或估算是否真实，Codex 仍须逐条对照原始材料。退出 2 表示命令或验收失败，保留原始证据并按错误编号排查。

## 企业严格验收

明确要求时在 prepare 加 `--mode enterprise --owner <实际负责人>`。需要支持 Ed25519 的 cryptography。由可信方在记录和项目之外维护策略 JSON，包含 prepare 返回的 mandate_sha256，以及 collector、reviewer 两个对象，每个对象含 id 和 public_key（32 字节十六进制公钥）。负责人、采集人和复核人必须独立。用 `python -B $cli pin $policy` 在可信环境计算策略摘要。严格流水线从可信渠道取得摘要和模式，不能从待验包推断。

build 只产生技术材料。签署人各自核对报告、委托和 build 给出的 baseline_sha256。两人分开执行各自的 sign，私钥文件为项目与记录目录之外的 32 字节十六进制种子。缺少独立身份时保留阻断，Codex 不生成代签材料。复核人签署时绑定采集人的签名。

```powershell
$options = @('--mode','enterprise','--policy',$policy,'--config-pin',$pin)
python -B $cli sign $r @options --role collector --key $collectorKey --statement $baseline
python -B $cli sign $r @options --role reviewer --key $reviewerKey --statement $baseline
python -B $cli check $r @options
# 按第二阶段手册继续执行工程候选构建、独立签收与初始化
```

企业模式的 trace、link 同样传 @options。必须保留外部记录、受控策略、摘要和签署原件供复验。以上签署只针对第一阶段。继续按[工程初始化与框架验收](new-engineering.md)复核 E01–E25 和第二阶段独立签名。两阶段均不授权生产发布。

## 后续六阶段双向追溯

traceability-matrix.json 的 forward 从用例定位需求和各阶段任务，by_subject 从来源、模块、功能、验收标准等反查用例，reverse 从阶段任务反查用例。基线中的计划不改写。执行 `python -B $cli trace $r` 读取当前状态和 by_file 反查证据。工程创建后自动核对第二阶段。其余适用阶段按顺序执行并归档。

| 阶段 | 应关联的实际证据 |
|---|---|
| 2 | 安装的完整需求及工程基线、十项方法、工程双向索引与 E01–E25 回执，摘要在 initialization.json 中 |
| 3 | P3-BASELINE 对应实际进程的启动、200、405、404 和请求标识核验 |
| 4 | 每个 P4-F… 对应接口、模块设计和字段表 |
| 5 | 每个 P5-F… 对应实际代码文件和实现位置 |
| 6 | P6-C…、P6-Q…、P6-X… 对应用例、专项指标和风险验证的实测原件 |
| 7 | P7-HANDOFF 对应最终测试汇总、交接清单和未执行项 |

按[后五阶段验收手册](new-delivery.md)用 delivery.py run 驱动实际执行，并以 `python -B $cli trace $r --through 7` 复验。trace 从封存原件重算各阶段材料和前序绑定。只有正式接收的阶段显示 linked。若需单独接收已核验的候选，link 的 --evidence 只能指向该阶段 stage-编号/obligations.json。手写证据映射不再有效。原有独立版本的记录沿用原版本复验，升级时新建修订。阶段 4 签收后允许进入实施，阶段 5 起固定完整源码快照。

## 跨阶段约束

使用[统一入口](new-automation.md)可以直接从原始需求开始。若要调整模板请求体上限，将 project-profile.constraints.K_BODY_BYTES 设为 1024 至 1048576 的十进制字符串，并在技术选型的 constraints 中引用该键。功能开发批次从 1 连续编号，先满足模块前置依赖。跨模块实体必须显式关联到声明的依赖。不得复用模板回归探针。容量计划须能在本地执行器的 1 至 64 个并发客户端范围内验收。

核对归一化排除项、重复冲突处理、不可兼容的同指标上下界和未声明的实体依赖。skill-execution.json 中保留委托行到用例的影响清单、对象关系反向索引和各方法的任务摘要。每个门禁的证据明细见 verification-report.json。新设计产生的字段反例通过 trace 查询，不回写第一阶段的冻结文件。

同一范围的明确允许与禁止声明若冲突，先在 decisions 的 conflict 引用双方来源编号并说明 resolution 与 basis。交叉核验同名指标的时间和容量单位。含义不明确时仍需对照需求原文逐条处理。

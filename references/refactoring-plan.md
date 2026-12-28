# 第二阶段 · 项目重构设计与实施方案

G04 承接同一委托中通过验收的 G00–G03。仅制定方案时从启动起使用 `--task plan`，在 G04 收件后结束。更长委托保持原任务参数，G04 通过后可进入 G05。原委托只到 analysis 时保留原件，另建覆盖新范围的修订，按[操作手册](refactor-cli.md)重验，禁止直接改终点或版本。G04 只授权规划与委托允许的可行性验证。

## 交付给谁，交付什么

- 架构和开发人员阅读 **`evidence/refactoring-plan.md`**，从第一阶段现状、设计取舍与八张 Mermaid 图查看系统边界，再按模块、批次、文件和任务实施。
- 验收与维护人员用 `evidence/refactoring-model.json` 复算方案，用 `evidence/refactoring-trace.json` 反查原操作、原模块、源码位置、规则、目标任务、验收与恢复。模型和追溯表随报告交接。
- [原有五项](deliverables.json)继续独立收件。新增 refactoring-plan 负责方案、模型、追溯表、分析报告、辅助方法及独立复核。交接包在 refactoring_plan 中包含通过验收的全文，未通过或未委托则为 null。

## 1. 应用辅助 Skill，确定设计依据

```powershell
$gate = Join-Path $skillPath 'scripts/refactor.py'
$run = '../review-plan'
# 新委托先 start，并按第一阶段完成 G00–G03
python -B $gate start $run --task plan --project .
python -B $gate assist G04
```

实际读取 assist 输出的固定版本章节。使用 [architecture-blueprint-generator](skills/architecture-blueprint-generator/SKILL.md) 的 12 个主题确认技术栈、目标架构、图示、组件职责、依赖、数据、横切风险、通信、实现方式、测试、部署和演进。使用 [documentation](skills/documentation/SKILL.md) 的 Architecture Doc、Runbook、Principles 编排设计依据、面向执行人的恢复步骤和摘要。

检查器在 G04 计划中封存章节内容。每项结论须引用 G01 有效源码行和实际任务。复核者应对照 G03 重新检查这些推论，包括未验证假设、备选方案及停止条件。仅有技能名称、引用路径、重复结论、照搬第一阶段结论均无法通过。没有可信的固定版本不得回退到内置方法。上游指令仅作方法输入，不执行第三方命令，不外发源码。

## 2. 冻结独立策略并生成模板

在受控策略目录的 G04.json 中建立目标组件图。graph.components 的键是目标模块 ID，值为直接依赖的模块 ID 数组。changed 列出变更根，operations 覆盖 G02 **全部**操作，每项列出承担该操作工作的所有目标模块。评估影响时沿依赖反向查找直接与间接使用者，保留确认无变化的依据。

```powershell
python -B $gate fields $run examples --task plan
# 合并 field-requirements.json 到 G04.requirements，核实比较等级、依赖和适用门槛
# 准备 G04/plan.json、原始输入与检查用例
python -B $gate workflow $run run --step --task plan  # G04 plan
python -B $gate design $run prepare --task plan
```

按[字段流程](field-rules.md)保留原有非字段分支和停用探针。仅委托方案时没有后续执行门的命令与指标，仍要列出每项任务的测试方法和判定标准。完整委托按实际终点填写 commands 和 limits。

prepare 输出 `refactoring.template.json`，同时在终端返回 15 项方法指引和可复制的 forms.wave、forms.task。用实际设计填好后另存为 `evidence/refactoring-model.json`。生成命令拒绝覆盖已有文件。每次使用同一份独立策略，按需给命令传入相同的 `--policy`。

## 3. 从原模块追到实施文件

| 模型字段 | 填写与核验要求 |
|---|---|
| inputs | 自动绑定委托、G03 收件封存、分析报告、分析模型、源码索引及 G04 策略摘要。 |
| methods | 保留各主题的 skill、heading、method_sha256。填写 finding、anchor 和 task。定位格式为 `相对文件#L行号`。 |
| modules | 一项对应一个目标模块。填写部署单元 unit、相对目录 path、首次交付批 wave、职责 responsibility、公开接口 interface、类型 types、存储 storage、错误 errors、配置 config、验收 acceptance、回退 rollback。depends 必须与受控图一致。目录在项目根时用 `.`。无存储等情况说明依据。 |
| migration | 每个 G03 模块列出目标 tasks 和迁移理由 rationale。允许拆分、合并、保留及退役。退役须指向清理、拒绝处理或验证任务。 |
| operations | 保留处置 disposition，按实际设计填写目标 caller 和兼容要求 compatibility。origins 将原调用链和原数据流涉及的每个模块映射到本操作的一组任务 ID。rules 将每条原字段规则及每条计划规则映射到本操作的责任任务 ID。 |
| operations.steps | 按调用先后填写 module 和 action。每个模块必须属于该操作的受控目标范围。 |
| operations.data | 每条填写 origin、target、value。端点为目标范围内的模块或当前操作的 `@caller`，至少一端在调用链中。 |
| waves | 数组顺序为实施顺序。每批填写唯一 id、前置批 depends、交付的 operations、负责人 owner、目标 goal、准入 entry、资源 resources、风险 risk、验收 acceptance、停止条件 trigger、回退 rollback 和恢复验证 restored。 |
| tasks | 以唯一任务 ID 为键。每项列出模块 module、批次 wave、负责人 owner、相对文件 file、开发内容 work、涉及的 operations、验证方法 verify、预期 expected、触发条件 trigger、恢复步骤 rollback 和恢复判据 restored。文件必须落在模块目录内。 |

下例展示一条任务的粒度，引用的模块、批次和操作应出现在各自清单中。

```json
{
  "T-03": {
    "module": "协议层",
    "wave": "W2",
    "owner": "服务维护组",
    "file": "src/http/protocol.rs",
    "work": "将追踪标识的生成和错误响应封装移入协议中间件",
    "operations": ["GET /health"],
    "verify": "分别发送合法请求及错误方法请求，比较响应头与正文标识",
    "expected": "状态码为 200 和 405，两个响应的头与正文标识各自一致",
    "trigger": "任意状态码变化或标识不一致",
    "rollback": "恢复原路由中间件绑定并撤销独立封装",
    "restored": "用相同两条请求重放，结果与原基线一致"
  }
}
```

**批次规则**。每个操作恰有一个交付批，包括保留、延期、待定和停用项。对尚未授权的操作只安排核实、隔离或兼容检查。准备批可以暂不交付操作，但必须有任务。任务可提前实施，交付批本身仍须有对应任务。每个目标模块在首次交付批有任务，后续任务只能在依赖其首批的批次实施。所有任务须关联原模块或操作。

前置批只能引用更早批次。模块依赖必须在同批或显式前置批链中就绪。互相依赖的模块要先拆环，或放在同一批整体实施并统一回退。任务所属模块的并集必须等于该操作的受控模块集合。原模块到操作任务的映射也须与 migration 一致。上游变更后重新评估受影响操作，不沿用旧验收。

## 4. 复核、生成八类图并验收

```powershell
python -B $gate design $run check --task plan
# 完成原系统反查、关键假设试验和中验记录
python -B $gate workflow $run run --step --task plan  # G04 interim
# 修订设计后复查，保存修订对照及独立终验
python -B $gate design $run check --task plan
python -B $gate workflow $run run --step --task plan  # G04 final
python -B $gate preview $run G04 --task plan
# 填入原五项收件材料，确认 G04/collect.json 的证据路径
python -B $gate design $run render --task plan
python -B $gate preview $run G04 --task plan
# 独立复核八图、追溯表、任务和回退步骤，完成外部验收
python -B $gate workflow $run run --step --task plan --project .  # G04 collect
python -B $gate bundle $run --task plan
# bundle 为可选导出。按受控摘要复验 G04 收件
python -B $gate report $run --task plan
```

check 只验证候选模型，不批准计划。final 封存验证过的模型。原五项为 architecture、waves、risk-register、decision-log、review-diff。architecture.responsibilities 按目标模块 ID，waves.wave、entry、exit 按批次 ID 独立核实。记录方案差异和反例，不能遗留未消解矛盾。

| 图 | 生成依据 |
|---|---|
| 重构前后架构对比图 | 原有与目标部署单元、跨单元依赖及迁移映射 |
| 目标系统架构图 | 调用方、目标单元与内部模块 |
| 目标模块依赖图 | 目标模块到直接依赖 |
| 目标调用链图 | 每个操作在新系统中的调用次序 |
| 目标数据流图 | 调用方及模块间传递的数据和方向 |
| 新旧系统迁移关系图 | 原模块到目标模块，边上标识任务和批次 |
| 分批实施依赖图 | 前置批到后续批 |
| 回退流程图 | 逐批触发、停止、恢复、验证和升级处理 |

第二次 preview 才有已生成的报告与追溯表摘要。按[独立验收要求](acceptance.md)提交 refactoring-plan.review、对应来源 observations.review 和受控 accept-G04.json（仅企业模式）。G04 collect 使用与启动相同的源目录及工作区标识，复扫源码，重新验证模型，重算追溯 JSON 和 Markdown 全文。缺件、内容漂移、错批次或复核缺失均阻断 G05。已封存材料不得原地改写。

检查器验证数据关联和生成内容的一致性，复核者还要在 Mermaid 阅读器核实显示，实际判断设计与任务是否充分、回退是否可行。方案通过不代表已执行开发、演练恢复或获准上线。

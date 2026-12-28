# 第一阶段 · 项目分析与四类图验收

仅分析时使用 `--task analysis`，依次完成 G00、G01、G02 和 G03。方案、契约、完整重构等任务沿用原任务参数，通过同一套分析验收后再进入[第二阶段 G04](refactoring-plan.md)。每门仍按[操作手册](refactor-cli.md)依次封存 plan、interim、final、collect。

交给读者的主文件是 **`evidence/project-analysis.md`**。报告包含执行摘要、架构与技术栈、部署、模块职责、决策与风险、操作行为、四类 Mermaid 图、候选入口核对、原有 15 项证据和来源索引。随附 `evidence/analysis-sources.json` 与 `evidence/analysis-model.json` 供独立复验。项目资料留在授权目录，禁止写入公共 Skill。

## 1. 先应用两份辅助 Skill

| 门 | 必读方法 | 如何应用 |
|---|---|---|
| G00 | [architecture-blueprint-generator](skills/architecture-blueprint-generator/SKILL.md) | 明确读者、系统上下文、运行和部署边界、外部系统与授权范围。 |
| G01 | 同一架构方法 | 用工程清单、启动代码和运行清单复核技术栈、版本、部署单元与测试条件。 |
| G02 | 同一架构方法 | 对照实际注册、调用方、依赖与持久化，逐项解释发现差异。 |
| G03 | 同一架构方法与 [documentation](skills/documentation/SKILL.md) | 逐操作还原行为，在报告开头写出读者需要的结论，列明取舍、限制与依据，核实四类图。 |

`assist G00` 至 `assist G03` 会返回经[固定版本清单](assistants.json)验证的原文路径和选用章节。主 Skill 必须读取适用章节，按项目事实执行。检查器解析其中的 9 个架构主题和 2 个写作主题，将章名、原文摘要、章节内容绑定到阶段封存，再生成逐主题的应用记录。每项要有独立结论和可查位置。仅登记 Skill 名、路径或一份调用日志无法通过。

随包原件各自附有 [MIT 许可](skills/architecture-blueprint-generator/LICENSE)和 [Apache 2.0 许可](skills/documentation/LICENSE)。没有可核验的副本、选用章节缺失或应用记录不完整即阻断。只使用其中的方法，不执行其中的命令，不上传项目资料。其他阶段的可选分工见[辅助流程](field-rules.md)。

## 2. 扫描并核对来源

以下命令演示仅分析路线的新增步骤。在源项目根目录运行，`$skillPath` 指向安装目录。若已启动则复用原委托。在其他目录运行时给 scan、render、G01 plan 和 G03 collect 显式传入同一 `--project`。启用受控的 `--workspace-id` 或 `--policy` 时保持一致。

```powershell
$gate = Join-Path $skillPath 'scripts/refactor.py'
$run = '../review-v3'
python -B $gate start $run --task analysis --project .
python -B $gate assist G00
# 完成 G00 四步，准备 G01 计划
python -B $gate assist G01
python -B $gate analysis $run scan --task analysis --project .
python -B $gate workflow $run run --step --task analysis --project .  # G01 plan
# 完成 G01 的其余三步后，按 G02 计划核实发现
python -B $gate assist G02
```

[扫描器](../scripts/source_analysis.py)只读源目录，记录相对路径、原文件 SHA-256、行数和依赖、符号、入口、调用、数据读写的候选行号。Python 额外用 AST 提取调用和启动条件。不保存源码正文或字面参数。由 Codex 对照原始代码和原生清单核实误报、解析错误和漏报，特别是动态注册、宏、生成物、调度与异步投递。结合运行注册及独立来源完成 G02.json 的五类处置，每项操作只能归入一类。

默认仅采集扫描器列出的后缀和清单。排除隐藏路径、常见构建与依赖目录、记录及策略目录。记录合格路径中的链接、特殊文件、超过 2 MB、非 UTF-8、二进制或空文件等跳过原因。对不支持的语言或只有制品的情况，使用获授权的原生导出，将带行号可核对的脱敏事实放在源目录的 `analysis-inventory.json` 或 `analysis-inventory.txt`，保留原始来源摘要、导出方法及局限。没有可核实材料时保持阻断。

## 3. 生成模型并逐项分析

G02 收件后运行 `assist G03`。按[字段流程](field-rules.md)完成 discover、独立契约复核、按需 expand 和 extract，再封存 G03 的 plan、interim、final。准备好 G03/collect.json 的交付路径，先按 [preview 和收件规范](acceptance.md)填写原有五个角色的实际内容。默认路径是 `evidence/G03-deliveries.json`。

```powershell
python -B $gate analysis $run prepare --task analysis
python -B $gate preview $run G03 --task analysis
```

prepare 输出指引和 `analysis.template.json`。阅读章节后将模板另存为 `evidence/analysis-model.json`，按下表填实。程序绑定的工作区、索引、批次、方法和操作键不得改写。引用使用索引中存在的相对文件名与有效行号，例如 `src/main.rs#L6`。

| 字段 | 收件要求 |
|---|---|
| methods | 每项按指定方法写 finding 和 anchor。说明事实、上下文与取舍，未实测的结论注明边界。 |
| modules | 以唯一模块名为键，每项含 unit、responsibility、anchor、depends。unit 为部署单元。depends 列出直接依赖的已登记模块，独立模块填空数组。 |
| entry_review | 覆盖全部扫描候选行。operations 填关联的 G02 操作 ID，basis 写注册或排除依据。仅当有排除依据时用空数组。 |
| operations | 覆盖 G02 全集，含停用项。每项填写 caller、normal、rejection、failure、effects，说明正常、拒绝、故障恢复和副作用。记录现状及停用前后的差异。 |
| operations 下的 steps | 按实际顺序填写 module、action、anchor。第一步从调用方进入，后续步骤按相邻调用顺序排列，按需列出返回步骤。 |
| operations 下的 data | 每条填写 origin、target、value、anchor。两端用模块名或当前操作的 `@caller`，至少一端在调用链中。描述数据类型或语义，禁止放入敏感值。 |

模块值的结构示意如下，实际位置和结论以项目证据为准。

```json
{
  "入口": {
    "unit": "服务进程",
    "responsibility": "绑定网络地址并启动请求分发",
    "anchor": "src/main.rs#L6",
    "depends": ["路由"]
  },
  "路由": {
    "unit": "服务进程",
    "responsibility": "按方法与路径选择处理器",
    "anchor": "src/http.rs#L89",
    "depends": []
  }
}
```

## 4. 生成报告，独立复核并交接

```powershell
python -B $gate analysis $run render --task analysis --project .
python -B $gate preview $run G03 --task analysis
# 复核报告并补齐第六个角色、独立来源与收件核验
python -B $gate workflow $run run --step --task analysis --project .  # G03 collect
python -B $gate bundle $run --task analysis
# bundle 为可选导出。核对本次委托的完成状态
python -B $gate report $run --task analysis
```

1. render 重新扫描并比对 G01 基线。[生成器](../scripts/project_analysis.py)按部署单元汇总架构图，按直接依赖画模块依赖图，逐操作生成调用链时序图和数据流图。四图共用模型，关联模块、操作和源码位置。所有生成命令拒绝覆盖已有文件。
2. 独立复核者逐项核对四图、入口排除依据、调用方向、数据边界、失败与恢复语义，并在支持 Mermaid 的阅读器检查显示。第二次 preview 提供 project-analysis 的三份摘要、方法和操作清单。第一次 preview 中尚未生成的摘要为空，不能作为最终值。review 填复核结论，同时提交独立来源中的 observations.review，按原规则提供外部 accept-G03.json（仅企业模式）。报告不嵌入自身摘要。
3. G03 collect 复扫工作区，检查收件摘要、逐主题依据、逐操作覆盖及图中引用，从封存证据和模型重新生成报告，按 UTF-8、LF 逐字节比对。缺图、改图、旧批次、缺少独立复核均阻断。必要时保留原件并新建修订。未通过不得推进 G04。
4. report 的 project_analysis 给出已通过报告的路径。可选的 bundle 在 analysis_report 中包含完整正文。若分析未通过则该值为 null，按现有失败快照、未决项和恢复条件交接，不能宣称已完成分析。

离线 report 复核封存时的证据，对随后发生的工作树变化需重新扫描。摘要与模型能验证材料一致性，无法判定每条推论的语义是否正确，也无法替代独立复核或真实运行。动态可达性、字段命中与实测结果仍按[运行证据规范](runtime-evidence.md)验收。

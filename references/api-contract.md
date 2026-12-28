# 第三阶段 · 项目 API 接口与行为契约规范

G05 接收同一委托中已通过验收的[现状分析](analysis.md)和[重构方案](refactoring-plan.md)。产物描述拟实施的接口与行为。实际路由可达、状态读回、双端等价和发布资格由后续门禁另行核实。只委托契约时从启动起带 `--task contract`，G05 收件后结束。完整重构保持原任务。历史分析或设计委托要扩展时，保留原件并另开修订。

## 1. 实际采用辅助 Skill

先执行 `python -B $gate assist G05`。仅当所有旧版和目标操作都不涉及 HTTP 时，可在查看说明时加 `--non-http`。按以下方法逐项处理当前工程。

| 辅助 Skill | 必做工作 | 留存依据 |
|---|---|---|
| [documentation](skills/documentation/SKILL.md) | 用 Principles 写范围和读者摘要，用 API Documentation 整理输入输出、错误及示例，用 Architecture Doc 核对八图，用 Runbook 说明拒绝、恢复与重试 | 四项方法各绑定一个操作、G01 索引中的文件行号与不同的具体结论 |
| [openapi-spec-generation](skills/openapi-spec-generation/SKILL.md) | HTTP 必需。核对 3.1 结构、生成方式、凭证和可空语义、复用及示例，再按[本地模板](skills/openapi-spec-generation/references/details.md)复核参数与各状态报文 | 五项方法都须引用 HTTP 操作。用 operationId 和字段位置重新提取核对 |

检查器依据已冻结协议和请求行选择方法。计划锁绑定实际读取的章节、文件摘要和独立范围。模型校验拒绝缺件、错版本、错主题、重复结论、无效定位或错用协议。Codex 须逐项对照原文、源码与运行证据复核结论，企业模式另由独立复核人签署。检查器无法仅凭文字确认操作者理解了原文。内置 OpenAPI 主文件保留固定上游版本，模板依据 MIT 许可改为通用探针，原版和本地摘要见[辅助清单](assistants.json)。不执行辅助资料里的命令。

## 2. 冻结范围和独立差异

以下 PowerShell 片段沿用[操作手册](refactor-cli.md)的变量，示范仅契约任务。全程沿用启动时的任务、策略目录和工作区标识。先按[字段规范](field-rules.md)补全样本、独立判据、原生事件和对外输出。

```powershell
python -B $gate assist G05
python -B $gate fields $run render --task contract
python -B $gate contract $run scope --task contract
# 由独立来源复核范围模板，写入策略目录的 contract-scope.json
python -B $gate contract $run diff --task contract
# 审核每项变化，填好 approvals 和原有 G05 计划
python -B $gate workflow $run run --step --task contract  # G05 plan
python -B $gate contract $run prepare --task contract
```

`contract-scope.template.json` 以 G02 全集为分母。逐项填写 operations 下的 anchor、basis、baseline 和 target。anchor 形如 `src/router.rs#L18`。保留证据中的真实协议和入口。HTTP 使用大写方法、一个空格和路径。RPC、事件和批处理保留原生标识，说明确认点、重放、选取条件和检查点。消息示例使用原生投影。

- **旧版**的非停用操作从 G03 的 api.json、字段清单和来源提取。不得手动修改这些基线。另从调用者、绑定、序列化与受控读回补齐历史行为。停用项没有 G03 活跃模型，须由独立证据补齐旧入口与行为。目标仅保留拒绝场景，前后状态相同且 effects 为空。
- **目标**按 G04 任务填写。字段沿用稳定 slot，改名修改 at，移除时删除对应条目，新增时使用新 ID。at 是解码后的位置数组，例如 `["path","id"]`、`["header","X-Count"]`、`["body","application/json","items","*","value"]`。原生值以 `["value"]` 开始。无响应体用 noBody，完全没有某个方向时在 absent 写该方向依据。约束、出现条件、类型、默认值、单位、精度、关联、冲突优先级及错误处理都应与绑定器一致。必填与可空分别声明。HTTP 认证用 security 位置的 identity 与 schemes 对照，不把密钥写入样本。
- **行为**填写 preconditions、encoding、ordering、transaction、retry、timeout、recovery。calls 只写真实调用的操作 ID。dependencies 以外部依赖为键，填写 exchange 和 failure，目标并集须等于 G04 依赖清单。没有外部交互时留空并在 basis 说明依据。
- **场景**以稳定 ID 区分成功、拒绝和各类故障。每个启用操作至少一条 success 和一条 failure，覆盖所有 outcomes，每条列出 condition、outcome、status、code、priority、before、after、effects、rules。HTTP status 写具体三位状态字符串，按精确码、范围、default 顺序解析。非 HTTP 留空。用 2xx 表达应用拒绝时须显式设置 application_error 为 true，其他情况为 false。无状态变化填写相同前后态，无副作用填写空数组。rules 引用同一操作的 G04 规则。对单项违规列出 violations，比如 `slot-x/maxLength/0` 表示第一个数组元素超长。无法移植的谓词由受控 predicates 提供同样键的布尔判据，原生证据仍按[独立验收](assurance.md)提供。
- **差异**由 diff 生成 `contract-changes.json`。逐 ID 记录旧值、目标值、绑定摘要、原因 reason、受影响方 consumers、失效条件 expiry、审批引用 approval 和实施任务 task。将已独立批准的条目放入策略 approvals，引用形如 `review#12`。无变更使用空对象。未知差异、缺审批、误用其他操作的任务或修改获批值均阻断。差异对照描述设计预期，后续双端观测单独回收。

## 3. 建模、验证与生成

`prepare` 返回本轮适用方法的原文并生成 `contract.template.json`。将填写后的文件存为记录内的 `evidence/api-model.json`。保留 inputs、每项方法摘要和 target。填写 methods 中的 operation、anchor、finding。每个场景在 examples 填 request、response、anchor、task 和 evidence。task 对应同操作的规则任务。所有例子均须脱敏。下面的配对报文表示首个元素超长时的拒绝。

```json
{
  "request": {"path": {"channel": "alpha"}, "body": {"application/json": {"items": ["abcde"]}}},
  "response": {"body": {"application/json": "TOO_LONG"}}
}
```

实际填写时每个场景必须独立提供成对报文。请求中可按需使用 path、query、header、cookie、body。响应仅用 header、body。每次只给一种媒体类型。非 HTTP 报文填 `{"value": ...}`，无报文使用空对象，显式空值使用 `{"value": null}`。失败请求准确列出违反的规则，拒绝响应自身必须有效。外部条件导致的拒绝由 condition、code、状态与独立证据说明。敏感字段仅使用脱敏占位和受控原生样例，禁止写入真实凭证。

```powershell
python -B $gate contract $run check --task contract
# 完成真实中验和反例，再独立完成终验
python -B $gate workflow $run run --step --task contract  # G05 interim
python -B $gate workflow $run run --step --task contract  # G05 final
python -B $gate contract $run render --task contract
python -B $gate preview $run G05 --task contract
# 补全独立来源、收件记录与 accept-G05.json（仅企业模式）
python -B $gate workflow $run run --step --task contract --project .  # G05 collect
```

check 和 final 对照独立范围，逐字段检查嵌套数组、必填、显式空值、关闭额外属性的对象、边界和具体报文。失效时按缺口修订，不能通过编辑生成文件跳过校验。生成命令拒绝覆盖已有文件。G05 collect 复扫启动时的源码目录。各阶段的原始验证、反例、独立复核和审批仍必需。

## 4. 必交文件与验收口径

以下文件位于 evidence。检查器校验原有 field-api.md、field-examples.json 和独立判据，并新增以下交付。

| 文件 | 验收内容 |
|---|---|
| api-contract.md | 项目 API 接口与行为契约规范，包含接口分类与分布图、接口调用关系图、接口请求处理流程图、接口交互时序图、数据读写流程图、状态转换图、异常处理流程图、外部依赖交互图。图与表都从同一模型重建。 |
| api-model.json、api-trace.json | 从 G01 定位、G02 注册来源、G03 行为与字段规则，到 G04 原模块、目标模块、文件、批次和任务，再到场景、样例及用例。字段用例保留冻结 ID，普通分支按操作、规则、环境、变体与 G06 对接，不能提前声称已执行。 |
| openapi.json、openapi.yaml | 仅 enable 类 HTTP 操作使用 OpenAPI 3.1.0。生成可读的 YAML 1.2 子集，离线独立解析并与 JSON 和模型核对。重新提取路径、参数、认证、各状态响应及字段约束。非 HTTP 与停用项保留原生记录，纯非 HTTP 不生成这两份文件，对应摘要为 null。 |
| api-compatibility.json、api-compatibility.md | 按操作、字段、规则、状态及副作用列出新旧值，变更项附影响范围和审批。 |
| contract-coverage.json、contract-coverage.md | 接口、请求字段、响应字段、规则、成功示例、失败示例、状态变化、副作用、对照项和任务追溯分别列出分母、覆盖数、比例及缺失和多余 ID。规则区分来源规则与目标约束，状态只统计有变化的场景。零分母显示不适用，未验收显示 UNKNOWN。 |

按[验收规则](acceptance.md)提交 contracts、examples、compatibility-diff、contract-check 和 api-contract 五项。独立工具另验 OpenAPI 结构与报文样例，记录版本、输入摘要、结果和限制。逐一复核八图、协议细节、差异、恢复、原始状态读回与证据。将差异 ID 写入 compatibility-diff.difference。由独立复核人在 api-contract.review 和对应原件中记载结论，确认各文件摘要后提供 accept-G05.json（仅企业模式）。缺件、改图、字段或状态漏列、来源漂移及未经批准的差异均阻断 G06。可用 bundle 导出通过验收的 api_contract 正文与 contract_coverage。停止时仍按实际缺口交接。

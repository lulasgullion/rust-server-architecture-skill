# 通用 API 契约与字段专项验收

同时执行[运行证据规范](runtime-evidence.md)。八项门禁随委托阶段默认启用，旧版记录保留并按新修订重新取证。

必须同时执行[内容验收与执行对账](acceptance.md)和[独立证据与发布资格](assurance.md)，按该页补全来源复核、独立判定、实测事件与回收字段。

本规范补充[字段操作流程](field-rules.md)。操作可以是 HTTP 请求、RPC、消息、文件导入、定时任务或流水线。request 表示输入，response 表示可观察的输出，包括结果事件、错误记录和调用方读回。使用项目自己的状态与应用码。所有命令默认由 Skill 调用，策略由受控来源保管。

## G02–G03 双向盘点与独立复核

先用 G02 确认操作、调用方、版本及处置。逐个比对协议、注册、代码、运行配置、存储、消费者、错误路径与脱敏样本。盘点所有非停用操作，停用操作继续执行原有拒绝与零副作用测试。

| 来源 | 如何记录 |
|---|---|
| OpenAPI 3.0、3.1 JSON | fields.json 中保留 kind、location、file、sha256、environments、semantics 六项。每个操作按 operationId 匹配，自动读取参数、请求体和所有声明的 responses。包括出错状态、默认响应、媒体类型、响应头和无响应体。方法和路由写入字段路径。 |
| schema 或 native | 六项之外加 direction 和 outcome。输入用 request 和空字符串，输出用 response 和非空的状态标识。同一操作可登记多个方向、状态和来源。每层校验明确 location。 |
| 单向或无字段操作 | 在 api.json 的 absent 中逐个提供缺失方向的独立证据。无输入也无输出才使用 none 作为唯一来源。只有输出的操作直接登记 response 来源。HTTP 204 仍是可观察结果，必须验证没有响应体。 |

```powershell
python -B $gate profiles
python -B $gate fields $run discover
```

discover 生成 `api.template.json`。用它定位字段，从独立依据填写外部 `api.json`。操作 ID 必须逐项对应，slot ID 由操作、方向、状态、位置与路径派生。不要改写生成的坐标或用显示名称作主键。来源为不完整的 OpenAPI、无法解析的外部引用、递归模式或组合条件时，先由原生工具解析或转为可追溯的原生规则，保留原始快照。检查器只对提供的独立来源负责，遗漏整份来源须靠注册表、消费者和运行清单交叉发现。

### 操作契约

| 属性 | 必填内容 |
|---|---|
| protocol、entry、summary | 协议及版本、方法和路由或主题、用途 |
| authentication、permissions | 身份、调用方及授权边界，无须认证也要写清依据 |
| idempotency、effects | 重放、重复提交、事务、写入和外发 |
| outcomes | 状态标识到实际含义的映射。有输出时与所有提取的状态严格相等。无输出仍需说明任务终态。 |
| absent | 无此方向时填写到 evidence 下的相对文件路径。文件严格含 subject、direction、reason、anchor。双向均存在时填空对象。 |
| fields | 按 slot 分组的字段契约，包含嵌套层、数组元素、响应头和各状态下的字段 |

### 字段契约

| 属性 | 必填内容 |
|---|---|
| direction、outcome、location、path | 自动核对的方向、状态、来源位置和完整字段路径 |
| label、description | 展示名称与实际含义 |
| types、profiles | 线上传输类型列表与专项类别列表。原生字段没有声明类型时补填实际类型。 |
| presence、default | 必填条件、缺失和显式 null 的区别、默认值及触发方式 |
| normalization、unit、characters | 转换顺序、长度或数值单位、允许字符和禁止字符 |
| precision、relations、preconditions | 精度、舍入、依赖互斥、操作前置状态和权限。没有对应限制时写清已核对的事实。 |
| security | 脱敏、回显及日志约束。密码必须为 secret。其他秘密字段也选 secret。 |
| order、conflicts、error_policy | order 依次列出真实约束名，每项一次。conflicts 指定可能共同失败的组合。error_policy 写明首错或聚合、优先级及错误映射。 |
| basis | 代码版本、定义位置、配置或观测依据 |
| checks | 逐个场景填写布尔值，表示目标契约是否接受。未定值、缺项或额外场景均阻断。 |

检查器根据明确的类型、枚举和格式生成必测场景，例如数组、布尔值和声明为 uuid 的字段。含独立 password 词段的字段仍自动启用密码保护。其他字段名不触发专项。在受控契约的 profiles 中声明额外类别，并由独立来源复核。类型或专项有调整时运行 `python -B $gate fields $run expand`，复核生成的 `api.expanded.json`，把新增场景及判据纳入外部契约。可重复生成到新记录，命令不会覆盖已有文件。无公开响应字段的事件示例如下。

```json
{"subject":"scheduler.tick","direction":"response","reason":"任务只更新内部计数，无返回值或结果事件","anchor":"dispatcher@v2#tick"}
```

## G04–G06 专项场景与用例

G05 同时执行[项目 API 接口与行为契约规范](api-contract.md)，按独立目标范围生成并核验完整规范、图与配套文件。

`profiles` 输出当前机器清单。每个字段检查正常值、缺失、显式 null 和适用的错误类型。字符串额外检查空串、单空格、多空格、全角空格、制表、换行、前后空格、字面量 null、空数组、空对象和 Unicode 文本。实际接受或拒绝取决于接口契约和归一化顺序。长度边界、枚举成员、类型与这些场景分别覆盖，禁止相互抵扣。

| profiles 值 | 补充核对 |
|---|---|
| email | JSON Schema 的 email 和 idn-email 格式，检查语法、本地部分、域名大小写和 Unicode |
| name | 可用名、保留名、大小写、字符、重复 |
| password | 强弱、禁止字符、保留空格、禁止回显 |
| decimal | 零、负数、精度、标度、舍入、溢出 |
| integer | 零、负数、小数、溢出 |
| datetime | 合法和非法日期、时区、闰日、范围先后 |
| id | 标识符格式正确与错误，声明 uuid 时自动启用 |
| reference | 引用不存在、归属不符、无权限，仅在契约明确引用资源时添加 |
| enum | 集合外值、大小写、废弃成员，声明的枚举另测每一项 |
| url | 允许地址、协议、主机、端口、路径、错误格式 |
| file | 大小、数量、扩展名、媒体类型、内容签名、名称 |
| array | 空数组、重复、非法元素、顺序、嵌套元素 |
| object | 空对象、缺属性、额外属性、嵌套和深度 |
| boolean | 真、假、字符串布尔、数字布尔 |

例如，请求追踪 ID 声明为 uuid 时只需要 id。若同一格式用于受访问控制的资源引用，在受控契约中同时指定 id 和 reference。项目特有的格式、前缀、分隔符和组合规则通过 [native 来源](field-rules.md)声明每个分支，并提供独立判据。

完成契约后执行 extract、examples、render，顺序见[门禁手册](refactor-cli.md)。examples 自动生成每条分支和部分固定输入，保留缺失与 null 的区别。原生场景的条件、数据准备及跨字段组合仍由项目提供。

- 每条专项输入的 context.condition 记录前置条件和构造方法。数字、日期、资源引用、文件等依赖实现的操作语义从独立判据、项目原生断言及事件核实。检查器核对固定字面量、适用的类型、部分结构、边界及来源绑定，不凭字段名猜具体阈值。
- 当 format 与 pattern 共存时自动增加 priority。其他联合失败在 conflicts 中登记，例如 `{"lengthAndFormat":["maxLength","format"]}`，expand 增加 priority-lengthAndFormat。样本 context.conflicts 列出同时失败的规则，state.winner 必须为 order 中最早者，轨迹中必须有相同的首个失败事件。跨字段优先级用原生规则另建决策分支。
- expected 必须含 accepted、code、field、normalized、state、effects。state 至少含 outcome、message、readback。outcome 必须来自操作结果表。响应方向的 accepted 表示字段满足该响应契约，即使 HTTP 返回 422，正确的错误体也应通过。readback 应包含实际状态码、终态和允许/禁止副作用的读回。默认值、条件规则和特殊计量以真实原生语义为准。
- 仅允许使用可公开的合成样本。secret 场景要求 context.synthetic 为 true、normalized 为 `[redacted]`、state.leaked 为 false，实测值须一致。禁止把真实密码、签名、访问令牌或敏感数据写入样例和快照。布尔标志不能代替日志审查。
- G05 精确重算接口总表、请求和响应表、规则详情及输入输出示例，并按独立 oracles.json 比对。G06 依据 G04 分母核对每项设计。将项目原生契约、文档、错误映射及证据一起交付。

## G07–G14 执行与原始读回

先在隔离环境做 G07 错误注入。运行门的每条字段事件文件额外含 wire，严格包含 direction、outcome、location、path、mode、present、value。请求方向使用 live。响应正例使用 live，观测真实输出。响应反例仅在隔离环境将错误输出交给消费方或契约校验器，使用 mutation。禁止在生产返回故意损坏的响应。两类结果分别列账，缺少真实正例不能以变异测试补足。

响应字段原始运行日志还需独立的 output，与同条 trace_id 绑定。示例用于响应体 `{"items":[{"ok":true}]}` 中的第一个 ok。

```json
{
  "outcome":"200", "mode":"live", "location":"http",
  "document":{"value":{"items":[{"ok":true}]}},
  "indices":[0]
}
```

document.value 是媒体类型对应的完整脱敏响应体或响应头映射。无响应体时用空对象 document，显式 null 时用 `{"value":null}`。数组通配符按顺序消耗 indices，须与样本 context.indices 相同，不使用数组则填空数组。schema 和以 $/ 开头的原生路径从根读回。原生非路径标识由采集器在 document.value 放入对应投影。独立核对实际值、字段是否存在、状态和运行模式。响应头名需与契约一致。任何项目特有的变换由采集端保留原始证据并说明。

## 按委托范围统计覆盖率

报告 field_coverage.segments 展示各方向、字段、状态和专项分母，executions 下每个门的 segments 列出执行、命中、通过、通过率及缺失 ID。response/live、response/mutation 分开回收，待定结果在设计前记作 response/pending。分组之间可能重叠，禁止将其相加作为总数。总分母按复合键去重。只在适用的终点和已核实来源上报告结论。未取证的整套源码或采集记录的真实性无法由结构检查代替。

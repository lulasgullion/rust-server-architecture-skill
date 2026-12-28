# 独立证据与发布资格

同时执行[运行证据规范](runtime-evidence.md)。八项门禁随委托阶段默认启用，旧版记录保留并按新修订重新取证。

本页与[通用契约](api-contracts.md)、[基础格式](field-rules.md)配合使用。这里的新增字段和检查默认生效。目录由 `refactor.py start` 建立，个人模式由 Codex 依据授权范围与独立实测建立技术策略和复核记录，企业模式由调用方或独立 CI 管理外部策略并签署。两者都须满足下列技术判据。示例均为结构说明，不能作为验收记录。用 `python -B scripts/refactor.py profiles` 查看全部专项。

同时执行[十项验收与数据格式](acceptance.md)。

## 信任边界

先固定委托、代码快照、配置和原始接口清单。按实际协议编写只读发现适配器、独立判定器及执行采集器。不要由一个待测进程从自己的结果复制出所有预期。策略目录和采集任务的写权限应隔离。检查器不执行项目代码，无法证明未接入的路由、隐式语义或报告签发者的真实性。自由文本实际含义须独立复核，改动后重新签认。缺少可信来源时报告 UNKNOWN 或受阻。

- `file` 是记录根目录下 `evidence/` 起始的相对路径，`sha256` 为文件原始字节的 SHA-256 小写十六进制。后文称这两个键为文件引用。
- 对象摘要使用 [gate_checks.digest](../scripts/gate_checks.py)，等价于对 Python 的 `json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)` 的 UTF-8 字节计算 SHA-256。保留默认分隔符空格和原始值类型。对象摘要与文件摘要分别计算。
- 所有方向、状态、条件、版本、身份和媒体均按实际契约冻结。不同条件使用稳定的来源位置、操作键或环境键，不依赖 HTTP。消息的确认、重投与死信，RPC 的操作终态，任务的调度触发与工作执行应分别列明。调度触发不能用手动执行成功代替。

## G02–G04 交叉发现

G02 的 sources 合并后与所有处置逐项相等。G03 执行 fields discover、复核、按需 expand，再 extract。另由独立导出器检查注册、绑定器和序列化输出。对比调用方与实现，向策略目录的 `review.json` 写入每个非停用操作的复核记录。

```json
{
  "probe.read": {
    "reviewer": "contract-review-job",
    "contract": "<api.json 中该操作对象的摘要>",
    "export": {"file": "evidence/discovery.json", "sha256": "<文件摘要>"}
  }
}
```

导出文件格式如下。操作无字段时 fields 留空，仍须提交登记、绑定、序列化和双向缺席证据。未发生的方向在 absent 列出，与 api.json 中的证明一一对应。

```json
{
  "subject": "probe.read",
  "registration": "router@revision#read",
  "binding": "input@revision#value",
  "serialization": "consumer@revision#ack",
  "outcomes": ["ack", "reject"],
  "absent": ["response"],
  "fields": {
    "slot-<计算值>": {
      "anchor": "validator@revision#length",
      "direction": "request", "outcome": "", "location": "message",
      "path": "$/value", "aliases": ["raw_value"],
      "types": ["string"], "profiles": [], "unit": "bytes",
      "environments": ["worker"],
      "constraints": {"type": "string", "maxLength": 100}
    }
  }
}
```

slot 为 `"slot-" + digest([subject, direction, outcome, location, path])[:24]`。每个坐标都要登记，约束值写实际参数，原生规则不重复包裹 parameter 和 anchor。专项由 profiles 单列。别名来自验证器、绑定映射和反序列化声明。导出清单须和契约精确匹配，无法推断的别名由复核者明确专项。G04 以变更依赖图和操作处置冻结全量必测分支，历史取消项另记，不得从运行结果推算分母。

OpenAPI 接受 3.0 与 3.1 JSON 的受支持子集。3.0 的 nullable 需要显式类型，布尔排他界与数值界一同转换。无法无损展开的组合、递归、无约束子字段和其他不能安全展开的定义，必须导出原生事实并用上述独立清单对账。不得单改版本。路径参数和正文的 required 只接受布尔。非空 security 产生身份变体，继续补实际权限矩阵。未列 content 的普通响应必须有已确认的 `x-no-body-basis`，如处理器位置和观测依据。协议明确无体的 HEAD、1xx、204、205、304 例外。未知响应阻断，不能写成无体。

## G05–G06 冻结样本语义和完整预期

每条规则变体保留独立样本、触发前提、原生执行记录、单条决定、最终决定、状态、消息、副作用与读回。条件不同的候选终态拆行，禁止用任一结果成立替代条件判断。字段说明只描述线上类型，内部转换写 normalization。对字符串约束在来源 semantics 对象的 unit 指定 codepoints、bytes、utf8 或 utf16。简写时直接写上述单位之一，未识别的长度单位阻断。非整数边界必须在 semantics 指定正数 step，按精确有理数计算相邻值。小数精度、时区、别名、跨字段和专用正则按项目引擎复核。仅对安全的简单字面表达式做内置匹配。项目正则始终由独立引擎运行。

在 oracles.json 之外，`judgments.json` 保存一个文件引用。无字段用例时该策略为 `{}`。对于每个 G05 用例，原生判定报告均须提供以下各项，缺行、多行、输入变化或判定不一致均会阻断。input 是整个样本对象摘要，branch 与样例中的分支对象一致。predicate 写可追溯的判据位置。matched 表示样本确实触发指定场景，合法样本和反例都要为 true。

```json
{
  "engine": "reference-validator", "version": "2.1", "source": "reference@revision",
  "observations": {
    "F-<分支>": {
      "input": "<样本摘要>",
      "branch": {"subject":"probe.read","rule":"field-<规则>","environment":"worker","variant":"above"},
      "predicate": "length-test#above", "matched": true,
      "decision": {
        "accepted":false,"field":"$/value","code":"TOO_LONG","normalized":"<观测值>",
        "state":{"outcome":"reject","message":"too long","readback":{"writes":0}},"effects":[]
      },
      "events":[
        {"rule":"field-<类型>","field":"$/value","accepted":true,"normalized":"<观测值>"},
        {"rule":"field-<规则>","field":"$/value","accepted":false,"normalized":"<观测值>"}
      ],
      "native":{},
      "control":{"positive":"F-<对照>","rule":"field-<规则>","peers":"<其余输入摘要>","code":"TOO_LONG"},
      "output":{"document":{},"metadata":{}}
    }
  }
}
```

- decision 为完整 expected。局部判定不同于整体结果时填 `state.rule_accepted`，例如长度 4 满足最小 3、违反最大 3。多错误收集器要把按实际顺序拒绝的规则 ID 数组填入 `state.error_rules`，一般短路不填。返回成功码但应用拒绝时须记录 `state.application_error=true` 和真实读回。
- output.document 包含完整脱敏输出，形如 `{"value":...}`。无体为 `{}`，显式 null 为 `{"value":null}`。metadata 是响应头、媒体或消息属性等其余可观察数据。响应头放 metadata.headers，emission.document 始终是响应体。响应头探针另在 raw.output.document.value 给出完整头映射。动态值用预先冻结的确定性映射处理，保留对应关系。数组按从外到内的顺序在 input.context.indices 冻结每个索引。原始响应和预期必须使用相同索引。
- G06 按环境和变体核对矩阵。测试函数共享时分别记录参数实例、断言及证据 ID。同一请求涉及多个字段只给实际到达且有对应证据的目标记功。

## G07–G14 验证真实执行

G07 的每个 control 除原有字段还含 executions，键为 original 和 mutant，分别指向两份文件引用。文件包含 run_id、version、case、input_sha256、rule、artifact、invocation、observed。前四项与对照一致，rule 为规则 ID，artifact 是该次制品摘要，invocation 是独立调用标识，observed 为对应侧数据。制品与调用均须不同，保留原始运行输出，禁止在真实流量中注入。

G08–G14 的 interim 与 final 对每条适用用例执行以下核对。

1. 所有尝试带 binding。字段原始日志追加 trace_id、chain_sha256、emission、control。chain_sha256 是 hits 文件中该用例完整轨迹对象的摘要。emission 与独立判定报告 output 同结构。响应探针还需提供原有 output 的读回坐标、模式及 document。G12 自身的 terminal 仍为操作终态，单独核验。
2. 一次尝试使用唯一轨迹，重试分别采集。每个事件对应真实规则、字段和判定。先请求后响应，按字段顺序检查前序、重复、短路与最终判定。成功不得漏掉末尾规则。专项汇总排在参与规则后。预期事件与实测事件逐项比对。没有实际到达的分支不能用推测补事件。条件链、并行链或重试必须拆为可独立核验的路径，不支持的顺序不得伪造为串行。
3. secret 探针使用合成数据，原始运行还要带非空的脱敏 logs 字符串数组。no-echo 使用至少六字符的唯一合成标记。核对消息、读回、输出、日志和副作用，不把布尔声明当作唯一证明。生产凭据不得进入任何证据文件。

## 各门收件与上线准备验收

每个未决项都填 id、owner、impact、resume、gate、obligations、due、blocking。gate 是来源门，obligations 是非空义务 ID 数组，due 是期限，blocking 必须为布尔。blockers 精确列出所有阻断 ID。存在阻断项时当前门不能收件，后续门受阻。report 保留失败快照和已验收的范围，complete、scope_complete、ready_for_release 均为 false。

非阻断项只能指向 future.json 预留的未来义务，必须在独立的 deferred.json 中逐 ID 预批，每项含 reviewer、basis、issue，issue 为该完整未决项对象摘要。不得将必测门、操作、规则或用例转成未来工作。历史未结项必须原样保留。解决后另建修订记录并保留关闭证据。无延期项时策略为 `{}`。委托终点收件时核对延期登记与各门累计未决项的 ID 集合。生产发布由发布方另行决定。

报告中的 operations、fields、documented、designed_rules、designed 分别展示入口、字段、文档、规则设计和分支设计。执行门另列 executed、hit、passed、complete_ratio、失败与缺失集合。按操作、环境、变体、规则、字段、方向、专项和状态分组。case_history 保留逐 ID 的批次、版本与有效性，denominator 为适用义务集合摘要。来源未核实时保留 UNKNOWN。按确认无义务处理的分母不给百分比。失败时可保留独立核验的命中，不能获得放行分。封存失效后不沿用旧命中。使用 report 按封存链复核当前结论。

## 维护人员复验

从仓库根目录运行 `python -B -m unittest discover -s tests -v`。定位示例可看 [独立导出夹具](../tests/test_refactor.py)、[合成事件与完整流程](../tests/test_fields.py)及[边界反例](../tests/test_assurance.py)。夹具只用于检验工具。目标项目必须使用独立来源与原生采集，不得照搬夹具的自生成数据。

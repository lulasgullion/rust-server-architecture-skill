# 新建项目第三至第七阶段强制验收

优先使用[统一执行入口](new-automation.md)续跑委托、分批验收及恢复。先完成[需求规划](new-requirements.md)及[工程初始化](new-engineering.md)。在 Skill 根目录使用 Python 3.11+。沿用第一阶段的记录目录、项目、修订、负责人和验收模式。Codex 负责填写设计、实现代码、补充隔离观察器、诊断并复跑，按用户委托范围完成。无需个人用户配置审批人。

## 执行

```powershell
$r = '../plan'
$d = 'scripts/delivery.py'
python -B $d assist
python -B $d run $r
python -B $d check $r --through 7
python -B scripts/requirements.py trace $r --through 7
```

- 骨架执行 1、2、3、7，功能服务执行 1 至 7。用 `run --through 3` 限定终点。没有阶段范围时自动推进。run 返回 0 表示达到委托终点，返回 1 表示需要完成响应中的任务，返回 2 表示检查阻断。完成一个任务后继续执行同一命令。check 默认要求已完成第七阶段。用 status 查看当前进度和待签候选，用 check --through 3 单独核验至第三阶段。
- complete-contract 要求 Codex 按原需求补全记录目录的 delivery-plan.json。implement 要求按已冻结的范围在项目里实现功能和测试。sign 只出现在企业模式。仅有待签候选时 status 给出 candidate，不能算作已验收。
- 失败时查 delivery-events-阶段号/ 中的原始原因。先修复，执行 `python -B $d recover $r` 校验前置状态，再用 run 全量复测。前序原件、覆盖范围或已签收的设计发生变化时使用新修订，保留旧记录。恢复不会把失败记为通过。
- 企业模式所有操作附带第一阶段的 `--mode enterprise --policy $policy --config-pin $pin`。每次 build 或 run 得到待签 statement 后，采集人和复核人分别核对原件，再各自在独立环境执行 `python -B $d sign $r --stage 3 --role collector --key $collectorKey --statement $statement @opts` 和对应的 reviewer 命令。阶段号按实际替换，@opts 包含上述策略参数。用 run 复验双签并继续。每阶段绑定签署用途、前序回执和本阶段所有文件。缺少独立身份时保留阻断，禁止代签或降级。
- 运行边界为用户授权的本地工程、回环地址及专用隔离依赖。运行前检查构建脚本、测试、观察器和环境，使用可清理的合成数据。不得传入生产凭据或对真实用户数据做演练。个人记录用于本地一致性校验。需要独立身份担保时启用企业模式。

## 阶段门禁

| 阶段 | 辅助方法 | 执行及阻断条件 |
|---|---|---|
| 3 · S01–S09 | end-to-end-testing、observability-validation、deployment-validation | 读取已验收制品并复验摘要。验证非法配置和端口冲突，在回环临时端口实际调用健康、错误方法和未注册路由。核对状态、正文、请求 ID 唯一性、缓存、媒体类型和 Allow。独立控制台发送中断信号，必须正常退出并释放端口。 |
| 4 · D01–D09 | openapi-spec-generation、api-to-testcase-generator、test-design-techniques、property-based-testing | 冻结模块、字段、端点、测试、改动范围与读回条件。生成 OpenAPI 3.1.0、按用例的测试输入与结果判据、模块与用例映射。拒绝遗漏、重复、无效样例、缺权限场景和字段规则缺口。 |
| 5 · I01–I11 | batch-code-implementation、pilot-test-driven-development、regression-impact-analysis、architecture-conformance-review、pilot-code-review | 清点增删改文件。先在未实现制品上观察新增路径拒绝，再从干净源码运行锁定构建、架构与完整验证，核对测试名与源码锚点，复跑全部场景。保留二进制与完整源码包，任何未声明改动或跳过的测试均阻断。 |
| 6 · V01–V10 | end-to-end-testing、dependency-integration-testing、observability-validation、regression-impact-analysis、performance-testing、load-testing | 同一已测制品启动新进程，复跑全部用例。独立核对实际依赖、请求标识、变更前后状态、副作用和清理。逐项核验质量目标和风险触发及恢复。 |
| 7 · H01–H10 | release-readiness-review、regression-impact-analysis、documentation、reproducible-build-verification、rollback-rehearsal | 重算每阶段原件，从相同源码冷构建并对比制品字节，重跑架构、格式、Clippy、全部测试和真实场景。交付项目、逐文件摘要、阶段报告和交接指南。终验不执行生产部署。 |

## 设计与实现输入

第一阶段的 F1 及 C1、C2、C404 由检查器维护。其他功能和用例的编号与需求基线完全一致。以下片段展示一个公开 JSON 操作的输入结构。实际项目要填写所有编号，示例值须脱敏。

```json
{
  "interfaces": {
    "F2": {
      "module": "size",
      "request": {
        "type": "object", "additionalProperties": false, "required": ["value"],
        "properties": {"value": {"type": "string", "description": "输入文本", "minLength": 1}}
      },
      "response": {
        "type": "object", "additionalProperties": false, "required": ["bytes"],
        "properties": {"bytes": {"type": "integer", "description": "字节数", "minimum": 1}}
      },
      "anchors": {
        "apps/sample-api/src/bootstrap.rs": "size::routes",
        "apps/sample-api/src/modules/size/http.rs": "async fn size"
      },
      "tests": ["modules::size::http::tests::checks_size"]
    }
  },
  "shared_files": [
    "apps/sample-api/src/modules/mod.rs",
    "apps/sample-api/src/modules/size/mod.rs",
    "apps/sample-api/Cargo.toml",
    "acceptance/measure.py"
  ],
  "cases": {
    "C3": {"path": "/v1/size", "body": {"value": "a"}, "data": {"bytes": 1}, "code": "OK", "headers": {}},
    "C4": {"path": "/v1/size", "body": {"value": ""}, "data": null, "code": "VALIDATION_ERROR", "headers": {}}
  }
}
```

request 为 JSON 对象约束，无请求体时填 null。response 约束成功响应中的 data。字段须有描述，可用 object、array、string、number、integer、boolean，使用 nullable、enum、required、minimum、maximum、minLength、maxLength 及 items 明确范围。对象禁止未声明字段。递归生成必填缺失、未知字段、类型、非空、长度及数值越界反例。数组需提供实际成员，选填属性至少有一个成功样本可供变异。请求体按实际 JSON 编码字节核对上限。路径参数填写实际测试路径，状态、方法和副作用从需求取得。headers 只写环境变量名，例如 `{"Authorization":"TEST_AUTH_HEADER"}`，值在执行时注入。使用可重复的隔离数据，响应 data 按冻结的 JSON 值逐字核验。允许用接口的 dynamic 声明少量顶层动态响应属性，取值为 uuid 或 positive。其他字段仍精确匹配。HEAD 和 204、205 使用空响应体，response、data 均填 null。路径模板和必填查询参数可在接口上设置 `"parameters":{"path":{"id":{"type":"integer","minimum":1}},"query":{"size":{"type":"integer","minimum":1}}}`。保留固定的健康探测及拒绝路径。OpenAPI 生成后再次解析，交叉检查操作、权限、样例与状态。本地检查覆盖该生成器支持的 OpenAPI 3.1.0 子集。流式和二进制协议在扩展执行器前不能放行。

anchors 的键是改动文件，值是可定位的源码片段。每个模块需提供 mod.rs、http.rs 和应用装配。tests 必须是 cargo test 真实输出中的完整测试名。shared_files 加上所有 anchors 须恰好覆盖变更集合，包括工作区、锁文件、模块声明、迁移、观察器、测试及文档。不得放宽已有架构规则来迁就实现。

多批工程另按[批次说明](new-automation.md)设置 batches，提前标明共享文件归属。每批先验证旧制品无法满足新增用例，再验收当前增量。批次提交后禁止覆盖既有源码包和回执。

## 独立证据

对有外部依赖或副作用的功能，由 Codex 在隔离项目实现 acceptance/observer.py，并在设计阶段纳入变更范围。通过标准输入接收 JSON，通过标准输出返回单个 JSON 对象。退出码非零或缺原件时阻断。

- 每个场景顺序执行 before、after、cleanup。输入含 action、run、case、port，after 另含 response。输出回传 action、run、case，附隔离实例 instance、isolated 为 true、独立读回 state 及按依赖编号组织的 dependencies。每个依赖需含 real 为 true、真实 identity 和 version。同一用例前后必须使用同一实例。
- after 必须返回 request_id、实际观察到的 effects 列表和 verified 为 true。按独立读回验证内容与预期，拒绝时不可有副作用。cleanup 必须清除测试写入并把状态恢复到 before。不要用固定成功值、替身输出或请求方自己的返回值充当独立证据。
- 内置核验响应时限、错误协议、请求标识和端口冲突。新增或修改质量指标和风险时实现 acceptance/measure.py 并纳入改动范围。输入为 run、observed 和 targets，按目标 ID 返回。质量项含 run、method、unit、samples、statistic、value。至少三个有限数值，statistic 取 min、max、mean、p95 或 p99。检查器复算统计量与阈值。风险项按下文 V08 提交三个独立样本。

### 独立读回及负载

设置顶层 witnesses，键为依赖编号。只有副作用且未关联外部依赖时键用 state。每个描述符包含 kind、env、target。环境变量名须以 TEST_ 起始。不得写入凭据、生产路径或真实用户数据。读取应限制在专用的可复位测试环境。

| kind | 环境值 | target | 独立检查 |
|---|---|---|---|
| sqlite | 隔离 SQLite 文件的绝对路径 | 单个表名 | 只读连接、完整性检查、稳定排序的行摘要，最多 10000 行 |
| file | 隔离状态文件绝对路径 | 空字符串 | 文件字节数与摘要，上限 16 MiB |
| http | 独立测试观察服务的回环端口号 | 只读路径 | 200、Server 版本、响应摘要，上限 1 MiB |

例如在顶层设置 `"witnesses":{"D1":{"kind":"sqlite","env":"TEST_DB","target":"entries"}}`。单依赖写入默认指向该依赖。多依赖写入必须在对应接口上列出每项副作用涉及的依赖，如 `"writes":{"新增记录":["D1"]}`。检查器在请求前、请求返回且项目观察器尚未读回时、清理后独立采样，逐项比较变化集合与恢复状态。读回范围必须能排除并行干扰。其他协议须先扩展独立适配器，不能仅由项目脚本声明真实。

每个带依赖或副作用的功能在顶层 isolated_load 中列出所有可隔离重放的成功用例，如 `"isolated_load":{"F2":["C4","C5"]}`。观察器还要支持 load_before、load_after、load_cleanup。输入包含 run、port 和 cases。load_after 还会收到 request_ids，返回 run、cases、verified 为 true 及同序 request_ids，前后两个动作返回 JSON 对象。检查器独立采样并验证读回、恢复和全部响应。不得对无法隔离的写操作施压。

在第六阶段、终验及解包复验中，实际执行三轮回环并发调用。按功能选取成功样本，功能服务不以健康路由替代。依据 capacity-plan 的 concurrency 配置 1 至 64 个客户端，每轮至少 24 次调用。逐次记录时间、响应与请求标识。performance.json 保存每轮吞吐和各样本 P95、P99、最大延迟。每轮须同时达到单实例目标和保留余量后的峰值要求。实测为当前隔离实例能力，多实例值为按计划折算。

## 原件与交付

记录目录 stage-3 至 stage-7 分别保存 report.md、verification.json、skill-execution.json、obligations.json、by_case.json 和 raw.json 等原件。history/ 下是验收回执，按前序摘要串联。trace 会复验完整链，普通日志、伪造锚点或手写 PASS 均不能满足。终验交付 stage-7/project.zip 和 delivery-manifest.json。交付包包含工程源码、锁文件、十个工程脚本及适用阶段报告。二进制、原始观测、外部签名和密钥不随项目分发。有外部依赖或 migrations/ 文件时，delivery-plan.json 的 operations 须含 backup、restore、readiness 和 migrations。前三项填写可执行的备份、恢复、就绪验证步骤，migrations 按迁移文件路径逐一描述逆向操作。检查器核对清单与内容是否齐备，生产恢复需另行演练。archive-proof.json 保留从实际 ZIP 解包构建的命令、原始响应及初始制品恢复记录，archive-verification.json 汇总其摘要，均由阶段七回执覆盖。已封存记录要连同原项目与 Skill 版本保留。

## 执行证据与恢复版本

七阶段完整功能委托检查 94 项，明确的空骨架检查 64 项。新建和重构共用 acceptance_core.py 的方法回执、证据绑定、恢复记录与累计测试核对。每项方法绑定阶段、固定章节、Skill 摘要、输入和输出。第三至七阶段的 verification.json 含 acceptance，按阶段及模式绑定上游、原件摘要、方法任务、失败恢复与回归集合。acceptance-index.json 把场景回连到模块、批次、原始用例和门禁原件。阶段报告列出实际判据、期望、观察、失败与恢复、两类图和适用的专项数据。旧版封存件保留原版本复验，使用本版验收须在独立记录目录重采，禁止手动升级旧签名。

第三阶段 S09 在串行调用中采集序号及单调时钟，启动、负例和重启后各有健康证据，关停前再核对一次独立请求。进程就绪结论只适用于探针范围，依赖就绪由真实依赖读回另证。

第四阶段 D08 要求每个声明上下界的路径参数、查询参数、嵌套 JSON 输入都提供恰好命中各合法边界的成功用例与期望输出。枚举取实际可达极值。禁止猜测输出。需求基线缺少对应场景时先修订委托。D09 在归一化及 JSON 往返后重算变异全集，每个自动反例绑定一个真实合法母例并且只能被拒绝。内部 nullable 在导出 OpenAPI 3.1.0 时转为含 null 的类型联合。第五阶段 I11 对每个模块交叉核实实际实现入口、测试名、成功和拒绝路径，Rust 注释和字符串不计为实现。

第六阶段 V08 的额外风险由 measure.py 输出 run、trigger、before、during、restored、verified 和 cases。trigger 必须与风险登记一致。cases 必须是按实际采样顺序排列的三个独立原始用例 ID，按 ID 字典序执行。三个用例属于同一功能，方法、路径、身份和请求体一致，状态依次为成功、故障和原成功码。默认按这三个状态验收。指定 dependency 时，从三次请求各自的独立 before 同源读取状态摘要，核验依赖在该风险范围内并满足原态、异常、原态。普通写入与 cleanup 不能代替故障演练。

仅当风险为无状态 JSON 输入校验时，可在额外风险结果指定 kind 为 validation，cases 填写同一合法母例、原始非法输入、同一合法母例的三个编号，例如 ["C4","C3","C4"]。检查器核实相同身份和路径及真实字段违规，另起隔离进程按顺序实发三次请求并核验 400 或 422 拒绝后的成功响应。它不接受依赖风险、写入或服务故障。归档解包时重新执行测量及独立探测。用隔离观察器按用例建立故障条件，保证每次都可清理。

V10 对无副作用的成功场景全部采样。涉及依赖或写入时，在 isolated_load 中显式列出全部可安全重放的成功用例，如 {"F2":["C3","C5"]}。仅一个用例可写字符串。无法隔离时保持阻断。三轮分别检查稳态、热点和持续负载。可在 delivery-plan.json 的 load_profile 提供 hot_case、p99_ms、sustain_seconds 和 requests_per_client，持续期 0–3600 秒，每客户端配额 1–5000 且超过持续秒数，需满足容量计划并留有余量。报告区分客户端数和实测重叠并发，逐场景和逐窗口验收尾延迟。未约定长稳时默认第三轮至少 24 次每客户端，不能推断长期稳定性。

## 持久化恢复 H10

有写入或迁移时必须先取得隔离演练授权。将 acceptance/recovery.py 和独立的 acceptance/legacy.py 加入 shared_files。operations 除 backup、restore、readiness 与逐文件 migrations 外，还须提供 drill，例如 {"targets":["D1"],"timeout_s":30}。targets 精确覆盖写入依赖，涉及迁移时覆盖全部观察目标。每步时限为 1–60 秒。

脚本从标准输入读取 JSON。recovery.py 依次处理 backup、apply、restore，输入含 run、action、targets、operations 及 images。images 将目标映射到本轮独立临时文件。文件和 SQLite 由检查器先复制或在线备份，HTTP 由项目适配器在 backup 时把隔离端可恢复的快照写入对应文件，内容摘要须匹配独立观察端。变更前核对目标与实测清理记录、备份摘要、运行标识、隔离声明和时限。任一不满足则禁止 apply。apply 执行实际迁移或可逆写入，每个目标须有独立可见变化。restore 使用对应备份，备份或旧版读回意外改变状态以及变更出错时仍尝试恢复。legacy.py 在还原后以旧版客户端或旧版读取方式独立复读，输入不包含备份路径。演练中禁止修改原始备份。

每步仅输出 JSON 对象，含 run、action、isolated 为 true、migrations 为排序后的迁移路径列表、observed 为各目标的当前独立读回 SHA-256、backup 为各备份文件的 SHA-256 映射。legacy 的 backup 为 null。SQLite 按 sqlite_master 中该表结构与排序后的行表示共同计算摘要，具体编码见 delivery_samples.snapshot。实际回执以请求前后直接观测、备份实物摘要、脚本输出和时序互核。交付归档需另起进程再次验证。有失败时保留事件并复验。禁止将演练结果当作生产发布授权。

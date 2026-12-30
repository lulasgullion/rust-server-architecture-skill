# 新建项目第三至第七阶段强制验收

先完成[需求规划](new-requirements.md)及[工程初始化](new-engineering.md)。在 Skill 根目录使用 Python 3.11+。沿用第一阶段的记录目录、项目、修订、负责人和验收模式。Codex 负责填写设计、实现代码、补充隔离观察器、诊断并复跑，按用户委托范围完成。无需个人用户配置审批人。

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
| 3 · S01–S08 | end-to-end-testing、observability-validation | 读取已验收制品并复验摘要。验证非法配置和端口冲突，在回环临时端口实际调用健康、错误方法和未注册路由。核对状态、正文、请求 ID 唯一性、缓存、媒体类型和 Allow。独立控制台发送中断信号，必须正常退出并释放端口。 |
| 4 · D01–D07 | openapi-spec-generation、api-to-testcase-generator | 冻结模块、字段、端点、测试、改动范围与读回条件。生成 OpenAPI 3.0.3、按用例的测试输入与结果判据、模块与用例映射。拒绝遗漏、重复、无效样例、缺权限场景和字段规则缺口。 |
| 5 · I01–I10 | batch-code-implementation、pilot-test-driven-development、regression-impact-analysis | 清点增删改文件。先在未实现制品上观察新增路径拒绝，再从干净源码运行锁定构建、架构与完整验证，核对测试名与源码锚点，复跑全部场景。保留二进制与完整源码包，任何未声明改动或跳过的测试均阻断。 |
| 6 · V01–V09 | end-to-end-testing、dependency-integration-testing、observability-validation、regression-impact-analysis | 同一已测制品启动新进程，复跑全部用例。独立核对实际依赖、请求标识、变更前后状态、副作用和清理。逐项核验质量目标和风险触发及恢复。 |
| 7 · H01–H09 | release-readiness-review、regression-impact-analysis、documentation | 重算每阶段原件，从相同源码冷构建并对比制品字节，重跑架构、格式、Clippy、全部测试和真实场景。交付项目、逐文件摘要、阶段报告和交接指南。终验不执行生产部署。 |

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

request 为 JSON 对象约束，无请求体时填 null。response 约束成功响应中的 data。字段须有描述，可用 object、array、string、number、integer、boolean，使用 nullable、enum、required、minimum、maximum、minLength、maxLength 及 items 明确范围。对象禁止未声明字段。自动加入顶层必填字段缺失和未知字段的拒绝用例。路径参数填写实际测试路径，状态、方法和副作用从需求取得。headers 只写环境变量名，例如 `{"Authorization":"TEST_AUTH_HEADER"}`，值在执行时注入。使用可重复的隔离数据，响应 data 按冻结的 JSON 值逐字核验。此执行器适用于模板的 JSON 协议和确定性测试结果，流式、二进制、动态结果需扩展执行器后再验收。

anchors 的键是改动文件，值是可定位的源码片段。每个模块需提供 mod.rs、http.rs 和应用装配。tests 必须是 cargo test 真实输出中的完整测试名。shared_files 加上所有 anchors 须恰好覆盖变更集合，包括工作区、锁文件、模块声明、迁移、观察器、测试及文档。不得放宽已有架构规则来迁就实现。

## 独立证据

对有外部依赖或副作用的功能，由 Codex 在隔离项目实现 acceptance/observer.py，并在设计阶段纳入变更范围。通过标准输入接收 JSON，通过标准输出返回单个 JSON 对象。退出码非零或缺原件时阻断。

- 每个场景顺序执行 before、after、cleanup。输入含 action、run、case、port，after 另含 response。输出回传 action、run、case，附隔离实例 instance、isolated 为 true、独立读回 state 及按依赖编号组织的 dependencies。每个依赖需含 real 为 true、真实 identity 和 version。同一用例前后必须使用同一实例。
- after 必须返回 request_id、实际观察到的 effects 列表和 verified 为 true。按独立读回验证内容与预期，拒绝时不可有副作用。cleanup 必须清除测试写入并把状态恢复到 before。不要用固定成功值、替身输出或请求方自己的返回值充当独立证据。
- 内置核验响应时限、错误协议、请求标识和端口冲突。新增或修改质量指标和风险时实现 acceptance/measure.py 并纳入改动范围。输入为 run、observed 和 targets，按目标 ID 返回。质量项含 run、method、unit、samples、value。风险项含 run、trigger、before、during、restored、verified。脚本负责项目特定的实测和断言。当前框架只复核约定结构、阈值和前后关系，具体观测实现需要审查。

## 原件与交付

记录目录 stage-3 至 stage-7 分别保存 report.md、verification.json、skill-execution.json、obligations.json、by_case.json 和 raw.json 等原件。history/ 下是验收回执，按前序摘要串联。trace 会复验完整链，普通日志、伪造锚点或手写 PASS 均不能满足。终验交付 stage-7/project.zip 和 delivery-manifest.json。交付包包含工程源码、锁文件、十个工程脚本及适用阶段报告。二进制、原始观测、外部签名和密钥不随项目分发。已封存记录要连同原项目与 Skill 版本保留。

# 新建项目七阶段自动执行

从 Skill 目录执行。用独立目录保存验收记录，目标工程保持可独立构建。Python 3.11+、Cargo、Rust 1.85+、rustfmt 和 Clippy 须可用。CI、验收脚本及真实依赖都只在授权的隔离环境运行。

## 从委托到交付

```powershell
$r = '../plan'
python -B scripts/new_service.py $r --name sample-api --project ../sample-api --brief ../brief.txt
python -B scripts/new_service.py $r
python -B scripts/delivery.py check $r --through 7
python -B scripts/requirements.py trace $r --through 7
```

首次省略 `--brief` 只用于明确的空骨架委托。该路径执行 1、2、3、7，明确标识其余阶段不适用。提供功能需求后必须完成 1 至 7。传 `--through N` 可限定委托终点。重复执行会核对现有成果，未到终点时继续工作。验收包与 Skill 版本应一起保留。旧格式记录用对应版本复查，不能靠手填新字段升级。

| 退出码或动作 | Codex 接着做什么 |
|---|---|
| 0 | 确认 accepted 达到委托终点。仅 complete 为真时可按最终交付处理 |
| 1 · complete-requirements | 阅读 requirements.py assist，按原文逐条补全 analysis.json，核对需求冲突、质量阈值和实现约束 |
| 1 · complete-contract | 应用 delivery.py assist 的方法，按需求完成 delivery-plan.json、文件预算和场景判据 |
| 1 · implement | 仅实现 work 中本批功能和测试，完成后再次执行同一命令。不要提前写下批文件 |
| 1 · sign | 仅限企业模式。按当前阶段与批号分别交给采集人、复核人核实并签署 |
| 2 | 查看报错门禁与原件，恢复后重跑。禁止跳过失败、改写历史或用人工 PASS 代替原件 |

个人自动化模式为默认值。Codex 负责需求解释、方案设计、代码及适配器实现和故障修复，检查器负责运行确定性方法、构建与取证。自动化不代替外部环境授权，也不代替企业独立签名。企业模式从首次创建传 `--mode enterprise`，按[第一阶段说明](new-requirements.md)用返回的 mandate_sha256 建立独立策略。后续命令固定带 `--mode enterprise --policy $policy --config-pin $pin`，分别按阶段及批次核对 statement。两种模式的技术条件一致。

## 五项跨阶段能力

| 能力 | 约束及可查原件 |
|---|---|
| 辅助方法与执行 | 完整委托 41 项，骨架 26 项。依阶段调用 8、10、3、4、5、6、5 项方法。固定 Skill 原文摘要和选用章节，执行专用逻辑，并在隔离 Python 进程与主检查器间互核结果。skill-execution.json 记录任务、输入及结果。assist 仅供阅读 |
| 证据与追溯 | 94 项门禁按阶段写入 verification-report.json 或 verification.json。逐项含判据、实测、期望、运行或推导标识、原件路径和摘要。按冻结输入和采集原件重算，不信任手填结果。trace 的 cases、by_subject、obligations 和 by_file 能从要求查到回执和文件，也能反查。acceptance 按阶段返回统一验收摘要，by_skill 和 checks 按方法和门禁索引回执，by_batch 关联快照、任务和重放集，observations 定位到每次请求的原件和 JSON 指针。自动反例从 origin 回连母例、字段、批次和任务 |
| 分批、回退与累计回归 | 每批独立比较变更预算、上批失败样本、新版通过结果、原生测试、历史用例和快照。每批封存源码、制品、原件和回执。复验按最早受影响步骤重建 |
| 依赖与专项实测 | 日志与请求标识逐一对应。隔离依赖由检查器直接采样，和项目观察器交叉验证。功能压测覆盖各接口，并发窗口按原始样本重算。恢复必须重新读回 |
| 可重复交付 | 终验检查原始工程及最终 ZIP 的独立解包构建，比较二进制、原生测试和真实场景，另行拉起初始制品验证可恢复。部署授权始终为 false |

具体指标、范围和方法见[需求](new-requirements.md)、[工程](new-engineering.md)与[第三至七阶段](new-delivery.md)。

## 冻结批次

从 F2 起的新功能按连续整数 1、2、3 等分批。F1 和原始健康用例属于基线。接口 anchors 指定该批新增的实现入口。每批必须提供独立的原生测试，先前测试不能改名、删除或冒充新测试。上一制品对新增成功请求默认应答 404 与 NOT_FOUND。路径已存在时可在接口上设置 `"red":{"status":405,"code":"METHOD_NOT_ALLOWED"}` 等符合历史行为的拒绝判据。仅有成功结果无法通过 I09。

单批默认接收 shared_files。多批在 delivery-plan.json 中增加 batches，各批数组只列该批实际改动的共享文件，同一路径可跨批重复。所有数组的并集须等于 shared_files，批次与模块顺序必须满足依赖。每批实际变更集合须与该数组和本批所有 anchors 的并集一致。

```json
{
  "batches": {
    "1": ["apps/sample-api/src/modules/mod.rs","apps/sample-api/src/modules/size/mod.rs"],
    "2": ["apps/sample-api/src/modules/mod.rs","apps/sample-api/src/modules/check/mod.rs","acceptance/measure.py"]
  }
}
```

检查 batches/批号/verification.json 中的 red、green、prior、restore、run_ids，对照 source.zip、application.bin 和 raw.json。batch-history/ 中逐批绑定父回执。企业签署批次须给 delivery.py sign 同时传 `--stage 5 --batch 1`，阶段五总验收单独签署，省略批号。角色按 collector、reviewer 顺序操作，禁止复用其他批次的签名。

## 失败与变更

先读取对应失败记录，确定最早受影响的功能、文件、批次和验收步骤。第一阶段未建基线时修正输入后重跑。第二阶段按 engineering-events 纠正问题，执行 engineering.py recover。第三至七阶段在 failures-阶段号 保留失败信息和已经获得的原始采样，在 delivery-events-阶段号 按摘要关联。使用 delivery.py recover 并可附加 `--reason` 记录修复说明。重试前校验前置回执，重试后仍需完整执行失败步骤。

```powershell
python -B scripts/delivery.py status $r
python -B scripts/delivery.py recover $r
python -B scripts/new_service.py $r
```

已封存步骤需要改动时，在新目录创建修订。原记录保留失败与署名，新记录只沿用未受影响的已验收前缀。修订记录包含旧材料摘要、原因、失效范围与上游绑定。命令共用原项目工作树，切换修订前自行保留当前改动。restore 只向未占用目录写出复核过的源码，不删除或回写工作树。批号 0 表示初始工程。

```powershell
python -B scripts/delivery.py restore $r --batch 1 --output ../checkpoint-1
python -B scripts/delivery.py revise $r --stage 5 --batch 2 --reason "修正第二批实现" --output ../retry
python -B scripts/new_service.py ../retry
```

契约变化从阶段四修订，代码变化从受影响的最早批次修订，环境变化从需要重采的阶段修订。仅阶段五指定批次。需求、委托、签署策略或模板变化需新建独立委托并重跑前置阶段。失败、未执行、证据缺失或待签均不得算作已验收。

## 验收边界

需求的自然语言意图和外部依赖的业务含义由 Codex 对照原始材料核实。检查器可以证明指定执行环境中的命令结果、协议样本、独立读回与契约相符。个人记录支持本地一致性复核，无法提供独立签名方的身份担保。短窗口压测不能推断长期稳定性、跨节点调度或实际生产容量。终验只准备交接并在隔离环境演练，不进行线上数据恢复和流量切换。

# 存量后端门禁检查器 1.3.0

先按[执行规范](backend-refactor.md)选择本次终点和逐门核验内容。工具只使用 Python 3.10+ 标准库。可在任何工作目录运行，输入、输出均为 UTF-8。项目不需要安装 Rust。下例在 PowerShell 7 中假设 `$skillPath` 指向本 Skill 根目录。

## 一次记录的生命周期

```powershell
$gate = Join-Path $skillPath 'scripts/refactor.py'
$run = './reviews/stock-v1'
python -B $gate catalog
python -B $gate init $run --through G04 --scope stock-v1 --source 'Python MQ' --target 'Go worker'
python -B $gate report $run
```

初次报告应返回 1，指出未完成的门。只做分析选 G03，方案选 G04，候选就绪选 G14，获准实际发布才选 G15。使用本仓库 Rust 工程模板时在 init 命令加 `--rust-workspace`。范围从 G00 至终点，始终追加 G16。一个目录对应一个范围版本和批次。按依赖关系可并行取证，封存依序进行。跨批复用时导入已验证的输入和原始记录并复算，最终候选要覆盖计划启用的全集。禁止只拿最后一批报告代替全集。

`init` 只接受新目录或空目录。生成 project.json、evidence/ 和各门的 plan.json。填写 G00 计划后，分四次执行，命令之间必须完成指定工作。

```powershell
# 冻结计划，生成余下三张空表
python -B $gate seal $run G00 plan
# 执行反例与首条路径，填写 interim.json
python -B $gate seal $run G00 interim
# 按原计划独立复算全量结果，填写 final.json
python -B $gate seal $run G00 final
# 审阅交付物、登记收件与遗留项，填写 collect.json
python -B $gate seal $run G00 collect
```

其余门重复上述四步。每步均检查上游封存记录和文件。G16 允许在受阻时单独做完这四步。单次 seal 退出 0 仅说明这一阶段的记录已封存，不能据此推断整次委托通过。只把最终 `report` 的退出码作为 CI 判断。

```powershell
python -B $gate report $run
# 将成功报告最外层的 digest 存入受控 CI 或交接记录，再在干净副本核验
python -B $gate report ./clean-copy --pin $trustedDigest
if ($LASTEXITCODE -ne 0) { throw '门禁未完成或归档发生变化' }
```

report 输出 JSON，0 表示约定范围和 G16 全部通过，1 表示未完成、失效或摘要不符，2 表示参数或项目无效。seal 校验失败退出 2。按 highest、每门 status、sealed、phase、error、files、results、counts 和未达标 ID 定位问题。分母 required 包含漏测项，执行率用 executed / required，通过率用 passed / required。只统计各自门和阶段，不跨门相加。OUT_OF_SCOPE 不得计入通过。

## 按表录入真实证据

所有文件路径以本次记录目录为根，使用 `evidence/子路径`，禁止绝对路径、反斜线、上级引用、符号链接和目录联接。使用非空、脱敏的本地快照，控制访问权限。敏感原件保留在受控系统，快照给出来源、版本、原件摘要及复验权限说明。保留原始字节，换行转换也会影响证据摘要。不要把业务证据提交进公共 Skill 仓库。

### 1. 计划

填写负责人 owner、范围 scope、实际环境 environment、基线或制品指纹 version、输入快照路径 inputs、核验方法 method、成本与时间窗口 budget、失败动作 stop_action。inputs 包括选择依据、命令目录、工具版本、样本和环境配置标识。exclusions 是冻结前就认定不适用的 ID 到依据文件路径的映射。未知、没账号、没运行均不得排除。不得将同一个 ID 同时写入 cases 和 exclusions。

每门至少一个可观察断言。每一条 cases 用独立 ID 描述一个对象、规则、输入标识、比较方式和预期。多环境或多变体使用复合 ID，环境组写在 environment，同组各条件以输入快照和 ID 区分。比较方式 eq 对 JSON 值严格比较，set 对不重复的字符串 ID 数组双向比较，>= 和 <= 只接受有限数值。禁止以 null 代表已观测，验证空值可用带字段的对象。下面是 G00 的示意计划，须替换为本项目事实。

```json
{
  "owner": "inventory-team", "scope": "stock-v1 只交付方案",
  "environment": "offline", "version": "requirements-r3",
  "inputs": "evidence/requirements.md", "method": "逐项核对委托与权限清单",
  "budget": "本轮 2 小时", "stop_action": "归属冲突则停止相关设计",
  "cases": [{"id":"Q1","subject":"reserve.v2","rule":"唯一执行者",
             "input":"requirements-r3#Q1","op":"eq","expected":"warehouse"}],
  "exclusions": {}
}
```

### 2. 中验与终验

运行编号 run_id 全记录唯一，at 为带时区的 ISO 8601 实测时间，collector 为真实采集者。版本、环境与模式须匹配计划。中验写 counterexample，说明反例如何暴露错误。可只提交本次抽查的非空 runs 子集，移除尚未选中的中验行，保留计划和全量终验。已提交的中验行必须通过。每次扩批、修复、窗口结束均执行中验，多窗口保留每次输出与缺口，汇总进本批证据，需分开冻结时另建批次。终验使用不同的运行、观测文件和独立方法 independent_method，时间不得早于中验。

- counts 是逐门固定的缺陷数量，必须有观测依据且均为整数 0。具体字段由脚本生成，含义和应构造的反例见[逐门规则](backend-refactor.md)。采集不到就保留缺项并报告阻断。
- runs 每行包含 id、status、actual、evidence。行内 evidence 指向该断言的原始日志、读回或可复核记录。status 使用 PASS、FAIL、BLOCKED、PARTIAL、NOT_RUN、SKIPPED、STALE。缺行保留在分母，重复、多余、跳过、伪造 PASS 均无法封存。检查器独立比较 actual 和冻结预期。
- 表顶层 evidence 指向独立采集端的 JSON 导出。必含 run_id、version、environment、counts、values。values 是用例 ID 到实测值的对象。阶段表有 mode、checkpoint、measurements、mapped_operations、reachable、rejected 时也须在导出中包含同名实测字段，在 G08、G09、G14 的终验导出中，额外提供 commands，每项含实际执行的 command 字符串和 exit_code、executed、failed、ignored 四个整数，与计划及终验表匹配。除此不加字段。不要从待验证的阶段卡反向生成观测。静态分析可用独立复核记录，标明局限。

上述 G00 中验的原始核对记录可保存到 `evidence/review.log`，对应 runs 为 `[{"id":"Q1","status":"PASS","actual":"warehouse","evidence":"evidence/review.log"}]`。另将采集端的结果保存为 `evidence/g00-mid.json`，并将此路径填入顶层 evidence。

```json
{"run_id":"scope-mid-01","version":"requirements-r3","environment":"offline",
 "counts":{"conflicting_decisions":0},"values":{"Q1":"warehouse"}}
```

### 3. 各门追加校验

| 门 | 计划、观测和阻断条件 |
|---|---|
| G00–G01 | 对委托处置、权限冲突和基线漂移分别取证。以输入快照封存来源和受保护对象清单，将逐项差异写入 cases。 |
| G02–G05 | G02 的 operations 将全集互斥分到 enable、retain、later、disable、pending。G02–G04 的 mapped_operations 必须恰为全集，G05–G06 恰为本批 enable 与 disable 的并集。 |
| G06 | matrix 每行包含 cases 的六个字段加 gate 和 environment。指定 G08–G14 中的实际执行门，subject 覆盖全部启用操作，允许停用反例。指定门的 cases 必须原样包含该行的六个断言字段，环境一致。G06 自身 cases 验证用例设计，不能提前当作运行通过。 |
| G07 | rejected 至少列出 missing、duplicate、wrong-version、empty-observation、wrong-value、extra-effect、out-of-order、early-stop 八种已实测拦截的反例。保留各自失败原因。 |
| G08、G09、G14 | commands 为名称到原生命令的映射，至少有 tests。模板项目须含 cargo xtask verify。终验逐条登记 exit_code、executed、failed、ignored、log。执行数必须大于零，其他三个数字必须为零，日志必须存在。非测试命令按实际检查目标计数。 |
| G08–G11 | G08 试点用 runtime，G09 选 runtime 或 simulation。G10 用 real-dependency，确无依赖时用 no-dependency 并在 exclusions.dependencies 给依据。G11 选 paired、replay 或 static。G10–G15 必须匹配 G09 候选指纹。 |
| G12、G14、G15 | 在 cases.subject 覆盖每个启用操作，在终验 reachable 填实际可达 ID。重算计划、可达、有效通过、禁用的差集和交集。G12 选 consumer 或 equivalent-replay。 |
| G13 | runtime 模式。limits 至少含 duration_seconds、samples 下限和 quality_metric 目标，填写 op、target、unit。可加具名指标。终验 measurements 逐项填同量纲实测值，原始窗口与分位数计算过程另附。 |
| G14 | rehearsal 模式。冻结恢复时间 recovery_seconds 和数据损失 lost_units 上限并实测。pending、G09 模拟、G11 纯静态、G12 等效回放均阻断发布就绪。 |
| G15 | live 模式。limits 预设 duration_seconds、samples、traffic_percent 下限，流量必须等于批准档位且不超过 100。checkpoint 预设中验同三项数值，样本和时长达到下限、流量匹配才可继续。多档逐档记录。authorization 指向授权快照 JSON，字段为 approved 布尔真、authority、reference、scope（project.json 的范围 ID）、version、environment、traffic_percent。必须另核对真实授权与截止条件。 |
| G16 | clean-copy 模式。自动生成 recovered 索引，逐门核对状态和摘要。已受阻的每个门都须在本门 open_items 用对应门号登记恢复步骤。上游未通过时收齐记录仍返回整体未完成。 |

### 4. 收件、复验和恢复

collect.json 必填 receiver、reproduce、next_action。blockers 有未解决项不得放行。open_items 各含 id、owner、impact、resume。deliveries 的键必须与本门全部交付物名称相符。每项提供 file 和 anchor，锚点为 UTF-8 文件中的独立定位标记，例如 `{"file":"evidence/scope.md","anchor":"[scope]"}`，同一行还须有实质内容。共享文件需不同锚点。逐项核对规范要求的业务字段，文件存在和锚点命中不能证明事实正确。

封存文件 `*.lock.json` 链接父摘要、阶段内容摘要和证据 SHA-256。失败时保留每次失败记录、原始输出、复现条件与复测对应关系，未封存的草稿修正后重试。暂停时保留原目录，先 report，再按 G16 收件。已封存的证据有误、计划或候选改变时保留旧目录，建立新版本，从最早失效门复核，重新封存上游仍有效的证据。不得删除锁、覆盖原始失败或手改摘要。完整目录与独立保存的成功摘要一起交接。

工具不会执行计划内命令、连接生产、授予权限或自动识别任意语言的业务入口。它验证结构、数值、集合、文件和前后关联。人工或受信 CI 仍须负责采集真实性、独立性、样本完整性、授权真伪、阈值合理性及复核业务语义。摘要没有签名，能重写整份目录的人也可以重建记录，务必从目录外取得可信 pin。

# 运行证据

完整重构默认强制执行。缩小委托仍执行到对应终点，提前终止照常回收，未执行的层次不能报通过。继续执行[内容验收](acceptance.md)和[字段、事件链与回收规则](assurance.md)。本页补充八项检查，与 17 个阶段、87 项交付角色及既有上线授权边界配合使用。第一阶段另见[分析收件](analysis.md)。

## 采集边界

在项目中实现适配器。把构建系统、进程或托管运行时、路由或调度器、测试引擎、存储或消费者的实测结果规范成以下 JSON。仅使用授权的隔离环境和脱敏样本。生产验证只在独立授权的 G15 观察，不向真实用户流量注入变异、破坏性调用或探针。

用项目方控制的独立策略目录和只追加的运行历史，保护导出器、原始日志、构建输入、审批身份及报告摘要。策略目录应由可信维护方或 CI 管理，不能让待测服务或生成结果的同一任务自行批准。调用方用受控任务类型、策略和已保存的报告摘要复查。检查器离线验证字节、摘要和跨来源约束，不能证明同一人可改写的全部文件确实源自实际执行。缺少可信来源、实际执行或独立复核时停止放行。禁止将测试目录的合成结果导入项目。

| 门禁 | 默认动作 | 拒绝示例 |
|---|---|---|
| 执行身份 | G00 定委托，G08–G15 按执行批次核对 | 其他工作区的同名程序、错误入口、加载制品不一致 |
| 入口可达 | G06 冻结入口，G08 试点，G09 和 G12 校验实际分发 | 文档有操作但运行时未注册、回退处理或只返回找不到 |
| 成功路径 | 正常请求、完成状态、独立读回与副作用逐一配对 | 只受理、只通过拒绝用例、读回指向其他调用 |
| 字段命中 | G05 冻结精确预期，G08–G14 复算目标规则、事件、控制组 | 多个备选码、混改旁路字段、缺失命中 |
| 失败回收 | 所有失败和未执行尝试必须保留，补交根因、修复、同条件复验和独立复核 | 只交最后成功日志、丢弃前次失败 |
| 忽略补跑 | G06 冻结测试发现清单，G08、G09、G14 按原生 ID 对账 | 过滤测试、冒名补跑、仅凭退出码 |
| 版本一致 | 采集前后复核同一指纹，G16 核对交付实物 | 执行中源码改变、替换契约或套用旧报告 |
| 独立覆盖 | report 和 bundle 按操作逐层算差集 | 用文档、禁用项、重复请求、字段断言数抵扣操作实现 |

## G00–G06 冻结范围

1. start 的 workspace 默认取已解析项目绝对目录字符串的 digest。跨目录构建可用 --workspace-id 指定受控仓库与工作区的稳定标识，写入 project 和 mandate。启动提示不能代替 G01 源码清单。冻结独立发现的全部操作、分支、环境和依赖。按 [CLI 手册](refactor-cli.md)建立外部策略。
2. G05 单项反例的 code 必须是一个精确值。通配、候选列表、空白分隔和区间占位不得代替唯一预期。固定非目标上下文，拒绝样本关联相同环境和坐标的正例。拒绝码限单个十进制整数或以英文字母或下划线开始的机器标识。标识可以用点、短横线或冒号分隔非空的字母数字下划线段。范围、中文并列值和通配符不得当作机器标识。优先级组合另列，用实际冲突、获胜规则及顺序验证。
3. HTTP、HTTPS 的常见版本标记和 h2、h2c、h3 按同一协议族判断。HTTP 请求行须有可识别的协议。G06 逐项核对具体 2xx 与独立判据，执行阶段再核对真实输出、终态和读回。元数据 status 与数值型 outcome 不能冲突。
4. G06 策略 execution.json 使用下表。成功用例必须是 case_oracles.json 中独立审核的普通 eq 用例，每个启用操作和矩阵环境至少一个。字段变异、拒绝探针和停用操作不能抵扣。试点计划包含选中操作的真实成功用例。完整矩阵在 G09、G10、G11、G12、G14 回归。G15 仅在授权范围内观察冻结的成功用例。

| 键 | 内容 |
|---|---|
| workspace | 同委托 |
| entries | 所有启用操作 ID 到 {protocol, entry, handler}。前两项逐值对应 api.json，handler 来自可定位的实际实现。HTTP 使用动词和路径，其他协议使用方法、主题、调度标识或任务入口 |
| positives | 成功用例 ID 到 {code, effects, basis}。code 是单个协议成功码，HTTP 要求具体 2xx 且匹配普通契约。异步受理仍须终态。effects 按副作用 ID 映射到 {before, after}，无副作用时填空对象并在 basis 说明证据 |
| tests | 按 G04.commands 的门号、命令名分两层映射到非空且唯一的测试全名数组。先用原生发现机制获取完整清单，含默认忽略、平台过滤和独立套件。不得从成功列表反推 |
| checks | 按与 tests 相同的门、命令、测试全名组织。每项为 {rerun, required}。rerun 是独立冻结的单项补跑命令，required 是该测试必须实际完成的检查 ID 非空数组。普通断言、外部进程完成与必要对端均由独立观察者指定和采集。 |

## G08、G09 构建实物

G08 先按[试点规范](pilot.md)打包干净源码，以此 ZIP 原始字节摘要绑定 source。套件结果须与同编号原生观察一致。以独立见证核对启动、停止和三次恢复读回。

策略 build-G08.json 和 build-G09.json 含 workspace、version、files、registry、runner、entrypoint。files 按 composition 六个键给 evidence/ 下的文件路径。文件原字节 SHA-256 必须等于对应指纹，version 等于 digest(composition)。source 包含未提交变更，artifact 使用实际产物或部署包，解释型服务采用实际加载的可分发包。configuration、dependencies、instances、flags 保存相应脱敏快照。

runner 指向实际测试执行器文件或完整执行器清单。entrypoint 是构建系统确认的应用启动入口。registry 来自当前构建的可执行注册表，逐操作给出与 entries 相同的三项，G08 至少覆盖试点，G09 覆盖全部启用操作。G09 后保持同一候选。多进程可共用同一部署包和清单，不要求某一语言的二进制格式。

## G08–G15 中验与终验

每次由独立观察方提供策略 witness-Gxx-interim.json 或 witness-Gxx-final.json，字段为 observer、file、sha256、attempts。observer 独立于计划 owner 和采集者。file 是 evidence/ 内的实测 JSON，sha256 是文件字节摘要。attempts 为独立流水线按时间记录的相关运行 ID，包含失败尝试，最后是本轮 run_id。不得在被验程序内根据通过记录回填。

实测 JSON 使用以下字段，不接受缺项或多项。对象摘要 digest 的算法见[内容验收](acceptance.md)。原始实测行继续按既有格式提交，G15 普通成功行也须包含 binding、outcome、emission。

| 键 | 取值与来源 |
|---|---|
| run_id、at | 对应本轮阶段观测 |
| before、after | 分别从启动前和执行后采集，均含 workspace、revision、version、composition、runner、contracts、tests。runner 为执行器文件字节摘要，contracts 为 digest(api.json 对象)，tests 为 digest([G06.matrix, case_oracles.json 对象, execution.json 对象, G04.commands])。各来源实际重算，不能复制计划冒充采集 |
| processes | 实际进程实例 ID 到 {workspace, image, started, entrypoint}，image 为实载部署产物 SHA-256，started 是含时区的启动时间。托管平台使用可追溯的执行实例标识 |
| calls | 逐一对应 runs 的用例 ID。每行含唯一子调用 id、process 实例 ID、raw_sha256 即 digest(对应单条原始实测行)。额外键按下节添加 |
| native | 工程门终验按命令对账，其他场合填空对象 |
| incidents | 各失败和未执行尝试的修复回收数组，无旧项时为空 |

### 调用和成功结果

- 普通成功行另给 route、dispatch、code、readback。route 是从实际分发事件取得的 {protocol, entry, handler}，dispatch 必须为 handled。code 等于冻结值。readback 指向独立查询或消费端的原件，含 reader、run_id、invocation、terminal、value、effects、outcome。reader 独立于观察方和 G06 计划所有者，invocation 等于子调用 id，terminal 必须为 completed，其余逐值匹配实际结果、冻结副作用和操作终态。
- G11 成功行另给 reference 文件路径。旧端或独立回放结果含 reader、baseline、run_id、invocation、input、environment、variant、level、value、outcome、effects、emission。按同一输入环境核对旧端基线、操作等级、完整输出和副作用。value 与 emission 保留独立旧端原值，按[差分验证](comparison.md)核对冻结规则、原始记录和比较结果。不得用新端读回代替旧端。静态对比不计行为等价。
- G12 另按[真实调用方联调](consumer.md)收集实际调用和只读终态。原始 consumer 对应独立配置编号，journey 取该原始用例编号。附加多步链单独按执行序号和前一关联编号复核。
- 字段行另给 hit，含 rule、slot、code、accepted、trace_id、chain、peers、changed。accepted 为目标规则局部判定，chain 是原始 chain_sha256。peers 为去掉 condition、conflicts 后的非目标上下文摘要。changed 从正反样本差异提取，接受时为空数组，拒绝时仅含目标 slot。逐项核对完整有序事件和独立预期。响应变异在隔离环境执行。
- 其他行只给三个基础键。每条调用有独立 ID，不允许复用其他轮次记录。

### 原生执行与补跑

G08、G09、G14 终验的 native 按命令给 {workspace, runner, report, initial, supplements, engine}。report 等于 digest(该命令结构化日志对象)。initial 以原生测试全名映射首次状态，须与 G06 清单相同。PASS 必须有完整事件和检查回执。IGNORED、SKIPPED、NOT_RUN 逐项补跑。FAIL 另开批次复验。

supplements 键集等于待补跑测试集合。每项用 {file, sha256} 固定补跑记录。记录含 id、parent、test、status、version、command、suite、runner、workspace、engine。id 不同于父运行号和其他调用号。parent 等于当前 run_id。test 是原测试全名，status 为 PASS，command 与 G06 为该测试冻结的命令一致。最终 results 按清单去重，未解决 ignored 和 failed 为零。初次忽略记录仍须保留。

engine 用 {file, sha256} 绑定外部观察者导出的独立原生记录。每次执行都要新采集，不能从验收报告的 PASS 倒推。记录字段如下。

| 字段 | 核对目标 |
|---|---|
| run_id、version、suite、command、runner、workspace | 首轮按父运行和冻结的整套命令核对。补跑用子 ID 与该测试的单项命令。其余逐值核对同版本、命令名、执行器摘要及工作区。 |
| selected | 引擎实际选择的原生 ID 数组。首轮等于发现清单。每次补跑只能有该项。 |
| events | 按 selected 的测试 ID 提供 {before, loaded, after, started, finished, status, checks}。before 是实际测试程序 SHA-256 小写十六进制，后两份镜像摘要分别来自加载与结束时。必须与初次发现的程序一致。started 和 finished 是布尔值。未执行项两者为假，loaded 可为 null，checks 为空对象，status 保留原始状态。 |
| events 中的 checks | 通过项按 required 逐项给 {file, sha256}。每份独立观察回执含 run_id、suite、test、image、check、status，依次核对运行、命令名、原生 ID、程序摘要、检查 ID 和 PASS。需要 Java 互操作时应观察实际对端和关键比较。进程未启动、测试提前返回或引擎选择不符时不发回执。 |

独立策略和采集程序必须从真实测试入口与断言来源生成以上记录。离线检查器无法鉴别互相串通的导出者，无法用文本推断任意测试框架的选择语法。缺失独立来源即保留阻断。旧版原生报告需要新运行取证。

### 失败与复验

每一条 incidents 包含 prior、case、status、conditions、observed、cause、fix、reviewer、evidence、rerun。prior 为原运行号，case 为用例 ID，status 保留原状态，conditions 为 digest(该门 plan.cases 中完整用例)，observed 为早于本轮的带时区时间。cause 与 fix 分别填写定位结论和实际修复，reviewer 独立于 owner、observer 和 collector。rerun 指向本次同条件重新执行成功的运行号。evidence 指向原始失败明细，逐值含 prior、case、status、conditions、observed、actual、diagnostic。失败必须有实测值。

原生测试失败另给 native 数组 [命令名, 测试全名]，case 为 digest(native)，conditions 为 digest([命令名, 测试全名, 冻结命令, 本轮环境])。完整重构在 G14 终验核对 history.json 全部非 PASS 项，较短的实测委托在其终点核对。旧项无法按原条件重跑时保持阻断，不能通过改名清空。

G08–G15 终验按冻结清单逐项核对，整表为空、少行或缺原生命令结果均保留 NOT_RUN。中验允许已计划的部分观测。名义全绿但独立证据被拒时，保留 BLOCKED。首次封存实测失败时，检查器会为已识别的失败或未执行明细写入 evidence/failed-门号-阶段-摘要.json。相同内容只存一次，再次封存要求逐项核对原运行号、时间、状态和实际值。report 不写文件。该日志仅覆盖送入检查器的尝试。进程崩溃、未提交给检查器的运行和旧修订仍须从受控流水线的完整历史导入，保留原件及诊断。

## G16 回收

report 与 bundle 的 operation_coverage 从已通过阶段独立重算。分母为 G02 的 enable，其他处置单列。每层报告 required、verified、ids 和 missing。documented 来自 G05 契约，implemented 来自 G09 构建注册，reachable 要求 G09 和 G12 的成功分发，successful 再要求 G14 对同一候选的成功与读回，equivalent 再要求 G11 非静态对照。每项须覆盖冻结的全部成功用例。试点阶段未取得的层次不外推，失败或失效门不计分。executions 保存已封存的观测指针、完成用例、原生补跑和已解决失败索引。

交付可运行包时 source、dependencies 对齐对应候选实物，发布包额外核对 artifact。短任务和受阻回收不能授予发布资格。最终必须检查 ready_for_release、field_coverage、operation_coverage、未决项和所有阶段状态。

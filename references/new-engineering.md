# 新建第二阶段 · 工程初始化与基础框架建设

从[已验收的需求记录](new-requirements.md)开始。使用 Python 3.11+（标准库 tomllib）、Rust 和 Cargo 1.85+、rustfmt、Clippy 以及本机链接器。保留 Cargo 缓存或允许获取锁定依赖。工作区使用 Rust 2021。第一次运行会在两个隔离的临时目录编译，给源码、目标文件和原生记录留足空间。

## 个人自动化

在 Skill 根目录运行。以下假定第一阶段指定的路径为 ../probe-api、记录目录为 ../plan，实际执行沿用原委托。Codex 读取方法、完成生成、检查和追溯。默认不需要签名或人工确认。

```powershell
$r = '../plan'
$project = '../probe-api'
$e = 'scripts/engineering.py'
python -B $e assist
python -B scripts/new_project.py $project --name probe-api --requirements $r
python -B $e check $r
python -B scripts/requirements.py trace $r --through 2
```

需要先看候选工程时可单独执行 `python -B $e build $r`。初始化器会复验已有候选。check 核验候选、原始证据、签名要求及已安装工程，installed 表示是否已写入目标。trace 只有在落盘回执与原件一致时才将 P2-WORKSPACE 标为 linked。下载的示例项目可以独立运行 Cargo。复验原委托须保留原记录、位置和工具平台。

## 企业严格验收

先完成第一阶段独立签收。沿用原策略、模式及从可信渠道取得的摘要。第二阶段的两位签署人分别核对候选、日志与 build 返回的 statement，在各自环境执行对应的 sign。签名绑定本阶段用途、原委托、完整工程、验收报告和原生证据摘要，复核人还绑定采集人签名。第一阶段签名不可复用。私钥和策略保留在项目及记录目录之外。禁止代签。

```powershell
$opts = @('--mode','enterprise','--policy',$policy,'--config-pin',$pin)
python -B $e assist
python -B $e build $r @opts
python -B $e sign $r @opts --role collector --key $collectorKey --statement $statement
python -B $e sign $r @opts --role reviewer --key $reviewerKey --statement $statement
python -B $e check $r @opts
python -B scripts/new_project.py $project --name probe-api --requirements $r @opts
python -B scripts/requirements.py trace $r --through 2 @opts
```

## 十个辅助 Skill 的分工

按[固定版本清单](engineering-methods.json)读取 20 节原文。[执行器](../scripts/engineering_methods.py)消费委托、已验收的模块和场景、固定模板、源码、Cargo 解析图、原生测试和两次构建记录。每个方法有独立的结果文件及输入、章节、输出摘要。检查器从原件重新计算全部结果。Markdown 只作为方法说明，不执行其中的程序。复用重构方法时仅采用下表所列的工程检查，重构专用的授权、批次、旧基线、G09 制品与生产动作仍限定在原流程。

| 方法 | 具体应用 | 主要结果 |
|---|---|---|
| rust-workspace-engineering | 清点成员、目标类型、入口、层级及逐文件摘要 | workspace-manifest、crate-inventory、directory-manifest、source-file-manifest |
| rust-dependency-management | 对照解析边、声明、版本和校验值 | dependency-inventory、feature-matrix |
| architecture-blueprint-generator | 按实际 crate 关系和需求边界建模 | architecture-model |
| architecture-conformance-review | 在本次授权工作区核对允许方向和实际邻接表，复查偏差 | architecture-rules |
| rust-configuration-management | 读取配置入口并核对原生正反例 | configuration-schema、environment-matrix |
| rust-service-foundation | 追到函数、协议、诊断和资源接入条件 | component-inventory、lifecycle-model、http-foundation、error-catalog、observability-plan、infrastructure-plan |
| engineering-quality-automation | 检查脚本、CI 与恢复链 | recovery-plan |
| reproducible-build-verification | 对比两次独立构建的输入、环境和二进制 | toolchain-manifest |
| pilot-project-engineering | 选择干净工程入口、继承边界、固定模板与恢复点 | project-profile、requirements-baseline、engineering-scope、template-manifest |
| documentation | 从用例、验收标准和归属关系生成双向索引 | traceability-matrix |

## 强制验收 E01–E25

| 门禁 | 逐项拦截条件 |
|---|---|
| E01–E05 | N01–N20 未通过或签名不足、名称、目录、范围、修订不符、工具链不合格、模板来源、清单或内容变化、工程文件缺失、多余或被替换 |
| E06–E10 | 工作区成员和入口不符、crate 依赖违规、来源、特性、用途缺口、Cargo.lock 版本或解析边不符、A001–A012 架构检查失败 |
| E11–E15 | 目录漂移、四库缺失、应用装配不完整、配置读取、默认值或非法值测试失败、启动及优雅关闭路径缺失 |
| E16–E20 | HTTP 基础行为异常、DTO 校验失败、错误响应或诊断不符、资源未关联使用者和探针、脚本、CI、格式、Clippy 或原生测试失败 |
| E21–E25 | 双目录重建、输入或二进制不一致、失败未处理或恢复链错误、十个辅助方法有缺口、需求至工程双向索引不完整、交付、回执或独立审批不完整 |

最终在 docs/02-engineering/ 交付《项目工程初始化与基础框架建设报告》。25 章内嵌工程架构、Workspace、crate 依赖、目录、生命周期、HTTP、配置资源及质量门禁八图。diagrams/ 包含独立 Mermaid 源文件。表中 23 份结果加 skill-execution 和 verification-report 共 25 份 JSON。逐文件清单覆盖工程输入，报告附件用 verification-report 单列，外部 seal.json 覆盖整个候选，避免自引用。模板按 [34 个文件](engineering-template.json)的 LF 规范化字节校验，更改模板应复核差异，更新清单与源码固定摘要并重跑反例。

## 执行与恢复

- scripts/ 下的 preflight、requirements、template、workspace、dependencies、architecture、configuration、verify 均为可执行 Python 脚本。示例用 `python scripts/verify.py`。template 供初始交付时使用。生成的 GitHub Actions 工作流在 push 和 pull request 上执行常规检查。实际远程 CI 结果须由仓库运行记录提供。
- reproduce 和 recover 需传 Skill 目录、原记录目录和适用策略参数，使用绝对路径。也可从 Skill 根执行 `python -B $e reproduce $r`，同一工具环境重建两次并与原制品比对。原生 stdout、stderr、构建记录及两个二进制保留在记录目录 engineering/logs/。工程和 Skill 分发包均不携带这些文件。
- 生成或安装失败时查看 engineering-events/。修复后运行 `python -B $e recover $r` 复验环境和空目录，再重试原命令。保留失败与恢复的摘要链。企业模式所有命令均附原策略参数。原候选或需求已变化时使用新修订。发现用户文件时停止，不代为删除。
- 将原始候选和回执保存在项目外。个人模式提供本地一致性复验，无法证明同一操作者未重写整份记录。独立签署请用企业模式。交付检查不包含真实 HTTP 进程或生产放量授权。
- forward 从每个用例定位模块、功能、需求依据、文件和组件，reverse 从具体工程对象反查用例。通用库和工具归入共享基线。外部资源按实际使用者分配，只记录接入计划。按[第三阶段启动基线](../assets/workspace/docs/new-service.md#验证启动基线)取得真实证据并关联 P3-BASELINE。阶段五实施时允许工程源码演进，封存候选和两阶段报告仍然复验。

## 统一执行与证据

[统一入口](new-automation.md)在需求通过后继续本阶段。除编译十个脚本外，在第一份隔离构建中实际执行 CI 的七个脚本，逐项绑定命令、退出码与输出。workspace 使用预期的成员清单，随后以 Cargo 元数据再次核验。独立进程重放工程方法，核对十组任务产物。E01–E25 在 verification-report.json 中逐项给出期望、观测、来源和摘要。

可通过需求中的 K_BODY_BYTES 冻结请求体上限，生成时同步调整应用与越界测试，默认 4096 字节。应用向标准错误输出请求标识、状态和正常退出事件，不记录请求内容或凭据。运行时门禁将真实 HTTP 响应逐项与进程日志核对。

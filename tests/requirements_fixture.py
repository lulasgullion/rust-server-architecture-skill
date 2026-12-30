"""Generic service used exclusively as synthetic planning input."""

BRIEF = """为已授权调用方提供输入大小检查，接受 1 至 64 字节，越界拒绝。
向隔离存储写入一次探测记录，返回记录编号，存储不可用时不写入。
"""


def populate(plan):
    p = plan["project-profile"]
    p.update(background="本报告使用合成需求示例，不代表真实项目委托。验证服务能否在隔离环境中提供边界检查和可读回的写入探测。",
             architecture="HTTP 入口装配独立的输入检查和写入模块。写入模块复用检查器，在存储适配层提交数据。")
    p["terms"]["有效载荷"] = "调用方提供的 UTF-8 字节序列"
    plan["project-scope"]["goals"]["G2"] = dict(objective="检查输入并验证隔离写入",
                                                measure="边界、权限、提交与依赖拒绝用例全部符合预期")
    plan["modules"].update(
        M2=dict(name="输入检查", responsibility="按编码后的长度判断请求是否可接受", depends=[],
                acceptance="边界内返回字节数，超出范围拒绝，拒绝无写入"),
        M3=dict(name="写入探测", responsibility="提交探测记录并返回标识", depends=["M2"],
                acceptance="成功只新增一条，失败前后记录数一致"))
    plan["roles"]["R2"] = dict(name="已认证测试客户端", permissions=["probe:check","probe:write"])
    plan["functional-requirements"].update(
        F2=dict(title="检查输入长度", module="M2", goal="G2", sources=["S1"], priority=1, batch=1,
                description="接收 1 至 64 字节的有效载荷，按字节数校验", role="R2", permission="probe:check",
                protected=True, method="POST", path="/v1/check", inputs="UTF-8 字符串 payload",
                outputs="字节数或拒绝码", entities=[], dependencies=[], effects=[], recovery="只读，可安全重试",
                acceptance="1 和 64 字节通过，0 和 65 字节拒绝，无凭据拒绝"),
        F3=dict(title="提交探测记录", module="M3", goal="G2", sources=["S2"], priority=2, batch=2,
                description="为每个唯一请求号创建一条探测记录", role="R2", permission="probe:write",
                protected=True, method="POST", path="/v1/records", inputs="唯一请求号和有效载荷",
                outputs="record_id 或错误码", entities=["E1","E2"], dependencies=["D1"],
                effects=["保存记录"], recovery="按请求号读回，确认未提交后重试",
                acceptance="成功返回唯一编号，可独立读回，拒绝不写入"))
    cases = plan["use-cases"]
    for i, length in enumerate((0,1,2,63,64,65),3):
        valid = 1 <= length <= 64
        cases["C"+str(i)] = dict(feature="F2", kind="success" if valid else "rejection",
            given="已授权，按 UTF-8 编码", request=f"提交 {length} 个 ASCII 字节",
            steps=["构造指定长度输入","调用检查入口并核对响应"], status=200 if valid else 400,
            expected=f"返回字节数 {length}" if valid else "返回长度错误", before="无写入", after="无写入",
            effects=[], readback="独立测量请求原始字节并对照结果")
    for i, feature in enumerate(("F2","F3"),9):
        cases["C"+str(i)] = dict(feature=feature, kind="rejection", given="缺少身份凭据",
            request="提交一个合法字节和唯一请求号", steps=["移除凭据","发起请求","核查无新增记录"],
            status=401, expected="拒绝未认证访问", before="无记录", after="无记录", effects=[],
            readback="按请求号查询，结果为空")
    cases["C11"] = dict(feature="F3",kind="success",given="已授权，存储可用", request="新请求号和一个字节",
        steps=["发起请求","读取返回编号","独立查询存储"], status=201, expected="返回刚写入的唯一编号",
        before="无记录", after="一条已提交记录",effects=["保存记录"],readback="按请求号检查数量和编号")
    cases["C12"] = dict(cases["C10"],given="有权限但存储不可用",steps=["停止隔离存储","发起请求","恢复后查询"],
                         status=503, expected="返回依赖不可用")
    plan["data-entities"].update(
        E1=dict(name="请求标识",module="M3",source="请求头",lifecycle="测试后随记录清除",relations={"E2":"一对一"}),
        E2=dict(name="探测记录",module="M3",source="已通过检查的输入",lifecycle="隔离环境结束前清理",relations={}))
    plan["external-dependencies"]["D1"] = dict(name="隔离存储", purpose="记录提交与独立读回", prerequisite="可清理的测试实例",
        failure="拒绝新写入", recovery="恢复连接后按请求号对账",probe="提交测试记录，读取并清理")
    for row in plan["nonfunctional-requirements"].values():
        row["modules"] += ["M2","M3"]
    plan["nonfunctional-requirements"]["Q1"].update(metric="各端点 P95 延迟", target=250, unit="ms",
                                                  verify="目标负载下按端点统计成功请求延迟")
    plan["technology-selection"]["T2"] = dict(area="隔离存储", constraints=["K1"], selected="独立测试数据库",
        alternatives=["进程内集合"], fixed=False, basis="独立进程能够验证实际提交",cost="需启动实例并清理",verify="停机后重新查询")
    plan["capacity-plan"].update(peak_rps=80,concurrency=20,instances=2,instance_rps=60,reserve_percent=25,
                                 basis="合成测试负载假设，尚未实测",validate="逐档压测并核对 P95 和成功吞吐")
    plan["risk-register"].update(
        X2=dict(module="M2",dependencies=[],trigger="编码后长度越界",impact=3,probability=3,owner="接口维护者",
                mitigation="只按字节数校验",recovery="拒绝并返回长度错误",verify="用 0 和 65 字节验证拒绝"),
        X3=dict(module="M3",dependencies=["D1"],trigger="提交后连接中断",impact=5,probability=4,owner="数据维护者",
                mitigation="以请求号保证唯一",recovery="重连后按请求号核对",verify="断开连接再验证没有重复记录"))
    return plan

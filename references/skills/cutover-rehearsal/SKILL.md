---
name: cutover-rehearsal
description: 按流量档位演练并验证新旧版本共存、写入接管和游标。
---

# Cutover Rehearsal

## Verify traffic steps

先验证旧入口，再以部分流量演练共存，最后接管。每档比对路由计数、版本响应与唯一写入方。

## Transfer write ownership

冻结旧端写入并确认排空，再转交写权限、消息游标和任务租约。用独立观察证明任意时刻最多一方能提交。

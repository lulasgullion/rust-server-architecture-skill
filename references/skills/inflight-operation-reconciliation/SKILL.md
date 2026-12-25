---
name: inflight-operation-reconciliation
description: 将每个已受理操作对到账本、终态和副作用。
---

# Inflight Operation Reconciliation

## Reconcile accepted operations

冻结在途编号、操作和预期提交次数。对照受理方、移交方与独立账本，逐条检查副作用和最终归属。

## Check ambiguous acknowledgements

对重复投递、无回执和旧端重连先查提交记录，区分重试与重复生效。核对去重键、偏移量和生效次数。

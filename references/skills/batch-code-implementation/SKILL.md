---
name: batch-code-implementation
description: 按已冻结任务落实工程源码、行为和恢复路径。仅在分批重构 G09 的授权工程内使用。
---

# Batch Code Implementation

## Implement the task

Start with the smallest failing example. Reuse approved pilot infrastructure. Implement the operation through its real entry, including validation, authorization, state changes, error handling and side effects. Link the exact code lines and test ID to the task.

## Verify the source and recovery

Build from the reviewed export. Compare every added, edited, deleted or moved file with the change budget. Exercise misconfiguration, startup and shutdown. Rehearse recovery under isolation and compare independent before, changed and restored observations.

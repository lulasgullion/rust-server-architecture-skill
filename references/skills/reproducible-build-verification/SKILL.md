---
name: reproducible-build-verification
description: 在两个独立干净目录中复建同一候选并比较字节。
---

# Reproducible Build Verification

## Isolate both builds

从同一签收源码分别解包到两个空目录，使用冻结的构建入口、依赖和环境，保留不同运行号与原生记录。

## Compare binary digests

分别读取两次输出并与 G09 制品按字节比较。核查生成后源码是否漂移，记录环境和非确定性来源。

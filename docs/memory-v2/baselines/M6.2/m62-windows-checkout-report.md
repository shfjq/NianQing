# M6.2 Windows 冻结源码清单字节兼容调查

## 证据与根因

固定工具源 `bb1bcdc75afd666a06658490027e7d8bf96e21fc` 的真实 Hosted Windows CI（Native #13 / run 47256782461，job 144785933413）实际报告 489 tests、4 failures、40 errors、0 skipped。公开失败注释明确显示两个 `test_business_archive_extracts_only_exact_frozen_bytes` 在 `_copy_business_source` 的 RAW map/archive SHA 校验处拒绝，部分后续 errors 来自同一 module fixture。原始注释保存在 `m62-windows-checkout-annotations.json`，不以本次通过结果覆盖。

未放宽任何校验。在临时 Git 仓库中保留原始四个 Git blob，启用 `core.autocrlf=true`、`core.eol=crlf` 并真实 checkout。结果为两个 ZIP 完全不变，而两个 map 从 LF 转为 CRLF：

| 清单 | Git 原始字节 | checkout 字节 | checkout SHA-256 |
| --- | ---: | ---: | --- |
| legacy | 13408 | 13542 | `c3a97023e58af73f4f3ecbe17308034788d432424af2f10e73c52202af00c544` |
| candidate | 10751 | 10862 | `0695665c4ee722f95c79242b4dc464e5fc26131f3cc51f17c8cc6998257e36a1` |

逐字节验证表明唯一变化是每个 LF 增加 CR；分别为 134 和 111 处。controller 安全拒绝 `M62_FROZEN_SOURCE_CHANGED`，builder 安全拒绝 `M62_PACKAGE_ARCHIVE_BYTES_CHANGED`。使用上述 Windows checkout 字节直接调用四个原测试断言，精确复现 4 failed / 0 passed / 0 skipped（0.50 秒）：两个 controller 精确提取测试、两个 builder 全叶校验测试。它们与 CI 的总失败数相符，但本报告不冒充已下载完整 CI JUnit；公开注释最多保留十条。

原先猜测 `test_archive_extraction_preserves_existing_destination` 也会失败不成立，因为 `Refused` 继承 `ValueError`，该断言接受此类型。没有据此修改测试预期。

## 最小修复

仅新增根 `.gitattributes`，对以下两个精确路径设 `-text`：

```gitattributes
/experiments/memory_m6/legacy-source-map.json -text
/experiments/memory_m6/candidate-source-map.json -text
```

这两份清单是按 RAW 字节固定的验证材料。规则禁止 Git 平台换行转换，不修改任何 map/ZIP 内容、任何业务源码、任何哈希常量，不把校验改为 canonical JSON，也不全局改变其他源码的换行方式。两个 ZIP 及其 124/99 份叶文件继续严格匹配原固定来源。

## 修复验证

新增暂存测试 `m62-windows-checkout-tests.py`：

1. 没有属性规则时真实 Git checkout 重现换行变更，并验证 controller/builder 必须拒绝且不得开始提取。
2. 有属性规则时旧源 map/ZIP 完全等于 Git blob，124 份叶文件全部 SHA 正确。
3. 有属性规则时新源 map/ZIP 完全等于 Git blob，99 份叶文件全部 SHA 正确。

两项通过路径同时检查普通 `ordinary.txt` 仍转 CRLF，证明只是精确路径修复。最终专项 **3 passed / 0 failed / 0 skipped，0.45 秒**；Ruff 与格式检查通过。此前红测完整保存。

此处使用 Linux Git 模拟 Windows 的换行 checkout 语义，不是新的 Windows SDK 运行或 DSH 实机验收。真正 Windows 修复效果仍以修复提交后的 Hosted Windows CI 为准。全程真实模型请求为 0。

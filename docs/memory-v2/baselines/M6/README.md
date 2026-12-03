# M6 准备证据与软件协议测试

基线`fdc84e4 / v0.6.0a41 / Schema9`。[完整方案](../../M6-preparation.md)区分真实连续模型评估、真实框架配测试替身与零调用准备。本轮真实模型请求0，不含M6事实/人格/自然度/更新评分。

| 文件 | 真实范围 |
| --- | --- |
| [verification.json](verification.json) | 两档请求/Token规划、实际测试范围、包校验及未验证项 |
| [special-final.xml](special-final.xml) / [日志](special-final.txt) | 最终56项协议专项：29入口/封存、16框架配替身、11预算 |
| [entry-before.xml](entry-before.xml) / [日志](entry-before.txt) | 初期21过/2失败的字段命名对齐，不是模型质量结果 |
| [harness-before.xml](harness-before.xml) / [日志](harness-before.txt) | 初期11过/1失败，新增测试误查revision.key，保留 |
| [harness-intermediate.xml](harness-intermediate.xml) / [日志](harness-intermediate.txt) | 中期14过/2失败：测试初始化时机、结构状态名同步，保留 |
| [sealing-entry-final.xml](sealing-entry-final.xml) / [日志](sealing-entry-final.txt) | 29项入口与稳定封存：进程退出、锁忙、安全路径等 |
| [manifest-issue-before.json](manifest-issue-before.json) | 首版临时WAL/SHM清单不稳定，旧包不得当正式完整包 |
| [minimum-unsealed-manifest.json](minimum-unsealed-manifest.json)、[recommended-unsealed-manifest.json](recommended-unsealed-manifest.json) | 原不合格manifest保持不变，不补造消失的临时文件 |
| [tested-code.json](tested-code.json) | 最终完整回归前冻结的301份项目Python源码 |
| [protected-originals.json](protected-originals.json) | 98份生产/配置/既有Provider和M5文件逐字节保持 |
| [prepared-minimum/manifest.json](prepared-minimum/manifest.json) | 2个正式首轮零请求准备样本的文件索引 |
| [prepared-recommended/manifest.json](prepared-recommended/manifest.json) | 4个正式首轮零请求准备样本的文件索引 |

`prepared-*`这里只提交JSON观察与索引；**不是完整数据库包**。为避免把隔离库与随机journal秘密加入Git，SQLite及journal原文件仅随交付ZIP保存。按索引验证整个payload时，应使用该ZIP解压后的minimum/recommended目录；不能在只含JSON的Git子目录假称全包校验通过。

正式ZIP为`nianqing-m6-preparation-20261203.zip`，SHA-256：`a30c85f13f01742fa24156673abd2dcd844df2b15cde754b5a000abf5cdfc734`。包内数据均为新合成测试状态，不导入生产，不作为恢复激活凭据，不含模型API Key、真实用户聊天或人工评审结果。

当前每序列只有第一轮实际插件输入，无模型回复或提取输出；后续均为`NOT_EXECUTED_AWAITING_PRIOR_REAL_REPLY`。Token表仅从实际首轮长度校准基础、用数值假设规划未来上下文，绝不构造假的未来助手回复。

字面脱窗结构证据、模型事实正确、自然度与人格连续是不同问题。`COMPLETED`只是执行状态；真实质量四维仍未评。原M5八次完成属于用户报告，不在此目录生成伪造的原答卷。各专项与全量有重叠，不能相加成新的测试总数。

最终完整记录：[full-final.xml](full-final.xml) / [日志](full-final.txt)，**3002 passed、0 failed、0 skipped（675.49秒）**，新增56项已包含；[旧目标首次诊断](full-runtime-diagnostics.json)保持原观察语义，不改变任何旧安全门。301份Python及98份受保护输入校验一致，Ruff/格式通过，仅原audioop警告。推送后CI实际状态由交付消息和GitHub运行链接核验，不提前填绿。

# M6.1 已完成证据的公开子集

本目录是本次最终交付的公开证据子集，不是 DSH 原始运行目录，也不是新的真实模型结果。审查源码固定为 `2d4bd579491f1cea2e05b1236fbc06c501d44d40`，对照基线为 `09bf8105eb565f03c6c4d6047cedd66f4b471f23`。本轮这些离线审查、测试和证据整理没有调用真实模型或发送 QQ 消息。

## 必须分别理解的两件事

1. **原 M6 第 1 组第 6 轮故障：根因仍未确定。** 原报告将该轮解释为请求派发前失败；现有记录为 calls=0 且没有 wire/actual_llm_kwargs/chain 证据。这不能单凭计数证明从未进入派发包装层；云端也没有原私有运行数据库和完整逐轮输入。六条历史消息的替身复现正常，两个受控故障可以产生相同表面现象，所以不能依据相同错误外观认定原始异常类型，也不能宣称已修复原根因。已交付诊断和父任务只读快照工具供 DSH 在新副本中验证。
2. **本轮实际引入且定位的兼容回归：已实施最小修复，完整最终回归另报。** 第一轮全量 `first-full-regression.*` 真实结果是 3315 passed、1 failed、0 skipped。失败为原有 pending reconciliation 框架测试。第一版新增独立诊断审计类别，使原有权威状态水位变化。修复将经过精确五字段验证的诊断放入原有非权威 `model` 类别的 `chat_failure_diagnostics_v1` 信封，原终态字符串仍最后写入。`privacy_proof`、`privacy_reconciliation`、journal、恢复规则及其他权限门没有放宽。原有失败测试没有删除或修改答案；`original-reconciliation-and-proof-final.*` 三项均通过。旧第一版独立诊断类别行不回写、不删除，若旧 pending 凭证受其影响仍保守拒绝。

## 文件分组

- `M6-public-result.original.md`：用户提供的明确公开版，原样保留，4202 字节。详细报告只在 `user-report-inputs.json` 保存字节数和 SHA-256，不公开正文。报告中的主观评分不是独立人工验收，报告也不等于云端直接核验了原九次请求。
- `first-full-regression.*`、`first-full-runtime-diagnostics.json`、`first-full-tested-python.json`：第一轮完整回归及冻结信息，保留失败原貌。
- `initial-*`、`*-before-*`、`*-initial.*`、`parent-snapshot-second.*`：开发过程中的真实失败记录。包括模型审计末行兼容、合成夹具未关闭 WAL、JSON 列表、旧历史兼容和 proof 测试缺少事务等问题。新 proof 测试最初 `before is None` 是夹具没有 `BEGIN`，不是把安全断言放松后通过。
- `*-final.*`、`corrected-audit-and-framework-targets.*`、`parent-snapshot-validated.*`、`native-proof-after-model-envelope.*`：已经结束的专项结果。不同运行大量重叠，**不得累加为独立测试总数或当作完整最终回归**。
- `completed-test-counts.json`：逐份 JUnit 的原始统计。
- `source-c1-native-*`、`source-c1-ci-run-snapshot.json`：第一版固定源码的 GitHub 托管合成 Windows/Linux 原生测试记录。它们不代表 DSH 的 Windows 实机、移动 SSD 或断电测试。Windows 记录的 Python 版本依记录本身为准，不替换为本地版本。
- `source-c1-security-review.json`、`final-source-c2-security-review.json`、`audit-envelope-readonly-review.json`、`audit-envelope-invariant-probe.py.txt`：只读审查及合成 SQL 不变量验证。
- `final-source-safety-comparison.json`：21 个安全、配置及业务核心文件与基线逐字节一致的 SHA-256 对照。生产侧改动范围仅为安全诊断及原有聊天参数构造提取；Schema 9、业务版本 v0.6.0a41、关闭的功能开关保持。
- `evidence-manifest.json`：本子集每个文件的 SHA-256（不包含清单自身）。

## 明确不包含与未验证

- 最终 C2 完整本地回归已结束：3318 passed、0 failed、0 skipped（844.19秒），361项框架集成，320份Python前后完整哈希匹配；见 `full-final.*` 和 `verification.json`。其后仅更新两份交付测试/脚本并单独验收，没有改变已测业务源码。Source CI #82另为3317 passed、1 skipped、0 failed；不要与本地混写。
- 不包含私有原始父数据库、WAL、journal、聊天上下文、克隆数据库、`/tmp/m61-cli*` 私有输出或详细用户报告正文。
- 当前 paid `run` 无条件拒绝，没有 force 开关；前五轮不重放，原失败第六轮不重置，新任务用独立 attempt。剩余预算为 37−9=28，但原始异常及修复未获证实时不启用真实 continuation。
- 父任务需停用且 WAL 封存，快照使用 SQLite Backup API 并在前后核对原件。缺失/非空 WAL、缺少绑定 journal、未知来源、未完成 pending 等情况拒绝，不会对原件做修复或 checkpoint。
- 本地故障和网络拒绝测试不是云端计费证明、跨回滚域新鲜度证明、真实断电/Windows ACL 证明。没有私有原件和 DSH 实测时，原根因仍为 UNDETERMINED。

合成断言、用户报告事实与未验证边界必须分开陈述；不要将报告里的旧“剩余30次”或“重复全部20轮”的建议当成执行授权。

## 最终交付核验

`full-final.*` 保留完整新运行，`package-source.*` 为实际解包 C2 源码子集302通过，`delivery-final.*` 为11项容器检查，`powershell-final.json` 为最终包20/20离线下载器测试（Linux PowerShell7.7，不是Windows5.1）。上述专项不与全量累加。最终包125份源码逐字节匹配固定C2，原有隐私/配置和语料保护文件未变。

`source-c2-*` 以及`source-c1-plugin-*`保存公开GitHub run/job/annotations/artifact元数据；签名artifact下载体在当前网络未获取，不冒称取得远端完整JUnit。源CI82成功与源CI81真实失败都保留。后续最终交付Commit的实际CI状态由可信交接单独核验，不写自引用Commit。

本目录失败JUnit中的堆栈属于明确合成测试的pytest证据，不是实际运行诊断输出；真实诊断五字段不记录异常消息或堆栈。原M6根因仍未知，当前只能由DSH在本地原现场做零调用取证。

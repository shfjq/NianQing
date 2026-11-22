# Memory V2.1：在线 pending intent 可信对账

2026-11-22（Asia/Shanghai）。基线 `059a9e2` / v0.6.0a33 / Schema 9，交付 v0.6.0a34 / Schema 9。本轮只实施在线对账，不启用记忆融合、正式恢复或跨设备迁移。所有验证使用合成数据库和测试 journal。

## 1. 修改前的风险分析与方案

现有生命周期：SQLite `BEGIN IMMEDIATE` → 独立 journal fsync 发布 intent → 原 SQL 事务写 `privacy_applied` 并执行清理 → SQL commit → journal 追加 completed。journal 与 SQLite 没有跨存储原子事务。

| 中断位置或状态 | 风险 | 本轮规则 |
| --- | --- | --- |
| 登记未成功发布 | SQL 不能假定已有可靠删除登记 | 沿原异常处理回滚，不重建/清空 journal |
| intent 已发布，SQL 未开始或已回滚 | journal 留存，DB 未变化；两种情况可能具有完全相同的持久化状态 | 只称“可验证的未提交原状”；必须有新冻结证据且当前完全匹配才允许重放，**不伪造更细失败原因** |
| SQL 已提交，completed 写入失败 | 直接重放可能重复应用状态；只看 marker 也可能漏清正文 | 核验原 intent 绑定、准确版本/范围及实际清理结果，只补 completed |
| marker、来源或实际结果不匹配 | 可能是损坏、旧副本或未知 writer | 安全拒绝，不强行改 marker |
| SQL 或完成登记提交后抛错 | 异常不能证明是否已提交 | 保留实际持久状态，重试重新核验，不做猜测式补偿 |
| 并发对账/正常写入 | 旧检查可能过时，整个 journal 文件的并发修改可能丢记录 | 应用写者统一 DB 写锁→journal 锁；两阶段重新核验 head，陈旧 checkpoint 拒绝 |
| 复制数据库或隔离副本 | 同 ledger_id、同 SQL marker 不证明是当前在线权威库 | 拒绝隔离标记/隔离重放结果，并核验当前文件实例；不采纳恢复副本证书 |

风险分析及拟实施方案先在开发会话中输出，随后实现。未修改 Schema 9 或已发布迁移。

## 2. 可自动处理范围与证据

新增 `privacy_proof.py`，只为 **Schema 9 的新 `privacy_deleted` / `source_revoked`** 尝试冻结无正文 `details.online_v1`。已有 journal format 1、旧空 details 记录继续可读；新 details 是严格版本化契约，未知字段/损坏记录拒绝。旧程序不认识新 details，会拒读 journal，须固定 a34 及后续兼容版本，不能降级处理。

证明包含目标 ID、确切 head revision、来源事件/状态/性质、原场景与当前作用域、相关历史版本/事件/活动结果 ID、人物 epoch、审计水位和当前数据库文件实例摘要。版本通过原 `_matches` 与真实 actor/scope 检查；不会把 AI/第三方目标登记为本人已核实事实，也不会记录私人正文、模型推理、内容指纹、API Key 或绝对路径。

依赖范围复用 `dependency_impact.plan`。目标集、版本或闭包变化，未知/缺失读取依据，未登记 writer 或预算不足，都不能取得可自动重放的证明。没有正文、没有任何读取边的既有 `privacy_erased` 墓碑可以被明确验证为无输入；不因此把 legacy_unknown/partial 改写成完整历史。无法取得证明时，原合法隐私删除仍走既有受控路径；如果随后出现 pending，则不能自动对账，必须受信审查。

审计水位只排除已知不写记忆正文的 `lifecycle/model/message` 诊断类别，避免错误日志或正常停机本身使原状不可恢复；这些日志不构成来源证据。实际来源事件状态、当前行与版本、epoch 和闭包仍须精确匹配。未知状态 writer 的审计变化不会被当作可忽略日志。

`privacy_registry.intent` 在原 SQL 事务写 `privacy_online_bound_v1`，绑定 ledger_id 与完整 intent hash，保留原 `privacy_applied` 动作字符串。两个标记都必须唯一、相符，并且实际效果可验证；不能凭存在任一标记就宣布完成。

普通 `memory_updated`、共享撤回、复杂事实纠错及旧无证明 intent **不自动重放或补完成**。不能把它们当作永久隐私删除。来源缺口不按文本相似度、当前 head 或“目标已经不存在”反推历史。

## 3. 两阶段在线协议

受信 API 为 `await store.reconcile_privacy(event_id, trusted_checkpoint=...)`，实现于 `PendingIntentReconciler`。没有注册模型工具、聊天自动修复命令或新调度器。

1. **准备/提交阶段**：选定已有在线库，取得 `BEGIN IMMEDIATE`，核验外部提供的当前可信 head、角色绑定、文件实例、记录、SQL 标记及原状态。已提交则只检查结果；未提交且原状完全可证时，复用现有在线 apply、排队失效、目标清理及 `_purge`，同事务写原 intent 的已应用绑定，校验后提交。只使 epoch 失效一次，不发消息、不重演情绪/关系/人格成长/目标进度。若存在另一条未应用 intent，则拒绝猜测操作顺序。
2. **完成阶段**：重新取得数据库写锁和最新 head，检查已持久提交的绑定与实际效果，才能由 `complete_checked` 追加 completed。两阶段之间 head 改变时拒绝本次完成；已提交删除保持有效，之后须拿新的可信 checkpoint 重核。此阶段 SQL 只写固定脱敏审计，失败不会撤回第一阶段的已提交删除。
3. **重复请求**：只有完整绑定与实际结果仍有效时返回 `already_completed`，不再执行清理或增加状态影响。旧 checkpoint 失效不会自动改用任意本地 head；线程/进程竞争者可以安全拒绝后由受信调用方重试。

结果区分 `verified_uncommitted_replayed`、`committed_pending_completion`、`already_completed`；未提交原因明确为 `not_started_or_rolled_back`，不能细分的情况保持未知。错误只给固定的 journal、SQL、证据/绑定或权限边界分类，不记录底层异常值和私人内容。

普通事务结束的 `Storage.complete_privacy` 也取得同一个 SQLite 写锁，修复此前完成登记未参与应用级跨进程串行化的问题。低级 `PrivacyJournal` 自身仍不是多进程同步服务；任意外部程序绕过 SQLite 锁修改文件不在可证明并发协议内，不能据此承诺不会丢更新。

## 4. 实际结果检查与启动限制

对账重新读取选定在线连接，检查目标当前/历史版本、FTS、读取回执和边、相关正文及人格来源回执是否残留；复用现有有界残留检查器，但**绝不把隔离副本的检查报告、重放结果或 marker 当在线提交证明**。还须独立存在匹配的在线 intent 绑定。

事件范围须有无正文 `privacy_erased` 墓碑且不存在原 dialogue 或读取边。目标删除不允许遗漏 FTS、摘要、派生记忆或已知辅助来源；损坏、残留、来源不明或预算不足拒绝。继续复用 D2-B1 实时历史消费安全门，不因对账完成而放行失效上下文。全量第三方 writer、媒体文件、备份或设备并未因此取得覆盖证明，返回 `all_writers_verified=False`。

启动时只核验 pending 是否确实已经提交，**不追加 completed、不重放**。未应用 intent 继续由原门阻止启动；旧未知 pending、错误标记、来源/结果不能证明时也拒绝启动并要求受信审查。原聊天、人物/作用域、memory_id 与人格/情绪/关系/目标的数据契约保持。

新增 guard 限128条 pending，沿用原闭包1024记忆/4096回执/16384行及时间预算，证明最多1MiB；人格来源残留检查有16384行/4MiB/1秒限制。超过上限拒绝，不把截断结果声明为完整。SQLite 锁等待和全局完整性查询仍有原有成本，不承诺端到端延迟 SLA。

## 5. 文件实例、可信条件及未解决风险

新增反例在修复前真实复现：一份没有隔离标记的普通 SQL 备份，也能在共享 journal 上错误补 completed，而在线库仍保留原内容。修复后冻结的是当前连接文件的设备号/inode 摘要，不保存路径；复制、替换或无法核验文件身份时拒绝 pending 对账。只在相同当前文件且身份可证时工作，不是永久把角色绑定到电脑。

这不是跨回滚域可信检查点：同一文件被写回旧内容、整盘镜像同时回滚 DB/journal、inode 重用或恶意文件系统替换仍需要独立可信新鲜度和外部安全条件，**本轮不解决**。复制/移动到另一文件系统后的旧 pending 不自动改绑；应先在可信原库对账，无法做到时保留隔离/人工审查，交未来迁移专项。已完成记录不因普通数据搬迁自动变成待重放。

调用者必须是受信管理流程，明确选择当前权威库并提供已可靠保留的最新 checkpoint。不能从一个来源不明的旧镜像读取 `checkpoint()` 再自称它是最新可信依据。现有独立 journal 不被 SQLite 备份覆盖，不为消除异常删除 pending、重置链或强制补 marker。

仍未覆盖：旧无证明 intent 的自动修复；非私人永久撤销动作的完整事务结果证明；未遵守不可变版本/读取账本的第三方 writer；媒体 Provider 文件与外发内容；所有离线副本/SSD物理残留；跨设备/跨进程不合作文件修改；Windows/真实断电/SSD实机效果。逻辑一致性依赖现有 SQLite FULL 和 journal fsync/原子发布及可信本地文件系统，注入异常测试不等于真实物理断电验收。

## 6. 操作与测试

最终专项 **165通过、0失败、0跳过**；完整回归 **2038通过、0失败、0跳过，238.65秒**。其中真实AstrBot4.29.4框架264项、本地1774项，原1990项保留，新增48项，原95份测试文件字节未改。158文件源码manifest运行前后一致，155份Python AST、Ruff/158份格式、冻结锁文件及差异检查通过；仅既有audioop弃用警告。专项包含在全套，不重复计数。

```python
# 仅限受信管理代码；变量不得由模型/不可信旧镜像自行决定。
store = Storage(confirmed_online_database, privacy_journal_path=independent_journal)
result = await store.reconcile_privacy(
    pending_event_id, trusted_checkpoint=operator_retained_latest_checkpoint
)
# 保存返回的新 checkpoint；不自动把过期输入替换为任意本地记录。
```

专项及完整回归的实际结果、命令、源码 manifest 与中断记录见[机器报告](baselines/online-pending-intent-reconciliation.json)和[进度](../../PROGRESS.md)。测试直接断言数据库内容、journal 状态及无重复影响，包括注册后未执行、SQL 回滚/提交前后异常、完成发布前后失败、再次对账、线程/进程并发、状态/版本/权限变化、旧未知来源、损坏/缺失/顺序错误、错误标记、FTS/正文残留、隔离及未标记副本拒绝。真实 AstrBot4.29.4框架用本地 Provider/QQ 捕获器验证实际命令链，不操作真实账号或付费模型。

修复未标记副本边界时，先前全套被中止，部分通过数量不视为完整回归；必须以最终冻结源码的新全套为准。风险与覆盖清单不因测试通过升级为全部 writer、备份或设备已解决。

本阶段完成后停止。后续建议仍是**独立的跨回滚域可信检查点设计**，另保留旧 pending 受信审查/非私人动作证明方案；不自动开发。M3-B/C、M4、D1—D5、P6—P8、T1-C/D/E、SSD量产及其余安全恢复计划全部保留。

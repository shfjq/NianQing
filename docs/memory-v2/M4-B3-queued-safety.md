# M4-B3：queued_reads精确上下文安全闭环

2026-11-23，运行版本v0.6.0a37 / Schema9。本轮修复[M4-B2已复现缺口](M4-B2-provenance-audit.md)，不迁移记忆、不开生产compact/fusion/rank/恢复、不改QQ传输层。

## 原缺口与本轮修复

原bind保存实际memory/history/auxiliary，却丢失ReadReceipt.context_manifest。撤销about_person后原context_valid=False，队列仍可能validate=True。原测试已从“缺陷仍存在”转换为**明确的安全断言**，不是修改黄金答案或掩盖失败。

新发payload继续使用`_read_dependencies_v1`保留键，但内部`format=2`。strict业务模型解析前仍由body移除服务端封套，不向模型/QQ披露元数据。新生产能力仍关闭；现有受信队列只更换证据封套，不增加发送器或调度器。

链路为：原context核验→freeze→检查既有ReadReceipt完全一致→逐context登记→JSON持久化→执行前精确重新验证。登记owner/scope、owner epoch及policy，融合上下文还复核原受信request/run及projection signature。不能从当前head补造旧版本/重新签发旧任务。

每份真实context各自保存：

- 实际使用的memory_id、revision_id、source_event、role、via_event；总封套保留history及auxiliary，不把候选当已读。
- 原始context_v1（segments/准确refs、已披露关联、historical）；不同context不能用联合reads伪造单一manifest覆盖。
- 独立`association_guards`：实际读取版本source_revision域的完整typed关联字段集合。它是保守的控制快照，不是额外模型读取或真实性证据；避免仅复制about_person清单仍漏co_occurs/derived_from/supports原始边撤销。

绑定前先验证原融合投影仍有效，才在该事务发控制快照；执行时比较原集合与当前集合，撤销/删除/新增/修改outgoing边均拒绝。新summary指向原输入的incoming derived_from不应使本次合法整理自失效，已有定向测试。没有正文、媒体路径或凭据副本；但人物/事件/版本标识仍属敏感元数据，应受原权限和删除约束。

## 执行准入与有界性

保持调用者SQLite事务及原既有任务/账本原子边界；不跨事务或并发共享HistoryValidator。

1. 核封套版本/结构/owner/scope/覆盖状态；缺完整manifest拒绝，不填补旧证据。
2. 每个context单独validate_manifest，比较association_guards；只给明确声明的historical版本相应历史权限，legacy context不能借另一compact为旧版本取得许可。
3. 保留原HistoryValidator有界上游闭包、确切版本、当前源事件、scope和媒体授权规则。历史B没有新增记忆也必须查其上游A。
4. 保留auxiliary和goal_history；原goal_updates仅允许该活动自己的可信目标进度变更，禁止外部暂停/修订被例外掩盖。
5. 所有业务权限、预算/去重、急停、取消及真实执行前guard继续原机制。source/权限在claim后变化仍拒绝；并发仍由原task claim确保一次执行。

封套总256KB、上下文最多2、memory读取1024/history64、每context guard256，保留原时间/节点/深度门。超量明确拒绝，不截断后称完整；畸形/未知/未追踪输入仍保守拒绝。

## 旧payload规则

| 数据 | 行为 |
| --- | --- |
| format2完整合法contextual | 所有精确依赖和业务权限仍有效才执行 |
| format2缺contexts/compact manifest或不一致 | 拒绝绑定/执行，refs标未知；不重建 |
| format1 contextual | 无法证明原来是否丢过compact，**拒绝执行，不自动升级或用新快照重签** |
| format1 literal | 保持原精确来源/版本/权限检查，可正常使用；不代表任意未知模型输入已认证 |
| 无凭据/未知coverage/legacy不完整 | 原有保守拒绝，不静默清除源聊天/记忆 |

旧任务拒绝是明确的安全语义变化，不是关闭全部队列。若需要重规划，必须产生新的受信决定/完整输入，不能以“升级”名义执行旧决定。Schema9及稳定memory/person/revision标识不变；旧格式可确认ID仍保留供影响匹配。

## 删除与恢复边界

refs扩展精确association_ids并保留memory/revision/source/history/辅助标识；明确授权隐私删除沿原D2清理payload、结果/决策及依赖数据，不在审计留私人正文。

**纯关联撤销主要保证执行前实时拒绝。** 当前Impact没有统一association_ids字段；invalidate支持显式关联影响，但不能宣称所有既有边撤销都立即主动取消队列。记忆根隐私删除仍按已登记ID闭包传播，v1未知覆盖不伪称已认证。

隔离恢复借原refs理解格式，正式激活仍关闭；all_writers_verified/media_files_scanned等未覆盖状态不因本修复消失。旧pending/journal不能强改完成或补造来源，无法证明的旧数据仍须隔离/拒绝。没有宣称覆盖所有writer、离线副本、Provider留存或全盘回滚。

## 验证

新增33项及既有相关集合87项通过（Python3.12.16、AstrBot4.29.4，7.30秒）。覆盖about_person/原始event边/正式关联撤销、superseded/failed source/删除/共享撤销、历史B上游A失效、不同人物/场景、多个context、旧格式、重启、取消、4并发一次执行、claim后撤权、实际隐私清payload、SQL回滚、incoming summary、预算耗尽和畸形guard。

这些是实际合成SQLite/服务行为断言，不是接口只返回success；真实QQ未操作。最终完整回归和源码哈希以本轮机器验收/PROGRESS为准，不重复累加专项。M4-C生产准入仍不由此自动通过。

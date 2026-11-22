# M4-B2：来源与删除闭环审计

2026-11-23，基线45c04b8，业务v0.6.0a36 / Schema9。本轮只读审查及合成反例，不修改生产清理或真实数据。**已注册路径通过不代表所有writer覆盖100%。**

## 实际依赖图

```mermaid
flowchart TD
    A[受信宿主 / 活动 / 平台事件] --> B[events: actor scope status run]
    B --> C[memories: 稳定 memory_id]
    C --> D[memory_v2_meta 当前头]
    D --> E[memory_revisions + provenance]
    E --> F[memory_links 硬依赖 / typed 精确关联]
    F --> G[C3 事件 / 派生认知 / 摘要]
    G --> H[RecallView / CandidateView / EvidenceView]
    H --> I[context + context_v1 实际披露清单]
    I --> J[capture / freeze]
    J --> K[dialogue_memory_reads / history_reads / auxiliary]
    K --> L[与 dialogue 同事务提交]
    L --> M[HistoryValidator 有界重读]
    F --> N[D2 逆向影响查询 / journal / 清理]
    K --> N
```

语义相关边不是硬来源，时间先后不是因果；图表示已有数据结构，不宣称每条箭头所有writer都完整覆盖。

## 已注册路径：18类输入writer + 1类回复writer

`memory.commit_turn`、`memory.correct`、`memory.pending_claim`、`memory.claim_confirmation`、`memory.claim_lifecycle`、`memory.evidence_reassessment`、`memory.summarize`、`memory.observe_interaction`、`memory.episode_identity`、`memory.episode_step`、`memory.episode_link`、`activity.observe_chat`、`activity.complete`、`qq.observe_experience`、`qq.receipt`、`vision.persist`、`speech.persist`、`voice_choice.observe_inbound`；回复`speech.persist_history`。

这只是registry静态名单，不是全系统来源闭包证明。`legacy_live_snapshot`、`schema8_legacy_snapshot`刻意保留未知兼容身份，不能假补新来源。准确入口与旧审查继续见[writer清单](writer-inventory.md)。

| 路径 | 已有保护 | 本轮确认的缺口/后续门 |
| --- | --- | --- |
| 普通/更正/待核实/确认/重评 | 精确版本、来源类型、稳定ID、受信事件；C2独立有效证据重评 | 旧unknown不补造；复杂语义/开放世界独立性非已验证 |
| 摘要`_summarize` | 2–8受限来源、typed derived_from及权限；普通召回精确头检查 | 写入前并非全等于RecallView live/head/media gate；去重基于memory_id集合而非revision。旧调用守卫有补强，但不能作为新M4完整契约 |
| C3事件/关联 | 候选/确认/冲突/待核实状态、精确证据、受信查询 | 事件归属不等于内容真实；关联的撤销也应进入未来任务完整manifest |
| D2历史 | 新回复实际读取回执、递归上游、有界HistoryValidator；unknown/partial缺口拒绝 | 辅助字段完整性依writer而异；旧历史不能批量猜测来源 |
| 人格 | `persona_sources_v1`精确回执与撤销；全局字段保守清理 | 不具备全部状态的可重建版本化投影；本轮不重算人格 |
| 情绪/关系/同意 | 社会事件唯一、依据检查、防重复累计 | 一些贡献仍是mutable memory_id，非统一不可变版本输入；不能用查询重放社会状态 |
| 目标/成长/活动 | 既有守卫/任务胶囊/权限/取消/急停 | `GoalService._evidence`的直接写者仅检查部分owner/scope/epistemic/source；并非精确revision/闭包/media purpose完整认证。旧整理与活动完成分事务 |
| 媒体/工具 | vision/speech各自source/purpose及后代校验；旧generic回退拒绝无目的地授权媒体 | 第三方writer、Provider外部留存、原媒体/临时文件、异步缓存不全覆盖 |
| queued_reads | 精确记忆/历史/auxiliary、现有执行前重核 | **context_v1关联清单缺失：见下述实际反例** |
| 隔离恢复 | 独立journal、在线pending对账、隔离重放与拒绝正式激活 | `all_writers_verified=False`、`media_files_scanned=False`；context_v1不是恢复已覆盖完整证明 |

## 已复现未修复：压缩上下文到任务的清单丢失

`tests/test_m4b2_isolated_sql.py::test_compact_queue_manifest_gap_is_explicit_unfixed_limitation`用实际Schema9、合成人物、M3-C上下文完成：

1. 为关系记忆创建受信about_person关联并prepare compact上下文。
2. `queued_reads.bind`绑定任务胶囊：有memories/history/auxiliary/coverage，没有完整context_v1。
3. 撤销about_person后，**原MemoryStore.context_valid=False，但queued_reads.validate仍=True**。

这是一个**通过断言展示的未修复缺陷**，不是安全验收成功。compact默认关闭，不宣称当前默认QQ路径已经泄露；但未来M4消费该胶囊前必须阻断接线。下一独立修复须保存完整受信manifest并重核，或明确拒绝这类绑定；不能用“当前关着”替代契约修复。本轮禁止生产修改，因此只保存复现与准入阻断。

## 删除、撤销与查询边界

D2区分事实纠错、来源撤销、共享撤销、隐私删除；授权删除沿独立journal、可验证在线SQL证明、已知逆向闭包和任务失效。未知污染writer拒绝，unknown旧回执计数而非猜测。普通纠错保留合法历史，独立有效证据重评不能绕过明确隐私删除。

已知范围查询有上限：1024记忆、4096回执、16384行、4MiB、约1秒预算。超出应拒绝，不截断后宣称清理完整；长期容量增大须另测。`memory_history`/管理证据查询某些递归源查询未统一显式节点上限；BEGIN IMMEDIATE管理读取也有锁等待风险。`_list`先LIMIT100再accessible属于管理可用性风险，不等同prepare泄露。

全文索引触发器在当前库清理已知记忆；未来FTS rowid优化必须额外验证删除/更新映射。新索引不是第二权威库，但错触发器可能复活索引正文。本轮只在可丢弃库比较，不部署。

## 未覆盖与不作保证的范围

- 完整媒体文件扫描、Provider/第三方插件外部缓存与留存、所有自定义writer、未登记辅助状态。
- 已复制到离线介质的备份、SSD物理残留、WAL/空闲页及OS缓存的取证级清除。
- 整盘数据库+journal共同回滚、跨设备最新可信状态；Trusted Checkpoint2-B仍未授权，不以哈希/本地测试替代可信新鲜度。
- 归档/降权不是删除；不能清空全部历史规避精确依赖。

后续优先：独立修复queue manifest→冻结M4输入/操作/删除契约→目标/社会贡献精确版本化及媒体writer按风险分阶段治理→恢复覆盖对账。与[生产契约提案](M4-B2-production-contract.md)共同作为M4-C阻断项，不自动进入开发。

## 完整回归中的既有偶发门

首轮2216通过/1失败：`test_legacy_activity_is_not_resigned_with_fresh_snapshot`在正常任务准备时被history_dependency重核拒绝；没有不安全执行。保留[首轮诊断](baselines/M4-B2-first-regression-diagnostic.json)、[同用例10次隔离复测](baselines/M4-B2-gate-rechecks.json)和[最终2217通过](baselines/M4-B2-verification.json)。根因未证明，不因复测通过就宣称已修复，也不将它强行归因于100k来源查询；未改该既有用例或放宽门。

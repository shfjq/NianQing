# M4-B3：M4-C最小生产契约最终逻辑设计

2026-11-23。承接[M4-B2提案](M4-B2-production-contract.md)，本轮只冻结逻辑契约/迁移必要性，不安装Schema10、不执行生产巩固。Schema9单一SQLite、现有memory_id/revision、隐私journal及D2仍为权威。Trusted Checkpoint冻结协议不改，不能把本地ledger承诺称为跨回滚域新鲜度证明。

## 身份与不可变输入

| 项 | 最小字段和规则 |
| --- | --- |
| 协议 | contract_version、canonicalization_version，规范JSON编码、顺序、空值、effect比较算法必须冻结，未知版本拒绝 |
| 本地绑定 | local_dataset_binding引用已核实的本地privacy registry/ledger身份；不是外部dataset_id、dataset_generation或SQLite user_version |
| 操作 | operation_id全局唯一、task_id一对一维护活动；同任务重试只换attempt，不能换operation绕过取消；run_id不是逻辑操作身份 |
| 授权 | owner、origin_scope、目的、受信target_binding及允许操作范围；模型不能决定路由、身份映射、凭据或写权限 |
| 执行权 | state_version、attempt_generation/token、runtime所有权；同run的过期工作者也必须被fence |
| 目标CAS | expected_target_head_revision及目标状态世代；新目标有受信槽位唯一性约束，不能只CAS operation行后让两个operation互相覆盖 |
| 输入 | memory_id、准确revision_id、source_event、原始来源族与证明状态、角色support/counter/background、适用时间窗；history/auxiliary使用原D2完整受信回执，不复制正文或补造旧来源 |
| 关联 | association_id及其完整受信source/target/evidence revision、target person/event/social、status快照；Schema9没有独立association revision_id，不编造版本号 |
| 域 | 受信有界域谓词、参数/人物/场景、实际成员与缺口、授权覆盖边界及policy_version；未知时间、未追踪writer必须显式表达 |
| 结果 | 输出memory/revision、适用域与生成政策，producer_event_id及producer_operation_id；同时source_kind=ai_inference、epistemic=inferred |
| 删除屏障 | ledger_id、action/intent_id、record_sequence、record_hash/head commitment、opaque target_binding/来源版本族；不同ledger或同seq不同head不可比较，单一erasure_floor整数不足 |

不同event_id、不同消息或多次模型总结本身都不证明独立来源；同源多角色、重复引用或访问次数不能提高事实可信度。只承诺“当前已授权有限域内完整”，不是开放世界不存在反例。

## 有界域重核与写入准入

计算阶段可在锁外；提交必须在短`BEGIN IMMEDIATE`的新快照中重跑**同一受信有界域谓词**，比较成员、关联、版本、权限和缺口。仅input hash、owner epoch或旧候选集合不能检测期间新出现的反例。超预算/覆盖不完整/未知独立根就拒绝，不用LIMIT抹掉不利来源。

同事务核验operation state_version、attempt、runtime和expected target head；派生memory/revision、精确inputs/typed边、COMMITTED回执及原activity终态一起提交。不能先summary.commit再activity.commit。持久化域不可只留在RAM；不能依赖并发工作可改写的`_current_activity_id`实例变量，须传不可变执行上下文。

新writer不只是registry名字：普通Recall/M3候选/上下文、辅助提示、队列、D2删除和隔离恢复都须核验producer operation确已COMMITTED、result_revision匹配、精确inputs仍有效且目的地允许。现RecallView仅对memory.summarize专门核精确derived_from；通用memory_links是可变ID硬边，不能充当新writer完整证据契约。

现ActivityEngine._event在执行前就写generated/internal_decision_accepted，**不证明整理成功或结论真实**。整理完成可记录“做了整理”的真实动作，但不能让该事件成为认知的独立证据，更不能重新累计人格、情绪、关系、目标或外部操作。

## 状态转换与异常

| 旧状态 | 允许后继 | 必要条件 |
| --- | --- | --- |
| 未登记 | PREPARED | 受信新task/op绑定，输入域/授权完整，目标无删除屏障冲突 |
| PREPARED | COMMITTED | 同事务所有CAS、域/源/权限重核及实际效果提交 |
| PREPARED | CANCELLED / EXPIRED / BLOCKED | 取消先赢事务、过期、来源/覆盖无法证实；终态不重新prepare |
| PREPARED | PREPARED（新attempt） | 持久证明SQL明确未提交、目标未改变、原task仍有效；重新验证全部输入，不复用旧过期工作者 |
| COMMITTED | DONE | 仅补确认，核实原持久回执和实际输出，不能重放效果 |
| COMMITTED / DONE | ERASED | 明确授权隐私删除完成正文/派生/输入/索引清理后留下最小墓碑 |
| 其他终态 | 无同op重启 | 新授权应走独立受信流程，不复活已取消task或旧来源 |

相同operation不同effect拒绝；完全相同输入/政策/effect重复返回原结果。A→B→A的新证据是新修订，不复活旧版本。不同operation也必须竞争同一target head CAS。

SQL明确回滚可以受控重试；SQL结果未知、ACK丢失、journal与在线DB不一致，先查持久回执/实际效果。没有完整证明就拒绝确认/隔离；不猜提交、不强改完成标记、不拿隔离副本重放证明在线完成。

COMMITTED是发生过的事实，不因后来来源失效而倒写为BLOCKED。后续失效限制结果准入并按既有D2处理；隐私删除可以ERASED，但墓碑保留是否曾提交的必要标记，不伪造提交。取消与提交以SQLite事务先后决定：取消先成功不得产出；提交先成功取消应返回已提交。

## 删除、重新学习及未知旧数据

清理正文、草稿、派生认知、摘要、历史版本、FTS/关联、实际读取回执、任务/缓存；继续实时D2验证，不把清理完成当免检证书。所有新输入边进入既有有界影响查询，超范围/未知writer不能宣称全部清理。

ERASED保留受保护的opaque目标/版本族、完整ledger屏障及最小操作状态，不留正文、敏感路径、凭据或可猜测的正文hash。换operation不能复用旧输入或重新生成已删认知。新的明确授权与晚于屏障的真实新来源，可以在独立政策下重新学习，但不恢复旧版本/旧证据。不能可靠映射语义等价目标时拒绝；不承诺开放语言全部语义抹除。

离线副本、SSD物理残留、Provider已接收内容及全存储/journal回滚不在本地清理保证内。单调sequence/签名/hash不能独立证明最新；跨回滚域条件继续属于Trusted Checkpoint与单独授权测试。

## 最小持久化与Schema10风险

推荐同库两表：memory_maintenance_ops（UNIQUE operation/task、CAS/attempt/target、域、producer、结果和删除屏障）与memory_maintenance_inputs（受类型约束的精确memory/revision/event/history/association/auxiliary绑定）。反向索引需覆盖memory/revision/event/history/association；同输入不同role不得被当多份独立证据。task FK和来源FK不能CASCADE抹掉操作/删除屏障或把失效输入变成“零依赖安全”。

Schema9可继续只读投影和隔离实验；也能把更多JSON塞入旧activity，但生产替代必须重新证明唯一性、CAS、取消终态、反向查询、删除及恢复同等保证。本轮没有这一认证，推荐两表方案而非未经证明的旧payload扩展。生命周期/archive表和FTS稳定doc ID映射均需独立评审，不自动混入最小ops迁移。

迁移设计必须包括：

1. 完成或阻断全部旧pending；可靠备份并保留独立journal，不能降低删除底线。
2. 新本地proof版本明确覆盖Schema10，保留旧8/9 journal原文与hash；不把online_v1检查放宽为任意schema。
3. privacy_journal/registry/proof/reconciliation、Storage版本门和recovery全部适配；recovery当前schema==9才检查读取账本，未来不可遗漏高Schema分支。
4. 单事务增量迁移，保留ID/原始权限/未知时间，FK/integrity/精确证据/旧数据兼容测试；中断回滚，不修改已发布迁移。
5. 新写入/删除后不得降user_version或直接启用旧备份称回滚；不能证明最新journal和源状态时隔离/拒绝。正常旧客户端拒新Schema不防恶意明文读取或整盘回滚。
6. 新writer/ops/inputs/删除屏障在D2、历史、队列及隔离恢复全部注册和实际验证后才能进入受控实现；Schema10的设计通过也不等于M4-C生产准入。

## 本轮结论

这是最终逻辑契约，不是生产实现或可直接运行的迁移脚本。M4-C仍NOT_QUALIFIED；生产fusion/rank/compact/正式恢复关闭，实际迁移和生产巩固须另行审阅。采购/云服务/QQ容器和冻结检查点协议均不在本轮操作范围。

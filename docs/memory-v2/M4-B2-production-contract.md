# M4-B2：M4-C 最小生产数据契约（提案冻结，未实施）

2026-11-23，业务v0.6.0a36 / Schema9。本文冻结本轮建议的字段和安全约束，**不是迁移授权，也不是生产功能**。Trusted Checkpoint冻结协议未修改；外部checkpoint_seq、未来dataset_generation和SQLite user_version仍是不同概念。

## 为什么不能直接复用旧整理任务

现有`ActivityEngine.enqueue`的去重键绑定owner/scope/date/kind/goal/topic，但不比较完整实际输入版本和effect。`activity._perform`中`memory.summarize`自己提交，`_complete`随后用另一个事务记活动/经历：中间退出可能留下摘要和未完成活动。这不是未来M4的原子认知提交协议。现有摘要以稳定memory_id集合去重，不是版本集合；不得把这套旧幂等假设作为新writer证明。

Schema9具备稳定memory_id、revision、typed association、来源边和D2读取账本，足以继续只读投影/隔离实验；**不足以认证未来M4可持久终态、精确effect幂等和完整任务输入**。把任意JSON塞进settings或任务payload并不自动建立唯一约束、CAS或删除登记覆盖。

## `m4c_maintenance_v1` 最小契约

| 数据 | 必要字段/约束 |
| --- | --- |
| 身份 | task_id引用已有activities；operation_id不可变且唯一；run_id/attempt_token仅表示受信执行所有权，不能当操作身份；owner/origin_scope/purpose/目标由受信调用者绑定 |
| 输入 | 每份实际支持/反例/背景输入的memory_id、revision_id、source_event、association_id及其确切版本绑定；历史输入带D2回执身份；关系/人格等辅助输入必须有受信来源清单。不能用昵称或相似文本猜来源 |
| 范围 | topic/domain标识、有限反例域、覆盖状态、截断状态、policy_version、授权和目的地快照。反例不完整、未知旧来源、超预算就拒绝，不伪造完整性 |
| 效果 | operation effect的规范化内部比较、预期输出/证据集合；相同operation不同effect拒绝。内部可用摘要比较，但外部删除审计不保留正文hash作为可猜测替代物 |
| 状态 | PREPARED→COMMITTED→DONE；CANCELLED/EXPIRED/BLOCKED/ERASED终态；state_version做CAS；取消后同ID不得重新prepare。attempt失败不重置终态 |
| 输出 | 派生memory_id/revision_id、准确输入边、生成政策与推断性质；AI整理同时写`source_kind=ai_inference`与`epistemic=inferred`，不能把“执行了整理”的系统观察当认知本身已被观察证实 |
| 时间 | UTC记录/修订时间，与未知或已知真实事件时间分离；不把停机当经历，过期任务不集中重放 |
| 隐私 | 当前人物/场景/来源/媒体目的地与历史版本全部核验；关联不是授权；主体或来源失效后实时拒绝；删除闭包覆盖本契约全部对象 |

相同exact inputs/policy/effect重复提交无新版本。A→B→A若有新证据，是新修订，不复活过去失效的版本。来源重复引用不是独立来源，重复整理不提高confidence。新writer必须登记**实际消费字段和清理方法**，不能只把名称加进白名单。

## 事务、并发、取消与崩溃

1. 长时间检索/模型工作在锁外；PREPARED冻结实际受信输入，不把所有候选当已读。
2. 短`BEGIN IMMEDIATE`中核验租约/attempt、state_version、取消/过期/急停、全部来源/版本/权限及目的地；进行CAS。
3. 派生memory/revision、来源和typed边、COMMITTED回执、原activity完成状态**同一事务**。不得先摘要commit再活动commit。
4. COMMITTED后ACK丢失只补确认；已存在effect逐字段核验，不重放情绪、关系、人格、目标或QQ动作。证据不完整导致BLOCKED仅限提交前；已提交事实/回执不可倒写。提交后来源失效只禁止结果准入，ACK无法证明就拒绝确认或隔离，不能重置操作或重放；明确授权隐私删除可转ERASED墓碑。
5. 取消赢得CAS则不提交；提交已赢得CAS则取消返回“已提交”，不能伪称取消成功。并发争用只允许一个有效attempt。
6. 在线隐私操作沿独立journal→SQLite证明→完成确认；对账仍以在线实际状态为准，不能引用隔离副本成功来完成在线pending。

## 删除闭包与最小保留

硬输入边必须进入现有D2影响范围、索引和预算；context_v1、辅助源、事件关联、草稿、任务、实际读取回执都要纳入。先清正文/摘要/输入快照/缓存，再保留ERASED最小墓碑（opaque operation、状态、时间、必要范围；不留私人文本/路径/API Key/可恢复正文hash）。普通纠错、来源失效、共享撤销、隐私删除和自然遗忘仍是不同操作。

只留operation墓碑不足以阻止换operation重建。ops还必须保留受保护的opaque target_binding/来源版本族及erasure barrier（绑定受信journal删除底线，不是user_version或系统时间）。新操作不得更换ID绕过屏障、复用已删旧输入。target_binding只能由受信的有限作用域/人物/槽位映射生成，不能由模型或文本相似度选择；旧未知数据、语义等价目标无法安全核实时拒绝。新的明确授权、晚于屏障的真实新来源可按独立政策重新学习，但不得复活旧版本或借旧依据重新生成；**不承诺开放自然语言的全部语义删除**。这些受保护标识也不能公开给普通历史查询，整盘共同回滚的限制仍在。

不能依靠ON DELETE CASCADE把“曾经有来源、后来消失”的证明抹成“无依赖所以安全”。建议输入引用采用可检测的缺失标识或RESTRICT+显式服务清理，具体FK必须在下一轮迁移设计测试中定案。历史合法事实保留；隐私删除不得以独立证据或归档为借口恢复正文。

## Schema10 必要性与最小迁移提案

**本轮不执行迁移。** Schema9技术上可以把更多协议编码进activity/settings的JSON，但那需要重新证明活动语义、唯一性/CAS、反向查询、删除和恢复全部同等保证；不是信息表达能力不足，而是当前没有这一生产认证。本轮推荐可独立约束/审阅的最小两表方案，不宣称逻辑上不可能使用Schema9；如坚持无迁移，须另行提出并验证等价契约。

如下一阶段批准持久化，最小新增建议为：

- `memory_maintenance_ops`：唯一operation、task/actor/scope/purpose、policy、终态/state_version、attempt、时间、输出绑定及effect比较字段。
- `memory_maintenance_inputs`：operation、输入角色、精确memory/revision/event/association或history绑定、来源类型和覆盖状态；对reverse source/revision/operation建必要索引。

当前关联表没有独立的association revision_id。所谓“精确关联版本”应绑定association_id以及当时受信行的source_revision/target_revision/evidence_revision/target_person/status等完整规范化快照或承诺，并在提交时逐项比较；不能编造一个不存在的历史版本号。event也需绑定准确event_id/run/status及消费状态，而不是凭名称猜版本。

### 冻结的逻辑字段/约束（非可执行迁移）

- ops：operation_id TEXT全局唯一；task_id/owner/origin_scope/purpose/target_binding/policy_version TEXT非空；state为上表有限枚举；state_version非负INTEGER；attempt_token/run_id可空TEXT；created_at/updated_at/committed_at UTC TEXT（后者提交前可空）；effect_commitment内部BLOB/NULL，ERASED必须清除；output_memory_id/output_revision_id提交前可空；coverage枚举；erasure_floor INTEGER及protected version-family引用。索引覆盖task、目标绑定、未完成状态和并发CAS。
- inputs：operation_id引用ops，input_kind为memory/history/association/auxiliary；role为support/counter/background；memory输入强制memory_id+revision_id+source_event；history输入强制event_id+精确回执/闭包；association输入强制id+上述受信快照；auxiliary输入强制来源类型/版本/目的地及实际目的。使用discriminator CHECK约束禁止缺字段冒充完整；唯一约束去重同operation内同输入角色/版本。
- 输入到原来源的FK不得级联吞掉失效证据；选择可检测的opaque引用或RESTRICT+显式服务删除，具体物理DDL在下一次迁移评审定案。反向索引至少覆盖source memory/revision/history/association。ERASED仅保留屏障和最小墓碑，不保留私人输入快照及effect正文hash。

M4-A的“ops+生命周期表”只是历史提案；本轮建议先“ops+inputs”，**持久archive/lifecycle表仍需后续独立评审**。不增加第二套记忆库，既有原记忆ID和revision保持，旧活动不补造输入，不把旧unknown升级为完整证据。

仅加两张表或修改user_version不够：当前`privacy_journal`支持8/9、`privacy_registry`仅登记8/9，`privacy_proof`、`privacy_reconciliation`对9做精确检查；`recovery`和Storage有明确版本门。必须同时设计新版本证明/删除登记/恢复隔离适配，不修改旧迁移和旧journal链。既有Trusted Checkpoint字段与状态语义不变。

### 升级、失败及回滚策略

- 先验证可靠独立备份与当前journal；在线pending按旧证明完成可信对账或**阻止升级**，不能强标完成。
- 增量迁移用单事务；升级后FK/integrity/来源一致性检查；Schema9→10合成旧数据、隐私删除、旧pending、异常中止和回执读写全部验收。
- 不改变原始来源、访问权限或未知时间；新writer启用之前覆盖D2计划/删除/恢复隔离读取与全部消费门。
- 迁移失败回滚事务；新Schema写入/新删除后**不能降user_version或直接恢复旧业务备份宣称回滚**。受控回退应保持新数据、最新journal和删除底线；无法证明则隔离/拒绝。
- 旧客户端的正常版本门必须拒绝新Schema；这不能阻止恶意明文SQLite阅读器，也不能阻止数据库与journal整盘共同回滚。后者继续受Trusted Checkpoint未实施的边界约束。

## 实施前必过门

完整任务manifest（含已确认的queue缺口）、全部新writer清理/隔离恢复契约、两阶段ACK/并发/取消/异常实库测试、来源独立性与反例域、实际Schema兼容及用户迁移授权。生产rank/compact/fusion/restore继续关闭；不因为隔离性能变快就绕过这些门。

FTS rowid映射优化不属于上述ops+inputs最小提案；需另行评审稳定doc ID、VACUUM/备份/删除与索引一致性，不将临时触发器实验混入新任务迁移。

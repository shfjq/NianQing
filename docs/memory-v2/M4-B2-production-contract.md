# M4-B2：M4-C 最小生产数据契约（提案冻结，未实施）

2026-11-23，业务v0.6.0a36 / Schema9。本文冻结本轮建议的字段和安全约束，**不是迁移授权，也不是生产功能**。Trusted Checkpoint冻结协议未修改；外部checkpoint_seq、未来dataset_generation和SQLite user_version仍是不同概念。

## 为什么不能直接复用旧整理任务

现有`ActivityService.enqueue`的去重键绑定owner/scope/date/kind/goal/topic，但不比较完整实际输入版本和effect。`activity._perform`中`memory.summarize`自己提交，`_complete`随后用另一个事务记活动/经历：中间退出可能留下摘要和未完成活动。这不是未来M4的原子认知提交协议。现有摘要以稳定memory_id集合去重，不是版本集合；不得把这套旧幂等假设作为新writer证明。

Schema9具备稳定memory_id、revision、typed association、来源边和D2读取账本，足以继续只读投影/隔离实验；**不足以认证未来M4可持久终态、精确effect幂等和完整任务输入**。把任意JSON塞进settings或任务payload并不自动建立唯一约束、CAS或删除登记覆盖。

## `m4c_maintenance_v1` 最小契约

| 数据 | 必要字段/约束 |
| --- | --- |
| 身份 | task_id引用已有activities；operation_id不可变且唯一；run_id/attempt_token仅表示受信执行所有权，不能当操作身份；owner/origin_scope/purpose/目标由受信调用者绑定 |
| 输入 | 每份实际支持/反例/背景输入的memory_id、revision_id、source_event、association_id及其确切版本绑定；历史输入带D2回执身份；关系/人格等辅助输入必须有受信来源清单。不能用昵称或相似文本猜来源 |
| 范围 | topic/domain标识、有限反例域、覆盖状态、截断状态、policy_version、授权和目的地快照。反例不完整、未知旧来源、超预算就拒绝，不伪造完整性 |
| 效果 | operation effect的规范化内部比较、预期输出/证据集合；相同operation不同effect拒绝。内部可用摘要比较，但外部删除审计不保留正文hash作为可猜测替代物 |
| 状态 | PREPARED→COMMITTED→DONE；CANCELLED/EXPIRED/BLOCKED/ERASED终态；state_version做CAS；取消后同ID不得重新prepare。attempt失败不重置终态 |
| 输出 | 派生memory_id/revision_id、准确输入边、生成政策与推断性质；AI整理写`source_kind=ai_inference`，不能把“执行了整理”的系统观察当认知本身已被观察证实 |
| 时间 | UTC记录/修订时间，与未知或已知真实事件时间分离；不把停机当经历，过期任务不集中重放 |
| 隐私 | 当前人物/场景/来源/媒体目的地与历史版本全部核验；关联不是授权；主体或来源失效后实时拒绝；删除闭包覆盖本契约全部对象 |

相同exact inputs/policy/effect重复提交无新版本。A→B→A若有新证据，是新修订，不复活过去失效的版本。来源重复引用不是独立来源，重复整理不提高confidence。新writer必须登记**实际消费字段和清理方法**，不能只把名称加进白名单。

## 事务、并发、取消与崩溃

1. 长时间检索/模型工作在锁外；PREPARED冻结实际受信输入，不把所有候选当已读。
2. 短`BEGIN IMMEDIATE`中核验租约/attempt、state_version、取消/过期/急停、全部来源/版本/权限及目的地；进行CAS。
3. 派生memory/revision、来源和typed边、COMMITTED回执、原activity完成状态**同一事务**。不得先摘要commit再活动commit。
4. COMMITTED后ACK丢失只补确认；已存在effect逐字段核验，不重放情绪、关系、人格、目标或QQ动作。证据不完整则BLOCKED。
5. 取消赢得CAS则不提交；提交已赢得CAS则取消返回“已提交”，不能伪称取消成功。并发争用只允许一个有效attempt。
6. 在线隐私操作沿独立journal→SQLite证明→完成确认；对账仍以在线实际状态为准，不能引用隔离副本成功来完成在线pending。

## 删除闭包与最小保留

硬输入边必须进入现有D2影响范围、索引和预算；context_v1、辅助源、事件关联、草稿、任务、实际读取回执都要纳入。先清正文/摘要/输入快照/缓存，再保留ERASED最小墓碑（opaque operation、状态、时间、必要范围；不留私人文本/路径/API Key/可恢复正文hash）。普通纠错、来源失效、共享撤销、隐私删除和自然遗忘仍是不同操作。

不能依靠ON DELETE CASCADE把“曾经有来源、后来消失”的证明抹成“无依赖所以安全”。建议输入引用采用可检测的缺失标识或RESTRICT+显式服务清理，具体FK必须在下一轮迁移设计测试中定案。历史合法事实保留；隐私删除不得以独立证据或归档为借口恢复正文。

## Schema10 必要性与最小迁移提案

**本轮不执行迁移。** 如下一阶段批准持久化，最小新增建议为：

- `memory_maintenance_ops`：唯一operation、task/actor/scope/purpose、policy、终态/state_version、attempt、时间、输出绑定及effect比较字段。
- `memory_maintenance_inputs`：operation、输入角色、精确memory/revision/event/association或history绑定、来源类型和覆盖状态；对reverse source/revision/operation建必要索引。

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

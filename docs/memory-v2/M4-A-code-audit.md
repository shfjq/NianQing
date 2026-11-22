# M4-A 现有代码审查与兼容风险

基线main=`37e7ac9`，2026-11-23。审查包括M0、M3-A/B/C与D2及检查点文档；下列状态描述实际代码，不将规划算成实现。本轮业务版本/Schema9不变。

## 可复用与缺口

| 模块/入口 | 已有能力 | M4需要增强或保守限制 |
| --- | --- | --- |
| [memory_v2.py](../../nianqing/memory_v2.py) | 七类LogicalClass、稳定memory_id、版本状态、时间精度/有效期、typed associations | `memory_v2_meta`仅head/class/capture，不含attention/archive/policy；七类不是已启用遗忘引擎 |
| [memory_versions.py](../../nianqing/memory_versions.py) | 同事务capture、source_kind/writer、写入/turn去重、未知时间NULL | 写入次数不是独立来源；旧legacy/AI不能重标confirmed；无通用原始来源族或maintenance操作索引 |
| [memory.py](../../nianqing/memory.py) `_summarize` | 2—8个可见reported/observed源，精确head、memory_links+derived_from、来源集合key去重、min confidence | **当前是拼接再截1500字符**，可能失去末尾否定/冲突；使用首个来源的时间，不能当多事件实际时间；不是语义巩固，M4不能把其reported/summary当新独立观察 |
| [memory_recall.py](../../nianqing/memory_recall.py) | 当前head、来源、媒体用途及派生确切版本闭包；摘要源须2—8个、当前heads与边一致 | 不支持随意复用旧superseded源来支撑新的当前总结；合法历史样本要通过专门受信历史条件，不得统一放宽snapshot |
| [memory_evidence.py](../../nianqing/memory_evidence.py)、[memory_support.py](../../nianqing/memory_support.py) | C2本人确认/第三方/推断分离；版本级主/补充证据、失效重评与独立证据保护 | 独立性是有边界的受信流程，不是所有文本源的通用证明；AI总结不取得本人确认身份 |
| [memory_invalidation.py](../../nianqing/memory_invalidation.py) | 当前解释退休、目标/任务取消、真实历史与完成状态不重放 | 当前summary依赖更换可能保守删除；M4要保存受限解释历史需新writer/投影契约，不能重用retire作为自然归档 |
| C3 [memory_episodes.py](../../nianqing/memory_episodes.py)、[memory_episode_links.py](../../nianqing/memory_episode_links.py) | 显式稳定事件、受信归属/进展、确切关联版本及冲突/未知时间 | 事件成员不等于内容真实；不能仅靠主题/日期推同一事件或因果；没有通用稳定认知形成器 |
| M3-A [memory_candidates.py](../../nianqing/memory_candidates.py)、M3-B [memory_ranking.py](../../nianqing/memory_ranking.py) | 受信多路召回、有界ACL优先、重要性弱先验和已验证social importance | 没有持久attention。M3-B质量门未过、rank默认关闭；不能把关系强度当真值、把raw access次数当重要性 |
| M3-C [memory_context.py](../../nianqing/memory_context.py) | 完整授权原句/事件原子、可逆结构压缩、确切实际读取、上下文预算 | 不修复入库前就截断的旧摘要；可逆编码不是认知巩固；compact无生产接线，不能替M4提供语义正确性证明 |
| [dialogue_reads.py](../../nianqing/dialogue_reads.py)、[history_validation.py](../../nianqing/history_validation.py) | 回答与实际读取同事务、精确版本、context/auxiliary manifest及有界上游核验 | 旧legacy/未知partial不能补造；M4新类型须登记真实消费契约及历史验证，不可新增旁路 |
| [dependency_impact.py](../../nianqing/dependency_impact.py) | 在线来源/版本/历史/任务有界影响计划，私人清理与普通失效分别处理 | 新writer非自动覆盖；新增metadata/操作草稿/归档依赖需更新闭包和残留检查，semantic关联不是删除硬依赖 |
| [persona.py](../../nianqing/persona.py)、[persona_sources.py](../../nianqing/persona_sources.py)、社会/目标模块 | 核心配置、慢变受信证据、来源回执、社会账本及目标状态各自权威 | M4只形成解释，不自行写核心/好感/目标；原unknown writer/全投影资格仍有缺口 |
| [activity.py](../../nianqing/activity.py) | 原AstrBot调度、预算、去重、取消/急停、任务读取capsule；consolidate调用summarize | 已有“整理”必须保留，不重复开发调度；不把一次consolidate记录当多年真实互动 |
| [timeline.py](../../nianqing/timeline.py) | UTC、运行水位、恢复幂等、过期不补跑、活动中断和目标暂停 | 运行时刻不是往事时间；本机时钟不是防回滚新鲜度根；M4读取年龄不能制造离线任务 |
| [storage.py](../../nianqing/storage.py) | Schema9、事务迁移备份、SQLite online backup、FTS触发器 | 没有持久归档状态；不能删除FTS行当归档或用schema降号当回滚 |
| [privacy_journal.py](../../nianqing/privacy_journal.py)、[privacy_reconciliation.py](../../nianqing/privacy_reconciliation.py) | 独立删除登记、在线pending证明/重放/补确认，未知安全拒绝 | 不等于全writer或跨回滚域证明，M4不得改journal/reset pending来掩盖错误 |
| [recovery.py](../../nianqing/recovery.py)、[recovery_privacy.py](../../nianqing/recovery_privacy.py) | 可信水位下恢复到隔离副本、已知目标清理/残留审计、正式激活关闭 | context_v1等新metadata仍可能报告未知；M4对象必须新增验证才能取得恢复资格；当前不能自动切换 |

## 真实不足及优先风险

1. **派生解释失去原证据**：现有摘要有精确边可复用，但截断/首源时间不能承载完整长事件认知。未来先改输出结构和版本契约，禁止把旧摘要“升级为真”。本轮不改此入口。
2. **独立性和反例覆盖无法由现有ID完全证明**：两个event可能仍是同源转述，多个模型总结也可能同根。无通用origin provenance时保留unknown，不在迁移时猜测补齐。未找到反例不代表没有反例。
3. **生命周期不持久**：原Schema没有archive/state revision/maintenance幂等对象。只读年龄投影可无迁移；跨重启保护、人工归档和可靠操作结果需明确最小增量设计。提案见[M4架构§9](M4-A-architecture.md#9-schema9兼容与未来最小迁移提案)，不是当前迁移。
4. **合法历史证据与当前heads门不兼容**：M4不能放宽全部历史支持当前结论；应按事件观察、有效时间和当前ACL制定专门判定，失败保持pending。
5. **归档/新索引成隐私旁路**：必须仍在同库及原memory_id上查询，权限先于LIMIT；所有新派生/metadata进入D2删除闭包，不创建影子摘要文件、日志或向量副本。
6. **普通纠错与私人撤销API不同**：当前`revoke_source`明确私人清理，不得替换为模型里的软失效。当前journal action也不是自然遗忘动作，不能为了M4伪造删除登记。
7. **旧数据未知**：legacy、未覆盖persona/social/goal writer、媒体临时文件、第三方输入仍有缺口；未知不等于无依赖，不能宣称本轮“全面清理安全”。
8. **离线与整盘回滚**：即使SQLite及journal各自完整，同时旧镜像仍可能复活旧内容。M4不能代替外部可信检查点；不证明可删离线副本、Provider已收内容或SSD物理残留。

## 最小Schema提案的拒绝条件

本轮没有必要变更Schema：模型不接生产，所有原数据和迁移保留。未来若持久化设计须大规模改memory/社会/人格权威结构、复制正文或绕过D2拒绝未知，应停止该部分而非直接迁移。候选新metadata表须有精确version FK、操作唯一性、CAS版本、最小固定审计、删除覆盖、完整性检查及备份演练；新客户端不得在旧Schema中偷塞不可解释状态。

所有现有生产开关、QQ接口、业务版本与依赖继续不变。实际本轮运行范围和未运行的完整回归在[M4-A结果](M4-A-results.md)单独记录，不能把M3-C历史2172通过算成M4实现验收。

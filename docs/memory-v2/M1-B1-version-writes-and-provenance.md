# Memory V2 M1-B1：历史版本自动写入与来源管理

版本 v0.6.0a9、Schema 8；基线为 M1-A 提交 `b9e00c8`。本轮沿用原 SQLite、MemoryStore、FTS5、事务和来源撤销机制，不另建记忆库，不实施 M1-B2 或 M2—M4。[M0 设计](M0-review-and-upgrade-plan.md)和[M1-A 交付](M1-A-schema-and-migration.md)保留为各阶段的历史记录。

## 1. 数据结构与兼容性

原 `memories` 14列、`persons` 2列、稳定 memory_id、当前检索接口和 Schema 7 版本结构保持不变。新增伴随表：

| 表 | 内容与约束 |
| --- | --- |
| `memory_revision_provenance` | revision_id 外键级联删除；source_kind、write_kind、writer；来源和动作使用受限枚举及严格 Pydantic 校验 |
| `memory_write_receipts` | memory_id、event_id 唯一组合；只记已处理事件ID，不保存原文；随记忆删除级联清理 |
| `memory_turn_receipts` | event_id 唯一；只记已提交轮次，防止旧事件重建已失效的聊天历史或重复执行提交回调；无聊天正文 |

Schema 7 的 `memory_revisions`、`memory_v2_meta`、`memory_associations` 继续使用。普通新增和更新沿用 `change_kind=legacy_current_snapshot`，其含义是**捕获 legacy 当前读模型的兼容快照，尚未进行语义变化分类**，不表示本次版本产生于迁移。实际写入动作以 provenance.write_kind 的 `initial/update/correction/legacy_capture` 为准；明确纠错才使用 `fact_correction`。不借用时间变化或来源冲突标签冒充已完成复杂冲突分析。

## 2. 自动版本写入

`memory_versions.py` 提供同事务的 `before_update`、`capture`、事件去重和 ACL head 恢复。新增记忆生成首版；实际内容更新在原 memory_id 下保存前后版本、版本序号和前版引用，并更新唯一 current head。普通更新将前版标为 superseded，明确纠错标为 corrected；普通事实检索及 FTS 仍只读当前 `memories`。

写入失败会随原事务回滚当前值、版本、来源、去重记录及派生清理。已有未跟踪的真实当前行在覆盖前可捕获一份 `legacy_capture`；不会推测已被旧程序覆盖而丢失的更早内容。

重复事件不能回退当前值；普通重复陈述不新增内容版本、不提高 confidence，仅登记无正文处理记录。已提交轮次的重放不重新插入旧对话或执行提交回调。该去重不是社会事件重放机制，版本采集不会再次应用情绪或好感度。

## 3. 来源与时间

source_kind 区分 `user_direct`、`system_observation`、`third_party`、`ai_inference`、`unconfirmed`。聊天使用保守文本规则，可信内部生成或执行结果由原系统入口标记观察；视觉、STT 和语音派生上下文继续保持 inferred，不能因版本化升级为确定事实。来源标签与 confidence 都不代表独立核实或校准后的准确率。迁移旧快照除明确 inferred 外均保守标为 unconfirmed，不从 reported 推断其原始来源角色。

- event_time_start/end、asserted_at、valid_from/to 无可靠依据时保持 NULL；不从用户往事描述猜具体时间。
- 新版 recorded_at 是实际写入时间，revised_at 记录修订时间，captured_at 是捕获时间，均使用 UTC 感知时间。
- received_at 当前只承载 `events.created_at` 的**本地认领/处理时间**，不证明平台真实到达时间，更不证明所述往事发生时间。
- legacy_capture 不伪造原始记录时间；原 occurred_at、updated_at、processing_at 仍作为 legacy 字段保留。

## 4. 写入入口覆盖

已登记的11处 INSERT、4处 UPDATE 均已接入版本捕获或 ACL 专用处理，具体见[入口清单](writer-inventory.md#4-m1-b1-当前覆盖与后续门槛)。包括聊天、纠错、摘要、自身生成经历、兴趣与自主活动、QQ 观察及回执、视觉、STT、语音派生历史和语音偏好。

摘要沿用全部 `memory_links`、最小来源 confidence 和来源集合去重；不把首条来源的事件时间当作所有内容的真实发生时间。QQ 回执、视觉和 STT 的 `INSERT OR IGNORE` 使用实际已落库ID捕获，不能给被忽略的新UUID创建孤立历史。

共享和撤销共享是 ACL 操作，不新增事实版本：先保留 head，在原权限、依赖清理和 epoch 更新后恢复该 head。scope_at_capture 永久保留捕获时场景；**当前访问权限只以 memories 当前 ACL 判断**。恢复 head 不重新开放历史授权，也不恢复已撤下的关联。未接入的任意 raw SQL 仍受 Schema 7 登记/失效触发器保护，不被宣称已完整记录其写入意图。

## 5. 隐私、撤销与系统联动

没有新增历史内容检索API，历史不进入普通 FTS、记忆提示或模型上下文。当前共享不能授权全部旧版本，撤销共享后也不能借旧版本跨群读取。

授权删除沿原来源依赖闭包处理摘要、人格证据、社会事件、目标、活动、QQ 待执行操作及上下文，再通过外键级联清理版本、provenance、关联和记忆级去重记录。轮次回执只保留事件ID，用于阻止原事件重新生成被删内容；不复制正文。原事件、审计和备份的生命周期边界没有因本轮变成完整隐私清除产品。

不重放旧社会事件，不另存关系或人格权威状态。同槽内容变化仍沿用原撤销派生状态语义；偏好自然演变与事实错误的精细区分留 M2，不能宣称本轮已解决。

## 6. 迁移与恢复

已有 Schema 1—7 在取得原写锁、生成并验证升级前 SQLite 备份后，按向前迁移到 Schema 8；空库直接创建，不凭空生成用户备份。Schema 7 的 install 和建表/触发器正文保持不变，Schema 8 只追加来源与无正文回执结构；旧快照的ID、内容、权限和未知时间保留。提交前执行 SQLite、外键、head 和 provenance 完整性检查，异常回滚，不允许半完成升级。

恢复仍需停写、验证备份并复制到隔离目录，用兼容程序验收；不能通过降低 user_version 声称回滚。新旧备份包含私人数据，旧备份可能保留后来删除的内容，跨备份删除对账仍未完成。更换 Provider 不清空角色记忆，未写入 API Key，也未实现 SSD 启动器。

## 7. 测试与验收边界

专项覆盖初始/历史/current、来源分类、时间未知、事件重放、重复陈述、纠错、共享撤销、跨场景隔离、删除派生历史、事务失败回滚、重启及社会事件不重放；迁移测试覆盖真实旧结构、备份、失败回滚和完整性。各实际入口还需由对应测试验证，完整回归数量、通过/失败/跳过及最终提交状态以 [PROGRESS](../../PROGRESS.md) 的本轮记录为准，不能沿用上轮943项作为本轮结果。

测试替身与真实 AstrBot 框架集成不等于真实 QQ、NapCat 或付费模型验收；本轮不使用未经授权账号或服务。

## 8. M1-B2 的后续入口

本轮结束后停止。待用户确认细分范围，再完善版本级媒体出站限制、历史读取 ACL、来源与不可变证据版本的联动，以及更新/撤销传播的覆盖验收。只有这些边界完整后才考虑开放历史读取。复杂冲突分类、检索重排、巩固、自然遗忘仍按 M0 后续阶段实施；旧覆盖历史无法恢复、备份隐私复活及同槽变化的原撤销语义继续列为风险。

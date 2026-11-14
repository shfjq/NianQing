# Memory V2.1 · M3-A1：多维候选基础与权限前置过滤

2026-11-14（Asia/Shanghai），基线 `679ec40`（v0.6.0a23 / Schema 8），本轮交付 v0.6.0a24 / Schema 8。复用现有 SQLite、FTS5、jieba、版本、来源、ACL 及 [C3-D 进展证据契约](M1-B2-C3-D-progress-evidence.md)，无新表、迁移、依赖、向量库、Provider 或第二套事实库。实际测试与基准数字以[当前进度](../../PROGRESS.md)和[正式基准报告](baselines/M3-A1-baseline.json)为准。

## 1. 独立的本地只读入口

新增 `memory_candidates.py`，统一由 `MemoryStore.candidates` 接受候选请求；原 `prepare`、普通聊天召回和模型输入保持原接线。本阶段提供显式管理查询，不注册 LLM 工具，不自动替换原聊天召回、生成回复或写入新认知。

下列命令接在 `/念晴` 后，`TOPIC` 是检索词，`E` 是原场景可访问的准确事件 ID：

```text
记忆 检索 TOPIC
记忆 检索人物 TOPIC
记忆 检索事件 E [TOPIC]
记忆 检索时间 SINCE UNTIL [TOPIC]
记忆 检索历史 TOPIC
```

`检索人物` 使用当前真实 actor，不接受昵称或另一个人物 ID。管理命令每次接收一个事件 ID，API 的 `episode_ids` 最多接受两个准确 UUID（32 位小写十六进制形式），不按同题、时间相邻或昵称寻找并合并事件。时间命令的两个边界须为完整 ISO 日期，或显式带时区的时刻；API 也支持只提供一侧边界。`include_history` 默认关闭，只能显式开启。

API 的 `query` 最多 256 字符，`limit` 为 1—20，默认 10。无检索词、人物、准确事件或时间维度时返回空候选，不回退最近记忆；只有 `include_history=True` 而没有检索词也不扫描全部历史。输入错误不会自动猜日期、人物或事件。

## 2. 受信身份与权限必须先于 LIMIT

候选入口核对真实 `processing` 消息的 actor、原 `origin_scope`、当前 run 及既有运行/租约条件，复用 `trusted_request`。请求不能把自己声明为另一个 owner；`person_id` 如与实际 owner 不同，返回不可用。所有路线仍以原人物、原场景为界，逐版检查当前 ACL、冻结 ACL、确切 head、来源权限、媒体限制及现有派生证据效力。

结构化路线先以廉价维度建立 `MATERIALIZED` ID 集合，不在此处先截取若干行；随后在最终 `WHERE` 中调用请求内 ACL UDF，完成当前及所选历史版授权，再 `ORDER BY`、`LIMIT`。关键词路线同样将授权条件置于最终排序、限额之前。这样无权的高排名行不能先占满候选名额；如果扫描或校验耗尽预算，则整体拒绝交付，而不是跳过权限校验。

复用 C3 关联读取时，候选视图的 `authorized_link_rows` hook 同样先检查关联记录权限，再取最多 65 行来探测原 64 条上限；保留原 episode 查询的历史行为，不借调用 C3 投影绕过前置过滤。

当前共享不自动授予跨群历史读取权，冻结的原场景和版本 ACL 继续生效。`local_only=True` 说明本接口只做本地查询，不代表候选可以上传云模型；未来消费仍须独立核验具体来源的出站权限。

## 3. 路线与有限融合

| 路线 | 选择范围与排序 | 明确边界 |
| --- | --- | --- |
| keyword | jieba 分词、去重后最多 12 个长度至少为 2 的词，FTS5 OR 匹配；BM25 与 ID 稳定排序 | 词法相关性不等于语义理解或真实性 |
| person | 当前 owner 的 `person` kind，或当前 head 上 active 的 `about_person`，且 `evidence_revision` 也为该 head | 不把所有 relationship 正文、昵称或共同出现都当人物关联 |
| event | 准确 root、已有阶段及原 C3 关联的来源；最多两个事件 | 不新建关联，不按主题自动归并；已确认属于其他事件的来源不因本事件仍有possible关联而进入本事件路线 |
| time | 当前版已知且有效的 reported/observed 发生时间，同精度闭区间 | day 不造午夜；带时区 instant 规范为 UTC；不使用 legacy occurred、received 或写入时间兜底 |
| history_keyword | 显式开启后，旧 revision 内容的有界词面匹配，逐版授权 | 仅返回旧版元数据，旧正文不加入 snippet、普通 FTS 或聊天上下文 |

多个维度形成多路候选并集，按各路次序轮转，不把人物/事件/时间选项解释为所有结果必须同时满足的筛选交集。`relevance_sources` 保留每条候选的命中路线，候选以 `(memory_id, revision_id)` 去重，同一记忆的当前版与显式历史版不会混为一条。

每路最多 32 条，总候选池最多 96 条，最终输出最多 `limit` 条。取额外一行仅用于检测路线截断；超出路数、池、输出或事件展开范围时保留 `truncated`。融合不做语义重排，不产生新的重要性、独立来源或真实性评分，不提高原 confidence。

## 4. C3 证据约束贯穿候选

返回精确 `memory_id/revision_id/current_revision_id`、认识性质、来源、候选状态、相关路线及事件上下文引用，并保留 `role/eligible/supports_current`、`conflict/pending/gap`、未知时间、`coverage/truncated/read_only`。普通授权背景仍能被检索；进展 `eligible` 不是所有长期记忆的统一召回门槛。`fact_eligible` 与事件进展支持分开，不把 legacy `current_state`、confirmed 成员或相关性当真值。

`episode_ids` 只列当前已confirmed且可展开的归属；`possible_episode_ids` 与 `association_states` 单列possible、撤销及invalid等关联状态，`event_context_ids` 标记实际展开的上下文。显式查询事件B时，不把已confirmed事件A、但仍留B possible关联的来源项当B的候选；B原C3进展中的pending上下文仍保留，不借此伪造different或删去不确定记录。

每个事件沿 C3 的最多 64 阶段、64 关联范围构造证据。候选内部保存最多 128 条完整证据的私有索引，按精确 ID 和版号查找候选角色，避免公开进展末尾 20 条截断后丢失前面的 conflict、pending 或无效标志；公开 `events[].progress` 仍最多 20 条，不扩大正文或证据输出。超过覆盖范围仍显式截断，不声称完整现实历史。

同一候选关联多个事件时，conflict、pending、invalid、gap 及未展开上下文保守累积；一个事件里的可用支持不能覆盖另一个事件的风险。pending、无效、存在缺口或不能完整核验的候选不能支持当前结论，conflict 也不能成为当前结果支持。无法展开的事件不补猜结果；同源计数不增加来源独立性或 confidence。

snippet 只允许确切、有效、当前且为 reported/observed 的纯文本，最多 240 字符，移除不可打印控制字符但保留换行/制表；阶段只取已校验的 statement。事件 root 身份容器保持 inferred，结构化媒体 JSON、pending、invalid 和历史候选也均不回显正文。历史命中只说明有权检索到某个旧版本，不能据此把旧事实重新当当前事实。

## 5. 预算、快照与拒绝交付

| 限制 | 本轮值 |
| --- | --- |
| 单路 / 总池 / 输出 | 32 / 96 / 1—20 |
| 唯一候选与版本 ACL 评估 | 最多 512 个 `(memory_id, revision_id)` |
| 显式或展开事件上下文 | 最多 2 个 |
| SQLite VM 进度采样预算 | 约 2,000,000 步，每 1,000 步检查 |
| 查询执行预算 | 750ms，含路线、ACL 与 C3 投影工作 |

SQLite 进度回调与 Python 检查共同限制工作量；VM 值是采样计数，不是精确总指令数。750ms 从连接建立后的候选执行阶段计时，不含 jieba 冷启动、线程调度及原 `Storage._connect` 最长 10 秒锁等待；返回前第二次连接的等待也不在该执行计时内。因此它不是端到端硬 SLA。

预算耗尽返回 `status=budget_exhausted`、空 `items/events` 和 `truncated=True`，不交付部分事件结论，也不回退无权限过滤的旧路线。身份、权限或指定事件不可用时返回 `unavailable`；陈旧快照返回 `stale` 并清空候选与事件。空集和拒绝交付不能解释为现实中没有相关经历。

搜索连接设置 `PRAGMA query_only=ON` 后 `BEGIN`，在同一个只读快照内读取候选、来源及进展；本查询不写 audit、facts、revision、association 或任何人格、社会、目标、活动和 QQ 状态，原状态计数不变。实际消息的处理与结束仍沿服务既有流程，不能把管理命令全生命周期误称为数据库完全无写。

成功读取的结果带读取时的 `epoch`。读事务结束后通过第二连接重核 owner epoch，并比较 settings 快照，变化即清空结果。这覆盖检查时可见的纠错、撤权、删除或策略变更，不能冻结交付之后的未来变化；后续接入生成或发送时仍需保留 epoch、来源及最终权限 guard，不能据此宣称任意并发或外部副作用已获永久授权。

## 6. 可复现词法基准与后续范围

基准入口为 [`scripts/benchmark_memory_candidates.py`](../../scripts/benchmark_memory_candidates.py)，人工预标注集为 [`tests/fixtures/memory_candidates_gold.json`](../../tests/fixtures/memory_candidates_gold.json)。默认 1,000 条合成噪声、22 条黄金查询、5 次计分重复，记录环境、语料和源码校验、Recall@5、以实际返回条数为分母的 Precision@5、p50/p95、路线/池/ACL/VM/执行计数、权限泄露检查及查询前后逻辑状态无写校验。分词冷启动单独记录，不混为 SQL 执行预算。

首轮 smoke 暴露结构化路线扫描提前耗尽预算，已据此收窄为先廉价结构化选择 ID、再逐版授权的实现；正式结果只取修复后完整运行，不沿用失败 smoke 或编造数字。黄金答案不按候选输出修改；空黄金查询独立检查预期空集，不混入正例 Recall 均值。旧 `prepare` 仅在相同语料和关键词查询子集上保留词法参考，并列出其近期回退差异；不能用只读候选专有的人物/事件/时间/历史样例宣称相对旧聊天召回的公平语义超越。具体口径见[基准计划增量](benchmarks.md#5-m3-a1本地候选基准)。

正式基准还暴露了旧入口的范围缺口：合成反例直接将 source event 状态置为 `model_failed`、保留 memory 行，旧 `prepare` 在5次重复中仍返回该记录。正常 `delete/revoke_source` API 仍沿原物理清理闭环；该反例不能与正常永久撤销路径混称，也不能把新 candidates 的前置过滤结论推广为旧自动聊天已修复。旧 prepare 的来源效力过滤及近期 fallback 质量缺口，是 M3-A2 消费接线前必须解决的事项，本轮不越界替换聊天。

本轮不完成语义检索、质量重排、压缩、巩固、自然遗忘、多事件因果、开放语义冲突或全部状态 writer 重算。下一小阶段仅建议 M3-A2：候选质量、基线、受控融合与消费边界（包括上述旧 prepare 缺口），须用户新指令才实施。正式恢复激活保持关闭，T1-C/D/E 暂停；M2—M4 其余范围、D1—D5、P6—P8 与跨设备/Windows/SSD 安全待办全部保留，不改写历史阶段的交付范围。

# Memory V2.1 · M1-B2-C3-D：只读事件进展与证据边界

2026-11-14（Asia/Shanghai），基线 `5855c89`（v0.6.0a22 / Schema 8）；本轮交付版本 v0.6.0a23 / Schema 8。复用[C3-B事件阶段](M1-B2-C3-B-continuous-events.md)、[C3-C候选与成员确认](M1-B2-C3-C-candidate-links.md)、[C3-A证据查询](M1-B2-C3-A-trusted-evidence-query.md)及原事务、版本、来源和权限机制。无新表、迁移、依赖、数据库或Provider调用；实际通过/失败/跳过/未运行数量与最终提交，以[当前进度](../../PROGRESS.md)的真实运行记录为准。

## 1. 查询入口与兼容性

新增 `memory_event_progress.py`，由原 `MemoryStore.episode` 在同一次受信查询事务内调用，返回新增的 `report.progress`。保留C3-B的顶层 `current_state`、阶段列表及失效fence契约；关联来源不写成新阶段，不把进展结果另存到root或第二份事实库。

命令接在 `/念晴` 后，使用当前原场景可访问的事件ID：

```text
事件 进展查看 事件ID
事件 查看 事件ID
```

`进展查看`显示进展状态、依据、结果状态及有界证据元数据；原 `查看`增加进展摘要。两者沿原processing请求、actor/原scope/run、租约及当前/冻结ACL校验，不注册LLM工具。进展条目只返回ID、确切版本、来源、角色、状态、时间、冲突和固定原因；不复制linked来源正文、媒体JSON、API Key或文件路径。原C3-B阶段显示仍遵守原查询契约。

## 2. 成员、进展与真实性分别核验

| 输入 | 进展视图含义 |
| --- | --- |
| possible / insufficient成员候选 | 仅membership，pending，不推进状态 |
| confirmed成员关联 | 仍需原source确切head、绑定版、原始evidence、来源效力和权限全部有效；确认本身不证明进展或真假 |
| 本人窄句式或有效system_observation | 按原始evidence分类；仅有效user_direct/system_observation及reported/observed可成为进展依据 |
| 相关背景，如“我喜欢英语” | background，可保留相关性；不形成阶段、结果或当前进展依据 |
| 推测、第三方、AI、引语、问题、未支持句式或结构化媒体内容 | 保持pending或不可解释，不因content更肯定、关联确认或重复而升真 |

支持的进展是准备、进行、结束和结果陈述的受控子集；结果仅接受成绩公布或完整单一分数/通过结果原子句；分数原子限无学科修饰的单一成绩、小数最多4位，学科复合或超范围数字保留pending，不把语文和数学强行视作同一score槽。它不是开放语义事实核验。`role`表示消费角色，`claim_role`保留原声明角色；`eligible`表示已过进展证据门槛，`supports_current`还受冲突、重复及失效边界限制。reported仍表示本人报告，observed仍表示受限系统观察，均不等于外部独立证实。

同一实际 `source_event` 的相同状态、结果、时间重复条目标记duplicate，不重复支持，不提高confidence。`source_event_count`统计通过基础进展资格及阶段fence后的候选进展池涉及的不同实际消息事件数，互相冲突的报告仍计为消息；它不是最终当前结论的支持票数。多个消息不能据此推定来源独立或真实性概率，冲突报告不能按票数取真。

## 3. 纠错与结果冲突

“我之前说错了，我的成绩是85分”若是新的独立记忆，没有确切纠错目标，仍是correction/pending；不能撤下另一条90分记忆。只有C3-B `Step.corrects_revision_id`，或同一memory的 `fact_correction + previous_revision_id`，精确指向已corrected、仍有权核验的旧版，才可作为当前纠错。普通记忆纠错产生新head后，仍须重新发现并确认绑定新确切版，旧成员关联不能借新head继续有效。旧body不参与当前召回。

同事件未解决的90分/85分，或通过/没通过等互斥原子结果，保留conflicts并令进展 `current_state=unknown`、`result_status=conflict`；不按接收、录入、确认或消息到达先后选真。准备→进行→结束→结果可以是合法阶段变化，不因此标成真假冲突；分数与通过状态也不凭未知及格线互推。

未解决纠错、背景、不同事件和已撤关联不能补成新阶段。当前投影保守保留unknown，并通过固定 `state_basis`说明证据不足、时间歧义、顺序未知或依据缺口，不把旧C3-B状态解释成关联已经证明的真值。

## 4. 时间与迟到记录

发生时间 `event_time`、陈述时间 `asserted_at`、实际来源接收时间 `received_at`、写入时间 `recorded_at`分别返回。发生时间只采用确切阶段时间或来源版本有效的reported/observed时间；日期保持day，不造午夜，带时区时刻规范为UTC；无法核验时值为空、precision/basis为unknown。确认时间、录入时间和legacy occurred时间均不代替发生时间。

同一精度的已知发生时间可以排序；同日不同阶段仅有day精度时保留temporal_ambiguity，不假装知道先后。day与instant混合、未知时间混合且存在不同state时保守unknown；不退回按最新收到消息选状态。timeline分别给出日期、确切时刻、接收顺序、未知发生时间及迟到记录，不推因果。

late只以原source实际received顺序，对照此前收到的同精度已知发生时间判断；使用确认、重评处理或recorded时间会错判，均不采用。没有有效发生时间或实际接收时间时late留空；相同接收时刻不建立记录间的先后。

## 5. 失效、缺口与查询预算

C3-B原阶段失效fence继续生效；阶段物理删除后，进展仅保留原ID及 `revision_id=None` 等无来源、无时间、无结果的安全占位，不从历史版本恢复body。当前可见invalidated关联，以及已confirmed后withdrawn关联，可留下evidence_gap；未曾成为可用依据的待定关联不伪装为既成事实。

原source、root或candidate物理删除会沿原闭包清理关联。已被物理删除的C3-C candidate不能从audit重建，查询不重新发现或恢复关联；因此视图不承诺知道所有过去发生过的缺口。`coverage=current_accessible_evidence_only`表示只覆盖当前仍可访问、仍有记录的证据，删除后剩余依据的投影不等于完整现实历史。

每事件最多64阶段、64关联有限扫描，输出沿原limit限制为1—20条，冲突最多8组；截断或不可核验部分以 `truncated`显式保留。查询只沿原固定 `episode_query/episode_inspected`脱敏审计，不增memory/revision/association或confidence，不写社会、人格、goal/activity、QQ结果，也不重放任何旧事件。

## 6. 验证与进入M3的最低条件

本轮专项覆盖成员与进展分离、原始evidence优先、pending/背景/AI/第三方、确切纠错、分数与通过冲突、合法阶段、同日与混合/未知时间、source received迟到、来源换版、撤销/删除/物理删除候选、fence、重复同源、权限/分享隔离、重启、有界输出及无状态重放；另用真实AstrBot框架配模型/QQ替身验证命令与受信入口。最终真实测试数由主流程写入当前进度，不使用历史数量替代，不声称真实QQ、真实Provider或外部事件真实性已验收。

**准入判断：本轮完整回归与合成隐私场景已通过，C3基础达到进入M3只读多维候选、权限过滤和词法基准的最低条件。** 这不是M3检索质量、大规模性能、跨场景关联或整个M2完成的验收；本轮不自动实现M3。

M3使用事件“当前状态/进展”时，必须带上确切源版、role/claim_role、eligible/supports_current、conflict、pending、gap及truncation/coverage限制，保留未知时间和read_only性质；不能只把legacy `current_state`或association confirmed当成真值。上述进展资格不限制所有正常长期记忆的召回：有权访问的background仍可作为背景候选检索，只不能冒充进展或结果证据。普通事实、历史及背景继续遵守各自来源、版本和ACL契约。

高级开放语义事件理解、多事件因果、复杂时间区间、自动归并及所有状态writer全面重算保留后续优化，不阻塞上述基础M3，也不以“先把事件推理全部做完”无限扩大C3。巩固/自然遗忘及其余Memory后续仍须各自验收。正式恢复激活保持关闭，T1-C/D/E暂停，D1—D5、P6—P8与跨设备/Windows/SSD安全工作全部保留；本轮不覆盖既有阶段历史。

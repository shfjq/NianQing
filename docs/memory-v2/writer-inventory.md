# Memory V2 M1-A：现有记忆写入入口登记

2026-11-23 [M4-B6 来源补强](M4-B6-source-governance.md)，v0.6.0a39 / Schema9。`MemoryStore._commit_turn`同事务新增`dialogue_origin_v1`原文/读取hash；同意控制writer新增`consent_sources_v1`准确D2/版本/上游依据，覆盖/结束保留`consent_state_history_v1`非授权历史。`source_review_v1`只是原场景管理标记，不是事实writer或权限。旧未知不补签，原ID/合法历史保留。

活动既有payload增加`_planning_inputs_v1`，完整额外实际输入进入旧queued refs和D2闭包；执行只读原节点，实际写事务复核人格/子目标域，不重放状态。在线/隔离共用apply清origin/consent，postcondition和inspect拒绝已知残留；旧无准确event范围仍未验证。全套结果见本轮报告和PROGRESS；没有新增Schema/索引、M4维护CAS或QQ writer。未覆盖第三方、媒体/离线/物理残留和全局共享人格语义继续列为风险。以下登记按原历史阶段阅读。

原生`ActivityEngine._event`同事务增加`activity_execution_v1`（任务/内部event/人物/场景/准确payload承诺）；`dependency_impact`只把它作为accepted控制效果来源，不作为`activity.complete`成功或新记忆事实writer。已失败但真实写过目标的活动也参与已知删除闭包；GoalService当前门拒绝缺证，旧数据不猜映射，恢复检查拒绝残留。专项503、最终完整2576通过，详见本轮报告，不与首次2565通过记录混用。

2026-11-23 [M4-B5 高风险 Writer 修复](M4-B5-writer-fixes.md)：v0.6.0a38 / Schema9，无迁移。新增来源凭证类别 `goal_sources_v1` / `social_sources_v1` 存既有 audit，与目标实际历史/贡献同事务提交；每项冻结人物、场景、memory/revision/source/basis 和完整目标 hash，不存来源正文。`GoalService.create/revise/transition/get/list`、父链/重启/辅助和 `SocialService.apply/_events` 消费同一原证据验证；summary 在写前及提交前核验完整来源，以确切版本合同去重。隐私闭包/自然退休在删除相关行前清新凭证；原 D2/queued 安全门保留。

没有证据的旧目标/贡献保持 unknown 和原历史，不按当前 head 回填。`relationship_consents`、未声明 planner/reason 输入、第三方/媒体/离线数据仍不是全覆盖；原 M4-B4 静态清单保持原基线，不能将本轮三个入口修复称所有 writer 已认证。详见新报告的覆盖矩阵与升级影响。以下登记均按原历史时点解释。

2026-11-23 [M4-B3安全闭环修复](M4-B3-queued-safety.md)：没有新增事实/人格/社会writer。queued_reads新format2保原context_v1、准确读取/来源/历史/辅助及独立关联守卫，执行前原验证器重核；旧contextual缺证拒绝，不按当前head重签。纯关联撤销保证执行前拒绝，不保证所有任务立即主动取消；元数据仍应作为私人数据保护。已登记ID的D2/journal删除闭包继续使用，未扩大到所有writer、离线副本或媒体/Provider留存。

[M4最小生产契约](M4-B3-maintenance-contract.md)要求新writer结果精确绑定COMMITTED操作、输入域/反例、来源族、版本/关联及删除屏障，所有消费者/恢复有实际适配，不能仅增registry名称。目标/社会mutable来源、旧unknown、第三方与媒体依然未全面覆盖；Schema9/迁移历史不变、Schema10仅设计。以下旧清单和缺陷复现保持历史含义，以本段和本轮报告为当前状态。


2026-11-23 [M4-B2全链审计](M4-B2-provenance-audit.md)增量：明确18类输入+1类回复登记不等于所有实际writer100%覆盖。新实验没有注册生产writer；目标/社会mutable来源、旧unknown、媒体/外部缓存和隔离恢复缺口仍在。确认queued_reads没有完整context_v1关联清单，原context撤权后任务胶囊仍可能通过；反例通过只表示缺陷被复现，M4新任务必须阻断接线。

[M4-C生产契约提案](M4-B2-production-contract.md)要求每一新writer精确输入、终态幂等、原子提交及删除/隔离恢复覆盖，不能只登记名字。生产数据与既有清理机制未修改。以下历史清单保留其原阶段含义。


2026-11-22本轮：[在线pending可信对账](online-pending-intent-reconciliation.md)，v0.6.0a34 / Schema9。新增writer仅为原journal的online_v1证明及audit的privacy_online_bound_v1/固定对账结果；不是新事实/人格writer。受信入口复用原在线私有清理，精确原状才能重放；已提交或重复请求不再执行状态清理，不写猜测来源或置信度。原完成路径加入应用DB写锁，启动只校验。

本轮没有全面治理剩余目标/关系/媒体/第三方writer，也没有补造旧读取依赖。旧无证明与非私人动作拒绝自动对账；本地文件实例变化须审查，独立跨回滚域可信检查点仍未实现。以下所有历史writer登记保留。

2026-11-21本轮补充：[D2-B2-B2-A来源审计](M3-A2-D2-B2-B2-A-writer-sources.md)，v0.6.0a33 / Schema9。仅对可信人格演化写入增加同事务、无正文的 `persona_sources_v1` 回执，冻结实际依据、来源事件/性质、确切版本、人物、场景和用途；人格投影与辅助历史重核，不将今天head回填到旧变化。隐私删除及隔离重放同步清理对应回执；无Schema或历史迁移修改。

按风险排序的当前覆盖表以本轮说明第1节为准：目标直接writer、社会贡献/同意的逐次版本、旧未知输入、媒体Provider和第三方writer没有全面补强。管理配置仍是configuration，不当作经历；第三方/AI信息不经人格入口提升。来源回执不证明生成值的全部语义，不代表任意原始SQL writer已被治理；旧数据不猜来源。在线pending intent对账与跨回滚域可信检查点继续独立规划。

以下为B1及更早登记，保留历史语义。

2026-11-21补充：[D2-B2-B1](M3-A2-D2-B2-B1-offline-recovery-audit.md)，交付v0.6.0a32 / Schema9，专项67项及最终1962项完整回归通过。新增的`recovery_privacy`不是事实/人格writer：只在隔离候选的原事务复用受信删除和脱敏，随后只读扫描登记目标的残留。在线库仅沿原恢复审计写入，不写新隐私intent、伪造completed或重放社会事件。

剩余来源登记仍不完整：legacy/missing/partial历史不补账；无完整cap终态明确报告；管理员配置及空evidence的通用辅助writer不能凭语义反推依赖。STT/发送自建临时目录的正常清理不覆盖断电/进程终止；AstrBot TTS Provider共享输出所有权及元数据摘要用途未全治理，不擅删文件或声称匿名化。配置层媒体目的地/云端授权撤销也并非都写入memory-ID journal，正式恢复前须另有最新权限对齐。相关重大方案留D2-B2-B2，所有旧writer契约与后续需求保留。

2026-11-16当前补充：[D2-B2-A在线依赖闭包](M3-A2-D2-B2-A-online-closure.md)，基线`2dd9d06` / v0.6.0a30 / Schema9，交付v0.6.0a31。最终完整回归1943 passed、0 failed、0 skipped，净增93项；[验收报告](baselines/M3-A2-D2-B2-A-online-closure.json)记录命令、150文件manifest和边界。上次1885 passed/11 failed不作为验收，本次保留成果补完修复，三项旧测试按精确清理合同改名而未删测，专项不重复累计。提交号及远端同步结果见最终Git核验和交付汇报。主MemoryStore受控纠错/更新/共享撤销/隐私删除入口先取得有限影响计划，再在原事务处理精确历史与派生结果；D2-A回执及D2-B1辅助manifest是已知依赖，不等于任意writer来源都完整。排队活动/QQ操作新增受信元数据与执行重核，不能把调用方指定的来源或旧任务缺口追认为完整。

读取闭包只从已知硬边、确切版本及明确派生writer传播；受污染回复所在turn中，`memory.commit_turn`本人独立逐字陈述不能因回复读取A或共享`source_event`就删除，已作为单独回归场景。该判断核对当前版本快照与明确登记的writer输入合同，不能凭writer前缀或`source_kind`猜测；污染turn遇未知writer/不可核验快照则规划拒绝。活动/QQ payload里的`_read_dependencies_v1`由服务端绑定；active未知任务拒执行，已证命中终态仅脱敏保留实际状态，无可证命中且来源未知终态只报`unknown_terminal`缺口。全局人格字段不可按scope拆分时可保守清该受影响字段，不把跨scope共享撤销描述为全部原scope状态毫无变化。

本轮writer边界：`activity.complete`输出按已完成活动完整已知cap引用追踪，不只前16条evidence；活动事件派生的新目标及子目标隐私清理/普通取消，独立目标仅清受影响`goal_history`解释且保留实际progress。目标自更新例外要求冻结rowid水位后全部变更属于本活动可信事件。`qq.receipt`必须在写入事务中核对当前operation的status/结果/cap/epoch/run，不能让finish后隐私删除被late回执复活。临时媒体文件与已外发Provider内容不在SQL覆盖，不能由这些writer接线宣称所有副本或所有字节均已擦除。

完成活动必须有内部`activity_result/internal_activity_verified`审计来证明输出事件，不能把enqueue.source_event当完成事件。成功QQ操作的完整已知cap精确映射`qq-operation:<id>`与`qq.receipt`输出，隐私清派生体验，普通失效保留实际操作经历。以上仍不覆盖未知旧终态writer，不把operation状态当成真实对方回应。

本轮未覆盖writer、媒体/特殊授权完整链及所有备份的对账保留D2-B2-B。未知来源保守过滤，不宣称全量清除；不修改旧迁移、不批量重写历史或重放人格/社会/目标。实际落地路径与已覆盖/未覆盖清单按本轮专项及[进度](../../PROGRESS.md)最终实测报告；以下M1登记表和旧阶段说明保留原基线含义。


基线：`48e8cc2`（运行代码v0.6.0a7/schema6）。本清单登记现有写入点与未来接入责任，不把登记等同于M1-B已实现全量版本化。M1-A不修改事实提取算法、不改变现有kind和14列memories/2列persons契约；精确行号指向基线，后续源码增加行数时按函数名定位。

以上为 M1-A 登记基线；M1-B1（v0.6.0a9/schema8）的实际接入状态见第4节，不能用基线中的“后续”措辞判断当前实现。M0、M1-A 原阶段说明保持不变。

## 1. 主记忆写入点

| 入口 | 基线SQL位置 | 现实用途与必须保留的契约 | 后续版本化接入责任 |
| --- | --- | --- | --- |
| `MemoryStore._commit_turn` | memory.py:395 UPDATE、409 INSERT；360 persons INSERT | 聊天明确证据、同槽当前值、来源事件、去重和epoch；同事务社会/媒体回调 | 在原写事务登记旧/新版本及明确变更意图；不把普通变化全当纠错，语义切换另阶段完成 |
| `MemoryStore._correct` | memory.py:532 UPDATE | 明确用户纠正、依赖/人格/社会/目标撤回、FTS及历史清理 | 原ID不变；错误版本不得参与当前召回，隐私删除不能借历史版本复活 |
| `MemoryStore._share` | memory.py:577 UPDATE scope | 同人物显式共享/撤销、origin_scope、派生清理和epoch | ACL改变不是新增事实；冻结旧版本的捕获scope，新共享不自动授权全部历史 |
| `MemoryStore._summarize` | memory.py:627 INSERT；645来源依赖 | 2—8个授权来源、摘要集合去重、min confidence和memory_links | 派生版本关联全部实际来源；不能凭摘要生成提高来源可信度 |
| `MemoryStore._observe_interaction` | memory.py:685 INSERT；683 persons INSERT | 已生成/真实审计来源的自身交流经历 | 记录实际处理/执行性质，不能虚构外部投递或停机经历 |
| `ActivityEngine.observe_chat` | activity.py:269 INSERT；266 persons INSERT | 兴趣触发实际用户陈述与目标/活动依据 | 保留来源去重，不重复创建兴趣或推进目标 |
| `ActivityEngine._complete` | activity.py:1214 INSERT；1212 persons INSERT | 真实内部活动完成后的自身经历与来源链接 | 原执行事实与活动状态保持，版本登记不等于重做活动 |
| `QQSocialService._observe_experience` | qq.py:284 INSERT；280 persons INSERT | 真实群聊旁听/互动，独立来源事件与场景 | 保留观察来源、当前actor/scope，不把旁听当主动发言 |
| `QQSocialService._receipt` | qq.py:694 INSERT；691 persons INSERT | 经过原平台结果核验的操作经历 | 严格区分API回执/投递/已读；不能把版本回填作为新社交事件 |
| `VisionService.persist` | vision.py:398 INSERT | 视觉`context/inferred`、哈希/Provider/事件；不存原图或URL | 认识性质不升级，保留云出站限制及当前场景 |
| `SpeechService.persist` | speech.py:322 INSERT | 可能错误的STT转写与来源 | inferred仍非确定人物事实/管理命令，不扩大共享 |
| `SpeechService.persist_history` | speech.py:358 INSERT；来源链接 | 不复制转写的语音派生历史标记，依赖删除闭环 | 版本/依赖失效均需覆盖后续对话，不能间接上传本地语音资料 |
| `VoiceChoiceService.observe_inbound` | voice_choice.py:99 UPDATE、115 INSERT；113 persons INSERT | 单actor `voice:preference`权威行，随实际最近明确来源scope移动 | 控制偏好不可普通衰减；每版冻结来源scope，拒绝仍约束最后发送guard |

主表共有11处INSERT、4处UPDATE和1处集中DELETE语句（不同用途可能位于同一函数）；persons有多处2值INSERT。不得直接给这些表加列后继续沿用位置INSERT。以上入口均应在未来统一写事务内登记版本，不能只改`commit_turn`。

## 2. 删除、失效及依赖写入

| 入口 | 当前行为 | M1-A及后续必须保持 |
| --- | --- | --- |
| `MemoryStore._purge`（memory.py:153—158） | 删除前调用成长/QQ清理、社会撤回及人格证据回收，集中删除memories | 新伴随版本/关联须随真实来源删除；不额外删除人物、社会或目标原表 |
| `_dependent_ids`（memory.py:140）、`_invalidate`（132） | 递归来源派生闭包；清人物历史并推进epoch | 历史与关联不能绕过原scope/epoch；旧草稿不重新签新授权 |
| `_purge_growth`（161）、`_withdraw_social`（206） | 清除失效目标/活动/决定影子；撤销错误社会解释；取消脱敏QQ待执行任务 | 不因为迁移/快照回填重放事件或重复累计心情/好感 |
| 摘要、活动、QQ回执和语音历史的`memory_links`写入 | 来源→派生是真实失效依赖 | 新语义边不替代此表；about/before并不意味着删除所有邻居 |
| FTS触发器`memory_insert/update/delete` | 当前行与memory_fts同事务同步 | 原触发器行为保留；新历史内容不进入普通FTS或Provider上下文 |

## 3. 相关模块不是第二套记忆写入者

- `PersonaService`（persona.py:139、247）：写persona/persona_history，并校验memory ID、owner/scope、epistemic及完成来源；不另建人格事实库。
- `SocialService.apply/_project`（social.py:294、337）：写唯一event_id社会账本，读取有效证据投影关系情绪。迁移不能再次apply旧事件。
- `GoalService`（goals.py:120等）、`ActivityEngine.context`：写目标/活动并引用原memory ID；兼容迁移不得重建这些ID或重新安排过期动作。
- `ToolService`、TTS/VoiceSend及QQ适配：读取events、memory_epochs和来源记录进行权限/预算/最终写前检查；模型切换不应删除或复制记忆。
- `TimelineService`：管理真实UTC/恢复幂等，不是外部历史事件时间生成器。

## 4. M1-B1 当前覆盖与后续门槛

M1-B1 已将登记的11处 INSERT、4处 UPDATE 接入原事务，保留主表列数、稳定ID和当前检索契约。实现见 `memory_versions.py`，结构、语义和迁移细节见 [M1-B1 交付](M1-B1-version-writes-and-provenance.md)。

| 入口 | 当前处理 |
| --- | --- |
| `_commit_turn` | 新增首版；实际更新前捕获旧行、更新后追加版本；重复陈述仅记无正文来源回执，旧轮次重放不重建上下文或重复提交回调 |
| `_correct` | 稳定ID追加明确纠错版本，前版标 corrected；重复事件/同内容不生成无意义版本，保留派生状态撤销 |
| `_share` | ACL-only 专用处理：保留并恢复 head，不新增事实版本；scope_at_capture 冻结，当前 ACL 始终读 memories |
| `_summarize` | 首版及保守来源；保留全部 memory_links、min confidence 和来源集合去重 |
| `_observe_interaction` | 对实际且有审计依据的文本生成经历捕获 system_observation；不宣称平台投递 |
| `ActivityEngine.observe_chat/_complete` | 分别记录真实陈述来源、实际内部活动结果的首版；原活动去重不变 |
| `QQSocialService._observe_experience/_receipt` | 真实收到的陈述与适配器回执分别捕获；忽略重复插入后查实际ID，仍区分接口接受、投递和已读 |
| `VisionService.persist`、`SpeechService.persist/persist_history` | 已落库实际ID与 inferred 版本；语音派生历史保留全部来源依赖，不升级为确定事实 |
| `VoiceChoiceService.observe_inbound` | 首版与偏好实际变化追加版本；同场景同模式重述不增版本，不吞掉场景变化，拒绝继续约束最终发送 |

来源采用 user_direct/system_observation/third_party/ai_inference/unconfirmed 保守分类，重复次数不增加可信度。Schema 8 新增 provenance 和两个仅存ID的处理回执表；旧快照不猜来源或历史时间。普通更新使用兼容快照 marker，动作以 write_kind 为准，不提前判断复杂冲突。

任意未接入 raw SQL 继续受 M1-A 登记/失效屏障保护：INSERT 登记 untracked，UPDATE 使旧 head 失效并撤下关联，不能把过时快照当 current。受控入口覆盖不等于任意未来插件都已接入；新增 writer 必须显式接线并测试。删除继续通过原闭包及外键清除伴随数据，不重放社会事件。

当前仍不提供历史内容检索。后续 M1-B2 须经用户确认细分，重点完善版本级媒体出站限制、历史 ACL、来源与不可变证据联动及撤销传播；复杂语义变化留 M2。旧备份可能保留已删信息，旧覆写历史无法恢复，同槽变化仍沿用原派生状态撤销语义。实际测试数量及提交结果见 [PROGRESS](../../PROGRESS.md)，不沿用历史测试数宣称本轮通过。


## 5. M1-B2-A 权限与撤销补充

所有既有writer继续沿M1-B1版本捕获；媒体writer新增受控media_policy并冻结privacy_caps，未更改Schema8或旧迁移。history为独立受信只读管理接口，不替代prepare。revoke_source调用原永久删除闭环；既有纠错、共享撤销和隐私删除不回放事件。视觉影响的对话默认不进入后续通用历史；STT和后续TTS交接保留具体来源ID并复查录入上限。新语义排序、自然遗忘和版本级社会证据演化未实施。完整限制及备份恢复方案见[M1-B2-A](M1-B2-A-history-privacy.md)。


## 6. M1-B2-B1 撤销登记接入

MemoryStore的隐私删除/来源撤销、明确纠错、聊天同槽实际更新、共享撤销，以及VoiceChoice偏好变更/初次明确拒绝，均在原SQLite事务内先写独立无正文intent，再写privacy_applied并执行原清理，提交后标完成。重复陈述/无变化/重复删除不新增intent。MemoryStore静态_purge用于隔离恢复重放时不再次生成新撤销或社会事件。旧Storage6固定测试实现不接入新登记，也不修改已发布迁移。备份之后的撤销及未完成intent按[B1](M1-B2-B1-safe-recovery.md)保守清源，不从审计猜最新正确事实。


## 7. M1-B2-C1 变化/待核实入口

原11处INSERT/4处UPDATE是M1-A登记基线。本轮新增memory_claims.pending_claim受控context/inferred写入，仍同事务capture；自然变化的memory_invalidation退休过时派生，不重放实际经历。_commit_turn与受信_correct记录固定memory_change分类元数据；模型只交原文候选，不能选source_kind或变化类型。删除/纠错/共享撤销仍登记独立privacy intent，恢复预检与正式激活关闭保持。

自然变化保留人格/社会和完成记录；若原证据为将被退休的摘要，将其evidence IDs重挂到仍存续的真实来源（包括persona_history），不改变形成时间、进度或结果，保持日后隐私删除可达。明确错误、隐私删除和源撤销继续清失效依据；privacydelete还检查所有历史source_event以撤旧同意。完整不可变证据版本及复杂历史定位仍待后续。细节见[C1](M1-B2-C1-fact-changes.md)。

## 8. M1-B2-C2-A 证据生命周期入口

新增memory_evidence.confirm通过现有MemoryStore受信API调用：同事务核对原claim/真实消息/身份/原场景/运行，复用C1分类，新增或更新同ID事实，capture两个版本并写supports/revises关联；writer为memory.claim_confirmation。claim保留context/inferred，新本人陈述仅reported。memory_evidence.change_evidence用于撤销与claim纠错，writer为memory.claim_lifecycle；失效当前主要依据时同ID追加inferred撤销快照，旧版retracted，保留受限历史。无Schema变更或迁移。

确认、撤销和纠错复用独立无正文privacy intent/原事务/提交完成；重复事件和无变化不增版本/置信度。新增受控C2关联隐私闭包用于原_delete，清关联两端及原硬依赖；普通语义关联不做全图删除。当前读取、摘要及共享复核C2来源ACL。现有社会、人格、目标/活动清理器沿用，不重放旧事件。详见[C2-A](M1-B2-C2-A-claim-evidence.md)。

## 9. M1-B2-C2-B 具体证据与重评入口

原memory_evidence确认在claim确认版保存真实新原句、严格confirmation格式及录入主/补角色；supports.evidence_revision指向该确认版，事实主要依据以derived_from关联。无重复事实版本或置信度增加，旧C2A缺少原句的补充证据不补造升级。

memory_support.proofs在原撤销/claim纠正事务内核对当前head、确切事实/admission版本、人物/原场景、实际消息、权限、原句和同源去重。存在有效替代时reproject同ID更新当前事实并capture，writer为memory.evidence_reassessment、source_kind为unconfirmed，source_event是本次处理事件；实际本人证据事件由关联到确认版追踪。旧版retracted，新版重新绑定有效证据；不能直接重用旧事件绕过capture receipt。

保留原root有效人格/目标进度，不重放社会/活动/外部操作；清失效来源贡献及旧派生摘录。新增writer接入当前读取/摘要/共享ACL检查；ACL-only恢复只针对current端点与current证据，重核源权限。隐私删除、永久来源撤销仍使用原全清闭包，不能调用重评保留。Schema8安装和恢复安全机制不变。细节见[C2-B](M1-B2-C2-B-evidence-reassessment.md)。

## 10. M1-B2-C3-A/B 查询与事件阶段入口

C3-A的 `_summarize` 在原事务追加 `summary_revision --derived_from--> source_revision`，evidence_revision冻结为当时来源版本；旧摘要不按今天head回填。受信 `MemoryStore.evidence` 只查询有界版本元数据，不作为新事实writer，详情见[C3-A](M1-B2-C3-A-trusted-evidence-query.md)。

C3-B新增 `memory_episodes.write_episode`，仅经真实processing消息及原人物/原场景/运行校验调用：

| 入口 | writer与事务内处理 | 保留的安全边界 |
| --- | --- | --- |
| `start_episode` | `memory.episode_identity`写不可变context/inferred身份并capture；`memory.episode_step`写首个recent_event阶段并capture | 新主题不会自动借用旧事件ID；身份容器不算确定事实；无Schema改动 |
| `append_episode` | 新独立阶段及精确revision；写root→stage硬依赖、root_revision→stage_revision的derived_from/evidence关联 | 不改旧合法阶段，不对正常进展执行纠错撤销，不重放社会/成长/目标 |
| `correct_episode_step` | 同阶段ID执行before_update/capture correction，旧版corrected并写revises；新head重新绑定确切关联 | 先登记无正文privacy intent并清错误派生/状态依据；重复无变化不增版本 |
| `episode` | 受信只读投影，逐版ACL，固定脱敏查询审计 | 缺口不从旧版本恢复正文/结果；不增加置信度或写人物状态 |

阶段原句、when/precision、来源事件及认识性质均保存在原Schema8记忆/版本结构；root不缓存一份可绕过来源的“当前结果”。同请求及最新阶段相同原句/类型/时间幂等；audit处理回执仅有ID/序号/操作，不复制私人正文。根删除沿原memory_links清阶段及其历史/派生；阶段来源撤销与共享撤回继续用原保守权限及清理机制。完整接口、时间与限额见[C3-B](M1-B2-C3-B-continuous-events.md)。

## 11. M1-B2-C3-C 候选与成员确认入口

新增writer `memory.episode_link`，仍是Schema8的context/inferred记忆，不写第二套事件/事实库或改变原source/root内容。完整契约见[C3-C交付](M1-B2-C3-C-candidate-links.md)。

| 入口 | 原事务内处理 | 安全边界 |
| --- | --- | --- |
| `episode_candidates` | 有界FTS核验普通记忆与既有事件；新候选capture，按双方确切revision形成唯一键；candidate revision derived_from双方版 | 仅可能关联，root/source→candidate硬删除依赖；不复制源正文，不写正式co_occurs，不升事实 |
| `decide_episode_link` | 本人带双方ID的明确confirm/reject/withdraw；before_update/capture追加候选版本及revises；确认才写root/source co_occurs，evidence为确认版 | 当前/冻结ACL与原source来源效力重核，同源/跨事件竞争与重复幂等；不改源confidence或重放状态 |
| `episode_link` / 原`episode` | 查询精确双方版、原source_event、decision_event及动态状态/原因；只写固定脱敏查询审计 | 元数据无正文；失效不换绑今天head，不绕隐私删除/媒体权限或跨场景限制 |

撤销已确认关联沿原独立privacy intent、派生/人格/社会/目标与待执行任务清理器处理，保留原source与root；重复无变化不新增贡献或版本。隐私删除任一端沿两条hard依赖清候选历史、FTS及派生；分享/撤权可保守清候选，不自动重建。来源及事件本身的C1/C2/C3-A/C3-B写入路径不被本阶段替换，正式恢复激活仍关闭。

## 12. M1-B2-C3-D 只读进展投影

基线5855c89（v0.6.0a22 / Schema8），交付v0.6.0a23 / Schema8。新增 `memory_event_progress.build_progress`，由原 `memory_episodes.read_episode`在已认证的同一事务内调用；不是新的memory或状态writer，不新增表、迁移或依赖。详见[C3-D交付](M1-B2-C3-D-progress-evidence.md)。

| 入口 | 读取与返回 | 写入边界 |
| --- | --- | --- |
| 原 `MemoryStore.episode` | 新增report.progress；读取最多64阶段/64关联，沿原limit最多20条，冲突最多8组；保留C3-B current_state/fence | 仅沿原固定episode_query/episode_inspected审计；不改阶段、来源、confidence或关联，不生成第二份结果 |
| `事件 进展查看 ID` / 原 `事件 查看 ID` | 同processing/actor/原scope/run/租约及逐版ACL；progress仅有确切来源版本、角色、状态、时间、冲突与固定原因 | 不注册LLM工具，不复制linked源正文、媒体JSON、API Key或路径；不写社会/人格/goal/activity/QQ结果 |

confirmed成员还须通过原始evidence、有效source_kind、reported/observed及来源效力核验，不能借确认成为进展或事实。背景与pending不推进；纠错只使用确切旧版target，结果冲突不按新旧消息选真。同源重复不增可信度，source_event_count只计不同实际消息数。发生/陈述/实际来源接收/写入分开，late不取确认或recorded/legacy时间。

来源换版、撤销、权限及删除继续走原writer闭环；只读投影不修复或重建旧候选。已invalidated/已确认后withdrawn关联可留gap；物理删除candidate后不从audit恢复，阶段删除仅保留原ID与空版本占位。原fence和current_accessible_evidence_only/unknown/truncated/read_only必须保留到消费端。

完整回归与合成隐私场景已通过，C3基础达到M3只读候选/权限过滤/词法基准最低入口；M3使用进展须遵守role/eligible/supports_current及conflict/pending/gap，不以legacy状态或关联替代证据。background仍能按授权作背景检索，这些进展字段不是所有长期记忆的统一资格；高级推理与全部writer重算留后续，不自动接入新写者或重放历史。

## 13. M3-A1只读候选入口

基线 `679ec40`（v0.6.0a23 / Schema8），交付v0.6.0a24 / Schema8。新增`memory_candidates.search`及统一`MemoryStore.candidates`，不是新增memory writer；无新表、迁移或依赖，不改M1-A的原writer登记或后续已接入的写事务。完整契约见[M3-A1交付](M3-A1-candidate-retrieval.md)。

| 入口 | 读取与权限 | 写入及消费边界 |
| --- | --- | --- |
| `MemoryStore.candidates` | 真实processing actor/原origin_scope/run；关键词、本人类型化关联、准确事件、已知发生时间及显式历史版；最终逐版ACL先于ORDER/LIMIT | query_only+BEGIN快照，不写audit/memory/revision/association/状态；不注册LLM工具，不替换prepare |
| `记忆 检索/检索人物/检索事件/检索时间/检索历史` | 当前真实actor；人物不猜昵称，事件API最多两个准确UUID，时间同精度闭区间且不取legacy/received，历史默认关闭 | 显式本地管理候选，不自动进入回复；媒体JSON、root容器、pending/invalid及旧版无snippet；原服务消息处理生命周期另行保持 |
| 候选view对C3的读取hook | 原link rows在权限过滤后最多65行探测64上限；内部最多128-entry精确证据索引，公开progress仍20条 | 不重新发现/修复关联，不新增阶段或第二份事件结果；多事件conflict/pending/gap保守累积 |

廉价结构化维度先MATERIALIZED选ID且不提前LIMIT，再最终WHERE核当前/冻结ACL、确切head与来源。每路32、总96、输出1—20，按memory_id+revision_id去重轮转；不语义重排、不增加confidence。512唯一候选/版本ACL、约2M步进度采样及750ms执行预算耗尽时清空items/events，不交付部分事件结论；750ms不含jieba冷启动、线程调度和原_connect的最长10秒锁等待，不是端到端SLA。

返回读取epoch后二连接重核epoch/settings，陈旧清空；搜索不改人格、社会、目标、活动、QQ或其他状态计数，不重放事件。local_only不授云出站，当前共享不授跨群冻结历史；未来接线仍需最终来源/权限guard。原11处INSERT/4处UPDATE仅指M1-A历史基线，后续受控writer保持已登记范围，本阶段不新增写者。正式测试与基准数字见进度/实际报告；下一仅建议M3-A2候选质量、基线、受控融合和消费边界，须新指令，正式恢复及其他暂停/后续范围不变。

正式基准的source事件直接改为model_failed、memory残留合成反例中，旧prepare仍返回该行；这未改动正常delete/revoke_source的原物理清理写路径。本轮不替换旧聊天读取，也不把新候选权限结论推广至旧入口；旧prepare来源过滤及近期fallback缺口留M3-A2消费接线前解决。

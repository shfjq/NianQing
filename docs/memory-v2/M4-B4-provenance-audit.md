# M4-B4：全入口来源、权限、隐私删除与恢复审计

2026-11-23。审计源码基线 `beb0f61bfa0255d69e31f9e9d9d2f59e5a352f8e`，业务 `v0.6.0a37` / Schema9。只新增评估工具、合成数据库测试和本报告，没有修改生产 `nianqing/`、`main.py`、配置、Schema、旧黄金或真实数据；没有真实 QQ、付费模型、Provider 调用、提交或推送。

结论：**已有受控入口和已知依赖闭包可以复用，但不能认定所有状态 writer、所有副本或 M4-C 已获准入。** 本轮实际数据库安全检查 **6 passed / 0 failed / 0 skipped，1.37 秒**。另有 **3 个独立限制演示**，报告均标 `safety_acceptance=false`，不计作安全通过。没有重跑全套或性能基准。

## 审计差距与复用判断

先核对 [writer-inventory](writer-inventory.md)、[D2 writer sources](M3-A2-D2-B2-B2-A-writer-sources.md)、[隔离恢复](M3-A2-D2-B2-B1-offline-recovery-audit.md)、[M4-B2 来源审查](M4-B2-provenance-audit.md)、[M4-B3 queue 修复](M4-B3-queued-safety.md) 和 [维护契约](M4-B3-maintenance-contract.md)，再核实际源码。没有开发第二套来源库、删除器或恢复器。

| 能力 | 本轮核实 | 状态与边界 |
| --- | --- | --- |
| 受控记忆版本/来源 | `capture/before_update`、原始来源族、head 匹配、raw SQL 失效触发器已存在 | implemented；不能据此认证任意状态表或插件 |
| 实际读取 | D2 `ReadReceipt`、记忆/历史/辅助回执、`context_v1` 已存在 | implemented；旧 missing/partial/unknown 不补造 |
| 人格 writer | `persona_sources_v1` 与人格历史同事务，冻结实际 revision/basis | implemented；旧字段、全局字段可拆分性和完整值语义仍有边界 |
| 队列 | format2 保存独立 context、原 manifest、exact reads 和 association guards | implemented；旧 format1 contextual 拒绝，不重签；纯边撤销未保证全任务主动取消 |
| 隐私 journal/对账 | 独立 intent、同事务 applied/bound proof、受信 pending exact reconciliation | implemented；不是独立新鲜度信任根 |
| 隔离恢复 | 原受信 intent 重放、残留复核、封存/预检、禁出站 | partial；`all_writers_verified=False`、`media_files_scanned=False`、`activation_enabled=False` 保持 |
| 目标直接 writer | 有 owner/scope、来源事件、部分证据及事务 guard | partial；没有逐次不可变输入、完整 revision/root/purpose/media 检查 |
| 社会贡献/同意 | 唯一 event、防重复累计、canonical evidence、撤回及投影权限 | partial；贡献仍依赖 mutable memory ID，同意链未整体版本化 |
| 摘要写入 | 有 exact derived_from、硬依赖、2–8 来源、同事务捕获 | partial；写入门弱于 RecallView，去重键按 ID 集合，不构成新 M4 操作契约 |
| 文件/Provider/第三方 | 已有出站和资源边界 | partial / unverifiable；归属、崩溃残留、云端留存、宿主缓存及未知 writer 没有全覆盖 |
| M4 COMMITTED 操作、精确域反例、目标 CAS、删除屏障 | 维护契约已有逻辑设计 | design；生产未实现，不能把本轮测试工具称作实现 |

## 清单范围和遗漏判定

逐函数清单是 [M4-B4-writer-matrix.csv](M4-B4-writer-matrix.csv)，原始机器证据是 [source_scan.json](../../experiments/memory_m4b4/provenance/source_scan.json)。矩阵包含入口/函数定义行、**实际 SQL 调用行**、表/数据、操作、owner/scope、source/source_kind、确切版本合同、权限、删除依赖、失败恢复、已有测试、剩余风险和状态。`existing_tests` 是相关现有测试文件索引，**不是本轮运行声明，也不证明每一行已独立执行覆盖**。同一模块共享的合同必须与该行 SQL 和本报告的例外一起阅读。

源审查包含 `main.py` 与全部 `nianqing/**/*.py`：**64 个文件的 SHA256、404 个有 SQL/I/O 或明确语义投影的函数入口行、707 处 SQLite 调用、660 处 SQL 字面模板、16 处有界 SQL wrapper 调用**。含主记忆、版本、FTS/触发器、读取/摘要/派生、关联/事件/候选、人格、情绪关系/同意、目标、活动/任务、QQ、工具、媒体、配置/运行状态、journal、备份和恢复。数字是源码位置计数，不是独立业务事件数、运行覆盖率或安全通过数。

遗漏判定并非只数 `INPUT_WRITERS` 的18类输入和1类回复：

1. 独立遍历 AST 中全部 `execute/executemany/executescript` 调用，与 SQL/I/O 清单按路径和行号交叉比对，**未归类位置为0**。另9个同名 `execute` 逐一核实为 QQ dispatch、adapter 或 native/binding tool 调用，不当作 SQL。
2. 对参数化 SQL、不含本地关键词的调用保留 unresolved 标记，不能默认为安全。9处分别是 `dependency_impact._Budget.fetch:97`、`memory_candidates.search.route:404`、`recovery_privacy.inspect.scan:77`、`memory_v2.install:242` 和 `storage._initialize:117/135/144/159/170`。前3个由调用方模板/有限表名单解释；其余是已发布 DDL 模板循环。模板及16处 wrapper 调用另列在 JSON，动态表名仍需按实际参数审查。
3. 不只枚举落库；追加纯语义入口（appraisal/change classification、event progress、relevance、context codec、configuration prompt、identity/scene binding、compact/fusion/ranking）。这些不生成新的来源授权或独立证据。
4. 只有3个文件没有选中 SQL/I/O/语义入口：`__init__.py` 是包说明，`qq_policy.py` 是纯授权判断，`vendor/companion_decay.py` 是无存储的衰减计算。三者仍有源码哈希并人工审读，不把 vendor 模块名称当成远端第二份情绪状态库。
5. 文件/Provider/宿主/第三方边界独立列入。静态 AST 不证明动态加载代码、远端插件内部、任意原始 SQL 调用方和外部持有副本已获认证。源码全覆盖与**所有运行期 writer 可验证**是不同命题；后者当前不成立。

状态含义：`implemented` 只表示表述的现有局部机制已落地；`partial` 有明确缺口；`test-only` 为本轮隔离评估；`design` 为文档方案；`notimplemented` 为缺失能力；`unverifiable` 表示在本次代码内证据无法核验。CSV 当前404行分别为 implemented 24、partial 379、unverifiable 1；它不借“多数 implemented”推断整体认证。评估脚本和下列限制演示均属 test-only。

## 关键实际入口与来源合同

以下为便于复核的业务映射；CSV/JSON 保留全部函数和调用行。行号以本基线为准，后续按函数名定位。

| 入口与源码位置 | 表/数据和实际来源、确切 revision | 权限、删除/失败恢复、风险 |
| --- | --- | --- |
| `main.py:246 qq_input`、`:270 chat`、`:282 _reply`；`service.py:85 respond` | 真实框架事件→trusted identity/scene→文本/媒体→实际 context→Provider→commit；不是模型决定 owner/路由 | HostBridge 与业务门重核；主库回执/已知删除可复用，宿主日志和 Provider 副本未知 |
| `memory.py:1024 _commit_turn` | `memories/persons/dialogue`、change/turn receipts；逐字本人陈述按服务端保守 source_kind 捕获；同事件重放不重建 | owner/scope/epoch/context；同事务回调/读取账本；D2+隐私 journal；旧事件删除后不复活，重复不增信 |
| `memory.py:1318 _correct`、`:1440 _share` | 稳定 memory_id；纠错新 revision，ACL-only 保留原 head；捕获 scope 不等于新授权 | 受信事件与当前 ACL；已知派生/历史/队列撤回；来源撤销与普通更新不混为一谈 |
| `memory.py:1510 _summarize` | `memories`/`memory_links`/exact `derived_from`；当前输出 `source_kind=unconfirmed, epistemic=reported`，不是新 M4 AI 结果合同 | 2–8 distinct IDs、min confidence；写门缺源 provenance 完整核验，见 D-SUMMARY-SOURCE；不能直接接新维护 writer |
| `memory.py:1589 _observe_interaction` | 实际 generated/审计支持的自身经历；system_observation 的新 revision | 不等同投递或已读；已知根删除/失效闭包；不虚构停机经历 |
| `memory_claims.py:29 pending_claim`、`memory_evidence.py:237 confirm/:495 change_evidence`、`memory_support.py:231 reproject` | claim 容器 inferred；本人确认仍 reported；原始来源族与 exact supports/revises/证据修订；独立来源重评 | trusted request/run、source/media/owner/scope；不以重复消息增加独立性；隐私删除与保留合法其他证据区分 |
| `memory_episodes.py:267 write_episode`、`memory_episode_links.py:232 discover/:337 decide` | identity/step/link 容器、revision、typed relation 与请求回执；事件身份不是进展真实的独立来源 | EvidenceView 与原确切来源；typed about/before/co_occurs 不自动等于删除所有邻居；未知时间不补造 |
| `memory_versions.py:154 before_update/:178 capture`；`memory_v2.py:233 install` | `memory_revisions/meta/provenance`、handled-event/turn；旧迁移是 legacy current snapshot，不是丢失过去 | raw update 失效旧 head/关联；同事务 capture/rollback；Schema9/已发布迁移未改 |
| `storage.py:124–127` FTS triggers | `memory_fts.memory_id/tokens` 与当前 `memories` 同事务镜像 | 本轮直接核 known source/summary 删除后索引无残留；不承诺空闲页/WAL/SSD取证擦除 |
| `persona.py:54 _ensure/:114 _change/:217 _project`；`persona_sources.py` | core `configuration`；演变/短期输入以 persona_history.id 绑定 exact revision/basis，保留原 source_kind | 来源类型、人物/scope、source/版本重核；写回执失败整笔回滚；删除对应字段/历史/回执；旧ID-only字段过滤 |
| `social.py:289 apply/:337 _events/:498 _consent/:647 _end` | unique event canonical memory、appraisal contribution；`relationship_consents` 真实双边事件；目前没有逐次 immutable source revision | 防同事件重复累计、当前人物/scope、active/source检查；已知撤回；D-SOCIAL-MUTABLE。辅助 consent 链无法证明时拒绝，不补今天的版本 |
| `goals.py:115 _evidence/:153 _create/:274 _transition/:423 _revise` | `goals.evidence` ID数组、`goal_history.change` 理由/状态；完成 plan source；空依据可为显式计划 | owner/exact goal scope、evidence同人物/共享、epistemic/status、optional guard；部分证据门；D-GOAL-REVISION；不证明理由完整输入 |
| `activity.py:232 observe_chat/:720 enqueue/:935 _event/:1042 _perform/:1318 _complete` | chat兴趣版本；决策/任务 payload；format2 实际输入；verified internal result 的 experience | run/halt/cancel/claim/预算/最终guard；known source取消脱敏；`_event`预先generated不证明整理成功；summary/目标/完成尚非单一COMMITTED原子操作 |
| `dialogue_reads.py:105 freeze/:294 persist`；`history_validation.py` | actual memory/revision/source/role/history 和原 `context_v1`；完整/未知 coverage 区分 | 回复同事务回执，源/上游/媒体/权限有界重核；unknown不伪称已删净；D2 turn清理保留本人独立逐字输入 |
| `dialogue_auxiliary.py:200 social_row/:222 consent/:233 goal/:269 _snapshot` | 实际人格/社会/同意/目标投影的 refs/hash/source/current revisions；人格保留原 write proof | 当前读取证明不等于旧 state writer 写入时的依据；consent不完整退静态/拒绝；不从今天head重签旧状态 |
| `memory.py:706 _prepare/:918 _context_valid`；`memory_recall.py:24 snapshot`；`memory_query.py` | 当前/合法历史、精确head和source、summary exact input closure；无第二权威记忆库 | owner/current scope/frozen历史ACL/source/media；M3候选不是实际读取；缓存/投影不可绕门 |
| `memory_candidates.py:342 search`、`memory_ranking.py:488 search`、`memory_fusion.py:338 assemble`、`memory_context.py:336 assemble`、`memory_event_progress.py:284 build_progress` | 有界candidate/rank/event/compact投影；context refs明确 memory/revision/role/association；不同角色不增独立证据 | 全局开关和请求/runtime/目的地规则；超界拒绝/声明truncation；不以有限域证明开放世界无反例；生产相关功能继续关闭 |
| `queued_reads.py:90 bind/:404 validate/:482 refs/:546 invalidate` | `_read_dependencies_v1` 中 format2；每个独立 context_v1+association_guards；memory/history/aux exact refs | 格式/owner/scope/epoch/policy/source/历史/目的地执行前重核；旧v1 contextual拒绝；纯关联撤销未保证所有待执行任务立即取消 |
| `qq.py:278 _observe_experience/:422 enqueue/:508 execute/:712 _receipt` | inbound观察；operation/read-cap；当前真实result/cap/epoch/run核验后 receipt system_observation | route/policy/预算/最终dispatch；late回执不得复活已删来源；accepted不等于delivered/read；平台已接收内容无法SQL撤回 |
| `qq_ledger.py:81 inbound/:174 set_contact/:216 enqueue/:351 claim/:394 finish/:453 recover` | `qq_contacts/inbound/requests/operations`、dedup、实际终态、最小回执 | actor/scope/platform/account/target绑定；原primitive不自带完整发送授权；running恢复unknown不重发；联系人/请求元数据隐私生命周期仍partial |
| `host_bridge.py`、`communication.py`、`qq_port.py`、`qq_adapter.py` | 验证真实 subject/scene/account/target、QQ/neutral conversion、实际platform ACK | 类型契约不自行授新权限；before_dispatch与业务授权继续必要；外部transport内部留存无法核验 |
| `vision.py:382 persist`；`speech.py:324 persist/:373 persist_history` | 受限视觉/STT来源 hash/provider/event，ai_inference/inferred；语音历史 marker硬依赖原媒体 | source/purpose/local-cloud、具体目的地再核；不升级成确定人物事实；已知SQL后代清理，原图/URL不写主记忆 |
| `voice_choice.py:77 observe_inbound` | 单actor权威 `voice:preference`，明确 user_direct；实际变化追加准确版本和新来源scope | 拒绝/控制偏好仍约束最终发送；不是普通可衰减认知；活动/QQ待执行通路沿原guard |
| `images.py`、`audio.py`、`onebot_record.py`、`emotes.py`、`emote_send.py` | 有界本地/QQ媒体读取、资源manifest/hash/actor/scopes、codec私有临时文件、Record转换 | 本地根/符号链接/大小/format/hash/目的地检查；资源元数据不是人物事实；正常temp cleanup不证明断电清理或所有宿主共享副本清理 |
| `tts.py:104 synthesize/:294 synthesize/:458 prepare_handoff`、`voice_send.py:104 send` | Provider TTS输出→受限artifact验证/hash→最小审计→私有WAV交付；生成未等于投递 | 路由/voice/local-cloud/source/最终handoff检查；Provider shared输出归属、TTL/断电残留/外部留存未知，不能擅删宿主文件 |
| `tools.py:125 invoke/:252 register_native` | registered native binding、event/run、tool_calls和固定outcome；真实native输出不自动成为事实writer | allowlist/side effect/purpose/budget；实际FunctionToolExecutor内部writer/unregistered表/Provider保留为unverifiable；不得靠登记名称宣称覆盖 |
| `storage.py:83 _initialize/:269 _claim/:290 _finish/:326 _backup`、`timeline.py:103 _recover` | configuration、runs/events/audit/runtime/recoveries、管理备份；真实时间与恢复状态 | 单一SQLite/写锁/event唯一；停机不虚构互动/进度；备份本身含私人内容且不会随原根SQL删除 |
| `privacy_registry.py:55 intent`、`privacy_proof.py:87 capture`、`privacy_journal.py:244 _write/:357 intent/:377 complete` | 独立最小ID journal、ledger身份/序列/hash、exact online_v1 proof/applied/BOUND | journal intent先于原删除提交；SQL结果不明/旧unknown拒猜；无正文不等于匿名，ID/人物/scope也须保护 |
| `privacy_reconciliation.py:164 _prepare/:223 _finish/:250 _reconcile` | 受信latest checkpoint + exact original pre/post + durable applied proof | 可证明的私人动作才重放/补完成；重复不清理第二次，不拿隔离副本代替在线提交事实；same-disk一致不等于最新 |
| `dependency_impact.py`、`memory.py:1264 _delete`、`memory_invalidation.py:126 retire_current` | 当前根/硬派生/已知read/辅助/任务/状态；普通retirement保留真实经历锚点，隐私delete清正文与依赖 | 1024 memories/4096 receipts/16384 rows/4MiB/约1秒门；未知污染writer/超界拒绝，不截断后宣称完整 |
| `recovery.py:109 _backup/:187 _prepare_restore`、`recovery_privacy.py:40 replay/:68 inspect`、`recovery_preflight.py:110 preflight` | 注册backup+checkpoint→隔离候选→可信intent重放→actual残留核验→seal/preflight | 副本停任务/出站，Schema9读取账本实际清理；原备份/在线/journal不由候选重写；激活关闭；未知writer/媒体/离线copy/全盘回滚仍未覆盖 |

## 三个有界限制证据与独立修复建议

复现入口为 [limitations.py](../../experiments/memory_m4b4/provenance/limitations.py)，实际结果为 [limitations-result.json](../../experiments/memory_m4b4/provenance/limitations-result.json)。每个场景都通过原 `Storage._initialize` 新建临时真实 Schema9，用生产 `commit_turn` 生成来源，再**只在该合成库注入一项精确故障**。不接QQ，不读生产数据库。raw/元数据故障模拟未追踪writer或损坏输入，**不能解释为默认QQ用户可完成的攻击**。

| ID | 精确前提与实际观察 | 影响和独立修复建议（本轮不实施） |
| --- | --- | --- |
| D-GOAL-REVISION | 正常提交一条 reported/user_direct 记忆；只把它的当前 revision.status 改为 retracted；Recall不准入；直接受信 `GoalService.create` 仍落 `goals`/`goal_history`，evidence只有ID，`get`仍可见 | 直接目标契约没有统一exact-head/root/media准入，也无法证明旧目标用了哪个revision。下一阶段应限定create/revise/transition输入，原事务freeze准确来源和理由输入，所有get/辅助/队列/删除/恢复消费同合同；旧数据标unknown，不改绑今天head |
| D-SUMMARY-SOURCE | 两条正常记忆；只删其中一个准确 revision 的 provenance 行；原Recall过滤该输入；`summarize`仍实际写summary、revision、links/associations；后续Recall也过滤这条新summary | 已有读取门阻止此输出进入普通Recall，但不证明写入安全。下阶段摘要写门应复用完整RecallView输入与目的门，检查exact input集合后再去重/提交；按revision及政策区分结果，不能只增加writer registry项 |
| D-SOCIAL-MUTABLE | 正常提交与canonical evidence匹配的一次friendly贡献；raw UPDATE该memory.content触发真实Schema9 head失效；Recall过滤；`SocialService.history`仍返回贡献，SQL中social row仍1条 | 这证明直接社会投影与exact-head门不一致，不证明发生跨scope泄露或重复累计。下阶段冻结每次贡献/consent准确revision和实际事件性质，统一读/撤销/删除/恢复验证；修补不得重放已有情绪/好感或误删合法过去 |

局部强门仍存在：人格 writer 要 original source proof；辅助投影 `_Read.memory/social_row/goal` 还会重核可见来源，可能退静态或拒绝；summary 的后续普通Recall过滤已由演示实测。不能把一个直接API仍可写的限制推导成所有对话路径已泄露，也不能用这些消费者过滤替代完整 writer 合同。

## 失效、复活、重复、跨人物与旧任务检查

本轮 `test_m4b4_provenance.py` 用真实表和异常回滚断言：

- 同人物跨群scope、不同人物的直接目标创建被拒绝，`goals/goal_history`没有副作用，来源revision未变。
- 目标guard在事务内故意先写audit再拒绝，guard自己的audit与业务状态一并回滚；人格来源回执触发器故障也回滚`persona/persona_history/audit`实际内容。
- 删除来源根及其summary后，`memories/revisions/provenance/links/FTS/goals/goal_history/persona_sources`已知依赖实际清理、FK完整，独立有效记忆保留；journal只留ID证明。用**新epoch重放原旧event**仍不能重新创建已删事实/版本。
- 社会同一event第二次apply不新增row、不累计关系状态，私人贡献不会出现在另一个人物/群scope的投影；明确删除后不再参与社会状态。

旧 queued format1 contextual、format2原manifest/关联撤销、历史上游、claim后撤权、并发一次执行、实际payload清理与SQL回滚复用现有 [M4-B3专项](M4-B3-queued-safety.md) 和 `tests/test_m4b3_queued_context.py` 的实现/证据，**本轮未重新运行，也不把历史33项加进6项**。这里确认源码仍按原规则拒绝旧缺证胶囊，不能从当前head重新签发；纯关联撤销仍主要保证执行前拒绝，Impact尚无统一association_ids主动取消覆盖。

## 删除覆盖的明确剩余范围

| 副本/状态 | 当前保证 | 仍缺的可信条件或能力 |
| --- | --- | --- |
| 在线已登记根、版本、FTS、硬派生、D2实际读取、已知人格/目标/任务 | 原有界plan/journal/同事务清理/回执；本轮核查局部实际行 | 全部mutable状态writer的immutable输入；未知writer/legacy不可猜测 |
| 任务payload/result/decision、QQ receipt与private元数据 | 已知命中取消/脱敏、真实终态保留、late receipt防复活、执行前再核 | 所有纯关联变化的即时主动取消；未知终态的完整原输入 |
| 共享撤销/跨scope人格或关系 | 当前ACL及冻结来源检查；全局字段必要时保守清理 | 不能宣称撤销一个scope后全部无关贡献都可独立保留；新共享不授全部历史 |
| 配置权限、联系人/请求、资源manifest、宿主日志 | 局部配置/路由/数据结构门 | 非全部写进memory-ID journal；配置撤销不能由旧backup/journal自动证明全部对齐 |
| STT/codec/voice私有临时目录 | 正常退出/异常有局部context cleanup与权限 | 断电、SIGKILL、宿主备份/异步读取、未持有所有权的共享TTS输出生命周期 |
| Provider/平台/第三方 | 本地出站目的地、预算和前置权限 | 已接收内容的远端删除/缓存/保留无法由本地代码证明；native插件未知私有表不能自动认证 |
| 注册backup与隔离候选 | 原backup不覆盖；候选按受信最新intent重放并扫描已知残留，禁出站/激活 | 原始backup仍有旧正文；所有writer/media未验证；无独立latest checkpoint不能激活 |
| 未登记离线SQLite、拷贝、WAL/空闲页、SSD、OS/RAM缓存 | 不由SQL逻辑清理承诺字节擦除 | 全介质清点/取证级删除没有实现；同一设备DB+journal共同回滚的新鲜度仍需独立信任域 |

恢复报告中的 `False` 是有意义的覆盖声明，不能在展示层替换为“隐私全通过”。journal的hash/签名/sequence只能证明链内一致，不单独证明不存在更新记录。本轮未实现Trusted Checkpoint2-B、Schema10、M4操作表或恢复激活。

## 重现与本轮验证记录

Python为 `/workspace/.nianqing-m4b3-31216/bin/python`（3.12.16），`LD_LIBRARY_PATH=/workspace/.nianqing-python/3.12.16-actions/lib`。在仓库根目录：

```bash
LD_LIBRARY_PATH=/workspace/.nianqing-python/3.12.16-actions/lib \
  /workspace/.nianqing-m4b3-31216/bin/python -m pytest -q tests/test_m4b4_provenance.py \
  --junitxml=experiments/memory_m4b4/provenance/safety-results.xml

LD_LIBRARY_PATH=/workspace/.nianqing-python/3.12.16-actions/lib PYTHONPATH=.:tests \
  /workspace/.nianqing-m4b3-31216/bin/python experiments/memory_m4b4/provenance/limitations.py \
  --output experiments/memory_m4b4/provenance/limitations-result.json

LD_LIBRARY_PATH=/workspace/.nianqing-python/3.12.16-actions/lib \
  /workspace/.nianqing-m4b3-31216/bin/python experiments/memory_m4b4/provenance/catalog.py
```

[JUnit原始记录](../../experiments/memory_m4b4/provenance/safety-results.xml)记录6项、安全断言和1.372秒。先前受限sandbox的两个asyncio进程在线程阶段停滞且无结果，已终止；遵照父任务已核实的环境要求，以 `require_escalated` 只运行上述本地合成检查后正常完成，未把停滞算作通过或性能数据。一个限制脚本独立运行其中三个新库场景，输出3条 `observed_limitation`。

新增3个Python文件的Ruff检查/格式检查通过；CSV/JSON行数一致、64份生产源码哈希一致、全部已有测试引用存在，AST语法检查通过。机器摘要与本轮产物哈希见 [verification.json](../../experiments/memory_m4b4/provenance/verification.json)。

本轮不因6项通过而宣称全链安全；全部既有相关测试只作为代码审查证据，不冒充本轮全套结果。评估工具/测试可以交给后续独立修复使用，修复生产目标/社会/摘要与媒体治理仍需分别审阅和授权。

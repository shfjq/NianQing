# 念晴架构与边界

2026-11-23当前增量：[M3-C受信上下文](memory-v2/M3-C-context.md)，v0.6.0a36 / Schema9。新增只读`memory_context`及确定性`context_codec`，复用原Recall/Rank/C3权威投影、来源与当前权限、D2历史图和读取事务；按需求组织完整原句及不可拆的事件原子，事实/人物关系/事件配额可借用，历史另有硬上限。编码仅因式分解字段、重复字符串和原序片段，逐字可还原，不用模型摘要、Embedding或新增数据库。

原Schema9 coverage可保存无正文的`context_v1`片段→确切读取/关联版本manifest；历史验证与在线删除闭包消费该metadata，Provider前后/提交复核保持。源变更、未知依赖、预算不足不能借压缩绕过；人格/社会/目标辅助manifest不改写、不重放。compact不使用旧事实补集掩盖rank漏召，默认聊天未接compact。融合、rank、正式恢复仍关闭，未覆盖writer和隔离恢复新metadata资格继续保守。实际信息省略、字符预算及真实模型未验收限制见[报告](memory-v2/M3-C-results.md)。以下为历史架构，原检查点协议及QQ实现未改。

2026-11-22：[M3-B多维排序](memory-v2/M3-B-ranking.md)，v0.6.0a35 / Schema9。新增`memory_ranking`组合现有CandidateView/Recall与D2证据门；只读入口`ranked_candidates`先权限/来源/精确版本核验，再在有界候选池计算可解释序数特征，最后排序和LIMIT。人物选择仅用受信稳定ID与当前确切版about_person，事件使用已有C3完整冲突/待核实/缺口视图，时间不以写入时刻冒充实际发生。特征解释独立于原candidate投影，保留融合权威全等检查和实际读取账本。

新快照同时重核选中项、排序依据及完整披露的事件上下文；未跟踪writer不推进epoch也不能让已撤销阶段留在event输出，current head缺失安全拒绝。SQL仅固定原有关联索引驱动顺序与有界FTS流，不改Schema9或历史迁移。重要性/亲密度不授真值，查询不写人格/关系/情绪/目标。融合与rank默认关闭，ChatService默认路径保留；测试专用`prepare(fuse=True,rank=True)`复用原权限/预算/模型前后与提交guard，不引入第二套上下文/消息系统。规模与质量限制见[结果](memory-v2/M3-B-results.md)，无神经Embedding或生产云资源。

以下架构历史保留当时范围。当前Trusted Checkpoint 2-B仍未授权，正式恢复激活关闭，不因检索升级放宽跨回滚域/删除保护。

2026-11-22：[Phase 2-A最终审查/2-B准入准备](memory-v2/trusted-checkpoint-phase2a-final-review.md)只新增文档。独立故障域必须覆盖实际账户/恢复/部署/备份/密钥能力，CF runtime固有PITR能力不能被当不可回退硬件；第三根也须在每次确认前可靠参与，两个旧副本不能靠多数票自证最新。I07费用分层仅提案，冻结合同未变。外部原语探针与完整可信协议/生产许可分层，当前外部测试未授权、独立性未证、生产CLOSED；旧模型/业务/Schema9及恢复/融合默认值不变，未调用真实云API。

2026-11-22增量：[Trusted Checkpoint Phase 2-A](memory-v2/trusted-checkpoint-phase2a-selection.md)。Phase 1总体设计已接受。候选主存储DynamoDB区域强读/原子条件事务，独立见证候选为另一管理/备份域的Cloudflare SQLite-backed DO；不同厂商不自动证明独立，当前无真实故障域证据，生产资格未满足。内部可靠stage→见证条件确认→publish设计绑定完整control root，既有checkpoint_seq与辅助控制状态分开；不以普通签名或内部quorum witness代替外部最新性。

仅新增[隔离内存参考模型](../experiments/trusted_checkpoint_phase2a/README.md)，不被插件加载、无业务import/新依赖/SQLite/生产HTTP服务。36项模型检查通过，真实云/密码学/耐久/独立故障域均未验收，2038项业务回归未重跑；运行仍a34/Schema9。Cloud不能证明私人正文实际删除，旧明文reader、全根同时回滚限制保留；原源码/配置/安全门不变，融合与正式恢复仍关闭。Phase 2-B尚未开始。

以下Phase 1及原业务交付保留当时历史语义；“未开始Phase 2”指该轮交付时点，当前仅2-A选型/模型已完成，2-B未开始。

2026-11-22：D方案已获正式确认，是Portable长期原则。已接受的 **Trusted Checkpoint Phase 1文档**：[严格字段/签名/六状态与不变量](memory-v2/trusted-checkpoint-phase1-protocol.md)、[云硬件独占交接/注册/量产](memory-v2/trusted-checkpoint-phase1-handoff.md)、[故障矩阵与纯合成测试设计](memory-v2/trusted-checkpoint-phase1-fault-model.md)。保留[原架构研究](memory-v2/trusted-checkpoint-architecture.md)及A—D历史比较，不重新选型。运行仍599896b对应的v0.6.0a34 / Schema9，未新增服务、依赖、业务代码、密钥库或安全门。

权威元数据根与认证凭据分离；联网版用云强一致根，严格离线版须合格独立硬件，TPM只本机辅助。无网无当前合格硬件仅诊断，私人读取/模型/QQ均禁用；旧缓存/Windows时间/旧签名不可降级。一个dataset只有一个authority和session/fence，交接先冻结后释放、结果未知不回退。Schema9、未来dataset_generation、checkpoint_seq及硬件counter严格分开；删除floor准确延伸同ledger。

现场新鲜度是新增必要条件，不能代替现有来源/精确版本/pending/隔离门。云自身旧备份也须独立高水位见证；失去唯一离线根不因有备用登录key就可恢复。明文旧客户端/恶意宿主、离线旧副本及已出站数据限制保留。正式恢复和融合仍关闭。[官方来源记录](research/trusted-checkpoint-sources.json)沿用原8份资料，不代表服务/硬件已验收。本轮仅做文档核验，没有协议实现、协议测试或业务完整回归；Phase 2未开始。以下运行交付保持。

2026-11-22：[在线pending intent可信对账](memory-v2/online-pending-intent-reconciliation.md)，v0.6.0a34 / Schema9。`privacy_proof.py`在原journal登记无正文确切版本/范围及本地文件实例摘要；原SQLite事务追加intent绑定。`privacy_reconciliation.py`只在受信显式入口选择在线库、核验最新可信checkpoint，提交已证明的私人清理后再次锁内核验，才追加completed；启动只校验，不自动重放。复用既有依赖闭包、删除、历史和排队安全门，不新增权威库或修改Schema/迁移。

未知或旧无证明、非私人纠错/共享、不匹配标记、残留、过期head与复制/隔离副本均拒绝自动对账。文件实例仅保护当前同一文件，不是跨设备新鲜度或整盘回滚根；新journal details旧程序会拒读，需固定a34。M3-B/C、M4和全部后续规划保留，融合/正式恢复均关闭。以下历史增量保持。

2026-11-21本轮：[D2-B2-B2-A writer来源审计](memory-v2/M3-A2-D2-B2-B2-A-writer-sources.md)，v0.6.0a33 / Schema9。`persona_sources.py`复用audit登记新可信人格写入的用途、人物/场景、来源事件和确切版本；与原状态/历史同事务，权限及依赖验证复用既有 `_Read/RecallView`。人格投影和已冻结辅助回执验证原依据，未知旧行不改绑。隐私删除与隔离重放沿原清理器删新回执。没有第二套人格库、权限引擎、数据库迁移或QQ改动。

来源回执无正文，不能证明任意第三方状态修改的语义或完整性。目标直接写入、社会事件/consent逐次版本及媒体文件仍有覆盖缺口。新拒绝诊断只有固定类别，不改安全条件；在线pending intent与跨回滚域可信新鲜度继续分开治理，正式恢复仍关闭。以下历史增量保留。

2026-11-21增量：[D2-B2-B1隔离恢复审计](memory-v2/M3-A2-D2-B2-B1-offline-recovery-audit.md)，基线`ca2eace`，交付v0.6.0a32 / Schema9，最终完整回归1962项通过。仅新增`recovery_privacy.py`：沿备份水位选择受信登记，复用Schema9在线依赖闭包清理隔离副本，在封存与锁内预检中只读检查已知目标残留和来源缺口。未知覆盖明确报告，拒绝已知残留和预算不足；不创建第二套权威库、迁移、运行人格或QQ接口。

恢复结果仍为`quarantined=True`、`activation_enabled=False`。外部最新可信检查点、候选封存和最新登记检查保留；报告不是切换令牌。旧Schema8无读取账本，保持Schema原样；原隔离策略并非精确重建最新合法角色状态。媒体文件归属、未覆盖writer及跨回滚域信任只记录方案。以下a31及更早内容为既有能力/历史背景。

2026-11-16当前交付为[Memory V2.1 M3-A2-D2-B2-A在线闭包](memory-v2/M3-A2-D2-B2-A-online-closure.md)，基线`2dd9d06`（v0.6.0a30 / Schema9 / 历史1850项通过），交付v0.6.0a31 / Schema9。先计划有界依赖影响，再在原事务中区分普通失效和隐私清理；原始来源turn、精确读取版本、反向历史链及已覆盖辅助manifest都必须纳入。排队任务只增加受信读取元数据与执行重核，不替换调度器或QQ通信驱动。D2-B1实时历史门继续生效，不因清理成功跳过来源/权限验证。

`dependency_impact.plan/apply`在同一写连接先规划再处理，单次规划1024记忆/4096回执/16384行/4MiB/1秒受控预算超限拒绝；普通失效固定partial标记并保留正文，隐私清理删受影响正文、子边、辅助hash并留固定墓碑。`_invalidate`仅推进epoch；硬依赖/明确派生writer才扩散新记忆，不将同turn本人独立逐字陈述因回复读取A就猜为派生。现有任务payload增加服务端`_read_dependencies_v1`，active未知停止执行，隐私清草稿；已证命中终态脱敏保留实际status，无可证命中且来源未知终态只报`unknown_terminal`待B2-B。全局人格字段不能按scope安全拆分时保守清受影响字段，不承诺原scope所有派生状态原样保留。

目标自更新按`goal_history` rowid水位核对后续全部变更属于本活动可信事件；QQ `_receipt`在写体验的原事务核对当前operation的status/结果/cap/epoch/run，防止删除后迟到回执重建。已完成活动通过完整已知cap引用扩到`activity.complete`与活动新建目标，不仅依赖前16条evidence；隐私清派生目标、普通取消未完成计划，独立目标只脱敏受影响历史解释，不重算实际progress。临时媒体文件及已外发Provider内容不属于SQLite在线逻辑删除覆盖。

完成活动事件须内部completion审计，不接受入队来源冒充实际活动事件；成功QQ操作cap精确映射`qq-operation:<id>`及`qq.receipt`，隐私清派生体验而普通失效保留实际操作经历。Schema9未改，a30等同Schema旧程序仍可打开库却无a31新增门；需固定a31代码与受控队列，不能依赖Schema拒绝降级或降级后继续执行新任务。

最终完整回归1943 passed、0 failed、0 skipped，其中真实AstrBot4.29.4框架262项、本地1681项，较基线净增93；150文件manifest在运行前后一致。[验收报告](memory-v2/baselines/M3-A2-D2-B2-A-online-closure.json)与[进度](../PROGRESS.md)记录命令、恢复现场和静态检查，上次1885 passed/11 failed未作验收，专项不重复累计。提交号及远端同步结果见最终Git核验和交付汇报。未知来源不猜测，普通失效不等于隐私删除；不删除全部人物历史，也不重放状态事件。独立删除登记可能留下待对账intent，不能宣称跨文件完全rollback。在线逻辑清理不等于WAL/空闲页/离线副本擦除，离线/跨设备及未覆盖writer留D2-B2-B。融合默认false、正式恢复激活off、Schema9和已发布迁移保持，其他M/D/P/T计划全部保留。以下D2-B1及更早范围为历史记录。


2026-11-16当前增量为[Memory V2.1 M3-A2-D2-B1历史消费核验](memory-v2/M3-A2-D2-B1-history-validation.md)，基线`f11c6e4`（v0.6.0a29 / Schema9，1767项通过），交付v0.6.0a30 / Schema9，无迁移。`history_validation.HistoryValidator`接入原RecallView/MemoryStore，按当前人物/场景、live source、确切head/snapshot和关联图状态核验已有读取账本及有界历史DAG；legacy/missing/未知partial过滤，不删库或补造依赖。读取图签名在原模型前后和commit guard中重核，环或深度/节点/依赖/时间/扫描预算不足时拒绝。

今后新回复的原人格/社交/目标渲染以`dialogue_auxiliary`的同一渲染前后manifest绑定，存入Schema9既有coverage JSON的`auxiliary_v1`项，保留有界实体ID、确切版本/来源和状态hash，不存完整prompt或私人正文；旧partial不追认。当前voice/vision输入仍partial，旧未知/辅助partial不追认。辅助来源Invalid或Unavailable（含预算/特殊consent不可追踪）均只使本轮退至核心人格和空社交/目标提示；static也不能验证则中断，不改持久状态，生成期间变更同样中断。人格验证只绑定当时核心hash与已捕获change行/refs，value_hash用于生成前后比较，合法新增兴趣不自动使旧history失效。活动增加只读快照、planner前后和enqueue局部guard，不扩大为全writer安全证明。

实际测试、预算边界及剩余风险见[进度](../PROGRESS.md)和专项设计。全面隐私删除/备份闭包与未覆盖来源留D2-B2独立验收，融合默认关闭、QQ接入及正式恢复关闭保持；不提前推进M3-B/C、M4或原D/P/T计划。以下D2-A及更早叙述为历史记录。

2026-11-15历史增量为[Memory V2.1 M3-A2-D2-A读取依赖账本基础](memory-v2/M3-A2-D2-A-dialogue-read-ledger.md)，基线`101c5f6`（v0.6.0a28 / Schema8），交付v0.6.0a29 / Schema9。复用原MemoryStore精确快照、来源权限和事务，新增元数据回执、记忆版本读取及历史消息读取三表；生成前冻结实际交给上下文适配器的输入，随回复原子提交。候选池不等于实际读取，事件投影依据与正文读取分角色；无context适配器或未观测输入不伪记为完整。

Schema9只追加迁移与索引，原表、ID、版本、权限和已发布迁移保留，升级前沿原机制备份/核验，失败回滚；旧dialogue标`legacy_unknown`且不补造来源。新历史依赖记录可继承可确认的精确版本，但未知上游和未具备回执的persona/social/activity/多模态渲染仍标`partial`。本轮不启用完整失效传播或旧历史过滤，不能称历史隐私问题已解决；原风险复现保留。D2-B须独立验收当前权限/精确版本闭包、旧数据保守消费、撤销删除传播、并发与恢复边界。实际测试见[进度](../PROGRESS.md)。融合默认关闭、QQ适配层不变、正式恢复关闭，M3-B/C、M4及原D/P/T安全待办保留。以下D1及更早范围是历史记录。

2026-11-15历史增量为[Memory V2.1 M3-A2-D1相关性准入](memory-v2/M3-A2-D1-relevance-admission.md)，基线`5bdca21`（v0.6.0a27 / 1659项通过），交付v0.6.0a28 / Schema8。纯模块`memory_relevance.py`按请求拆分包装弱词、相邻主题词组、字面名称与旧slots/categories，主题组内证据合取、独立主题OR；仅`explicit`准入，`weak/insufficient`不填近期资料。任意key/容器UUID不作正文依据；通用词按查询角色处理，不全局封禁“记录”等子串，真实复合主题和字面名称保留。

仅融合启用时先以主题检索候选和旧prepare补集，避免弱词占用有界名额；默认`memory_fusion_enabled=False`及显式`fuse=False`逐字保持原路线。纯短槽位继续兼容，额外主题不能仅凭偏好/槽位绕过准入。公开`retrieval.items`相关性级别/依据与当前请求拒绝计数仅说明词法相关性，不提高事实confidence；不新增query持久化或全局缓存。原来源/确切版本、epoch/settings、支持与事件投影、媒体目的地、C3和模型前后/commit guard保留，无新排序、语义推理、表或迁移。实际回归与独立报告见[进度](../PROGRESS.md)。

完整history读取依赖账本尚未补齐，C的独立风险复现保留；下一优先独立M3-A2-D2安全任务。相关性改善不代表可真实启用，`real_environment_ready=False`、融合默认关闭、正式恢复关闭及原D/P/T安全待办保持。以下C/B及更早范围和失败结论为历史记录。

2026-11-14历史增量为[Memory V2.1 M3-A2-C本地观察与回退](memory-v2/M3-A2-C-observation-rollback.md)，基线`2123c7d`（v0.6.0a26 / 1638项通过），目标v0.6.0a27 / Schema8。默认`memory_fusion_enabled=False`、原数据库/版本/权限与4000字符预算保持，无迁移。唯一必要运行补丁为候选search的await增加`asyncio.timeout(min(memory_candidates.MAX_SECONDS, model_timeout_seconds))`，超时以`candidate_timeout`进入已有fallback_empty；迟到只读search结果不采用，assemble保持在取消窗口外，避免late worker修改context。线程/SQL/连接等待与重核不受同一硬期限承诺，0.75秒不是整条pipeline SLA。

多轮本地观察通过真实ChatService及固定Provider替身比较关闭/开启，回退只改原配置，不抹库或降级。正式观察发现通用词“记录”使无匹配旧茶查询召回无关noise，质量门槛未达；自动测试及权限/只读通过不等于质量通过，暂不建议在真实QQ或模型上开，继续仅隔离本地观察。独立诊断明确旧history缺完整read-dependency ledger：A raw source无epoch失效后，B旧reply引用A但无新memory时仍可能留在history；合法delete/revoke继续清owner history。M3-B前须解决通用词误召/空集，独立处理该读取依赖风险及真实授权接口验收，不在C中提前实现。实际证据见[进度](../PROGRESS.md)，原B及更早叙述保留历史语义。

2026-11-14历史增量为[Memory V2.1 M3-A2-B受控融合](memory-v2/M3-A2-B-controlled-fusion.md)，基线`6dcf270`（v0.6.0a25 / 1586项通过），目标v0.6.0a26 / Schema8，无迁移。`memory_fusion_enabled=False`默认沿用旧prepare；人工启用时，`memory_fusion.py`通过真实processing event/run，将关键词、窄本人自指、准确事件及完整ISO时间候选与旧槽位/普通共享当前事实有界融合。旧结果也经C3分类，facts/evidence/events分段，pending/conflict/gap等无正文，保留未知时间及coverage/truncated；字符上限默认4000，历史沿原独立预算。

原actor/scope/epoch/settings、确切head/硬依赖及有限历史检查继续生效，新增支持端点/关联边与事件投影签名，在模型前后、Provider路由await后和提交事务内重核，隐藏支持亦核验。技术失败清空长期资料、保留有效历史；stale/权限竞争中断。媒体及其后代无通用上传许可，原具体Provider及最终出站guard保留；旧dialogue完整读取依赖账本仍缺。合成gold20及原gold22质量、全回归与权限/资源门槛见[进度](../PROGRESS.md)，通过后仍须人工配置小范围启用，不自动开启。无语义重排/压缩、M3-B/C或M4；D/P/T及恢复安全任务保留。以下各轮“本轮”与下一步建议保留历史语义。

2026-11-14历史增量为[Memory V2.1 M3-A2-A旧prepare安全修补](memory-v2/M3-A2-A-prepare-safety.md)，基线 `e1bab45`（v0.6.0a24 / 1532项通过），交付 v0.6.0a25 / Schema8。`memory_recall.RecallView`组合原EvidenceView/head、_matches、live_event、accessible及媒体规则，为实际聊天旧prepare核验确切当前版、原来源事件和硬依赖；不将M3-A1多路候选接入回复。普通@shared当前事实保留origin_scope和原显式共享语义，不授历史或公开发布权限；媒体依赖事实排除出通用召回，原opt-in语音历史/Provider路由guard保留。

FTS与相关key标签补充均在SQL中先授权再ORDER/LIMIT，最多20词/20条，无匹配或空查询不回退近期事实；正常历史继续原轮数/字符预算，先验证历史再LIMIT。context_valid绑定actor/scope/epoch/settings、所选确切版本/硬依赖和有限历史，在读取后、service主模型前后、main Provider/媒体路由await后紧邻llm_generate前重核，commit在BEGIN IMMEDIATE中最终核验。变化时interrupted/privacy_revision_changed，固定撤回提示及无正文审计；模型后检查失败不再提取，事务拒绝陈旧提交。旧对话无完整读取依赖账本，直接来源失效可阻断该轮，不能据此保证任意历史引用依赖均已覆盖。实际测试与单独重跑基准见[进度](../PROGRESS.md)。

该轮无表/迁移/依赖/Provider/配置变化，C3、独立候选、QQ及Schema8保持。当时下一建议M3-A2-B质量与受控融合，先满足权限、确切版本/依赖及媒体具体目的地guard，再独立验收；当时尚未实现融合、语义重排、压缩或M4巩固遗忘。正式恢复关闭、T1-C/D/E暂停、D1—D5和P6—P8及安全/SSD待办保留。以下M3-A1及C3各轮的“本轮”“旧prepare未修复”和阶段建议是历史快照，保留原失败证据。

2026-11-14历史增量为[Memory V2.1 M3-A1多维候选基础与权限前置过滤](memory-v2/M3-A1-candidate-retrieval.md)，基线 `679ec40`（v0.6.0a23），交付 v0.6.0a24 / Schema8。新增 `memory_candidates.py` 与统一 `MemoryStore.candidates`，通过显式本地只读管理命令召回关键词、当前本人类型化关联、准确事件、已知发生时间及显式历史版候选；无新表、迁移、依赖或Provider。原 `prepare` 与聊天召回暂不接线，实际测试和基准以[进度](../PROGRESS.md)为准。

结构化路线先 `MATERIALIZED` 选择廉价维度 ID，不提前 LIMIT，再在最终 WHERE 做当前/逐版ACL及来源校验后排序限额；C3关联读取在view hook内同样先权限再取65行。每路32、总池96、输出1—20，以memory_id+revision_id去重轮转；不是语义重排，不增加confidence。人物只用实际owner的person-kind或当前head的active about_person证据，不猜昵称；事件最多两个准确ID，时间仅同精度reported/observed发生时间闭区间，历史默认关闭且仅元数据。无query及结构化维度时不回退recent。

候选保留C3-D的精确版、role/eligible/supports_current、conflict/pending/gap及coverage/truncated；内部最多128条证据索引不依赖公开20条截断，多个事件风险保守累积。episode_ids仅confirmed归属，possible_episode_ids/association_states单列可能或失效关系；显式事件路线不借possible召回已confirmed其他事件的来源。snippet仅允许有效当前reported/observed纯文本，移除不可打印控制符但保留换行/制表，最多240字符；root容器、媒体JSON、pending/invalid及历史无正文。正常背景仍可授权检索，进展资格不成为全部记忆的统一门槛。

查询使用query_only+BEGIN只读快照，不写audit、事实或状态；512个唯一候选/版本ACL、约2M步SQLite进度采样及750ms执行预算耗尽时清空候选和事件结论。750ms不含jieba冷启动、线程调度或原Storage._connect的最长10秒锁等待，不是端到端硬SLA。返回epoch并在第二连接与settings快照重核，陈旧则清空；未来消费仍须最终来源/出站guard，local_only不等于云可用，当前共享不授跨群冻结历史。默认1k合成噪声/22黄金查询/5次重复的本地基准单独记录R@5、实际返回分母P@5、p50/p95、权限与无写校验，不把旧prepare词法参考当语义超越。下一建议仅M3-A2候选质量、基线及受控融合/消费边界，须新指令；正式恢复关闭、T1-C/D/E暂停及D1—D5、P6—P8待办保留。

正式基准的残留memory/source事件直接设为model_failed合成反例中，旧prepare仍返回该记录；正常delete/revoke_source继续物理清理。本轮不把新候选前置过滤推广为旧自动聊天已修复；旧prepare来源效力过滤与recent fallback质量缺口须在M3-A2消费接线前解决。

以下C3及P阶段叙述保留各次交付时的范围；其中“本轮”“尚未实现多维检索”或“不自动实施M3”按该历史阶段理解，M3当前增量以上文及专项文档为准。

本轮为[Memory V2.1 C3-D只读事件进展与证据边界](memory-v2/M1-B2-C3-D-progress-evidence.md)，基线5855c89，交付v0.6.0a23 / Schema8。`memory_event_progress.py`在原受信episode事务内增加report.progress，原C3-B顶层current_state和失效fence保兼容。只从有效确切阶段及C3-C已confirmed来源的原始evidence生成有界元数据；成员确认不自动成真、不写阶段/结果。无新表、迁移、依赖或模型调用，实际测试以[进度](../PROGRESS.md)为准。

进展保留reported/observed、background、pending correction、原子结果conflict、缺口及未知时间；只对确切纠错目标采用新证据，不借旧body或今天head。分数/通过矛盾不按消息先后取真，同日不同阶段可时间歧义；发生/陈述/来源接收/写入时间分开，late仅用原source received。64阶段/64关联有限扫描，最多20条及8组冲突；物理删除candidate不从audit重建，删除阶段仅ID与空version占位。只写原固定查询审计，不重放社会/人格/目标/活动/QQ状态。

本轮完整回归与合成隐私场景已通过，C3基础达到进入M3只读多维候选、权限过滤及词法基准的最低条件。M3使用事件进展须保留确切来源、role/eligible/supports_current、conflict/pending/gap、未知时间及coverage/truncated/read_only；background仍可作为授权背景召回。source_event_count不是独立性或可信度分数，legacy current_state和成员关联不能单独作真值；检索质量/规模性能/跨场景尚未验收。高级语义、多事件因果、复杂区间与全部writer重算留后续，不无限扩C3、不自动实施M3。正式恢复关闭、T1-C/D/E暂停，Memory后续、D1—D5、P6—P8及SSD安全待办保留。

此前完成[Memory V2.1 C3-C事件关联候选与受信确认](memory-v2/M1-B2-C3-C-candidate-links.md)，v0.6.0a22 / Schema8。新memory_episode_links经原MemoryStore与受信命令发现有界FTS候选，独立context/inferred关联记录锁定事件与来源具体版本；候选不自动成为正式关系，确认只表示本人确认成员归属，不提升原记忆真假或推进C3-B当前状态。无新表/迁移/Provider，不改QQ边界；T1-C/D/E暂停，Memory后续、D1—D5、P6—P8及安全恢复待办保留，正式恢复激活关闭。

C3-C复用memory_links的“事件根→关联记录、独立来源→关联记录”删除汇点，避免删除事件时误删独立来源；candidate revision的derived_from锁双方版，正式root/source co_occurs以确认记录版为evidence。当前head、冻结ACL、原场景/人物、媒体权限及C2主要证据逐次核验；源换版不借新头，撤销只清关联与派生，不重放社会/成长/目标。候选最多12词/32事件扫描/5返回，每端最多64关联；查询只返回固定元数据，详见专项文档。

此前完成[Memory V2.1 C3-B连续事件基础与进展关联](memory-v2/M1-B2-C3-B-continuous-events.md)，v0.6.0a21 / Schema8。`memory_episodes.py`通过原MemoryStore和受信消息命令组织显式事件ID、独立阶段及精确证据版本；不新增表或迁移，不自动按关键词/昵称合并，不修改QQ边界。当前状态为可用阶段的有界投影，来源失效留下无正文缺口；普通进展与单阶段纠错分开，不重放人格/社会/目标。T1-C/D/E暂停，Memory V2.1其他任务、D1—D5、P6—P8及恢复安全待办保留，正式恢复激活关闭。

此前完成[Memory V2.1 C3-A受信证据查询与派生版本关联](memory-v2/M1-B2-C3-A-trusted-evidence-query.md)，v0.6.0a20 / Schema8。MemoryStore.evidence由原受信消息入口调用，复用C2 proofs及当前/冻结ACL，返回有界版本/来源元数据和失效派生，不导出历史正文或注册LLM工具。新摘要在原事务内绑定形成时的确切来源revision；旧摘要不回填，不重算人格/社会/目标状态。原T1解耦路径全部保留。

此前完成[Memory V2 M1-B2-C2-B](memory-v2/M1-B2-C2-B-evidence-reassessment.md)，Schema仍8。复用C1/C2-A，memory_support以严格结构化原句和具体版本区分主要/补充证据，原memory_evidence事务内重评撤销/纠正：有效独立依据保留同ID认知，否则降待核实。重评处理事件与实际本人证据事件分别追踪，不重放社会/成长/目标或外部行为；普通删除仍保守清全部关联历史及派生。本人陈述只形成reported，不是外部核验；来源ACL与历史权限继续有效。正式恢复关闭，[V2.1长期目标](memory-v2/Memory-V2.1-long-term-plan.md)和未完成安全事项不因此算完成。

```mermaid
flowchart LR
    M[受信消息 / actor / 原scope / run] --> E[显式事件ID与受控阶段校验]
    E --> R[不可变身份memory与revision]
    E --> S[独立阶段memory与具体revision]
    R -->|硬删除依赖 root到stage| S
    R -->|derived_from / evidence_revision| S
    R --> Q[当前与冻结ACL / 来源 / exact head核验]
    S --> Q
    Q --> V[有界阶段 / 未知时间 / 当前状态 / 失效缺口]
```

C3-B的identity writer为`memory.episode_identity`，阶段writer为`memory.episode_step`；真实进展追加独立记忆，明确更正保同阶段ID并追加corrected/revises历史。日期不填午夜，具体时间转UTC，无时间保未知；录入顺序不等于现实或因果顺序。查询最多20阶段/6000字符，每事件最多64阶段，不持久化第二份结果正文。当前共享不授予原私聊事件历史权限；根删除和阶段撤销沿原依赖传播，脱敏审计仅留标识与序号。自动归并、跨场景/多人事件、完整证据推理、多维检索及自然遗忘尚未实现。

本文保留既有架构演进：第十二节为P6.1工具基础，第十三节为P6.2-A视觉模式，第十四节为P6.2-B视觉适配与授权发送，第十五节为P6.3-A语音识别基础，第十六节为P6.3-B1固定音色TTS生成，第十七节为P6.3-B2受控QQ语音发送，第十八节为本轮P6.3-B3保守语音选择。更复杂的语音策略、声音克隆、绘画、音乐、视频、完整管理和SSD实现未进入本轮；未来范围见[路线图](roadmap.md)，验证见[进度](../PROGRESS.md)。

## 1. 一套角色状态，一套平台入口

AstrBot 负责插件生命周期、消息事件、会话上下文、模型 Provider、Persona、平台连接、工具注册和配置界面。念晴负责其独有的人物、记忆、情绪、关系、目标、成长规则以及行为审计。NapCat 是 QQ 能力适配对象，不是念晴的第二套人格系统。

接入替换的稳定边界以T0报告为准：保留唯一QQ队列、权限/预算/急停与未知结果终态；将当前aiocqhttp/OneBot桥接作为首个驱动，官方机器人接口是另一个账号/身份模型，不能直接继承个人QQ UIN和旧私聊权限。旧actor包含平台名，scope包含平台实例与会话命名，迁移必须受信核验，优先兼容绑定到旧键，禁止全库字符串替换。商业SSD的接入实现、QQ客户端和宿主许可证独立准入，不能因进程或Docker隔离推定获得商业授权。

初期只支持单 AstrBot 实例、单 QQ 账号、单角色与一套主要模型配置。DeepSeek 通过 AstrBot Provider 配置使用；插件不保存 API Key，也不另建通用模型客户端。

```mermaid
flowchart LR
    QQ[QQ / NapCat] --> AB[AstrBot 消息与生命周期]
    UI[AstrBot 插件配置界面] --> C[配置校验]
    AB --> E[念晴事件服务]
    C --> E
    E --> P[AstrBot Provider]
    E --> DB[(SQLite 状态与审计)]
    P --> E
    E --> AB
```

这张图覆盖 P1 的实际边界。长期记忆、情绪、关系和自主行动逐阶段接入事件服务；不为未来模块预先建立无行为的空类或重复框架。

## 2. P1 的最少模块

| 位置 | 职责 | 不承担的能力 |
| --- | --- | --- |
| `main.py` | AstrBot 插件入口；注册命令/消息处理、调用 Provider、启动与关闭服务 | QQ 底层登录、通用模型协议实现 |
| `nianqing/config.py` | 使用 Pydantic 校验已支持配置，区分业务配置与凭据 | 根据未知配置自动开放权限 |
| `nianqing/storage.py` | SQLite 连接、版本迁移、事务、事件去重及基础运行/消息审计 | 无来源的长期事实、自动人格成长 |
| `nianqing/service.py` | 编排配置、持久化与基础事件处理；对外暴露最小服务接口 | 未实现的自主社交、工具执行 |
| `_conf_schema.json` | 在 AstrBot 原生界面呈现插件配置 | 自建完整机器人后台 |
| `metadata.yaml` | 插件身份、版本和经验证的 AstrBot 兼容信息 | 未测试版本的兼容保证 |

P1 的角色名称、背景和风格配置是后续人格系统的输入，不等同于已实现三层人格、长期记忆或成长机制。普通聊天上下文优先复用 AstrBot，避免从第一阶段就维护重复摘要系统。

AstrBot 的固定目标版本、源码证据及实际 API 以 [AstrBot 调研](research/astrbot.md) 为准。升级时先在新版本上运行加载与消息集成测试，再扩大兼容声明。

## 3. 持久化与并发

P1 选用 Python 标准库 `sqlite3`。它是成熟的 SQLite 访问机制，足以承担少量配置、事件及审计表，无需立即增加 ORM 和外部数据库。若 P2 之后实体关系及迁移复杂度明显增加，再评估 SQLAlchemy；转换需保留已有数据与验收，不并行维护两个权威数据库。

持久化遵循以下规则：

- 所有实际时间戳存储为有时区语义的 UTC；展示及社交时间窗使用可配置时区，初始产品默认按 `Asia/Shanghai` 解释。
- 数据放在 AstrBot 插件数据目录，允许明确配置其他位置；相对路径的解析基准必须固定并写入部署说明。不硬编码盘符，不把关键数据放在系统临时目录。
- 数据库具有显式版本号，按顺序执行迁移；未知的更高版本必须拒绝写入，不能自行降级或清空。
- 使用参数化 SQL、事务和必要的唯一索引。事件的稳定身份包含平台/账号、场景及消息标识，避免不同场景的相同消息编号碰撞。
- 异步消息处理不得并发共享无保护的 SQLite 事务。阻塞数据库操作需控制在短事务内，并采用串行访问或有边界的线程执行策略；模型和网络调用不持有写事务。
- 关闭时完成已开始的短事务并释放连接；异常退出后依赖数据库事务恢复，不依赖纯内存变量判断是否执行过重要行为。

数据库表随阶段增加。P1 先满足事件处理和基础审计，不提前创建尚未实现的情绪、关系、活动、知识及工具权限表。P2—P7 的表设计仍需覆盖任务书要求的全部状态、索引删除、备份与恢复。

## 4. 身份与隐私分离

“同一个人”与“可以在哪个场景使用某条信息”是两件事。后续 QQ 人物身份以经过校验的 QQ ID 关联，不能以群昵称当主键；同一 QQ 用户在不同群中映射为同一人物。

每条来源事件、记忆和检索请求还需要明确的场景范围，例如某个私聊或某个群。关联身份不会自动赋予跨场景读取权限。模型收到的材料必须先经过场景过滤；群聊不得看到私聊或其他群的敏感记忆。公共知识、用户明确授权共享的信息与推测分别记录，授权变更需要可审计。

P1 基础审计不记录消息正文、完整 Prompt、模型隐藏推理或凭据。只保留事件标识、必要对象/场景、时间、状态和经过筛选的错误信息。人物标识本身也属于敏感数据，数据库和备份应受文件访问控制；对外导出在 P7 增加脱敏及保留策略。

## 5. 后续核心循环

```mermaid
flowchart TD
    A[接收事件] --> B[读取授权范围内的记忆和角色状态]
    B --> C[提出候选行为]
    C --> D[校验结构、事实依据、权限与预算]
    D -->|允许| E[持久化任务并执行]
    D -->|拒绝或暂缓| H[记录决策摘要与原因]
    E --> F[核实真实执行结果]
    F --> G[更新记忆、情绪、关系和目标]
    G --> H
```

模型输出属于待验证提案。Pydantic 校验解决结构问题，权限与事实检查解决是否可以执行的问题；通过结构校验不代表获得授权。重要但未执行的决定同样进入审计，但只记录可读依据摘要，不保存隐藏推理。

| 领域 | 权威来源与约束 | 引入阶段 |
| --- | --- | --- |
| 记忆 | SQLite 中带来源、可信度、范围及版本的事实/事件；检索适配器可替换 | P2 |
| 人格 | 稳定核心、缓慢变化、短期状态分层；变化关联真实事件 | P2，成长在 P4 |
| 情绪 | 唯一持久化状态来源；按事件影响与真实时间衰减 | P3 |
| 关系 | 身份、第一印象、熟悉、好感、亲密、信任、类型、趋势和历史 | P3 |
| 目标与活动 | 四级目标及状态流转；优先使用 AstrBot 已有调度，不叠加竞争心跳 | P4 |
| 决策、权限、执行 | 提议、许可、执行结果分开；保护名单和急停优先 | P4—P5 |
| 外部能力 | AstrBot/NapCat/候选插件适配层；能力探测失败不能报告成功 | P5—P6 |
| 管理与审计 | AstrBot 配置为入口，必要时增加受认证保护的局部页面 | P1 基础，P7 完整 |

候选插件先核实版本、维护状态、许可证和实际接口，再决定复用。依赖选择见 [组件调查](research/components.md)。念晴不同时引入多套记忆、情绪或调度系统；外部组件停止维护时，其专属数据结构不能成为核心人格无法替换的前提。

## 6. 外部副作用与恢复

P1 只提供明确触发的基础插件消息能力，不执行自主加好友、删好友、退群、QQ 空间发布或付费工具操作。

P5 实现自主删除好友和退群时，遵守用户已确定的“不逐次审批、不强制冷静期”规则，同时检查正确 ID、功能开关、保护名单、接口权限、事实依据、去重和执行结果。普通未回复不能直接当作删除依据。保护名单始终优先于模型判断。

QQ 等外部系统与本地 SQLite 无法组成同一事务。必须区分“尚未发送”“已尝试但结果未知”“已确认成功”“已确认失败”；网络超时后不能无条件重发并承诺恰好一次。优先查询可验证状态；无法确认的任务保持待核实，并阻止自动重复副作用。重启恢复需要处理这些中间状态。

停机期间只流逝现实时间，不执行活动，不编造经历。恢复计算时间差、更新可按时间衰减的状态、取消或重新安排过期任务；不集中补发错过的社交消息。恢复操作自身需要幂等记录。P1 的启动/关闭记录为这一规则打基础，P4 在原库增加目标与活动恢复；P5 的外部未知结果仍需单独核实，不由内部活动成功替代。

## 7. 运维边界

插件凭据复用 AstrBot 的 Provider/平台配置，不写入插件代码、日志或样例。未配置 Provider 时明确提示配置问题；超时或格式异常不得伪造模型回复或真实活动记录。

当前无需额外公开管理端口。后续局部管理页面必须复用宿主认证或提供可靠认证，不能公开免密管理服务。开发测试中的本地请求不等同于生产部署，也不建立真实 QQ 账号、DeepSeek 费用或第三方接口可用性的保证。

## 8. P2 实现：单库记忆、人格与有限对话

P2 沿用上述入口，新增 `nianqing/memory.py`、`nianqing/persona.py`，在同一个 SQLite 文件内原位迁移到 schema 2，不清空 P1 事件和审计。没有启用 LivingMemory 或另一个记忆写入实例。针对其维护、许可、原生能力与删除合约的调查见 [P2 选型复核](research/p2-memory.md)。

| 数据 | 权威存储和约束 |
| --- | --- |
| 人物 | `persons` 以平台、机器人账号与用户 ID 组成的稳定 actor 为键，跨群相同；昵称不参与身份判断 |
| 记忆 | `memories` 保存类型、属性键、原文、来源事件、可信度、认识性质、UTC 时间及来源场景；普通检索需 owner 匹配且 scope 为当前场景或显式 `@shared` |
| 检索 | SQLite FTS5/BM25 与成熟 jieba 分词；触发器与记忆写入在同一事务维护索引；不使用跨请求检索缓存，不提供任意语义检索保证 |
| 摘要 | `memory_links` 明确保存来源到派生摘要的依赖。摘要是原文合并，不额外生成未经证实事实。可递归清理多层派生内容 |
| 上下文 | `dialogue` 按 actor+scope 保留有限用户/助手消息对，默认 6 轮且总计 8000 字；通过 AstrBot 正式 Message 类型传递，避免读宿主默认群共享历史 |
| 人格 | `persona` 保存 core/evolving/short_term，`persona_history` 保存来源依据；用户配置才可改变 core，慢变需 3 个不同已完成事件，短期需 1 个；服务接口不等同于 P4 自主成长 |
| 并发隐私 | `memory_epochs` 记录人物记忆修订。生成中的旧快照若遇到删除、纠正或授权变化，拒绝提交并撤回该次生成结果 |

自动抽取只在正常回复完成后发生，最多额外一次同 Provider 调用；异常、超时或结构异常保留正常回复并回退保守规则。最终保存的是用户当轮逐字证据，不把模型改写当事实。疑问、转述、猜测或虚构表述宁可不自动存入，助手输出也不自动成为事实。用户陈述仅标为 `reported`，不是独立验证知识；UTC `occurred_at` 指真实收到该陈述的事件时间，不猜测历史往事日期。

八类记忆有明确类型：上下文使用 `dialogue`；近期事件、事实、人物、关系、目标、知识可来自经过校验的用户陈述；自身经历通过受信内部 `observe_interaction()` 入口绑定真正完成的文本生成审计，内容明确标注投递尚未确认。该入口不接受模型叙事、不暴露为聊天工具，也不虚构网络或停机活动。完整自主活动来源在 P4 接入。

删除和纠正会在同一事务维护主表、全文索引、所有派生摘要及引用证据的人格字段，并保守清空该人物各场景已有上下文。自动同槽纠正时，不保留可能引用旧值的当轮助手结果。模型和规则对同一引用的重复提案先合并，同作用域相同原文再次去重。不存在需要额外手动失效的跨请求检索缓存。

核心人格可公开显示，但由私聊证据形成的兴趣或短期愿望不能因此变成全局可见信息：`render(owner,scope)` 检查该字段最新依据的可见性，无上下文的默认 render 只显示核心。完整 `get()` 仅用于可信内部管理，普通命令不能无过滤导出它。

共享由记忆所有者显式命令授权，含义仅为“同一人物在其他场景可用”，不授予其他群成员读取权。共享和撤销共享保留来源 scope，不接受模型提出的 owner、scope 或权限字段。当前场景同属性的新记录在召回时优先于已共享的旧属性；私人新值不自动覆盖群聊可见的共享版本。

P2 的记忆与有限对话**会保存敏感正文**，与 P1 仅事件审计不同；基础审计仍不保存正文、密钥或隐藏推理。在线备份包含现有记忆、人格、上下文及索引。删除只作用于活动库的逻辑可用数据，不承诺磁盘安全擦除或自动修改离线旧备份；恢复旧备份后必须重新执行后续删除与授权变更并重新验收。

## 9. P3 实现：单一事件账本的持续情绪与多维关系

P3 在同一 SQLite 文件中迁移到 schema 3，新增 `social_events` 和 `relationship_consents`，不重建 P2 库、不引入另一套聊天客户端或独立调度。实现分为 `appraisal.py` 的解释校验、`social.py` 的事件派生，以及现有服务内的事务编排。

```mermaid
flowchart LR
    E[真实消息事件] --> V[来源与结构校验]
    V --> P[当前授权事件预览]
    P --> L[AstrBot Provider 回复]
    L --> T[现有记忆事务]
    T --> M[(规范来源记忆)]
    T --> S[(唯一社会事件账本)]
    S --> G[可信全局情绪和联系人档案]
    S --> A[按 actor 与 scope 过滤的回复投影]
    M --> A
    A --> L
```

当前真实事件可以先以未提交预览影响本轮回复；成功生成及记忆事务提交后才成为持久社会事件。来源、记忆与解释一致提交，同一个事件标识不能重复累计。模型、分析或数据库失败不能产生半写的关系增量。社会事件只保存类型、强度、重要性、可信度、UTC 时间和来源标识；敏感原文以 P2 规范来源记忆为准，避免多份矛盾事实。

### 9.1 连续情绪与时间

情绪是当前有效事件贡献按真实时间衰减后的确定性结果，不在每轮或启动时抽签，也不维护候选插件自己的第二份状态。每个事件区分情绪类型、强度、重要程度和发生时间；轻微事件的贡献更快回落，严重事件可持续多日，新的普通闲聊不会直接覆盖旧事件。多种贡献可同时存在，由聚合结果给出主要情绪和自然语气提示。

衰减小范围复用 proactive_companion 的 MIT 纯函数，源码和完整许可保存在 `nianqing/vendor/`。没有引入其词命中裁决、无互动扣好感、状态库或主动循环；取舍与测试证据见 [P3 组件复核](research/p3-affect.md)。候选词典会误判引用、否定和疑问，因此不能直接决定关键状态。

停机期间只增加真实时间差，读取恢复状态时按同一规则衰减。不会写出停机访问网页、学习、社交或完成活动的新事件。P3 当时只定义自主活动结果的受信输入契约；P4 的内部活动继续要求真实完成依据，不通过重放聊天重复增加社会事件贡献。

### 9.2 人物统一档案与关系变化

可信内部关系读取以 P2 稳定 actor 为键，同 QQ 跨群只是一位联系人；不同 actor 的关系独立。档案包含第一印象、熟悉、好感、亲密、信任、恢复上限与难度、关系类型、重要事件、历史和趋势。首次真实互动形成第一印象；后续变化来自可重放、可撤回的事件解释，不接受模型直接指定数值。

友好、理解、帮助、普通偏好差异、重要分歧、不尊重、信任破坏、道歉和实际修复有不同规则。普通偏好分歧不轻易损伤关系；重要分歧允许解释立场、考虑既有关系，并接受事实与合理理由。重大信任事件可留下长期影响，后续行动逐渐修复，一句道歉或单纯时间流逝不会必然重置。来源被事实纠正或撤回后重新推导，错误判断不永久固化。普通未回复不自动成为恶意，也不触发纠缠、施压、惩罚或报复。

聊天中的自述只能证明对方作出了该陈述，不能独立证明外部泄露、帮助或修复行动确实完成。其来源和可信度需保留这一边界；真正的受信外部执行结果要由后续已授权执行链提供，不能由模型或文本中的一句“已完成”伪造。

### 9.3 隐私投影与回复联动

唯一账本可产生两个用途的读取：无场景的全局读取仅供可信内部管理；实际回复始终使用 actor+scope 的授权投影。这些是同一证据的确定性视图，不是多个可独立写入的情绪状态。

私聊发生的敏感事件不能借全局情绪、第一印象、信任数值、关系类型或历史提示进入未授权群。投影只使用当前场景可见或明确共享的来源，再与 P2 人格、相关记忆和有限上下文共同进入官方 Provider 输入。用户看到自然的沟通态度、语气和社交意愿，不机械展示内部数值或泄漏隐藏经历。

删除来源记忆会清理依赖社会事件；纠正会撤回旧解释并保留修订事件依据；撤销共享会收回其他场景投影的访问。相关人格、派生摘要与旧对话上下文继续沿用 P2 的清理规则，避免已撤回的事件从旧回复旁路回流。

### 9.4 特殊关系与权限

普通熟人、朋友、亲近朋友由有依据的互动推导；`special` 另由受控同意记录决定。服务入口默认拒绝未授权调用，核验两个不同已完成事件中用户和角色的明确原文同意；任意两次聊天、模型 JSON 或管理者单方意愿都不等于双方同意。排他性在同一事务内检查，明确结束证据可使状态结束。原同意依据被撤回时不能继续依赖失效证据维持特殊状态。

授权审计只保存必要事件标识和证据摘要/哈希，不重复写出敏感原文。特殊关系目前是数据模型和服务边界，不表示已完成自动建立流程、完整管理页面、真实身份伪装或 P5 好友行为。

双方同意必须按实际接收顺序发生，结束后重新建立需要新的两条明确同意；旧结束也不能作用于后来建立的关系。角色消息若只是被要求复读、引用或扮演，不充当角色明确同意。建立与结束会更新人物隐私版本并清理旧上下文，使生成中的旧关系语气不能在权限变更后继续提交；当前有效握手的重复提交仅幂等确认。

## 10. P4 实现：时间、目标与内部自主活动

P4 在同一个 SQLite 文件原位迁移到 schema 4，复用现有 `Storage` 事务、事件去重、记忆来源、人格与社会投影。新增状态不是第二套记忆系统：长期事实仍由 P2 记忆表权威保存，情绪与关系仍由 P3 事件账本推导。P4 表保存运行时间、目标、任务、预算和执行历史，必要的经历记忆由核实后的执行结果产生。

| 模块 | 职责与边界 |
| --- | --- |
| `nianqing/timeline.py` | 真实 UTC、ZoneInfo 展示、本次运行观察与幂等恢复；不模拟离线生活 |
| `nianqing/goals.py` | Pydantic 四级目标、来源和场景校验、状态流转、进度及历史；不接受模型自报完成 |
| `nianqing/activity.py` | 授权上下文、候选规则/可选 Provider 规划、权限预算、持久任务、受信内部执行、审计与兴趣联动 |
| `main.py` | 在 AstrBot 已有 CronJobManager scheduler 注册唯一插件唤醒回调，连接生命周期、命令与官方 Provider |
| `nianqing/storage.py` | schema 4 迁移及既有来源纠正/删除闭环；保持 P0—P3 数据契约 |

### 10.1 真实时间与恢复

所有重要时间保存为有时区的 UTC，显示和每日预算使用 `ZoneInfo` 配置时区。无时区输入拒绝处理；角色背景只进入人格，不进入真实运行时间线。记录真实 last-seen、正常关闭和恢复时刻，停机差按非负真实经过时间计算。

每次运行只提交一次恢复记录。上次留下的 running 活动转 interrupted，结果记为未知，不自动执行；已到期 pending 活动转 expired；过期未完成目标转 paused，保留进度并等待后续有效重规划。取消、完成和持久急停不因启动而清空。恢复只维护状态，不生成停机期间活动和经历，重复恢复返回同一结果。

现有 P3 情绪继续在读取时依据真实 UTC 衰减。调度下一次唤醒从当前时间加间隔开始，不回放停机时间段，也不集中补发过期消息。未来 QQ 外部操作的“结果未知”必须在 P5 核实，P4 不执行这类操作。

### 10.2 四级目标与可信进度

目标级别依次为 `long_term → stage → short_term → immediate`，父子只允许相邻层级并保持同 owner、同 scope，防止越级、循环和跨场景关联。目标保存产生原因、优先级、兴趣、执行条件、进度、完成标准、来源事件、记忆证据及可选截止时间。

状态为 `pending`、`in_progress`、`paused`、`completed`、`failed`、`cancelled`。变更通过服务校验和事务记录历史；来源须是真实已完成事件，记忆证据必须对当前人物与场景可见。模型可以提出有界候选，不能任意写表、指定关键状态或证明自己的工作已完成。完成和进度推进需要受信执行器核验实际结果；研究计划完成不表示已经取得研究知识。

### 10.3 唯一原生调度

复用 AstrBot 4.29.4 的 `context.cron_manager.scheduler`，底层 APScheduler 已由宿主安装和管理。插件注册固定 ID 的 interval job，设置 `replace_existing`、`coalesce=True`、`max_instances=1` 和有限 misfire 宽限；首轮始终在未来。插件不新建 scheduler、后台轮询循环或调度线程，不启动/关闭宿主 scheduler；退出仅移除自己的 job。SQLite 操作仍复用既有 `asyncio.to_thread`，避免阻塞事件循环。

调度器只负责唤醒，业务任务以 SQLite 为权威。缺少原生 CronJobManager 时明确报告定时唤醒未启用，保留其他可用服务，不宣称“无人聊天活动已经运行”。选择已有 scheduler 的源码、许可与真实框架验证依据见 [P4 原生调度调查](research/p4-scheduling.md)。

### 10.4 决策、执行与预算

```mermaid
flowchart TD
    T[原生定时 / 真实事件 / 目标触发] --> S[同人物同场景授权状态]
    S --> P[规则候选 / 可选官方 Provider 结构规划]
    P --> C[结构 来源 权限 频率 预算 急停校验]
    C -->|允许| Q[(持久化去重活动)]
    C -->|拒绝或休息| A[简短决策审计]
    Q --> X[白名单内部执行器]
    X --> V[核实结果与最新权限]
    V --> U[真实经历 / 目标 / 兴趣更新]
    U --> A
```

读取材料包括当前授权人格、相关记忆、情绪、联系人关系、有限上下文、目标及真实时间。按真实经历和条件选择活动，允许暂时不行动。默认使用有界规则；可选模型规划继续调用 AstrBot 官方 Provider，不创建独立 LLM 客户端或把模型输出直接交给任意 Agent 工具。

内部白名单覆盖回顾、记忆整理、反思、目标推进、兴趣发展、研究规划、社交规划、目标暂停/取消/重规划与休息。模型请求搜索、主动发消息、删好友、退群或不存在工具时拒绝执行并审计；未来计划不记成已完成外部行为。只有真实取得且带来源的资料才能形成知识，P4 不接入 P6 网页探索。

频率、每日活动额度、模型尝试预算、任务去重、取消、到期和急停都由持久状态约束。模型调用前预留预算，异常或无效规划不无限重试。等待 Provider 后及执行前重新检查急停、任务和来源权限，防止旧快照在取消后继续执行。重要未行动决定保存固定类别和简短原因，不保存隐藏推理或完整 Prompt。

通过频率检查的决策唤醒先占用当日活动额度，即使最终选择休息或规划失败也不退回，防止失败循环。人格、目标和摘要等工作线程在写事务开始后再次检查原运行 ID、当前活动状态及急停；新运行接管后，旧规划不能继续落库或关闭新运行。取消、急停和超时阻止后续未提交步骤，已提交的短步骤保留真实结果，不承诺回滚。

### 10.5 成长、隐私与后续边界

真实交流中的兴趣可写入持久短期层并生成有依据的目标。缓慢演变层继续要求至少三个不同真实事件，稳定核心仍仅由受信配置改变。内部回顾与计划不再次将原始聊天作为新的情绪/关系事件，防止同一依据重复增加好感或情绪。

目标、活动、兴趣和规划材料继承 owner+scope 边界；跨群统一身份不授予读取私聊秘密的权利。活动候选及其简短理由可能包含敏感资料，按读取的记忆保存删除依赖，不能当作无敏感信息的基础审计导出。来源纠正、删除和撤销共享需使派生目标/活动、决策材料、人格证据及旧上下文失效，不能把已删除原文藏入任务或摘要再次召回。并发规划须检查记忆修订，离线备份仍需执行恢复后的再次删除与隐私验收。

P5 在上述持久任务、权限预算、取消/急停与审计基础上接入 QQ 行为；平台结果与内部活动结果分开核实。P6 外部学习与 P7 完整管理/恢复仍保留；本轮不开发便携启动器。

## 11. P5 实现：统一 QQ 能力与受控社交

P5 原位迁移到 schema 5，继续使用唯一 SQLite、P2 记忆与人格、P3 社会账本及 P4 目标/活动/恢复。QQ 联系路由、未回应次数和拒绝标记只是平台执行约束，不能作为另一份可独立改写的关系、人格或长期记忆。固定 AstrBot 版本与最新官方关键 QQ 接口对比、NapCat 原生扩展和社区取舍证据见 [P5 QQ 调查](research/p5-qq.md)。

| 模块 | 责任与边界 |
| --- | --- |
| `nianqing/qq.py` | 统一 QQ 入站观察、状态读取、候选、权限检查、入队执行、结果记忆及 P4 唤醒联动；可选择沉默 |
| `nianqing/qq_policy.py` | Pydantic 配置、准确 ID、独立开关、对象/群偏好、时窗、频率、保护名单与可信依据的纯策略；不接受模型授权 |
| `nianqing/qq_adapter.py` | 使用宿主已有 bot 的标准 OneBot/NapCat action，能力声明、参数校验、固定错误分类及业务结果查询；不新建协议连接 |
| `nianqing/qq_ledger.py` | 入站/操作去重、路由与节制、申请待办、原子认领、尝试计数、过期/未知恢复、取消与来源撤回 |

### 11.1 官方事件、稳定身份与真实观察

`main.py` 使用真实 `AiocqhttpMessageEvent.bot`，并按平台实例 ID 与机器人 QQ 精确注册适配器；不能猜“第一个 QQ 账号”。正常私聊、群消息、@、notice 和 request 均进入 AstrBot 已有事件管线，不另建 notice 网络监听器或客户端。QQ 总权限默认关闭时，过滤器不匹配普通群消息，避免意外唤醒宿主默认 Agent；显式 `/念晴` 保留原行为。

稳定 actor 仍由平台类型、机器人账号和用户 QQ 构成，scope 仍包含平台实例、账号和 UMO。群号不会分裂同一人物，也不会授予跨群读秘密。好友申请按原始 flag 去重；拍一拍按原始时间、发起人、目标和群等通知指纹去重，不使用 AstrBot 为 notice/request 生成的随机 message_id。

开启总权限及相应私群能力后，普通私聊或群 @ 可以复用旧 `ChatService.respond`，人格、记忆、情绪、关系、目标和有限历史继续实际进入官方 Provider。普通群消息可真实观察并选择沉默：规范来源记忆和社会事件记录当前互动，形成第一印象或兴趣，不伪造模型回复。显式回复路径和观察路径互斥，事件只更新一次；群氛围和真实来源参与后续选择。

### 11.2 同一调度与分层预算

仍只有 P4 固定 interval job；每次 tick 由 `QQSocialService.tick` 选择 QQ 候选或回到 `ActivityEngine.wake`，不注册第二个 scheduler、不维护另一条无限轮询。读取的是原有 owner+scope 授权状态：人格、记忆、情绪、联系人关系、目标、兴趣、有限历史及时间。

P4 的频率、每日决策额度、Provider 尝试预算和持久急停共同约束 P5；QQ 再增加每人私聊、每群参与、每对象拍一拍及账号级变更限额。默认09—22、私聊每日一次、群每日三次、连续两次未回应停止，未知/尝试结果也占用预算。同一人物跨群路由共用私聊次数与未回应状态，同群切换成员不能绕过群额度。

只有私聊、群中明确 @ 念晴或显式命令等真实互动才重置未回应次数，普通群旁听不重置。针对同一人物的明确拒绝及联系人级免打扰也约束跨群定向 @；群级屏蔽只作用该群，不扩散到该成员的其它会话。恢复联系必须是本人明确陈述，引用、假设或疑问不能解除拒绝。

真实入站互动可以重置未回应计数，明确拒绝则保留至明确恢复联系或合适的管理配置变更，普通新消息不自动清除拒绝。未回复不减少好感或信任，不触发纠缠、愧疚施压或报复。候选内容可由同一官方 Provider 生成并受预算控制，也可使用保守模板；空文本可作为不发送，模型失败不制造成功。

拍一拍提供 auto/poke/text/both/none 选择，结合当前情绪与关系；忽略自身回声、拍别人通知、重复指纹，使用至少30分钟冷却和日额度防双方自动互拍。

### 11.3 唯一操作账本与执行结果

schema 5 新增四张表：

| 表 | 可信数据 |
| --- | --- |
| `qq_contacts` | 已见路由、actor/scope、最后互动、未回应、拒绝/DND/屏蔽及平台好友状态，不存关系数值 |
| `qq_inbound` | 真实消息/notice/request 的稳定去重标识及接收元数据，不复制完整聊天正文 |
| `qq_operations` | 动作、目标、受保护 payload/证据、去重键、计划/过期/认领/完成时间、状态和固定结果 |
| `qq_requests` | 实际收到的好友申请身份、受保护 flag、待处理/暂缓/接受/拒绝状态 |

候选按结构、ID、来源和权限校验后持久化；执行前在事务内重新检查原运行、急停、当前权限和预算，再原子认领，网络调用不持有数据库写锁。来源修订或新运行接管使旧候选失效。结果需按动作分别解释：有消息 ID/作品 tid/评论 ID 才证明相应请求产生回执，签名/点赞可能只获得 API 接受；删除及退群须准确列表查询确认，OneBot 外层成功但 `valid=false` 等业务结果不得算成功。

每次副作用调用在适配层最末端再复核同一事务守卫，覆盖成员查询等内部等待后撤权的窗口；回调以 `ContextVar` 隔离，不让并发操作共用权限。好友申请 flag 的处理状态在认领事务内占用，不能用不同操作 ID 重复处理。同一危险事件对应的已结束或未知结果在预留活动额度前跳过，避免重复消耗预算或阻塞其它联系人。

QQ 网络副作用与 SQLite 无法原子提交。超时、响应丢失或重启遗留 running 标为 unknown，不自动重发；过期 pending 取消执行，不集中补跑。取消与急停阻止后续未开始操作，但不能宣称回滚已发出的网络请求。结果记忆是受信执行链生成的规范经历，不代表收件人已读，也不再次增加联系人的关系数值。

### 11.4 好友、退群和平台能力边界

收到申请绑定真实 flag，可根据关系和人格选择接受、拒绝或暂缓；接受/拒绝各有独立权限。主动发送好友申请未找到已核实 API，明确 unsupported 并保留需求，不能把处理收到申请当作主动申请。

自主删除好友和退群预先启用后无需逐次批准或强制冷静期。每次仍独立核对准确 ID、保护名单、当前开关、严重真实社会事件依据和实际对象/结果。普通未回复不构成删除依据。退群只用 `is_dismiss=false`，确认后取消同群后续 QQ 和内部待执行任务。

陌生群成员私聊须独立权限与精确成员校验。由于 NapCat 临时会话路径存在错误群回退风险，发送不传该 `group_id` 参数，可能因此被平台拒绝；不能换群发送或无条件尝试多个渠道伪装成功。拍一拍、删除好友、签名及空间为版本相关扩展，只有管理员声明当前部署支持的 API 名才可尝试，仍需真实验收。

### 11.5 空间、签名与公开隐私

空间只接原生扩展，不以 Cookie、浏览器、私有协议或其他插件 daemon 兜底。只有实际读取 feeds 才可形成浏览依据；当前理解为保守积极文字判断，可按独立权限对一条适当动态点赞或固定祝福评论。适配层支持准确成对评论 ID/作者 ID 的回复，但不自动抓取完整评论链，图片/视频空间发布不在本轮实现范围。

签名及动态发布只使用自身通用情绪模板，不将人物私聊、群聊记忆或 `@shared` 作为公开素材。允许空间操作不等于允许公开人物秘密；共享仅为同一人物跨场景读取。默认发布好友可见，明确可见性参数后才调用，作品回执也不证明可见给所有人或被阅读。

QQ payload、内容决策和受信回执继承来源依赖。删除、纠正或撤销共享会取消依赖的未执行操作，撤回/脱敏其敏感材料和派生记忆；基础操作状态可以保留用于防重，但不能从旧 payload 重新召回已删秘密。无法自动撤销平台已发送内容，也不改写离线备份，恢复旧备份后仍须重做后续删除与隐私验收。

### 11.6 验证和后续阶段

真实框架集成沿官方消息转换、插件过滤和 Wake/Process/Respond 管线验证；原生 scheduler 实际触发 P5，经官方 Provider 再进入捕获 bot 的 `call_action`。仅平台/模型网络边界为测试替身，不把直接调用业务方法冒充完整平台集成。

本轮没有授权真实 QQ 账号操作，真实 QQ/NapCat、真实 DeepSeek 与多日稳定性验收独立列为未运行；代码和模拟通过不能称完整上线。下一步 P6 可复用能力声明、权限、预算、来源及结果核实，接入授权探索和多模态；P7 完整管理/恢复和 P8 便携化需求继续保留。

## 十二、P6.1 统一工具基础

`ChatService.tools` 使用 `nianqing/tools.py` 的 `ToolBinding`、`ToolPolicy`、`ToolResult`。受信代码显式注册工具和严格输入模型；模型不能注册工具或修改授权。默认总开关关闭、名字和会话scope白名单为空、副作用禁止；不自动安装或激活任何工具，不在本阶段暴露给模型工具循环或 P4 调度。

原生桥接保留官方工具权限代理、真实事件身份和 `FunctionToolExecutor`。绑定仅对应一个真实事件，不复用旧管理员事件；宿主禁用或拒绝时不能由插件放行。后台、handoff、MCP及非文字结果暂不接入，普通工具也可能自行发送消息，副作用分类必须由受信适配器声明。

schema6只增加 `tool_calls`，复用现有SQLite/运行/急停/时区机制，无新调度器、记忆库或客户端。事务预留每日及单事件额度，尝试失败也计数；调用ID持久去重，超时/取消/恢复保留unknown，不自动重试。执行前后检查权限和记忆修订，撤回旧输出；已发出的动作不能承诺回滚。审计只保存固定状态及标识，不保存参数、结果正文或原始异常。`returned`不等于外部操作已核验，结果不自动成为记忆。下一入口及选型见[P6.1调查](research/p6-1-tools.md)。

## 十三、P6.2-A 可替换视觉接口与运行模式

视觉能力通过受信 `VisualBackend` 接口调用，默认适配器复用 AstrBot 官方 Provider 和 `llm_generate(image_urls=...)`；模型、服务地址与密钥由宿主 Provider 管理，念晴仅引用 Provider ID。Local、Cloud、Auto 选择只作用于本阶段的视觉调用和图像相关回复路径，不在本轮全局改写 P0—P5 的普通文字聊天或其它 Provider 选择。

Local 使用已配置且经过本地服务地址检查的视觉 Provider，本地不可用时保留失败或无法判断；Cloud 只有显式 `vision.cloud_authorized` 才能发送图像和相关上下文；Auto 优先本地，云回退须同时满足 `vision.cloud_authorized`、`vision.allow_cloud_fallback` 和统一工具层的副作用权限，仍受工具名、scope、预算、取消及急停限制。模式名或模型输出都不授予云端访问权限。

图像来源与视觉解释沿用当前人物、会话和记忆修订边界；模型的表情或情绪标签仅是未证实推测，不直接改写人物事实、真实情绪或关系状态。具体实现、验收与范围以 [P6.2-A 正式要求](requirements-supplement-p6-2a.md)及本轮测试记录为准。

移动 SSD 的无秘密母版、首次使用向导、独立用户数据、可迁移加密与硬件分级模型选择保留为 P7/P8 的长期需求。SSD 承担存储与携带，推理使用所连接电脑的 CPU、内存和 GPU；本轮不创建加密库、配置向导、启动器或模型下载流程。

## 十四、P6.2-B 视觉与发送边界

`AstrBotVisualBackend.image_capability`读取官方Provider的`modalities`，声明无image则不发送图像；未声明保持unknown而非假定成功，尝试受P6.1预算约束。失败、超时及无效JSON固定分类；本地/云端路由与父epoch校验继续有效。

`EmoteSendService`复用当前授权人格/情绪/关系选择，不建立另一份状态。资源在发送前由`EmoteCatalog.resolve`按ID重新验证当前双授权与文件SHA，并交给安全图片读取器；内容变成去元数据的PNG bytes。当前事件回调只使用官方`Image.fromBase64`和`event.send`，绑定准确QQ路由，模型没有任意目标或文件路径入口。

每个事件的`emote.send`调用由原有`tool_calls`去重与预算预留；外部尝试仍以QQ操作账本为权威，kind为`emote_message`，不另建发送数据库/调度器。默认关闭，受QQ私群权限、DND、工具副作用与scope、急停、运行/记忆修订及场景间隔约束。相同事件/未知结果不重试。

SDK发送返回不携带QQ投递回执：仅记录SDK返回、投递未确认；不得把测试捕获器或未抛异常称实际QQ投递成功。异常/超时记unknown，已发出的请求不能宣称回滚。当前只完成当轮显式或单独启用的对话附加表情，P4主动活动不新增主动发图入口。

## 15. P6.3-A：受控语音输入与现有对话

`main.py`以官方CustomFilter在WakingCheck捕获念晴负责的QQ直接Record，防止PreProcess先走宿主全局STT；引用语音占位且不识别。原始Record仅保留在当前事件extra，不修改其他插件事件、宿主源码或全局配置。关闭语音时也不会绕过权限借用宿主识音。真实管线测试覆盖Waking→PreProcess（宿主STT开启）→Process→Respond。

`audio.py`检查实际容器、编码、大小和时长，限定内联/授权目录/QQ CDN来源；WAV及宿主已有SILK/AMR codec转为单声道16k PCM16 WAV。SILK/AMR使用固定子进程及超时终止，不接收模型生成的命令参数；无新codec依赖、下载或运行模型。`speech.py`通过可替换`SpeechBackend`复用官方STTProvider，仅传0700临时目录内0600 WAV文件，完成/失败/取消后清理。Local限已配置受控地址或已加载宿主本地Whisper，不初始化模型；后续sherpa-onnx可在同一边界替换。

`SpeechService`通过P6.1 `speech.transcribe`绑定真实actor/scope/event和读取音频前的修订号；每个后端尝试独立计费到工具次数，超时/取消/重复不重放，Cloud需显式授权及副作用权限，Auto另需回退许可。语音回复模型也要通过同一云授权，避免本地STT将文字交给默认云模型。只使用念晴自身受控回复，不启动模型工具循环。

转写与文字一起检索并使用原人格、记忆、P3情绪关系、P4目标和有限对话；转写本身不触发管理、事实抽取、关系惩罚或兴趣证据。识别结果在成功回复同一事务中保存`context/inferred`，置信度0.6仅为保守上限，非识别准确率。保留事件时间、来源哈希、Provider和原场景；音频、源URL和原始路径不入库。语音敏感文字仍会进入授权对话及该场景的数据库，需保护数据及备份。

`DialogueContext.speech_sources`追踪历史语音来源；仅受控聊天显式选择`memory.prepare(include_speech=True)`，每次生成前后复查运行、场景、修订及云授权。后续依赖回复用原`memory_links`关联，删除源记忆可清理派生标记及历史；默认通用上下文不含语音轮次或派生回复，防止P4规划/P5社交绕路上传。推测不升级为普通事实召回或自动摘要。

新增配置`speech`默认关闭；schema仍6，没有第二套记忆、关系、LLM客户端或scheduler。格式、权限、不可用、超时和模型异常均封闭失败，不将模拟STT等同真实识别成功。详细边界及后续入口见[正式需求](requirements-supplement-p6-3a.md)和[技术依据](research/p6-3a-stt.md)。

## 16. P6.3-B1：固定授权音色与生成交接

`tts.py`提供可替换的TTSBackend、原生AstrBotTTSBackend及TTSService，调用官方TTSProvider.get_audio(text)，不创建模型客户端或调度器。当前原生适配限定已核对的openai_tts_api合同，可连接受控本地兼容服务或授权云服务；其他Provider需验证音色/实际传输后再扩展。未来sherpa-onnx、Kokoro、VITS留在同一边界，不下载模型。

官方get_audio没有统一voice参数，因此固定授权voice_id必须与Provider配置及已初始化实例voice同时匹配；不为单次调用修改共享Provider。Local还比较配置api_base和实际client.base_url，并沿用显式主机白名单/无代理限制；Cloud独立授权，Auto需回退开关，每次尝试单独占工具预算。未知/取消/超时不回放或回退，明确失败才可在剩余额度内回退。

ChatService在成功提交文字后通过可选synthesize_reply(text,committed_revision)钩子合成，修订号在同一提交事务内取得，避免在删除后给旧回复重新签授权。失败不撤销文字。tts.enabled、chat_enabled及voice_authorized均默认关闭；tts权限不能扩大当次STT/语音历史或视觉来源的云出站范围。生成不再更新情绪、关系或重复存经历。

结果复用安全音频读取、真实格式与时长/字节校验。TTSResult保存内存音频及actor/scope/event/run/revision，prepare_handoff再次核验权限与来源；main仅放入当前事件extra的nianqing_tts_result，不创建Record或实际发送。保留原GENERAL_RESULT，防止宿主全局TTS装饰器触发另一条生成/发送路径。B2未来须独立接官方QQ发送能力与权限。

生成状态及Provider/voice/来源事件/摘要/时长写原tool_calls与audit，不存正文、音频、路径、URL或密钥，不新增表或改变schema6。音频内存对象不在重启后恢复；宿主输出文件由宿主负责保护/清理，插件不删除共享文件，也不宣称控制了宿主内部落盘大小。详细边界见[正式需求](requirements-supplement-p6-3b1.md)与[接口依据](research/p6-3b1-tts.md)。

## 17. P6.3-B2：同一QQ链路的语音发送

VoiceSendService接B1 prepare_handoff与原QQAdapter.execute，不增加网络客户端、音频数据库或scheduler。原生Record.fromFileSystem沿AstrBot4.29.4 Aiocqhttp消息解析将WAV变为base64，再复用P5 _call；没有重复编码SILK。使用Record私有解析接口的兼容性仅声明已固定版本，通过实际框架回归；NapCat接收/最终转码和播放留真实环境验收。

来源由原tool_calls成功生成、tts审计摘要和固定音色绑定；数据再验格式/哈希。route必须和TTS actor/scope/event相同，并匹配qq_contacts原platform/self/user/group/scope，不允许把私聊或群A的音频换给群B。每次交接还检查当前Provider/音色及来源隐私修订，不能在删除后重新赋予旧音频权限。

tts.send_enabled与speech.send独立于生成许可，继续需要统一副作用/scope权限及QQ私群权限。原qq_operations存voice_message元数据，音频不入队列；发送认领、频率、取消、急停、预算、去重和恢复使用原组件。主动语音可信接口proactive=True受P5时窗/每日计数/未回应约束，语音与文字共用这些计数；当前只接回复链，不生成自主策略。普通后台执行跳过需内存音频的voice_message，重启/过期不能补发。

音频位于临时0700目录/0600 WAV，SDK读取转base64、OneBot写返回/失败/取消后清理。原P5 dispatch guard在异步Record转换后、实际网络写前再次检查权限/队列状态/期限与TTS来源，减少撤权窗口；已发请求不可假称回滚，未知不自动重试。宿主对本地WAV直接读取不产生转换副本，B1 Provider原文件仍由宿主负责。

生成结果与发送回执独立：event.extra.nianqing_tts_result保持生成阶段语义；nianqing_voice_send_result记录本轮发送结果。原QQ账本sent仅表示取得OneBot消息ID，accepted仅表示接口接受，均不证明收到或收听；缺ID、超时或网络错误unknown。保留普通GENERAL_RESULT及文字回复，避免宿主全局TTS装饰器重复生成/发送。正式配置/限制见[本阶段需求](requirements-supplement-p6-3b2.md)及[接口证据](research/p6-3b2-voice.md)。

## 18. P6.3-B3：保守的模态选择

VoiceChoiceService复用活动快照的人格、相关记忆、情绪、关系与场景，以有界规则选text/voice，不引入模型调用、发送器、调度或数据库。tts.auto_select默认关闭；打开后默认文字，只有明确请求或积极偏好与适合状态才选语音。群聊条件更严格，内容准确复制需求、愤怒、低信任或核心人格文字原则优先文字。

偏好使用原memories中voice:preference单人物权威行，来源为实际接收的明确文字事件，跨scope只读取偏好枚举而不传播私聊原句。更新清理旧对话并推进隐私修订，B2同步最后guard尊重never；不让普通聊天或ASR推断清除拒绝。可通过原来源场景记忆删除，恢复许可需明确新陈述。

当前回复和原QQ tick的新/待发送候选复用同一选择与执行链。主动选择语音时取消尚未认领的文字备选，避免并发双发；生成失败尚未写QQ可回原文字，语音尝试后不另发第二条。普通语音returned/unknown抑制文字与自动表情，确定失败回文字仍复核QQ许可及原隐私修订。新快照不能重新授权旧草稿。详细要求见[B3记录](requirements-supplement-p6-3b3.md)。

## 19. Memory V2：M0决策记录（未实施）

继续一套SQLite权威存储、原AstrBot Provider与P4唯一调度入口。保留memory ID、现有kind/epoch/删除依赖、人格/社会/目标权威模块；七逻辑类是视图与受限元数据，不建七套数据库或重复关系状态。当前同槽覆写和接收时间兼作occurred_at不能直接满足历史/生命周期要求。

推荐先M1新增同库版本/元数据底座并接全直接writer，保持旧当前投影；M2再切换变化/纠错/时间与版本化证据联动，M3做受权限约束的SQLite多路召回/重排，M4做分类型巩固/降权/归档与恢复对账。保留1—6迁移，不直接向固定列数INSERT主表加列，不重放旧社会事件；历史版本同样必须可授权删除。完整数据字段、依赖图、风险及门槛见[M0方案](memory-v2/M0-review-and-upgrade-plan.md)，未来测试见[基准计划](memory-v2/benchmarks.md)。M0提交后停止，M1待用户确认。

## 20. Memory V2 M1-A：schema7基础

原memories/persons列与ID不变；新增memory_revisions、memory_v2_meta、memory_associations及严格Pydantic契约。migration7仅为已有记忆建立一份legacy_current_snapshot，未知真实时间NULL，冻结来源/场景/认识性质，不重放人格、社会或目标事件。新旧式INSERT只登记untracked，旧UPDATE使快照跟踪失效；本轮没有M1-B全writer自动历史采集，也无历史内容接口。

Storage取得写锁后先独立读连接online备份并只读验证，再在同一原库事务内追加7、回填和检查完整性；异常回滚而不清库。删除沿既有闭环并级联新结构，当前FTS及Provider仍只读原当前值。升级/恢复、旧代码高版本拒绝与真实限制见[M1-A说明](memory-v2/M1-A-schema-and-migration.md)，未来接入见[写入者清单](memory-v2/writer-inventory.md)。


## 21. Memory V2 M1-B1：原子版本与来源

`memory_versions`追加schema8来源表与写入/对话去重凭据，不修改迁移1—7正文或memories/persons列契约。显式writer在原事务内捕获旧行、更新当前投影并追加新版本；普通重复保持单版本/可信度，旧事件重放不复活旧上下文或回调。模型不能自行授予来源类别、权限或更改关键关系。

来源分直接陈述、系统观察、转述、AI推断和未确认；分类不等于核实。真实发生、陈述及有效期无证据时NULL，received_at只代表本地来源事件处理记录。原change_kind的兼容快照标记与新增provenance.write_kind机械写入意图区别见[B1说明](memory-v2/M1-B1-version-writes-and-provenance.md)，六类智能语义判定未启用。

共享仅改变当前ACL，不产生新事实版本、不修改历史捕获scope。当前召回仍只读memories/FTS，历史无公开读取接口；删除级联全部版本与来源、清派生/上下文并推进epoch。来源撤销沿旧人格/社会/目标/QQ闭环，不回放社会事件；历史证据投影和媒体版本级出站契约仍待后续。


## 22. Memory V2 M1-B2-A：历史与来源权限

`memory_history.read_history`只供显式管理命令调用；消息actor/scope/event/run不能由模型提供。读取须满足活动请求、当前root ACL、逐版冻结owner/origin/capture scope及generated来源，硬依赖仍授权；最多20版/6000字符，仅superseded/corrected，不返回evidence。当前共享不授私人旧史，普通FTS/prepare不读history。

`media_provenance`检查录入时media_policy、revision.privacy_caps、当前开关及全部来源链交集。未知旧媒体保守拒绝；vision派生对话默认跳过，STT历史及其TTS交接须复查冻结来源上限，不因以后启Cloud自动放宽。无新表、迁移或第二记忆库；Schema1—8的安装迁移正文保留。

`revoke_source`采用保守永久清源策略，复用_purge/_invalidate联动所有历史、摘要、状态证据和未执行任务，不保留可召回撤销正文。纠错仍保留受限旧史，隐私删除全清，均不重放社会事件。离线备份不随活动库删除自动改变；隔离恢复、导最新无正文ID清单、重放或逐项核验方案见[B2-A说明](memory-v2/M1-B2-A-history-privacy.md)，本轮未开发自动恢复中心。


## 23. Memory V2 M1-B2-B1：独立登记与隔离恢复

`privacy_journal`保存独立于SQLite快照的ID-only hash链登记：intent/完成状态、备份记录及撤销、UTC/Schema和checkpoint，不存私人正文或API Key。数据库通过既有audit绑定ledger_id；隐私事务先fsync intent，再沿原MemoryStore闭环及privacy_applied标记原子提交，最后写完成状态。登记缺失、绑定不匹配或存在未对账intent的数据库不能静默启动。原迁移1—8不改，无第二权威记忆库。

`RecoveryManager.backup`复用Storage在线备份，并关联创建时间、有效备份ID、Schema、SQLite/FK/FTS/head、文件摘要及登记水位。`prepare_restore`要求受信调用者提供独立保存的最新checkpoint，验证后只复制到新路径；来源撤销/纠错/共享撤销在旧副本中保守清源，复用_purge/_invalidate清版本、摘要、索引和派生状态，不重放社会或自主事件。副本保持隔离、停止出站并取消旧任务，不能被Storage.initialize直接激活。

同盘hash链不能证明最新，整SSD回退可能同时回退DB和登记；checkpoint外部信任来源、持续更新、解锁与同步目前由受信操作方保障。首轮登记只建立新基线，未登记旧备份拒绝，手工文件覆盖/旧程序/管理员脚本不受全防回滚保证。边界、资源上限、故障和后续激活门槛见[B1说明](memory-v2/M1-B2-B1-safe-recovery.md)。


## 24. Memory V2 M1-B2-B2-A：最新登记预检

prepare成功时写入recovery_prepared审计，并原子补全隔离marker的准备ID、原checkpoint及最终候选摘要；不能仅改候选或调用参数来自证已清理。preflight_restore按当前DB写锁→本进程journal锁→候选DB写锁复核来源、摘要、SQLite/FTS/版本、关闭状态及已处理撤销；源DB忙时安全拒绝。登记head变化必须重新准备，不允许将新head贴到旧候选。

成功审计按准备ID幂等，拒绝仅记固定脱敏结果；异常回滚/释放锁，原库不替换。返回activation_enabled=False、requires_revalidation=True，报告不是激活票据。未来正式切换仍需停出站并持锁复核直到切换完成，未在本轮实现。跨进程登记同步、外部锚点新鲜度和整盘回退限制沿B1保留。


## 25. Memory V2 M1-B2-C1：受控变化判断

memory_changes只判断原句/证据，模型提取是候选；当前写入沿原事务、身份、epoch与去重。Schema8已有temporal_update/preference_change/opinion_change/fact_correction/unresolved_conflict用于版本，完整分类另以无正文memory_change审计关联revision。memory_claims将冲突/猜测留在同speaker/scope的context/inferred，人物名字不转换成当事人确认。

memory_invalidation仅退休过时当前摘要与未执行计划，保留根社会/人格和完成经历；清理摘要时保留完成证据的存续源ID，确保未来隐私删除仍能传播。纠错撤销错误当前依据，隐私删除检查全部版本源并清所有派生。完整不可变证据与时间语义仍未实现，详见[C1边界](memory-v2/M1-B2-C1-fact-changes.md)。原恢复代码、激活关闭与独立检查点条件不变。

# M4-B6：历史未知治理、特殊关系来源和规划输入

2026-11-23（Asia/Shanghai）。起始本地、远端 main 为 `7318bb34014d3aa269e3adfaf6fb6919d6b0b342`，工作区干净。运行版本 **v0.6.0a39 / Schema9**；不迁移、不增加表或索引、不操作真实用户数据。用户报告基线 Actions #54 为2485 passed/1 skipped；当前环境 Actions API 返回 Forbidden，不能据此独立证明新运行通过。

复用 [M4-B5](M4-B5-writer-fixes.md)、[原来源审计](M4-B4-provenance-audit.md)、[维护契约](M4-B3-maintenance-contract.md)、D2读取/排队证明及单一SQLite。以下是本轮局部生产修复，不是再做总体资格评估。**M4-C仍NOT_QUALIFIED，fusion/rank/compact/正式恢复全关闭。**

## 1. 实际缺口与修复前反例

特殊关系此前只检查事件、可变dialogue文字及active行，没有生成时正文证明或完整来源版本；`_special`直接信任active。同意/结束还会按owner删除大量合法聊天。自主规划虽已绑定长期记忆和部分辅助来源，公开输入中的触发事件、完成活动、额外字段和执行时新发现的输入仍有缺口。

本轮分别在原基线实际执行反例：三条特殊关系断言、三条规划输入断言均失败。失败记录保留在本轮baselines，不把“仍能复现缺陷”记为安全通过。没有修改任何冻结黄金答案。原M4-B5三个writer修复继续保留，未知记录不补签。

## 2. 旧未知数据的受控治理

新增内部受信API `SourceGovernance.inspect/archive_unknown`，没有注册为模型工具，也不是新的管理权限。

每次请求必须来自当前未结束run中的processing事件，严格匹配owner/scope；目标、社会贡献和同意还按原记录的owner与原scope查询。未授权、跨场景、其他人物或不存在的对象均返回无结果，不泄露其存在性。

诊断只返回ID、控制状态、证明是否存在、来源状态和行hash，不返回私人正文：

| provenance | 含义 |
| --- | --- |
| verified | 原准确凭证及当前业务门可验证；不等于外部事实独立验证，也不直接授予执行权 |
| missing_receipt | 没有原始证明，过去读取依赖未知；不得用今天head解释过去 |
| missing_execution_receipt | 主依据凭证存在，但原生规划的完整输入/执行来源绑定缺失；不能据此称整个规划可信 |
| unverifiable_receipt | 重复、损坏、缺口、预算或格式不能证明安全 |
| invalid_source | 已登记来源/权限/当前状态不再满足合同 |
| corrected_source / withdrawn_source | 原凭证明确指向已更正/撤销版本，区别于普通历史变化 |

`record_status`和`usable_current`分别表达原控制状态与可验证性；原行及ID不改。受控C2独立证据重评后仍可验证的目标沿用M4-B5的保留规则，verified不表示其每条原依据今天仍有效；详细版本状态仍由原受信evidence查询提供，管理视图不替代C3证据查询。`archive_unknown`需要额外明确管理授权，在同事务仅新增 `source_review_v1` 管理视图标记，相同请求/相同效果幂等，不同效果拒绝。它不是M4归档、删除、记忆巩固或恢复授权；不能归档成可信事实、激活旧目标或改变关系。其他人的活动不能挤掉本人物的归档标记查询。

**更正与确认规则**：既有受信记忆纠错仍经原版本/隐私机制；新确认必须是当前明确范围的新陈述或设置，生成新的事件及相应新业务对象，不能给旧对象追加“当年已发生”的证明。用户设定、本人陈述、真实观察和AI推断继续由原Memory V2来源合同区分；管理操作不是事实证据。本轮没有提供一键追认/恢复旧状态、批量补证、完整管理界面或自动迁移。未来新对象与旧对象的管理关联必须与新写入原子提交，不能事后猜测配对。

## 3. 新回复的原始证明

新增 `dialogue_origin_v1`，由 `MemoryStore._commit_turn` 在原回复事务登记事件/人物/作用域、原prompt+response hash以及原D2 receipt/准确memory reads/history reads hash。没有额外复制正文、密钥或模型隐藏推理；没有新数据库。

它解决“在同意时给今天的可变文字做hash”的不足。当前正文仍在时须匹配生成时hash；原回执或准确依赖被修改、缺失、重复也拒绝。旧回复不补写，重复已处理事件不重签。新增证明失败时回复、来源状态和证明共同回滚。

正常有限聊天窗口裁剪和授权隐私删除不同。普通轮转可以去掉dialogue正文，原生成证明及完整D2依赖仍可验证已登记同意；隐私删除则在共用 `dependency_impact.apply` 清除准确受影响的origin，包括“回复B读了A但没有生成新记忆”的B。普通纠错保留允许保留的历史，但D2失效状态不能继续支撑当前同意。

这些hash不是签名、外部单调检查点或防回滚硬件，也不等于匿名化或可移植凭据加密；ID/hash仍是需要保护的元数据。不复制正文和不提供反查不等于取证级擦除。不能对抗同时改写整个权威SQLite和凭证的高权限攻击者，也不能证明外部Provider删除了内容。Trusted Checkpoint协议与未授权Phase2-B保持原边界。

## 4. 特殊关系及撤销

`consent_sources_v1`绑定两条不同、顺序明确、同人物同场景的实际来源，保存生成时origin签名、准确D2历史签名、memory/revision/source及所有可证明上游。原保守肯定模板、反引述/反扮演规则及 `authorized=True` 受信宿主入口保留；模型不能直接调用。本人明确陈述不等于外部独立验证，角色实际生成不等于第三方真实人的意愿。

- 新grant必须有原生成证明和完整依赖。missing、partial缺口、未知旧记录、正文篡改或失效来源均不能通过；关联名称/今日head不替代原版本。
- `_special`、辅助上下文、历史与排队消费统一复核原凭证，跨群不能取得私人关系依据。来源被更正/撤销/删除时，当前特殊状态受限制，不重放任何情绪或好感事件。
- 过去回执中 `consent=None` 只表当时没读取特殊关系，不能在历史验证时发现新grant并追认；实际读取过的非空同意必须准确核验。生成期epoch及前后快照继续防止处理中途变更。
- 新grant不能借另一个非空grant作为自己的授权依据，避免循环自证。需独立的新明确握手；无法安全分离时拒绝。
- 同意和结束只推进epoch，不再批量清除合法聊天。普通对话窗口裁剪仍按既有预算执行，不声称永久保存所有聊天正文。
- 同意覆盖/结束前同事务将原7字段控制行存入 `consent_state_history_v1`，标记 `historical_metadata`、`authorizing=False`。无原证明的旧行仍unknown，历史快照不是补证。
- 结束是当前明确的限制操作，不要求先把旧未知grant变可信。旧未知active排他行可以保守阻止冲突新授权，但绝不能授予special；用户可用新明确结束事件解除限制。

关系亲密与联系权限分离。持久contact refusal、免打扰、频率、预算、急停和原QQ执行门仍独立决定出站；即使special有效也不能覆盖明确拒绝。本轮没有新增QQ主动操作或改QQ适配层。

## 5. 自主规划输入及执行

`ActivityContext` 的实际公开投影在新 `planning_sources` 中绑定，除原长期记忆/D2辅助来源外，还覆盖人格控制值、全部实际参与目标、社会贡献选择、准确触发事件及其记忆版本、真实完成活动和规划时间观测。只保存hash、标识和确切版本；不是模型推理记录。

元数据保存在现有活动payload的 `_planning_inputs_v1`，最多两个原规划快照，不新增队列或持久化服务。标准queued capsule继续保存原memory/history/auxiliary/context_v1/association guards；新refs并入原影响闭包和终态脱敏。业务解析前剥离服务端元数据，模型不能通过填写字段取得权限。

规划前后、enqueue、claim、执行事务guard及完成路径核验原依据。旧任务没有该证明时安全拒绝执行，不用重启时的当前状态重签；P5原literal队列不因没有规划字段被误认为缺证。

执行不再无限重新发现背景：从原冻结的目标、证据和触发ID读取仍然合法的实际输入。新人格控制值与原值不一致、推进目标所需子目标域新增/缺失或原来源变化时需要重新规划，不能悄悄消费新数据。人格/子目标的必要控制核验在实际写事务内继续执行，避免只在写前单独查询留下竞争窗口。真实时间可继续流逝并影响原有效情绪的自然缓和；不会因UTC每秒变化让所有任务失效，也不虚构停机活动。

旧完成活动仅在有实际native完成记忆、准确来源、真实 `activity_result` 和一致控制元数据时作为 `execution_metadata_only` 背景；不认证其旧规划理由，不回填旧payload。旧kind的核验只证明当前控制字段相互一致，不是生成时完整控制行的不可变签名，不能宣称所有旧控制字段已全面认证。没有必要依据的旧结果继续过滤。

### 失败活动已经发生的控制效果

第一次完整回归2565项通过后，独立反例仍证实：A仅进入额外目标背景、不在16条记忆摘录中；活动创建目标后、完成回执前失败；删除A虽清了任务payload，新目标仍能作为可信状态读取。复现记录保留；它证明来源失效遗漏控制结果，没有证明A的字面私人正文泄露。第一次全套通过不能作为该新增反例的验收。

最小修复使用Schema9既有audit的 `activity_execution_v1`：在原活动接受事务绑定activity ID、内部event、人物/场景和完整payload承诺，明确是accepted控制来源，不是activity.complete成功。D2沿该精确绑定处理running/failed/cancelled产生的目标及历史；隐私删除清新绑定，对账检查残留。不覆盖原activities.source_event语义，不重新执行事件，不为旧失败任务猜绑定。

目标当前读取额外核验该原生来源和准确记忆版本；缺原生标记/绑定或来源不完整时拒绝。原生保留命名空间仅用于拒绝缺证事件，不能作为授权或补版本的依据。合法分享当前事实与历史访问仍分开校验。旧原生规划目标缺完整执行凭证保持unknown和原ID，不因为已有主B证据就认证未登记的额外A输入。普通用户/受信系统明确创建的非规划目标继续使用原M4-B5来源合同。

这不是整项维护任务COMMITTED原子事务：已真实提交的独立控制效果不被虚构回滚，后续失效依据按原隐私/历史政策处理。完整CAS、attempt与删除屏障契约继续留给独立M4-C评审。

## 6. 删除、隔离恢复和在线对账

新同意的准确memory/revision/event refs进入D2 `_capsule`及queued refs。已知受影响证明和相应控制历史按原事务清理；旧未知历史无法精确分离时只保守处理原人物/场景内的元数据，不猜私人正文、不全清关系或聊天。

`recovery_privacy.inspect`与在线pending postcondition增加独立残留检查：准确删除范围内的origin或引用已删target的consent证明残留时拒绝；损坏的已注册consent证明不能被当作清理成功。旧intent没有准确event范围时明确 `origin_event_coverage=False`，并保持 `all_writers_verified=False`、`media_files_scanned=False`、`activation_enabled=False`。

正常删除测试之外，故意重新注入孤立凭证，验证对账拒绝、journal不伪完成、排除故障后仍可正常重试。该检查不授予正式恢复资格，不自动删除离线副本、WAL/SSD残留、宿主缓存或外部已接收内容。结束事件和管理视图等必要actor/scope/ID/hash是受保护的最小审计元数据，不声称audit全表被清空。

## 7. 验证、兼容和边界

全部使用合成数据库、本地Provider/平台替身、真实固定版本AstrBot框架和隔离备份。真实用户数据、真实QQ、付费模型、云资源和硬件操作均为0。环境为Python3.12.16 / SQLite3.46.1 / AstrBot4.29.4。最终数量、命令、冻结哈希和开发阶段失败记录见本轮baselines与PROGRESS；专项不重复加到完整数量。

在仓库根目录复现新增测试及完整回归：

```bash
uv run --frozen --extra integration pytest -q tests/test_m4b6_*.py tests/integration/test_m4b6_safety_astrbot.py
uv run --frozen --extra integration pytest -q --junitxml=test-results/full.xml
uv run --frozen --extra integration ruff check .
uv run --frozen --extra integration ruff format --check .
```

最终安全/兼容专项 **503 passed，0 failed/0 skipped，83.46秒**；最终普通完整回归 **2576 passed，0 failed/0 skipped，596.86秒**，其中 **304项真实AstrBot框架配替身、2272项本地检查**。本轮新增 **90项**已包含，不与专项或旧完整重复累加。194份源码及874份受保护文件前后哈希一致，Ruff/241份Python格式、锁文件和链接通过；人格投影原逻辑抽取的AST相同。只有原audioop警告。机器记录见 [verification.json](baselines/M4-B6/verification.json)，当前终验使用 [full.xml](baselines/M4-B6/full.xml)，第一次2565通过记录另存为 `full-before-execution-binding`，不能代替当前结果。GitHub Actions接口仍Forbidden，实际新CI结论未能独立核验；最终Git同步以交付核验为准。

旧测试fixture从手工dialogue升级为真实新回复writer和实际读取捕获；原两条“同意后清空历史”断言改为原历史保留、旧epoch和旧special仍被拒绝。原raw unknown active行不再让所有普通上下文都失败，而是明确不注入特殊关系、不生成证明、保留原行。没有修改黄金答案，没有放宽来源或时间预算。失败日志保存，不以反复重跑替代定位。

新增接受来源后的兼容检查中，两条原同日测试恰逢上海午夜：23:59的旧日模型预算为2，00:01的新日模型预算为1；另一测试的两条due分别在23日和24日，原去重键依法不同。SQLite原始证据见本轮 `midnight-evidence.json`。仅这两条无情绪断言的同日场景改用次日本地中午的模拟时钟，未修改全局Runtime或生产时钟/限额/去重规则；增加两条明确午夜反例验证实际跨日行为。原预期与黄金答案保留。

Schema9足以提供本轮原子凭证、操作事件幂等、历史控制快照和有界任务输入；没有实施Schema10。现有audit没有为新类别增加生产索引，大规模查询/凭证增长与Windows/SSD耐久性尚未取得资格。本轮也没有修复M3-B质量门、完成M3-C真实模型理解或人评。

M4-C仍NOT_QUALIFIED。后续保留大规模检索性能及必要索引评审、M3-B质量、M3-C真实模型、人评、受控巩固/归档、Windows/SSD、QQ替换、Portable量产、Trusted Checkpoint和其他既定计划。无本轮采购需求；本阶段结束停止，等待用户审阅。

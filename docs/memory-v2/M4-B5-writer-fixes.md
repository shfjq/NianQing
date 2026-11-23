# M4-B5：高风险来源 Writer 修复

2026-11-23（Asia/Shanghai）。起始本地与远端 main 均为 `6cfb159415657eb39edbf694672989fadb534eaf`，工作区干净。交付运行版本 **v0.6.0a38 / Schema9**。仅修复 M4-B4 复现的三个 writer 缺口及其必需的消费、删除、重启兼容路径；没有实施 M4-C、Schema10 或记忆整理。

原 [M4-B4 来源审计](M4-B4-provenance-audit.md)、[资格评估](M4-B4-assessment.md)、[M4-B3 维护契约](M4-B3-maintenance-contract.md)保持历史原文。它们的“未修复”描述属于原时点，本报告只更新以下三个缺陷。**M4-C 仍 NOT_QUALIFIED**，fusion/rank/compact/正式恢复继续关闭。

## 1. 修复前证据和验收范围

用 `git archive 6cfb159` 在独立临时目录恢复原始代码，只复制本轮合成测试，不重置开发工作区。在该基线执行三个安全断言均失败：

| 原缺陷 | 修复前的实际数据库行为 | 修复后行为 |
| --- | --- | --- |
| D-GOAL-REVISION | 当前 revision 已 retracted，仍可创建并读取有效目标 | 同事务核验准确 head、来源及完整依赖；写入拒绝，目标和历史均无残留 |
| D-SUMMARY-SOURCE | 输入 provenance 已缺失，仍写入摘要、版本和关联 | 写入前拒绝；不依赖以后读时过滤弥补不合格写入 |
| D-SOCIAL-MUTABLE | 原始内容经未跟踪 SQL 变更，贡献仍参与历史/关系投影 | 原贡献绑定原输入；不匹配时不参与投影，不重放、不删除无关历史 |

原始失败见 [before-fix.xml](baselines/M4-B5/before-fix.xml) 和 [stdout](baselines/M4-B5/before-fix.stdout.txt)：**3 failed，8 deselected**，属于漏洞存在证明，不计入安全通过数量。没有修改 gold20、gold22、既有黄金答案或历史评估产物。

## 2. 共用来源合同和事务

新增 `nianqing/writer_sources.py`，复用现有 `persona_sources.inputs`、`dialogue_auxiliary._Read`、`RecallView`、C2 独立证据机制和原 SQLite 事务。它不是新权限引擎、第二套状态库或调度器。

来源凭证放在 Schema9 既有 `audit`，类别为 `goal_sources_v1` / `social_sources_v1`；**不新增表、字段、索引、触发器或迁移**。目标凭证按 `goal_history.id` 绑定，社会凭证按 `social_events.id` 绑定。内容包括：

- 格式、人物、原场景、来源事件、目标/贡献完整行 hash；目标另绑定实际变更历史 hash 和操作事件。
- 每项实际声明的输入 memory_id、revision_id、source_event、origin_scope、source_kind、epistemic、writer、完整受信 snapshot 和依据版本。
- 对已确认认知，另冻结本次写入前已经存在的合格独立 claim/version/event；不保存来源正文。

每个操作最多 16 个根输入；沿用原依赖/权限预算；独立支持最多 128 项，凭证最多 128000 字节。缺失、重复或格式不合法的凭证拒绝；不会选一条“看起来能用”的记录。写者通过现有 `BEGIN IMMEDIATE`、业务唯一键和同事务登记防止并发重复。此处没有实现未来 M4 的 `state_version CAS` 或完整 PREPARED/COMMITTED/DONE 维护任务合同。

凭证只证明声明并核验的输入，不给新的访问权。每次消费重新验证今天的 ACL、原 source、精确版本和依赖；原捕获场景不替代当前权限。明确分享/撤销不改绑来源版本，撤销后其他场景拒绝，原场景仍可使用合法内容。

已失效、无 provenance、未知 writer、第三方转述、模型推断不能作为确定的直接写入依据。结构化确认和事件容器仍由原证据规则决定资格，不能因容器名获得事实地位。原生交互的“谢谢你”等逐字输入虽然可能被保守分类为 unconfirmed，仍可证明这句话确实被说出；其认识性质和可信度不会因此提升。媒体推断和无法证明目的地的输入保持保守拒绝。

## 3. 目标版本与历史

覆盖 `GoalService.create/revise/transition/get/list`、目标辅助上下文、既有排队读取重核和真实重启过期暂停。

1. 创建、修改、状态转换时先校验实际输入，再将目标状态、真实历史和确切来源凭证同事务提交；最后重核 guard 与来源。失败全部回滚。
2. 读取验证**最后一条实际历史**及目标完整行，不回退到较早但看似合格的凭证。最多四级父目标一起验证，缺失/循环/跨人物或场景拒绝。
3. 版本失效不将新 head 当旧依据。合法历史保留在原表；不把被过滤的目标作为当前可执行计划。普通纠错/撤销和隐私删除继续走原 D2 机制。
4. 真正的重启延期/暂停是新的运行时政策操作：只对原有可证明目标登记本次政策历史和输入，不虚构停机活动，不增加进度。旧未知目标可按原安全政策暂停，但不生成可信来源证明。

**C2 独立来源兼容**：若原有已确认认知被 C2 重评、但仍由另一条独立陈述支持，只允许用**目标写入当时已冻结且今天仍有效的那条确切陈述**，证明同一 slot 的同一值仍有依据。还要求原版本是合法 superseded/retracted 状态、当前版本确为受控 reassessment、人物/原场景/来源一致、原确认值相同。后来才出现的新证据不能替旧目标补证；不改写旧凭证，也不恢复被隐私删除的目标。不能安全分离的情况继续拒绝。

**隐私撤销的独立控制结果**：原 D2 允许删除规划理由，同时保留与该理由没有依赖关系的真实目标控制效果。清理前先验证原状态和原凭证，只把历史理由替换为固定 `source_removed`，沿用原 inputs/supports，更新被脱敏历史的 hash 并标记 `rationale_redacted`。不会从当前 head 重建原依据，不生成新进度；原凭证缺失或不能验证时直接撤去凭证。若目标自身依赖被删除来源，仍按原闭包删除。

## 4. 摘要写入

`MemoryStore.summarize` 保持 2–8 条、去重排序、单一 SQLite 及原摘要正文策略；本轮不引入模型总结或语义质量承诺。

- 在任何新摘要/版本/关联写入之前，核验完整来源 closure、确切版本、来源类型、当前人物/场景及 guard；超预算、未知或撤销输入拒绝。
- 幂等键从“可变 ID 集合”改为 format2 的人物/调用场景/完整受信输入合同 hash。相同输入版本反复或并发调用只返回同一摘要；输入真实换版后不能错误返回旧摘要。已存在输出也必须重新通过读门。
- `memory_links` 和精确 `derived_from` 版本边继续登记；输出仍是 `reported/unconfirmed` 派生认知，confidence 不因摘要或重复提高。
- 只有全部来源 closure 已共享时输出才是 shared；输出保留实际首来源的 `origin_scope`。跨场景获准使用共享输入不伪造该来源发生场景。输出自身须在提交前通过完整来源核验。
- 写入前、提交前重核相同输入和 guard。失败不留摘要、版本、链接、半张审计。删除仍按原闭包处理。

原摘要保留 1500 字符上限及摘录拼接行为；这不是无损压缩或 M3-C 真实模型理解验收。没有把旧摘要按今天的输入版本批量重签。

## 5. 社会贡献、情绪与关系

`SocialService.apply` 在原事务内先校验原 canonical event/evidence 与结构化 assessment，再验证确切来源，贡献和凭证以 SAVEPOINT 一起落库。即使调用方捕获异常，也不能留下没有凭证的半条贡献。原 event 唯一性保留；重复事件不新增、不重绑或提高影响。

`history/relationship/emotion/prompt` 投影统一校验证据版本。raw 内容/来源变更、缺失 head/provenance、明确更正、来源撤销、删除或当前无权访问时，旧贡献不能继续支持当前状态。合法 superseded 历史只在原历史证据仍完整且具有当前权限时可保留；历史版本不会被替换为今日 head。

投影仍由原单一社会账本计算，没有写第二份关系值，没有执行历史事件、追加新社会贡献或发送 QQ 消息。按有效证据重算读取投影不等于重放/重复累计事件。隐私清理或原自然退休删除社会行前，同事务移除其新来源凭证，避免 FK 删除后留下可追踪的孤立关联。

## 6. 旧数据和升级影响

**a37 已有目标/社会贡献没有本轮来源凭证时保持 unknown。** 不改动其原内容、ID 或历史，不批量补造版本，不用今天的数据库状态猜过去的输入。它们不能直接作为可信当前目标/贡献继续执行或参与关系数值；这是此次安全修复的实际升级影响，不能称“既有关系投影原样保持”。

辅助上下文只省略没有登记过来源证明的旧未知行，保留正常完整的新记录；对登记过但已经失效的行继续走严格失败/静态安全回退，不能把失效当成正常遗漏而放行旧冻结回执。原 D2 历史、context_v1 和 queued format2 在消费时仍重核，不因本轮“写入已修复”而绕过。

没有增加 Schema 版本，因此无法通过 schema_version 阻止不安全的旧 a37 程序重新读同一数据库。需使用 a38 及以后的修复程序；不能把“不迁移”解释为旧程序也自动具备新安全规则。完整 M4 新任务持久化、跨进程 CAS/删除屏障仍属后续合同评审，Schema10 未授权。

## 7. 验证和复现

正式专项命令在仓库根目录运行（环境变量按实际安装位置设置；路径不是业务绑定）：

```bash
uv run --frozen --extra integration pytest -q \
  tests/test_m4b5_writer_sources.py \
  tests/integration/test_m4b5_writers_astrbot.py
uv run --frozen --extra integration pytest -q --junitxml=test-results/full.xml
uv run --frozen --extra integration ruff check .
uv run --frozen --extra integration ruff format --check .
```

本地为 Python3.12.16 / SQLite3.46.1 / AstrBot4.29.4。真实框架加载插件和本地 Provider/平台替身；没有真实 QQ 投递、付费模型或真实用户数据。新测试检查实际表、版本、边、来源凭证、FTS、关系投影和回滚，不只断言返回值。覆盖三缺陷、正常来源、明确分享/撤销、多人物/群隔离、旧未知、合法历史/纠错、旧独立来源保留/后来证据不能补证、排队来源失效、重启/取消、并发和 SQL 失败；用独立子进程 `os._exit` 检查提交前/后崩溃及重试。

兼容测试的必要变更公开保留：

- 原 Schema0/6 手工 fixture 改用真实 Schema9，或明确在 `tests/fixtures/writers_before_m4b5.py` 冻结原 `6cfb159` 的旧 writer 构造真实旧库；生产没有 legacy 放行分支。
- 原 raw SQL“分享”改为生产 share/revoke API，避免把未追踪篡改当合法授权；自定义不明 writer 的样本改用真实 `commit_turn` 输入。
- 一条故意破坏摘要边的 fixture 在可信 writer 完成后注入故障，保留原删除效果断言。
- 旧 QQ 备份兼容测试故意销毁确切版本时，现在断言原目标/社会行和历史仍完整、但不能冒充有证据的当前状态；不再预期丢证后关系数值继续可信。原黄金集与自然语言期望答案没有改动。

最终普通完整回归 **2486 passed，0 failed、0 skipped，546.01秒**（JUnit545.935秒），其中 **301项真实AstrBot框架配替身、2185项本地检查**。新增31项已包含；`targeted-final` 的 **525 passed，0 failed、0 skipped，40.88秒**是相关兼容集合，不另加到完整数量。Ruff与229份Python格式通过，测试期182份源码与855份受保护文件哈希一致。没有重跑本轮范围之外的大规模性能、人评或真实模型实验。

具体哈希与命令见 [verification.json](baselines/M4-B5/verification.json) 与 [PROGRESS](../../PROGRESS.md)。`checkpoint.json`和`development-*`是原开发现场记录，包含当时未完成项或失败，不作最终通过证明。最终Git同步以交付核验为准。GitHub Actions API实际返回Forbidden，未认证页面404；新CI状态**未能独立核验**，不以用户报告的基线#53或本地通过冒充本次Actions通过。

## 8. 覆盖清单与剩余风险

| 路径 | 本轮状态 | 未承诺的范围 |
| --- | --- | --- |
| 目标 create/revise/transition、当前 get/list/父链/辅助 | 已补确切来源与事务凭证、失效过滤 | privileged reason/额外 planner 输入的完整语义来源不能从 evidence_ids 推断；未知旧目标不补证 |
| 真实重启过期暂停、排队来源消费 | 已接原输入门；无重复任务/进度 | 纯关联撤销仍主要保证执行前拒绝，未认证所有外部任务 writer |
| 原摘要生成/幂等/版本边/删除 | 已补写前/最终门和确切输入幂等 | 摘录质量、所有第三方摘要 writer、未来 M4 维护任务 CAS 不属本轮 |
| canonical 社会 apply 与历史/情绪/关系投影 | 已冻结确切来源；更正撤销后不参与或按合法历史保留 | relationship_consents 未全部版本化，第三方直接表写入不是受信来源 |
| 人格、D2、读取回执、已知删除闭包、隔离恢复 | 复用并完整回归；删除新凭证，无来源重签 | 原 missing/partial/legacy、未登记 writer 不能声明全部治理 |
| 媒体、Provider、外部平台、离线备份/SSD | 沿原拒绝/隔离边界，不放宽 | 外部已接收内容、断电临时文件、物理残留、离线旧副本不保证自动删除 |

本轮没有新增生产索引；audit 凭证在大量贡献下的扫描/JSON 复核开销没有专项性能资格证明，不能以功能通过替代 750ms 规模性能门。独立可信新鲜度、云端测试、Windows/SSD 实机、人评和真实模型质量继续保留。无需采购硬件或开通服务。

下一建议独立入口：先审阅旧未知数据的显式管理政策与 relationship_consents/额外 planner 输入的完整来源合同，再在隔离基准证明规模查询优化并单独评审所需索引/迁移。原 [M4-B3 维护合同](M4-B3-maintenance-contract.md)和 Schema10 仍为设计，不因三个缺陷修复自动获准 M4-C。交付后停止，不自动进入任何下一阶段。

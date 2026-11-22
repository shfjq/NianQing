# M4-B3：历史验证可靠性、CI复现与拒绝诊断

2026-11-23，v0.6.0a37 / Schema9。本报告区分用户报告的真实CI失败、独立确认的代码缺陷、本地框架替身验证；不预设250ms超时，也不通过修改原预期或预算通过。

## 精确环境与原CI场景

用户给定run：[45072780706](https://github.com/shfjq/NianQing/actions/runs/45072780706)，原用例`test_b1_valid_history_survives_restart_and_duplicate_never_replays`，正常乌龙茶回复曾被安全门拒绝。

本机uv0.13.4下载清单最初没有3.12.16；随后通过Actions官方versions-manifest找到官方Ubuntu24.04构建，隔离安装并使用原锁定依赖。实测Python3.12.16 / SQLite3.46.1 / AstrBot4.29.4；原本3.12.14为SQLite3.53.1，两者不可混称同环境。运行容器不是完整GitHub hosted runner；官方包URL/本机SHA及事实边界见[环境与基线记录](baselines/M4-B3-baseline-reproduction.json)。没有改版本字符串冒充环境。

在独立f98fe6e工作树（业务未修复、原断言未改）：

- 原失败用例单独1项通过；原历史模块9项通过。
- 新诊断器正确跟随真实插件重载后再跑9项，主动失效的反例确实记录拒绝，正常场景无拒绝。
- 完整基线2217项通过，0失败/跳过（301.83秒）。因此本地**未稳定复现所给CI失败**。
- 实测正常茶场景canonical source数量为0/1，不能把下述两来源排序缺陷直接说成该CI的已证实根因。

真实GitHub API目前被运行环境策略拒绝（CONNECT 403，api.github.com未获允许）；用户给定web页面对当前未认证HTTP返回404，不等于该run不存在。失败日志尚未取得，不能声称真实Actions已修复/通过。需要允许API域名后重新核验仓库Actions权限与新提交运行结果；不在聊天收取密钥。

## 已确认并修复1：无序来源签名漂移

HistoryValidator的canonical source_bindings原本依赖无ORDER BY SQL返回顺序，而证据集合的顺序没有语义。仅改变合法SQLite无序扫描方向，来源/权限/版本和数据库内容均不变，两来源历史的context_valid从True变False；诊断明确为row_equal=True、sources_equal=True、signature_equal=False，唯一变化分区canonical_sources。

[修复前确定性证据](baselines/M4-B3-history-order-before.json)独立保留，不是CI原因证明。修复仅在原MAX_READS/时间检查之后按稳定source id作有界排序，未改SQL/索引或事件时间，不重新写旧记录。D2摘要签名在重读时重算，并非持久历史字段，故无需迁移或补造旧依赖。

4项核心回归涵盖双向扫描、上游多轮、源失效仍拒绝、重启/重复请求；真实AstrBot多源回归也验证相同状态。读取不累计记忆、人格、情绪、关系或目标。

## 已确认并修复2：失败分支污染同请求缓存

同一验证器先遇超深根，会遗留active和cache=None；随后较浅、合法的根也可能被当作无效，尽管新验证器可以通过。这是独立的可用性缺陷，不是原茶两轮CI原因。

[修复前](baselines/M4-B3-history-cache-before.json)/[修复后](baselines/M4-B3-history-cache-after.json)保留原反例。修复只在异常展开后清除未完成None/active，保留completed cache、路径高度和**所有已消耗节点/读取量/起始时间**。坏深根仍拒绝，浅根恢复，修后累计34节点、33读取，未退款。

这两份原始JSON的scope沿用试验开始时的“Unverified liveness candidate”标签，没有事后修改原结果。随后前后数据库断言和10项回归确认了这一独立缺陷；它们仍不是原茶CI失败的根因证明。

新10项测试覆盖valid cache保留、浅根、重复环/failed source/legacy_unknown仍拒、跨人物/群隔离，以及64节点/1024读取/250ms耗尽后不能借缓存重试绕过。深度16、节点64、读取1024、时间0.25秒全部原值；验证器仍只允许同一人物/配置/事务快照内顺序复用，不能跨事务或并发共享。

## 纯测试结构化诊断

`tests/integration/history_diagnostics.py`只在显式pytest插件/测试context manager中安装，不被生产导入。观察器包装原检查恰好一次、不改结果和预算，固定记录：

- budget/condition/malformed等类别、原raising函数/行号；elapsed、nodes、reads。
- 原有_context_rejected的5项固定白名单标签；未知标签只输出固定占位，不输出原消息。
- 上下文重核的row/sources/signature是否一致，6个固定分区的布尔差异。
- 实际动态模块/加载次数、成功验证数量、canonical source长度分布，证明不是给旧插件对象打了无效patch。

无正文、身份ID、原异常消息或digest值导出；最多2048记录/64个RAM比较条目，截断显式报告。真实AstrBot会复制并重新载入模块，必须跟随runtime.load按实际模块对象接线并在退出恢复，不能只patch顶层nianqing或第一次加载的旧对象。

诊断重跑通过不能覆盖原全量失败。工作流固定Python3.12.16，原完整测试保持硬失败；仅失败后附加诊断重跑（continue-on-error只对诊断步），JUnit/诊断保留7天。不能把诊断成功变成CI绿色或删除原失败。

## 重复与安全回归的解释

另新增10轮原CI场景，直接调用原测试函数，仅给每轮fixture独立data_path后缀，同轮重启仍同库；原文件、全部断言及“你喜欢喝乌龙茶。”预期不改。正常历史/失效历史、重复不生成、状态不重放与core/框架测试共同验证。最终实际计数见PROGRESS及机器记录。

首轮最终全量为2342通过、1失败（308.85秒）：既有fusion的`test_m3a2b_candidate_failure_empties_long_term_context_and_keeps_history[malformed]`在应保留安全历史时被拒绝，并非原茶CI用例。失败时220份源码/配置/黄金/协议哈希不变；[失败证据](baselines/M4-B3-full-first-failure.json)独立保留，不能以专项通过抹掉。精确环境单独加诊断重跑该用例通过，实际挂接2组模块、10次合法验证、没有拒绝记录，仍不能据此给首轮失败定因。后续全量结果单独登记；未知偶发问题继续列入风险，不放宽任何门槛。

原fusion模块加诊断整体10项也通过，三个fallback场景均无拒绝，原断言不改；[计数](baselines/M4-B3-local-rechecks.json)、[单例](baselines/M4-B3-malformed-case-diagnostics.json)与[全模块记录](baselines/M4-B3-fusion-module-diagnostics.json)分别保存。全模块其他场景也包含主动来源/关联变化，不能把记录中的拒绝总数解释为本次fallback问题复现。

第二轮完整带诊断仍为2342通过、1失败（333.75秒），但失败已换为D2-A `test_d2a_actual_astrbot_prompt_records_selected_exact_revision_and_duplicate_once[False]`；原fusion malformed本轮正常。此次确切记录为history `time_budget`：431.85ms、nodes=1、reads=0，导致history_dependency拒绝。[全量失败/源码记录](baselines/M4-B3-full-second-failure.json)和[297个框架场景诊断](baselines/M4-B3-full-second-diagnostics.json)保留。它证明本次错误回复涉及250ms墙钟耗尽，不证明原CI或首轮也是同因；SQL、辅助验证、锁或运行时暂停仍须进一步区分，不通过增加预算处理。

结论：两类确定可靠性缺陷已修复；**用户给定真实CI失败根因仍待日志和实际新run证实**。来源失效、权限变化、缺失/未知历史继续拒绝，不使用无历史或其他用户历史伪装正常通过。没有启用生产检索融合、排序、压缩或正式恢复。

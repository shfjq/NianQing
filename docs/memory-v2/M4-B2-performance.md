# M4-B2：检索性能根因与隔离优化

2026-11-23，业务v0.6.0a36 / Schema9，原基线45c04b8。原[M4-B报告](M4-B-results.md)/[原始容量与性能](baselines/M4-B-storage.json)完整保留，不能把本轮新实验数据覆盖成旧记录。

## 根因与查询计划

原prepare的FTS计划已经使用倒排MATCH，然后memory_id主键查memories，再执行权限和来源回调，最后ORDER/LIMIT。**`memory_fts.memory_id UNINDEXED`不是这次读取慢的唯一或主因**。宽主题命中大部分行时，SQLite在安全LIMIT之前为大量候选调用Python RecallView；每行重复身份、递归source closure、事件和精确版本SQL，这些N+1核验支配开销。

`memory_links`原主键(source_id,derived_id)有利于从来源找后代，但从derived_id查父来源时缺少反向索引。一个反向覆盖索引可减少大量递归扫描，但仍留下大量Python/SQLite往返。物化FTS匹配本身不消除这个成本；不能只凭SQL看起来“使用索引”就宣称达标。

隔离leaf proof方案把**同一普通叶节点核验**批量放入SQL：owner/origin_scope、精确head/current revision、完整7项快照一致性、provenance、source event/run/runtime所有权、scope_at_capture、无父来源边。摘要、媒体、C2确认/重评和有依赖节点继续原Python闭包核验；最终capture、D2历史门和提交前context_valid全部保留。它是限定于Schema9固定prepare语句、完整外层ACL/epistemic条件的等价执行位置实验，不是取消检查，也不是新writer可信证明。

首轮原型遗漏local遮蔽子句中的reported/observed限定，可能让本地推断遮蔽合法共享事实；因此[首轮原始诊断](baselines/M4-B2-first-diagnostic.json)只作速度观察，不具备等价资格。已修复隔离SQL并新增精确反例断言；最终性能与专项以修复版本重跑，不覆盖首轮记录。原SQL快照保留在实验目录first_diagnostic_sql.txt。

所有方案保留原排序/必要结果上限；**不在权限/来源过滤之前加候选LIMIT**，也不以只跑快空查询替代宽查询。脚本对memory精确绑定逐次断言；history差异和最终context_valid拒绝独立保存，读取前后数据指纹核验不变。当前自动聊天prepare本身不解析结构化人物/事件/时间选择器，新增相应文字问句仅观察旧入口实际结果，不宣称新语义能力。

## 实验方法与证据

[脚本/方法](../../experiments/memory_m4b2/README.md)，固定合成seed20261123，复用M4-B原始corpus、分类/5%历史和25个摘要，额外4轮已登记聊天。1k/10k/100k每组10问×5次；单独EXPLAIN/SQL/callback插桩不混入无插桩p50/p95。另测4并发、50ms写事务持锁时读取、实际读取capture及persist后回滚、两个索引单独消融。

p50/p95包含公开prepare线程调度、内部核验及prepare自身的context_valid，不含建库和实验追加的再次context_valid；final_check_ms及拒绝次数另列，额外门拒绝不能当作可用上下文成功；暖缓存、本Linux宿主、每case只有5轮，不代表Windows/SSD/冷启动SLO。SQL execute、callback和根SQL统计**相互包含，不能求和当阶段总时长**；原始记录保留以便复查。

## FTS 写入触发器：独立瓶颈

原DELETE `WHERE memory_id=?`在UNINDEXED列扫描FTS虚表；rowid条件的EXPLAIN出现索引`INDEX 0:=`。50次`UPDATE tokens=tokens`以SAVEPOINT执行后回滚，测量真实更新触发器；只在合成库重建rowid映射及三个触发器，核对doc映射无误。

这证明写入路径存在可优化的扫描，不证明它导致只读prepare的全部延迟。rowid方案尚需VACUUM稳定性、显式持久映射、旧库升级、删除/更新完整性及故障回滚审查；本轮**NOT_PRODUCTION_QUALIFIED**，不部署。

## 生产接线边界

生产SQL/索引、Schema9、事实/人格/社会状态和默认开关未变。即使部分隔离读达到750ms，也须审阅等价性对抗范围、实际复杂来源比例、预算耗尽、并发、冷缓存和锁竞争。尚未用真实用户数据、QQ/Provider、Windows/移动SSD测试。不能把单机合成速度称为生产性能修复已上线。

## 历史读取的独立不稳定诊断

修正版首次重跑在baseline自身重复的100k history查询中触发精确相等断言，原始[中止日志](baselines/M4-B2-history-instability-diagnostic.txt)保留，不能删除失败后只报漂亮结果。旧HistoryValidator有不变的250ms整体时间界；来源查询`WHERE owner=? AND source_event=?`没有对应复合索引，可能重复扫描大量owner数据。门受时间影响的可用性必须实测，不能仅凭此推断所有差异原因。

最终实验增加独立source_index组（memories(owner,source_event)），记录历史数量、参考差异、最终安全复核及其独立时长。内存候选绑定必须严格一致；历史若因索引使验证更快而恢复更多合法项，单独报告而不伪称逐字等价。拒绝仍然拒绝，不增预算、不减必要上下文。额外100k阶段profile还分别观察D2历史、明确事件候选、时间候选和人物rank；结构化入口结果和延迟与旧prepare分开，不混算通过率。

## 修正版实际结果

[最终原始结果/全部EXPLAIN](baselines/M4-B2-performance.json)含五组、每尺度50次/组和独立profile；新增查询不会取代原M4-B固定4问。

| 原始规模 | 组 | 全10问p50/p95 ms | 原4问p95 ms | 宽查询p95 ms | history p95 ms | 额外门拒绝 |
| --- | --- | --- | --- | --- | --- | --- |
| 1000 | baseline | 4.51/69.54 | 69.54 | 76.72 | 8.20 | 0 |
| 1000 | materialized | 5.02/66.10 | 64.45 | 71.05 | 7.76 | 0 |
| 1000 | indexed | 3.32/48.94 | 44.80 | 49.56 | 11.05 | 0 |
| 1000 | source_index | 3.20/42.96 | 42.86 | 44.06 | 5.24 | 0 |
| 1000 | leaf_proof | 4.32/11.95 | 11.09 | 11.74 | 5.87 | 0 |
| 10000 | baseline | 9.85/651.70 | 611.92 | 710.04 | 71.20 | 0 |
| 10000 | materialized | 7.08/673.70 | 656.18 | 684.37 | 80.73 | 0 |
| 10000 | indexed | 6.43/443.60 | 443.60 | 459.90 | 73.26 | 0 |
| 10000 | source_index | 6.33/429.67 | 429.33 | 452.07 | 7.87 | 0 |
| 10000 | leaf_proof | 6.76/64.32 | 62.71 | 69.85 | 7.76 | 0 |
| 100000 | baseline | 40.56/6711.56 | 6711.56 | 6836.04 | 490.33 | 0 |
| 100000 | materialized | 30.98/6820.48 | 6920.88 | 7152.66 | 531.62 | 0 |
| 100000 | indexed | 25.72/4637.38 | 4593.66 | 4637.38 | 482.68 | 0 |
| 100000 | source_index | 24.15/4420.42 | 4517.09 | 4553.16 | 28.90 | 0 |
| 100000 | leaf_proof | 23.97/855.26 | 815.26 | 873.08 | 24.67 | 0 |

所有memory绑定逐项相等，数据指纹不变；本轮最终采样追加门拒绝0。100k基线/物化/双索引每次只留下2条history消息，增加source_index及leaf_proof后每次保留8条，仍通过原门和追加复核。与基线的5次history差异是明确披露的可用性改善，**不是整体context逐字等价**，也没有调大turns或验证预算。先前自身重复不稳定的中止诊断仍单独保留。

### 宽查询独立插桩（100k，包含成本不能相加）

| 组 | 回调次数 | SQL叶证明计数 | 回调包含时间ms | capture ms | persist SQL ms | 实际登记行（随后回滚） |
| --- | --- | --- | --- | --- | --- | --- |
| baseline | 99983 | 0 | 6349.69 | 2.38 | 0.158 | 6 |
| materialized | 99983 | 0 | 6955.21 | 2.72 | 0.143 | 6 |
| indexed | 99983 | 0 | 4610.66 | 2.06 | 0.142 | 6 |
| source_index | 99983 | 0 | 4643.65 | 2.26 | 0.156 | 6 |
| leaf_proof | 25 | 79965 | 5.98 | 1.87 | 0.145 | 6 |

SQL源闭包/精确版本/来源事件/身份/关联调用次数及包含时间、原参数化语句的EXPLAIN均在JSON。排序与去重属于SQLite根语句包含成本，本轮没有可分离的逐VM算子CPU精确计时；不能编造排序独立毫秒数。当前prepare不调用完整C3进展API，typed事件/时间/人物阶段在额外100k报告分列，不伪称旧入口已执行这些能力。

### 索引占用、写入及并发

| 规模 | reverse/head/source临时索引bytes | 进程累计峰值MiB | 4并发p95 ms | 50ms写锁时prepare ms | 原/rowid更新p95 ms |
| --- | --- | --- | --- | --- | --- |
| 1000 | 4096/77824/57344 | 107.28 | 124.82 | 3.42 | 0.332/0.144 |
| 10000 | 4096/741376/512000 | 139.84 | 105.54 | 5.72 | 3.733/0.199 |
| 100000 | 4096/7462912/5079040 | 278.21 | 911.40 | 20.32 | 18.753/0.445 |

单索引[10k消融](baselines/M4-B2-index-ablation.json)：无索引p95 673.60ms，reverse单独428.10，head单独690.58，两者426.76。head对这条宽查询无收益，不代表对所有API无用；reverse明确改善父来源遍历。FTS/原始索引容量继续以原[M4-B dbstat逐表报告](baselines/M4-B-storage.json)为基准：不把本轮三个临时索引字节当作总数据库占用。

**这组SQL实验100k仍未达到750ms观察预算**（全10问p95 855.26ms、宽查询873.08ms，4并发911.40ms）。没有修改生产或宣布性能门通过；接着独立试验临时连接cache/mmap，结果见下节。所有峰值是进程累计ru_maxrss，不是精确单组增量内存；未测Windows/SSD、真正冷启动或长时间多进程负载。

## 100k连接配置消融：仍未达标

[完整配置/逐次结果/额外阶段profile](baselines/M4-B2-memory-tuning.json)使用修正版叶证明及三个临时索引。所有memory绑定及本组history完整输出相等，数据指纹不变；公开prepare仍有自身context_valid，但此组没有主实验的逐次追加重核，不扩张为全部最终门证明。

| 配置 | p50/p95 ms（全10问） | 原4问p95 ms | 宽查询p95 ms | 4并发p95 ms | 累计峰RSS MiB |
| --- | --- | --- | --- | --- | --- |
| default | 22.63/832.98 | 832.98 | 846.53 | 998.75 | 236.79 |
| mmap256 | 36.38/781.71 | 794.11 | 802.33 | 879.29 | 1142.29 |
| mmap512 | 35.97/791.01 | 791.01 | 792.35 | 815.53 | 1194.49 |
| cache64 | 60.34/811.91 | 811.91 | 882.90 | 1545.94 | 1194.49 |
| mmap512_cache64 | 36.34/770.74 | 757.44 | 812.41 | 781.35 | 1314.68 |

最佳混合p95仍为770.74ms，高于750；它的宽查询812.41ms，也不能通过少数较快中位数宣称达标。扩大cache单独没有稳定收益，mmap/组合只小幅降低延迟，累计峰RSS最高约1.28GiB（包含并发映射、同一进程先前峰值，不等于独占物理内存或逐组增量）。**不建议为赶门槛部署这些连接设置或购买硬件**。还需Windows文件映射/关闭/异常拔盘、冷缓存和复杂来源负载评审；未作保证。

### 额外实际API阶段（100k，独立插桩）

| 阶段 | 状态 | 包含耗时ms | 返回数量 |
| --- | --- | --- | --- |
| history_with_D2 | legacy | 26.30 | 8 |
| typed_episode_candidates | budget_exhausted | 94.84 | 0 |
| typed_time_candidates | budget_exhausted | 291.59 | 0 |
| typed_person_rank | available | 13.28 | 1 |

明确事件和时间候选在原有预算门下拒绝，**不是快空集成功**；没有提高预算或缩小需求来让它们通过。人物rank此次可用不代表100k所有人物/场景都可用。额外SQL分类包含成本保存在JSON，不把这些不同API的结果混入原prepare p95。

[补充结构EXPLAIN](baselines/M4-B2-query-plans.json)逐项覆盖canonical source、reverse closure、head/revision、association、summary binding、dialogue reads和FTS删除；这是额外空合成Schema9上的结构计划，不是100k延迟测量。实际各规模主召回计划仍在performance.json。source_index组单独增加owner/source_event索引后history 490.33→28.90ms且8条合法消息恢复，提供实际性能因果对照；不将所有偶发拒绝归因于它。

## 下一步优化边界

可继续评审只读批量join/CTE、请求内精确闭包共享和结构化事件/时间路由SQL，硬权限/版本/反例范围必须保持，不允许粗LIMIT。当前模型大部分是普通leaf，只有25个摘要；实际复杂依赖密度增长、长期多进程和真实数据分布尚未覆盖，不把8倍速度改善外推为全业务SLO。FTS稳定doc ID/触发器需独立迁移与删除测试，不能直接用裸rowid方案上线。

性能门结论：**NOT_MET_750MS**。生产SQL/Schema未修改，M4-C生产资格仍NOT_QUALIFIED。

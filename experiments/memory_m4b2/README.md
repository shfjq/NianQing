# M4-B2 隔离实验

仅接收规模/输出路径，不接受现存用户数据库路径。业务v0.6.0a36、Schema9和默认开关不变；`nianqing`没有导入本目录。临时索引/FTS触发器重建仅在自动创建、可丢弃的合成库中。

```bash
uv run --frozen --no-sync python experiments/memory_m4b2/performance.py --sizes 1000 10000 100000 --repeats 5 --output docs/memory-v2/baselines/M4-B2-performance.json
uv run --frozen --no-sync python experiments/memory_m4b2/index_ablation.py
uv run --frozen --no-sync python experiments/memory_m4b2/quality.py --output docs/memory-v2/baselines/M4-B2-quality.json
uv run --frozen --no-sync pytest -q tests/test_m4b2_isolated_sql.py tests/test_m4b2_quality_lab.py
uv run --frozen --no-sync --extra integration pytest -q
```

性能采样期间串行运行，不与回归/质量测量争用CPU。全部临时DB在退出后清理；结果JSON、源文件sha、原始各次延迟、EXPLAIN计划可复核。时间单位ms；p95 nearest-rank，五轮只能作为本宿主暖缓存观察，不是SSD/Windows/冷启动或高并发SLO。

## 性能实验分组

1. baseline：当前prepare，原完整权限/版本/来源门。
2. materialized：仅临时连接代理重写SQL，物化全部FTS匹配，不在权限之前截断；保留原ORDER/LIMIT。
3. indexed：物化+临时reverse dependency/head两个索引。
4. source_index：再加临时memories(owner,source_event)索引，优化历史回执对来源事件的精确查询。
5. leaf_proof：普通无依赖leaf的原RecallView判定等价转为SQL；摘要、媒体、C2确认/重评和有来源边节点仍走原Python验证，最终capture/context_valid不动。

不能把leaf_proof称为“省掉权限检查”。它转移了核验执行位置，尚未取得生产资格；一切后续接线仍需更全面对抗、并发、运行环境和迁移审查。index_ablation再分别测两个索引，避免把组合提升全归因于其中一个。

公开prepare自身已调用context_valid；主实验额外复核另计final_check_ms/拒绝，不与prepare延迟相加伪装独立阶段。独立插桩profile统计SQL execute和回调**包含且重叠**，不能把各列相加当端到端；它还单测实际读取capture、事务内persist后回滚。普通延迟样本不开观察器。四并发和持写锁读取另报，不能混进单查询p95掩盖差异。

FTS写入对照重建rowid映射仅为原型。普通UNINDEXED memory_id删触发器与rowid索引删分别EXPLAIN/50次无变更UPDATE回滚，核对映射无误。rowid与VACUUM、升级、删除传播风险仍需独立方案；不部署到生产。

## 质量实验冻结

`quality_gold.json`为Agent事先编写48问、25条原始fact规格及一组受信考试事件；标签不是外部独立人工标注。sha256 `0038c5196fa1f9b18716e45a78b066091b80fa04fab3402d0f6c6ce86dd5eaaa`。另重跑原M3-B48问，旧gold20/22和全部报告不改。

pending样本的规格kind=context不能由聊天MemoryDraft直接新建，适配器将它通过真实fact写入入口形成pending claim；不修改被冻结原文/答案/sha。此为fixture构造兼容，不能把AI推断写为observed事实。

四组：旧候选、现rank、相同候选池轻量重排、预先固定有限同义词与主题路由union。最后一组最多3路×10条、去重池30、最终10、总750ms，最终复用production projection两次重核并保持完整状态。全量时限包括路由/投影，不对每一路另给750ms；无法核验或超时返回不可用，不以空集冒充available安全成功。扩展依据另存diagnostics，不改候选权威状态/来源标签。

该查询计划还不是production fusion协议，不能直接接线。有限词典不能解决所有零重合改述；分开报告dev/validation/holdout，输出后不调参、不改标签。相同池重排不删项，Recall@10不应靠挑数据提高。新增覆盖包括同名稳定subject、旧历史metadata、冲突/推断、撤销/删除和跨场景反例。

M3-C只测20份结构化文档codec精确roundtrip、否定/冲突/时间/来源字段和字符数；**没有真实模型、Token或理解准确率结论**。

## 安全测试的解释

`test_compact_queue_manifest_gap_is_explicit_unfixed_limitation`断言一个尚未修复的缺陷确实存在。它的pytest通过不能算该安全门通过，也不意味默认关闭路径已泄露。详见[来源审计](../../docs/memory-v2/M4-B2-provenance-audit.md)。其余SQL等价/来源故障和隔离查询断言也只覆盖列明条件，不是全writer认证。

## 补充诊断与源版本

首轮`M4-B2-first-diagnostic.json`与`first_diagnostic_sql.txt`保留：该版遗漏local的epistemic限定，会把本地推断误作共享遮蔽，故只作速度诊断，不是等价资格。修正版加独立反例并重跑最终`M4-B2-performance.json`；不得把两个源版本混报。

`memory_tuning.py`在新建100k库中再次复用修正版，分别试默认、256MiB/512MiB mmap、64MiB cache和组合，每组同样10问×5次、4并发、memory精确绑定和数据指纹对照；history差异单报。只设置临时连接PRAGMA；该消融使用公开prepare自身的context_valid，但没有主实验的逐次额外context_valid计时，不把主performance最终安全门验证结论扩展到每个mmap样本。内存峰是进程累计值，不能当逐组独立分配量。运行：`uv run --frozen --no-sync python experiments/memory_m4b2/memory_tuning.py`。即使某组低于750ms也不能据此认为Windows或生产环境已合格。

实际C1把photo_price/private/other等保守分为pending时，fixture适配保留真实pending状态和alias，不升级事实或改答案。`revoke_source`是既有helper的model_failed source夹具。新集仅同域新问法、非人类盲评或未见领域泛化。

修正版重跑曾在baseline自身的100k重复history查询中触发精确相等断言，记录保留为`M4-B2-history-instability-diagnostic.txt`及`history_diagnostic_performance.txt`。最终协议保持严格memory绑定断言；对history单独保存数量、参考差异、最终context_valid及复核耗时，不关闭/放宽250ms历史门，不缩小turns来制造一致性。新source_index可能恢复更多合法历史，所以不能要求它复制时间预算导致的丢失，也不能把差异悄悄计为完全等价。

补充结构计划：`uv run --frozen --no-sync python experiments/memory_m4b2/plan_probe.py`，输出query-plans.json。只在空合成Schema9对内部来源/head/关联/回执/FTS语句做EXPLAIN，不执行DELETE；不是各规模延迟测量，各规模主计划仍在performance.json。

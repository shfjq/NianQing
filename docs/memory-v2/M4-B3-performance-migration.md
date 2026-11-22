# M4-B3：SQLite性能实验与生产迁移评估

2026-11-23。本文与实验原始JSON共同交付；本轮生产prepare SQL、索引、FTS触发器及Schema9没有修改。运行代码修复仅队列依赖与历史验证可靠性。所有调优在自动创建的合成库，原M4-B2/黄金答案保留。

## 本轮方法

正式使用Python3.12.16 / SQLite3.46.1，不能直接拿旧Python3.12.14 / SQLite3.53.1的855/770ms当同环境对照。新数据每组复用同库/语料：原prepare、B2叶级证明、B3批量JOIN。原4问保留，再加宽主题、人物、事件/时间文字、多人物和history，共10问×5轮，各规模1k/10k/100k。

批量JOIN用现有唯一键一次连接meta/revision/provenance/event/run，替代逐行相关子查询，保留完整owner/scope/source/head镜像、epistemic及本地shared遮蔽规则。媒体、C2确认/重评、摘要或有依赖节点继续原Python验证。外层ACL、WHERE→排序→LIMIT顺序不变，既有128来源闭包、实际读取和公开prepare自带context_valid不变。

第一组物化JOIN仍复制全部FTS hits并提前算bm25；第二组direct FTS CROSS JOIN在同一WHERE/ORDER/LIMIT上移除这份物化，避免额外复制/评分开销。它不是关键词放宽、减少结果或调高时间预算。

任何速度都须先有安全等价：严格比较memory精确版本绑定，并与已含source_event索引、原安全门通过且多轮稳定的B2完整memories/history/recall_state比较。无索引原基线可能因历史预算只留下2条消息，而索引恢复8条，差异独立报告；不能强迫优化复制丢失，也不能悄悄缩小历史来过门。

750ms观察门保持：全部必要请求可用/无拒绝、B2参照完整稳定、整份binding相等、每个case和固定4问p95均应满足。混合p95单独小于750不算全部通过。冷建议、并发和生产资格另报。

## 实验与复核边界

- 1k/10k开发结果、首轮formal、第二轮direct formal分别保存，失败/较慢样本不覆盖。
- 旧bulk_callback开发候选在10k更慢，而且独立QA发现同包装连接重用的证明集合生命周期缺口；后续修正清空/重新绑定及跨提交/回滚撤权反例，仍不作为正式候选或生产缓存。
- 全部源文件hash运行前后核验；正式计时不与重型测试并行。每个规模结束原子保存incomplete/completed，异常不虚报完成。
- SQL/callback时间包含并重叠，不能相加；排序独立算子CPU未作不可得的精确毫秒断言。EXPLAIN、索引占用、source/revision/关联等分类成本、实际capture/persist回滚另存原始记录。
- 只有文件级POSIX_FADV_DONTNEED建议，不是已验证物理冷缓存；不操作全机drop_caches，不部署cache_size/mmap。
- 4并发、50ms写事务期间读取、SQLite逻辑rollback不是Windows/SSD/真实断电验收。文字事件/时间问句不是新增完整结构化语义解析，额外typed API状态分列，预算拒绝不算快空集成功。

## 索引必要性与方案（本轮不安装）

第二轮direct正式报告中，一次星港宽问的插桩对照如下。插桩总时长不是正式50次采样的p95；SQL execute、callback和外层FTS包含时间互相重叠，**不得相加**。普通叶证明减少往返，特殊/依赖节点仍走原门；来源与版本没有跳过。

| 规模/方案 | 插桩总ms | Python可见SQL调用 | 原callback次数 | 来源查询次数 | 精确版本查询次数 | 关联查询次数 |
| --- | --- | --- | --- | --- | --- | --- |
| 1k 原路径 | 83.87 | 6499 | 983 | 870 | 1876 | 105 |
| 1k direct | 14.09 | 777 | 25 | 108 | 352 | 105 |
| 10k 原路径 | 854.84 | 60409 | 9983 | 8058 | 16222 | 87 |
| 10k direct | 66.98 | 705 | 25 | 99 | 304 | 87 |
| 100k 原路径 | 9741.21 | 600409 | 99983 | 80058 | 160222 | 87 |
| 100k direct | 762.52 | 705 | 25 | 99 | 304 | 87 |

100k原callback包含约9162ms，递归来源SQL包含约4081ms、精确版本约1066ms；主FTS包含约9705ms。它们共同证明逐候选Python/SQL是主负担，而不是把每一段当互斥CPU耗时。实验direct仍要遍历合法匹配集、JOIN证明与排序，不能靠预权限LIMIT缩短。100k单次读取回执freeze约2.78ms、persist SQL约0.18ms，登记6项后实际rollback验证零残留；这不是所有规模/复杂图的持久提交p95。

原读取计划使用`memory_fts VIRTUAL TABLE INDEX 0:M2`、memories主键查找、local遮蔽的受scope/kind/key约束子查询及`USE TEMP B-TREE FOR ORDER BY`；它不是UNINDEXED memory_id的FTS写删除扫描。JOIN通过现有唯一主键连接head/provenance/event/run；每份完整EXPLAIN原文在JSON的profiles.plans中，不把B-tree排序“消失”作为无证据结论。

临时索引的dbstat实际页占用（字节）：

| 原始规模 | 逆向依赖lab_links_derived | owner/source_event | current_revision/memory |
| --- | --- | --- | --- |
| 1k | 4096 | 57344 | 77824 |
| 10k | 4096 | 512000 | 741376 |
| 100k | 4096 | 5079040 | 7462912 |

这是普通leaf为主语料，逆向依赖密度很低，不能推断复杂认知库也只需4KiB。稳定docid映射的独立页/写放大成本尚未完整量化，不能拿上述三索引之和当整个迁移总占用。第二轮累计峰RSS约115.43/140.81/276.81MiB，包含同进程前面各规模和测试对象，不是各方案独立峰值；不外推Windows或移动SSD内存配置。

| 项 | 依据 | 上线前要求 |
| --- | --- | --- |
| memory_links(derived_id,source_id) | 原主键偏向正向后代查找；反向源闭包在宽检索中重复执行 | 新增索引的锁/页占用/写入成本及新query plan；权限/反例/源精确检查等价 |
| memories(owner,source_event) | 旧canonical source查询缺复合索引，100k原历史反复扫描；B2隔离已观察490→29ms及2→8合法消息 | 保持完整源集合和排序规范，备份/迁移/并发/历史链/实际读取都测试；不以LIMIT替代 |
| meta(current_revision_id,memory_id) | B2宽prepare单独消融没有收益；其他按revision入口可能不同 | 不因组合提速归功于它，也不据单一workload全局删除旧索引 |
| 普通leaf JOIN | 减少相关EXISTS和Python/SQLite往返 | 当前固定Schema9查询与外层ACL前提；特殊节点fallback和最终重核必须保留；未知writer不是新可信事实认证 |

仅新增索引通常不改变逻辑事实，但不能据此偷偷在启动/prepare中执行DDL，或改已发布迁移。须经独立审批选择向前迁移/受控维护方案、可靠备份、锁等待及失败回滚。未来版本编号必须统一审批；不能把“Schema10”同时暗指多个未批准方案。当前仍9。

## 稳定FTS doc ID：解决写入扫描而非伪造读取根因

memory_id为UNINDEXED时，旧更新触发器按它扫描FTS。隔离新方案新增派生映射`lab_fts_docids(doc_id INTEGER PRIMARY KEY AUTOINCREMENT,memory_id UNIQUE)`，继承旧FTS rowid保留tie顺序，以后不依赖TEXT主键memories的隐含rowid。它是同一SQLite的派生索引，不是第二权威库。

FK采用deferred NO ACTION：ON DELETE CASCADE可能在AFTER DELETE触发器前抹掉docid，造成索引漏删。先用映射删FTS再删映射，事务完整；缺失/错映射必须明确ABORT而非假成功。测试覆盖VACUUM、源表rowid移动、插入/更新/删除与回滚、备份、重建中断和docid不复用。50次no-op UPDATE的触发器时间不是完整隐私删除服务吞吐。

### 迁移/回退风险

1. 新映射/触发器需单独表结构和隐私registry/D2/journal/恢复兼容评审，不能直接塞入正式Schema9。M4维护ops+inputs最小提案与FTS迁移是不同风险，不自动混装。
2. 先可靠备份及核实最新独立删除登记；影子构建需一对一memory/docid、无孤儿/重复、内容/FTS/排序与原数据一致，遇未知缺口隔离，不随意重编号。
3. 映射/索引/触发器同事务切换，FK/integrity和异常rollback；当前裸memories.rowid不能当稳定跨VACUUM/迁移身份。
4. 删除必须清FTS/映射/派生依赖；不把source gate能过滤旧索引当实际清理。损坏映射应先隔离并设计可信修复，不能承诺所有合法删除在损坏库无条件成功。
5. 新写入/删除后不降user_version、覆盖旧备份或回滚最新journal宣称安全；无法证明就拒绝/隔离，正式恢复不启用。
6. Windows映射/锁/突然拔盘、实际断电、SSD残留/离线旧副本、外部Provider留存均未覆盖，不构成采购或部署许可。

## 准入解释

实验局部更快不等于生产资格；大多数样本是普通leaf，复杂摘要/确认/媒体/长历史密度增长仍需独立负载。M3-B质量门、M3-C真实模型理解、剩余writer及真实CI结果不能被速度替代。默认fusion/rank/compact/正式恢复全部关闭，M4-C仍NOT_QUALIFIED。

实际数值与本机冷热/并发结论在本轮性能结果页；所有原始数据与源码见[实验README](../../experiments/memory_m4b3/README.md)。

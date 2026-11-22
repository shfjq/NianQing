# M3-B 多维检索与排序

开发基线：`932875b`，原业务v0.6.0a34 / Schema9。当前为可恢复开发检查点，尚未完成最终质量/性能及全量回归，不将专项结果当作阶段完成。

## 代码审查与复用

旧`memory_candidates`已有FTS、人物、显式事件、已知时间和授权历史元数据召回；每路32、池96、ACL512、SQL/时间预算，最终只交错后截断，没有综合排序。新排序放在同一授权快照的完整候选池之后、最终LIMIT之前；不对已经截断的20条结果再“排序”。

复用EvidenceView/CandidateView、RecallView、确切revision、C3完整进展投影与D2历史/读取账本。当前共享事实与原场景历史/事件权限不同，语义关联不授权跨场景读取。候选确认归属不确认事实，conflict/pending/gap/coverage/truncated必须保留；top-k未选某一矛盾peer也不让事件结果变成确定。

默认旧prepare仍使用已修复的原检索，不因新增接口而启用融合。M3-B只读入口为`MemoryStore.ranked_candidates`；本地受控聊天可显式`prepare(fuse=True, rank=True)`，默认rank=False、memory_fusion_enabled=False。未修改QQ、Schema、历史迁移、人格/情绪/关系/目标writer或Trusted Checkpoint安全门。

## 特征与策略（待独立评估冻结）

特征分别表达主题/字面名、稳定subject关联、确认/待核实事件归属、真实已知事件时间、查询意图、关系经历、来源质量、重要性弱先验及原confidence。相关性与证据质量互不冒充，亲密/好感/信任不是证真依据。用户陈述仍不是外部独立核实，重复引用不增加可信度。

`subject_id`只用于当前owner及授权scope中精确版本绑定的active about_person，不切换owner，不按昵称猜身份。发生时间来自原版本/事件结构，不用recorded_at/updated_at补造。历史依旧只返回受权元数据，不复制旧正文。

声明三种可解释的序数策略：lexicographic、intent_first、evidence_first；不是任意固定权重加总或真值概率。先以独立预写数据的development/validation对比，再冻结策略，最后报告holdout。不得根据holdout结果改答案或反复拟合。本轮不引入神经向量索引或付费重排模型。

已授权的候选item契约不加排名字段，解释放在报告顶层ranking，避免放宽融合中的实时权威投影全等检查。候选、版本、来源、辅助证据及当前请求在最终新快照重核；只用epoch不能覆盖未升级epoch的异常writer。缓存仅请求内，无跨用户持久检索缓存。

## 数据与验收边界

独立[48条分级数据](M3-B-dataset.md)由另一Agent在查看M3-B输出前预写并封存，用户已授权本轮使用这种明确标注来源的合成基准；它不是用户标签或真人标注。开发12、验证12、封存24，原gold20/gold22/观察集全部保留。冻结SHA见数据文档，不能改答案制造通过。

Embedding与CPU/Windows研究及隔离对照见[研究报告](../research/M3-B-embedding.md)。词法/LSA实验不得冒充神经Embedding；实际模型/权重许可/运行时等未取得的项目如实列未验。

最终交付仍须专项+真实AstrBot框架替身+完整回归、质量指标、1k/10k及资源允许100k性能、SQL与只读/权限/失败检查。本检查点不启用生产融合、正式恢复、外部云或真实QQ/付费模型，也不自动进入M3-C/M4。

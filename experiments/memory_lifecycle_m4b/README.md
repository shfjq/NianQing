# M4-B 隔离生命周期与容量验证

本目录复用被冻结的[M4-A模型](../memory_lifecycle_m4a/README.md)，新增有界反例域、任务终态保护、权限/缓存复核和隐私主题防重新巩固。**不是生产生命周期实现，不被main.py或nianqing导入**。业务仍v0.6.0a36 / Schema9；没有安装新表、迁移或启用任何业务开关。

仓库根、已配置的Python3.12环境：

```sh
python experiments/memory_lifecycle_m4a/run_checks.py --report /tmp/m4b-reused-m4a.json
python experiments/memory_lifecycle_m4b/run_model.py --report /tmp/m4b-model.json
python experiments/memory_lifecycle_m4b/storage_probe.py --sizes 1000 10000 100000 --report /tmp/m4b-storage.json
uv run --frozen --no-sync --extra integration pytest -q --tb=short --junitxml=/tmp/m4b-full.xml
```

原46项测试不复制或修改；新模型16项和原46项在独立runner执行，不属于pytest完整业务计数。新增`tests/test_m4b_schema9_probes.py`的8项专项属于完整pytest集合，不能重复累计。

`spec.json`固定seed、人数/作用域、六个时间点、停机区间、类别分布和期望。`longrun.py`生成十年符号时间轴，输出调度摘要哈希、真实于合成世界发生的事件/动作、离线无动作、偏好版本往返、已履行观察与推断区别。它不解析自然语言、不证明现实身份/独立来源，时间推进不是十年真实体验。

`lab.py`只封装原模型。完整域必须明确owner/scope/subject/proposition/已知时间窗，且128条上限；权限不可核验、反例漏选、未知时间、取消或隐私主题禁止时拒绝。该门是有限符号域覆盖，不是“世界上不存在反例”的证明。128限制匹配条数，不是扫描时间；模型仍扫描内存样本，域绑定不持久化，不能复制成大库生产查询/重启协议。任务取消不能用同operation重新准备，不能从幸存旧来源恢复已删私人认知。

`storage_probe.py`复用原M3规模corpus和实际Storage/MemoryStore，**只创建自动清理的临时合成Schema9库**，不接收用户数据库路径。给合成记录显式赋予类别与历史发生时间，另生成5%已声明状态变化，测量已有legacy summarize的25个独立来源组合及重复调用。存储和实际FTS探针与内存模型是分开的试验，不组成两套生产权威库。

dbstat给出真实页/索引占用；分类与归档的正文+证据字节只是逻辑量，不声称物理独占页。归档是只读测试分类，不在Schema9安装archive状态；模型未实现的M4-C语义认知/操作metadata成本必须记未验证。现有summarize仍有1500字截断/首源时间限制，不能把容量测量当语义验收。

子进程测试分别在未提交写入和已提交但尚未返回应用确认时`os._exit`，验证真实临时库/版本/索引及重复读取。不是切断硬件电源；并发测试验证SQLite多连接和模型锁，未证明生产多进程任务CAS。恢复只保持隔离，未知独立删除水位/整盘共同回滚依然不合格。

来源身份/原始来源族、已确认关联/保护标记依然是fixture假设；M4-A中全根回滚的1项是限制演示，不算保护成功。真实语义、未覆盖writer/媒体、外部已收数据和离线物理副本不在本目录保证内。

审查、最终报告与M4-C门见[M4-B审查](../../docs/memory-v2/M4-B-review.md)、[结果](../../docs/memory-v2/M4-B-results.md)与[准入](../../docs/memory-v2/M4-C-admission.md)。本轮停止，等待审阅，不自动进入M4-C；生产fusion/rank/compact及正式恢复继续关闭，Trusted Checkpoint2-B未授权。

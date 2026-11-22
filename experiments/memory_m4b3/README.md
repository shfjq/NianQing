# M4-B3 隔离检索/FTS实验

本目录不被插件导入，默认不启用任何生产功能。只创建TemporaryDirectory合成Schema9数据库，不接受现存数据库路径，不连接QQ/模型/云服务。既有M4-B2和gold20/gold22等数据、答案和报告不改。

## 历史墙钟/GC独立诊断

`history_gc_probe.py`是显式pytest插件，配合`tests/integration/history_diagnostics.py`观察真实AstrBot替身测试。它不接入生产，也不替换SQLite连接、调整GC阈值、主动触发GC、修改250ms预算或重算来源。按预算调用点记录线程/进程CPU、墙钟及GC区间，给出同进程其他线程触发的暂停与reader生命周期的重叠。

```bash
PYTHONPATH=tests/integration uv run --frozen --no-sync --extra integration pytest -p history_diagnostics -p experiments.memory_m4b3.history_gc_probe --history-diagnostics-json=/tmp/history-diagnostics.json --history-latency-json=/tmp/history-latency.json -q tests/integration/test_dialogue_reads_astrbot.py
```

正式精确环境仍按下方指定。最多10000窗口、20000 GC记录及每窗口4096检查点，超量显式diagnostic_truncated；不记录正文、事件/人物ID、SQL参数或digest值。fake-clock预算测试标`real_clock=False`，age和GC交叠不计入自然延迟；没有历史的原测试无需强制有窗口，但整次实际挂接必须有非零窗口/检查点。插件退出还原自身安装钩子和每轮包装，不作为新权限门。

探针增加少量计数/字典开销，可能改变GC触发位置；即使本次捕获暂停重叠，也不能倒推原CI或先前无GC记录的失败。只记录GC停顿而没有验证窗口/重叠，不能当根因。SQL隔离计时仍由正式性能脚本负责，不从该GC探针声称SQL已无锁或物理I/O问题。

## 候选与安全等价边界

- `original`：当前正式MemoryStore.prepare路径，保留全部原门。
- `b2_leaf`：M4-B2已修正的SQL普通叶节点证明，临时reverse/head/source_event索引。
- `batch_join`：在同一FTS结果/ACL/ORDER/LIMIT上，将每行相关EXISTS改为LEFT JOIN批量读取meta/revision/provenance/event/run，再检查**相同条件**。缺head/版本、非reported/observed、媒体、C2/summary、硬依赖等仍回原Python验证器，最终snapshot/capture/公开prepare自身context_valid不变。

没有在权限或来源检查之前加LIMIT。LEFT JOIN对象都是现有唯一键，不增加候选副本。local共享遮蔽继续用M4-B2已修正的完整visible规则，不能让inferred本地行遮蔽合法共享事实。当前固定Schema9语句和外层ACL是必要条件；这不是对所有writer的独立真实性认证。

`bulk_callback`是已保留的负面开发对照：本事务内批量证明后回调查集合，依然严格核验源和版本。10k下比JOIN和B2更慢，所以不纳入大型正式候选，也未部署。初始负面原型的缓存曾遗漏同Connection跨事务重用时的清空，旧开发结果只作速度观察，**不具备生命周期安全资格**。已修正为每语句执行前后、commit/rollback/close及新RecallView绑定均清空；新事务缺少重新绑定明确拒绝。修复实验仍不纳入正式候选；有缺口仍走原验证器，不能用当前head给旧任务补凭据。

## 已冻结开发结果

`results/development-1k.json`和`development-10k.json`是Python3.12.14/SQLite3.53.1开发测量，不是本轮Actions环境资格。10k三轮×10问：B2 p95 62.67ms、JOIN 52.21ms、bulk_callback 169.62ms，实际完整binding全部相等。与Python3.12.16/SQLite3.46.1的正式结果分开，不跨环境算资格提升。

`results/function-check-31216.json`为Actions对应环境中1k一轮runner功能检查，不是正式统计或大规模门通过。真正版本、平台和源hash始终以各JSON为准。

## 正式运行

```bash
uv run --frozen --no-sync --extra integration python experiments/memory_m4b3/benchmark.py --sizes 1000 10000 100000 --repeats 5 --output experiments/memory_m4b3/results/performance.json
uv run --frozen --no-sync --extra integration pytest -q tests/test_m4b3_perf_lab.py
```

须使用已经准备的Python3.12.16环境，并确认运行时SQLite版本；managed环境自编译解释器需要相应LD_LIBRARY_PATH。不要依靠浮动python3.12版本号来声称复现了3.12.16。正式计时不与完整回归或其他重型工作并行，冻结生产及实验代码hash，每个规模结束原子保存报告；中断保留incomplete而不虚报完成。

- 三组各相同10问×5次，包含M4-B2固定4问及宽主题/人物/明确事件文字/时间文字/多人/历史；旧prepare文字案例不等于已经支持所有结构化选择器。
- p50/p95是公开prepare（含其自身安全复核），额外context_valid独立计时。拒绝有单独状态，不算快速空集成功；同一条memory的精确绑定严格比较。750ms资格还要求B2（含相同临时索引）多轮完整稳定且JOIN每次memories/history/recall_state整份binding匹配，缺参考或任何历史减少/状态变化均不算通过；相对无索引原baseline的2→8合法历史改善单报，不强迫复制旧预算丢失。
- 一次不计分warmup后采样。SQLite连接仍按原公开入口打开/关闭；没有生产池化、mmap或cache_size调整。
- 文件级POSIX_FADV_DONTNEED仅是对自身临时文件的建议，不是已验证物理冷缓存，不触及全主机drop_caches。结果不能冒称Windows/SSD/断电资格。
- 4并发、50ms写事务期间读、实际capture和persist后rollback单列；SQL/callback/root execute包含时间重叠，不求和。
- 最终读状态指纹排除仅测试请求events/runs/audit；任务、记忆、人格和关系等业务状态仍逐表比较。触发器实验在全部读取检查之后执行，新增索引metadata不被冒称“数据库字节不变”。

## 显式稳定FTS doc ID实验

`stable_fts.py`在合成库中创建`lab_fts_docids(doc_id INTEGER PRIMARY KEY AUTOINCREMENT,memory_id UNIQUE)`，继承现有FTS rowid以保留tie顺序。之后身份不依赖TEXT主键memories的隐含rowid；VACUUM、源表rowid移动、备份副本和新插入均可验证。它只是派生索引映射，不是第二记忆权威，也不是防SSD回滚证明。

删除/更新触发器通过mapping的唯一键找到FTS rowid，缺映射或错映射明确ABORT，不静默宣称成功。FK用**deferred NO ACTION**：若用ON DELETE CASCADE，映射可能在AFTER DELETE触发器前消失，导致索引漏删。所有重建在同一BEGIN IMMEDIATE，测试覆盖两处中断和回滚。50次no-op UPDATE测量真实触发器并rollback，不把它当作真实隐私删除服务吞吐。

### 未取得生产资格；迁移前提

本轮不迁移或部署。未来若采用：必须独立评审向前迁移、可靠备份、源/FTS一对一及内容一致性、原rowid到稳定docid映射、原子切换、FK/完整性、失败回退和VACUUM/备份恢复；原FTS有未知缺口则隔离拒绝，不能随意重新编号。新mapping也必须进入隐私registry、D2删除/独立journal、恢复检查/备份兼容；目前Schema9不知道它，不能把实验表直接塞到正式库。

迁移失败只能rollback原事务；新写入/新删除后不能降低user_version或覆盖旧备份来假装回滚。没有验证Windows、物理断电、SSD残留、外部Provider或离线旧副本清除。生产配置及750ms观察预算不变，M4-C资格由主交付报告决定，不由一次更快的合成查询决定。

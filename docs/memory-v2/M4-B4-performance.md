# M4-B4：真实服务模板图的混合负载性能评估

基线 `beb0f61bfa0255d69e31f9e9d9d2f59e5a352f8e`，业务 v0.6.0a37 / Schema9。此轮仅新建实验、测试和本报告；`nianqing/`、`main.py`、生产配置、依赖、迁移、旧黄金与原报告保持原样。未使用真实用户数据、QQ、付费 API、云资源或采购。原生产 SQL 为唯一计时对象，没有部署实验优化。

## 负载与合成资格边界

[实验说明和运行命令](../../experiments/memory_m4b4/performance/README.md)完整说明数据生成、冷热、超时、资源指标的含义。固定 seed20261123，复用 M4-B 原 `corpus`、真实 Schema9 触发器与捕获 API；1k 模板通过真实 MemoryStore 服务构造15束复杂业务，包括私有/共享源、摘要与精确 typed 依赖、普通纠正及旧版本、源撤销/删除、C3 开始/结束/结果与85分明确纠正、实际事件成员发现和确认。发现未返回目标的情况保留，不伪造关系或改 writer 过门。

大尺度采用明确的 **fixture_bulk 图快照扩展**：固定人物与固定多群，不随块增加 owner 稀释宽查询。完整映射 current/旧 revision、provenance、来源事件、typed 关系、来源依赖、C3 audit 步骤回执与实际历史读取登记；替换 JSON 内 ID，重算 hashed key、变化内容的 FTS tokens。除事件/摘要的专用 hash key 外，fixture key 追加块后缀，避免 UNIQUE 槽位合并。因此重复偏好/身份槽只是实验 fixture 扩展，不代表生产 writer 会保留这些独立事实，也不是100万次真实业务执行、独立现实证据或自然用户分布。隐私操作实际在模板执行，克隆的是操作后的状态，不宣称为各克隆执行了隐私日志事务。

类别由原服务决定，未随机改 `primary_class` 或伪造特殊 writer；没有借未覆盖的类别声称全业务准入。metadata 顶层 `counts` 保留1k模板兼容值；实际各尺度行数统一读取 `storage.counts`。每尺度实测 owner/scope、kind、primary_class、writer/source_kind、typed relation/status、revision/status 分布保存在 metadata JSON。模板复杂图密度随规模保留，原主用户数据量随 N 增长。原块和第一/中间/最后克隆通过原 C3 三阶段/结果态、摘要/current 版本、删除缺失、异 owner 拒绝；在事务回滚内删除 provenance 应触发原 RecallView 拒绝，不能凭复制 writer 获得访问资格。专项测试另查 FK、完整性及 owner/class/writer 精确倍增。

## 测量与判定方法

正式环境 Python3.12.16 / SQLite3.46.1，`uv run --frozen --no-sync --extra integration`，4核 cgroup 配额、32GiB 内存。正式计时独占与根完整 suite 协调的 quiet window；校准单列且不作为正式结果。每个规模1k/10k/100k/500k/1M都尝试实际落盘构建与原路径读取，不按比例虚构耗时/容量。

十类业务用十一条请求覆盖：原四问（宽主题、咖啡槽、固定 sparse token、明确无命中），另加原owner/private精确稀疏命中nqscale000102；以及显式candidates(person_id)人物、历史、群共享、实际 C3 进展、typed 事件、typed 时间。文字入口与真实结构化 API 分开记录，不把原 prepare 说成完整 C3 语义执行。必要结果不缩水：旧sparse100是原corpus中other actor的已知空负控制，新增sparse102逐结果核对原句/key/owner/scope。宽问等需非空，history 需保留原八条合法消息，C3 需三阶段与 result_reported；typed API `budget_exhausted`、安全拒绝、必要项缺失都是不可用，不算快空集成功。

预先声明每类3次，独立进程内标记 process_first / 后续 warm；各操作30秒保护性截止，四并发整组120秒，建库1200秒。planned/started/completed/censored/failed/not_run逐组守恒，首个超时后未执行的重复不会算已采完；并发每次完成单独保存，整组截止不冒充各单项时长下界。尚未写request started checkpoint的启动失败归为外操作，query样本不伪造。截止包括额外 final check，右删失下界属于整操作，不自动断言 prepare 本身≥30秒。中断保留已完成记录、最后 checkpoint、资源观察和日志；有右删失的组不报精确 p50/p95/p99。无删失时采用 nearest-rank，3样本 p95/p99等于样本最大值，不能精确估计人群尾部。750ms观察定义保持；所有必要请求可用、最终门通过、每case及原四问均满足才可能宣称局部观察达标；此轮不授予生产资格。

p50/p95/p99记录公开 prepare/真实 typed API 包含时间；prepare 自身的 `context_valid` 保留，实验追加最终复核时长另列。完成样本 CPU 为进程 user/system 增量（含工作线程、排除导入）；删失资源包含启动及同worker前序完成重复，不能与逐次CPU相加当互斥总量，RSS为Linux进程累计峰值而非精确私有增量。容量来自 `dbstat` 各表/index allocated 与 payload 字节、checkpoint 后 DB/WAL；FTS与索引集合不能相加冒充互斥容量。原始SQL/回调相互包含，没有编造算子 CPU 分解。

另测四并发原宽问的同owner竞争组与不同用户组（固定主owner+actor1/2/3），显式传入身份和原scope，每行记录所有权/最终门。它们是MemoryStore API并发；ChatService同owner队列会串行，未把它称为完整消息并发。以及50ms `BEGIN IMMEDIATE` 写事务中的读、原 FTS UPDATE/SAVEPOINT 回滚，以及一致性 SQLite backup 上原 `capture_reads`/`commit_turn` 真实业务写入。复制成本与实际提交时长分列，原被测数据的读取前后指纹应保持。文件级 `POSIX_FADV_DONTNEED` 仅是建议，不能证明物理冷缓存；**Windows、物理SSD、全机缓存驱逐、长期流量与真实断电均未验证**。

所有原始结果 fsync 后原子保存，运行前后源码 hash 核验；既有结果目录拒绝覆盖。失败、超时及较慢样本均保留。

## 正式结果

正式结果将在 quiet window 运行完成后填入；当前校准和不完整记录不能替代正式完成证据。

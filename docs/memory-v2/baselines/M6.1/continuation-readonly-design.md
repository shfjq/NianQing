# M6.1 continuation 安全设计审查

2026-12-03。只读审查起点为 main 09bf810；原M6交付227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc/源码64e8cf41a62b9e7d15931202a3f9f8830fe9365d。后经root明确授权，在独立实验入口添加parent_snapshot及其专项测试，不改生产持久化、配置、harness或正式恢复。

## 事实、缺口与不可越过的门

DSH真实报告确认5个聊天回复+4个抽取，共9个已返回请求；第1组第6轮snapshot有但calls0/无wire/无实际kwargs/chain；具体异常类型UNKNOWN。真实JSON/SQLite仅在DSH私有原目录，当前Cloud只有摘要MD，不能用替身补签原始证据，不能把“第6轮首次六消息”说成已证实根因。

用户新授权上限28=15reply+13extraction；旧报告末尾的“30余量”是原文笔误，不修改原报告，由37-9得28。原始预算仍37，不因新目录/启动标记/软件包重置。单次输出<=400，28次输出参数最大11200，不是实际usage/费用。

**当前新增模块只做诊断快照，paid资格恒False。原异常未在准确父状态下复现、最小修复未通过对应回归前，不实现/启用真实28 runner。**

## 已有机制与实际障碍

1. `M6Profile.require_authorized`硬要求cases与完整37计划相同，不能把max_calls改28后继续复用原入口。未来需独立M6.1 continuation指纹，绑定父anchor、源代码、断点、已耗9、剩28、明确15/13、每次400和固定flash；保留原M6合同原样。
2. `JournalPersistence.for_synthetic_database`只在空目录创建token，进程内可重开同一dataset。不能给已有旧库补签token。应先在新空目标目录调用native宿主Storage.for_synthetic_test绑定准确目标，再Backup API写入该目标并复制配对journal；同进程使用返回的store/token。prepare和run各从冻结父建立不同新快照，不能跨进程复用preflight DB。
3. `Storage.claim`拒绝任何已有event ID，包括failed。不得删除或重置旧第6failed事件。新第6及后续使用M61 campaign前缀message ID，保持scenario身份生成器的actor/scope不变，另记录original_event_id及逻辑turn ordinal。
4. M6 prepare会claim并interrupt新turn，不能把其DB直接作为real续跑基础。原第一次7..10及第二序列没有模型回复，也不能用fixture补齐。
5. 旧第1轮receipt在合法纠错后可被标partial+dependency_invalidated，第2轮dialogue可被原有有界修剪移除，旧revision corrected合法保留；不能要求五个过去回执永远等同今日当前状态。实际第6轮保留的3/4/5必须和DB、原reply及读取边精确对应，当前消费还必须由D2重新核验。

## 不写原目录的SQLite方案

只接受原M6 CLI完整封存元数据（manifest hashes、CHECKPOINTED_AND_VERIFIED、Schema9、WAL、checkpoint busy/log/checkpointed均0）及当前不存在/零长度WAL。绝不对原库运行checkpoint、initialize、stop、迁移、修复或journal完成/重绑。

实证 `/tmp/m61-continuation-audit/sqlite-probe/evidence.json`：有已提交WAL时普通mode=ro可读到行，immutable=1却静默漏行；其PRAGMA journal_mode返回delete。已封存/无WAL源header字节18/19为2/2，immutable readonly Backup API能完整备份到WAL目标。因此：

- 非空WAL/rollback journal =>拒绝，不静默忽略、不写父checkpoint。
- 对已封存且当前WAL为空的父用mode=ro&immutable=1；以原header2/2+封存证据验证父WAL，不拿immutable pragma=delete误判。
- Backup API是逻辑快照，文件SHA可不同，不能只用字节相等代替版本/数据检查。
- 目标fresh空目录先绑定token、独占目标文件，SQLite Backup API写target，文件fsync；journal独占复制原字节+fsync；Linux目录fsync，Windows明确没有目录屏障。
- 检查源before/after SHA（含现存WAL/SHM状态和外部控制/包metadata）及祖先身份；任何变化拒绝并保留新失败现场。
- 检查源/目标integrity、FK、FTS、精确版本链和receipt元数据、journal哈希链/binding，任何pending intent直接拒绝，不在克隆中“修好”后声称在线已完成。
- 不调用RecoveryManager；正式恢复激活仍关闭。此操作仅限合成M6私有诊断副本，不能推广为跨设备正式恢复或独立新鲜度证明。

## 已实现实验API（38项隔离专项通过）

`inspect_parent(parent_run)->ParentEvidence`：解析原manifest/files、两组sequence、9wire、summary，核对5completed/6failedcalls0及未来未执行；核Schema9/版本/回执/journal。读取控制started/finished、source package manifest和delivery receipt。不存在的来源metadata保留gaps/verifiedFalse供离线诊断，不按今天的库推造过去版本；若提供但矛盾则拒绝。属性返回副本，repr不带正文/路径。

`clone_parent(evidence,target_db,storage_factory=Storage.for_synthetic_test)->ParentClone`：fresh empty绑定、readonly sealed Backup、journal原字节、前后父anchor一致性，返回store/token和无正文report。发生异常保留不完整目标，重跑拒绝目标非空。clone.report.eligible_for_paid_continuation始终False。

记录只能证明本地合作式artifact一致性，不证明DeepSeek计费、全信任域新鲜度或物理SSD掉电。源metadata不完整和test_double_parent均不能取得真实调用资格。

## 后续28 runner的最小插入点（未实现）

- 新continuation profile/config，沿用NativeBackend，open(cases=28)、max_calls28、SDK重试0，不创建DeepSeek HTTP客户端。
- preflight产生parent anchor+M61 ID+准确断点与28预算清单；run重验同一anchor及明确诊断修复门，再创建独立exec快照。
- 新.started使用O_EXCL并fsync，在任何backend请求前写入；记录parent campaign、parent anchor、consumed9、local cap28/global cap37、ordinal6..10+组2 1..10。finished仅表示流程退出，不替代模型质量。
- `_turn`允许独立message ID注入，保留旧failed6，不重放前5；`previous`从父已完成真实5record初始化。读取旧历史仍经D2筛选，不强灌所有5reply或旧事实。
- NativeBackend保留独立请求序号1..28，交接记录增加global ordinal9+n；每次wire reserved/response received分开保存，任何未知/失败停止，无补跑。
- seq1 restart-before9复用新绑定token，seq2新空数据库按原业务流程；无需复制旧第二组未初始化数据。
- manifest/summary区分parent9、continuation local<=28、global<=37，不用未来计划值冒充真实usage；完整证据链保留实际上下文、原始回复、落库/版本变化。

## 对抗测试与验收

独立测试文件最终38 passed、0 failed、0 skipped（6.66秒），Ruff与format通过。使用使用明确test_double_parent+0真实API构造5完成/第6调用前失败，不模拟成真实provider成功；必须包括：完整clone、corrected旧revision合法、原失败event保留、unknown metadata、hash/chain/binding错误、非空WAL、来源并发变化、精确receipt不符、wire重复/未知、后续偷偷执行、目标非空/目录scope、O_EXCL并发、不完整复制/fsync失败保留、readonly源before-after恒等、属性副本与脱敏错误。

最终代码冻结：parent_snapshot.py SHA256 fdeafcb2a987dea939dee851d7645ae0d70e1accf5ac8390fef95dce2923171e；test_m61_parent_snapshot.py SHA256 486e5e33f36d41626e231b9191121cbaf1c04ed905117e7708eb2fcdf87b0c59。真实父快照/精确异常复现、Windows物理机/SSD掉电、28个真实请求及最终质量均未验证。root应将诊断与continuation执行分成明确门，不能因模块测试通过消耗剩余额度。

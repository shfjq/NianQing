# M6.1 Windows 能力边界

M6.1 最终源码为 `2d4bd579491f1cea2e05b1236fbc06c501d44d40`（C2），已冻结并推送；本地全量 3318 passed、0 failed、0 errors、0 skipped，844.19 秒，320 份 Python 源码前后摘要完全一致。原生 Windows/Linux CI 与 Plugin #82 已通过；20e3 中间源码不进入正式包。本次是原现场的只读检查和私有离线快照诊断，不是生产恢复激活或模型调用授权。生产保持 v0.6.0a41 / Schema 9，原人格、QQ 与既定关闭状态不改；Codex 真实模型调用 0。

## 持久化策略不扩大

`production-strict-v1` 继续是生产 `Storage` / `PrivacyJournal` 默认。Windows 没有已验证的父目录项刷新屏障时，以 `directory_durability_unavailable` 在 SQLite 连接/初始化和 journal 写入副作用之前拒绝。只读诊断不取得原库写权限；POSIX 原文件 fsync、link/replace、目录 fd/fsync 顺序与错误拒绝保留。RecoveryManager 仍严格，不因本次快照具备正式恢复资格。

`synthetic-windows-file-sync-v1` 只在**全新空目录**中通过实例 factory 为准确一份合成数据库及默认 journal 绑定策略和目录身份。M6.1 先绑定 token，再用 SQLite Backup API 写入新库并复制核验后的 journal；不是对已经存在的任意库补签 token。没有 Settings、环境变量或全局放宽开关。

| 能力 | Windows 合成诊断 |
| --- | --- |
| 临时文件独占创建 | `O_CREAT/O_EXCL`，不覆盖已有文件 |
| 文件数据刷新 | flush＋`os.fsync`，逐项记录实际 attempted/succeeded |
| 初始发布 | 同目录 `os.rename`，原生语义拒绝覆盖已有目标 |
| 完整文件替换 | 同目录 `os.replace`；失败不降级 |
| 目录项持久化 | `directory_sync=false`、`directory_durability=unavailable` |

此表是原持久化策略的边界，不表示每一次诊断已执行了表内所有操作。`persistence_report` 的能力声明与实际操作计数分开；硬件掉电及 Windows ACL 验证均为 false。文件 fsync 成功、完整旧/新文档可见、进程退出与 SSD 断电是不同证据，不提供目录完全持久化、owner-only ACL、UNC/SMB、所有文件系统或硬件保证。

## 原现场只读要求

仅对已封存、checkpoint 为零、无非空 WAL / pending / 未完成事务且证据一致的 parent 使用 `mode=ro&immutable=1` 与 SQLite Backup API。读前、读后核对 manifest、wire、控制及文件锚点；原数据发生变化则拒绝。源库 immutable 的前提必须先被核验，不能在活跃 WAL 上直接忽略 WAL 读取。

原主库、journal、失败事件、一次性标记和回执都不修改。快照保持 journal 字节与绑定；SQLite Backup 是逻辑复制，目标主库字节可能不同，不能据此补写原 manifest。未完成新快照隔离保留，不复用为下次“干净”现场。

## 零网络与实机资格

诊断子进程在 Windows 先创建原生事件循环，再安装严格网络审计门；其后 loopback 连接和 DNS 仍明确拒绝，插件不读取 Provider 配置或凭据。这个局部测试初始化顺序不改变生产网络权限。没有付费探针、备用模型、自动重试或 WSL 替代验收。

20e3 中间源码的原生 CI [run 47123297392（#9）](https://github.com/shfjq/NianQing/actions/runs/47123297392) 在 Windows/Linux 各 248 项通过，但其后完整回归出现 1 项隐私对账失败。C2 原生 CI [run 47128886263（#10）](https://github.com/shfjq/NianQing/actions/runs/47128886263) 已独立 SUCCESS：Windows Python 3.12.10 与 Linux Python 3.12.16 各 249 tests、0 failed、0 errors、0 skipped，模型 0；没有沿用中间源结果补签。C2 Plugin #82 实际总 3318 项、3317 passed、0 failed、0 errors、1 skipped，与本地无跳过的全量分别保留。Hosted CI 不等同于 DSH 原场景、设备、Portable、ACL 或 SSD 掉电资格。

下载器草案只在 Linux PowerShell 7.7 离线夹具取得 20/20 通过，不是 Windows PowerShell 5.1 验证。最终包与脚本封存后的校验在仓库 baselines 独立记录，不外推新的平台资格。

新增观测的独立 audit 类别曾改变隐私证明 watermark；最小修复仅将 validated 五字段写入既有 `model` 类别的 `chat_failure_diagnostics_v1` 单键封装，原 terminal outcome 仍在同一事务最后写入。privacy_proof、reconciliation、journal 校验字节未改，没有新增类别豁免或删除旧日志。跨平台 proof 测试使用显式 synthetic 新库，Windows 生产默认严格拒写不变，不能用生产 fixture 伪造 Windows 通过。

若中间 20e3 曾运行留下独立类别日志，不回写、不删除、不补豁免；已有 `online_uncommitted_state_unverified` / pending 继续保守拒绝，单独人工复核，不通过新交付清理现场。

DSH 继续使用已有 Python 3.12 / AstrBot 4.29.4，不要求降级补丁版本。README 提供诊断前自动零调用 runtime 检查并保存私有 `staging/runtime.json`，失败以退出码 2 停止；这是手册前置条件，诊断 CLI 自身尚未强制版本。错误版本的重放异常不能记作原 M6 根因，付费入口仍独立硬拒绝。

原报告及旧失败目录保留，不删除、不重置、不迁移、不重绑。失败时保存现有诊断资料并直接反馈，不修改安全门或公开私人运行材料。

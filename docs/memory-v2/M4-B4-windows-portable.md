# M4-B4 Windows / SQLite / Portable 评估

2026-11-23 UTC；基线 `beb0f61`，v0.6.0a37 / Schema 9。本轮只新增独立实验、测试、手动 CI 及文档。**Linux 合成测试通过；Windows 与便携 SSD 尚未实测，不能承诺直接插盘可用。** 没有改生产 Storage、schema、配置、检查点协议或恢复激活行为。

## 已取得的证据

[Linux 报告](../../experiments/memory_m4b4/portable/linux-synthetic.json) 记录精确 Python/SQLite/OS 和编译选项；14 个案例 PASS，独立 pytest 共 16 项通过。复现、CI 入口及逐案例边界见 [README](../../experiments/memory_m4b4/portable/README.md)。`Storage` 是实际 Schema9 类，实验直接复用它及 MemoryStore、PrivacyJournal、RecoveryManager；未以替身实现推导可移植性。

| 层级 | 当前状态 | 可以据此声称 |
| --- | --- | --- |
| Linux 本地真 SQLite / 真 Schema9 API，合成临时数据 | PASS | 这些合成案例的观测行为成立 |
| 只读 URI、损坏头、页上限/ENOSPC 注入 | PASS（各自限定范围） | 识别或拒绝相应注入；不是物理介质故障测试 |
| windows-2022 / windows-latest 托管 runner | NOT_RUN | 只有待执行配置；尚无 run URL/artifact |
| Windows 10 实机、Windows 11 实机 | NOT_VERIFIED | Server runner 通过也不能替代这两项 |
| 实际 USB/NVMe/SATA 便携 SSD、NTFS/exFAT、线缆/桥接芯片 | NOT_VERIFIED | 无设备资格、安全等级或寿命保证 |
| 物理掉电/拔盘、跨两台 Windows 主机迁移、盘符改变 | NOT_VERIFIED | 子进程退出不覆盖这些情况 |
| 外部可信根、跨设备防全盘回滚与正式恢复 activate | NOT_VERIFIED / activate 关闭 | 当前合成检查点不是已部署的便携信任服务 |

## Windows 的具体阻塞候选

`privacy_journal.PrivacyJournal._write` 先写临时文件、file fsync，再以 link/replace 发布，最后对父目录 `os.open(..., O_RDONLY | getattr(O_DIRECTORY, 0))` 和 fsync。`recovery._json_file` 及恢复封存也使用目录 fsync。Windows 没有同等 POSIX 目录打开语义可直接假定；Microsoft 的 CreateFileW 文档明确要求以 `FILE_FLAG_BACKUP_SEMANTICS` 取得目录句柄 [W1]。因此真 Storage 初始化中的 journal 建立、备份 manifest 与恢复封存都是首批兼容风险。**这是源码审查发现的候选缺口，还没有真实 Windows 错误码；不能写成 Windows 实测失败或已经修复。**

实验单独测该原语，也单独测不依赖 journal 的 SQLite 基础路径；随后仍使用原始生产 API，不跳过目录 fsync、不打 Windows shim、不用 xfail 抹去失败。如果 runner 失败，应保留原始步骤和脱敏错误类型，把后续不可运行部分视为受阻，而非已验证成功。未来若单独实施持久化后端，必须论证 Windows 文件创建/替换、目录元数据持久化、失败清理和掉电后可识别状态，再做独立评审；不能用“忽略 fsync 例外”获得绿色 CI。

其他未决点：

- Python 的 mode `0o600/0o700` 不能直接视作 Windows DACL 保密保证；link、reparse point、重命名和被杀毒/索引进程占用时的行为须分别测试。NTFS 与 exFAT 的能力不能相互推定。
- 短路径中的中文、空格和非 BMP 字符通过，仅说明当前合成路径。长路径需要系统与应用 opt-in [W2]，还须覆盖嵌入 Python、宿主及媒体 SDK；当前没有更改注册表/manifest，没有 UNC/网络盘支持声明。
- SQLite 自己的 Windows VFS 使用 LockFileEx/FlushFileBuffers [S3]，不能据此证明 Python 写 journal 的持久化路径正确。操作系统 flush [W3]、SQLite FULL 同步及成功返回，也不是具体 USB 桥/SSD 的实测掉电证书。
- `privacy_proof` 的文件实例/inode 证明不等于可跨主机沿用的 dataset 身份；不要直接复制库后重写 audit/journal 绑定来强行通过启动。

## SQLite 模式、并发、备份与故障

现有 Storage 对新空库本来就设 WAL；本轮没有新增生产 WAL 开关。实验只在临时库明确比较 DELETE/WAL、读已提交和单 writer 的 SQLITE_BUSY，记录真实观察模式。8 个并发 writer 通过真 Storage 的事件写入，reader 通过真 MemoryStore 召回；这不扩大 journal 的多进程写入合同。

SQLite 官方 WAL 源码描述按提交 frame 取得一致快照，并要求同机共享内存；网络文件系统不在该保证内 [S2]。未来便携库应先限本机直接挂载卷、单活动进程；盘符/USB 连接不是跨主机并发协议。不能把 WAL/SHM 省略后直接复制正在写的主文件当成完整备份。

当前 `Storage.backup` 使用 SQLite backup API；真 RecoveryManager 在另一连接取得写锁后调用，避免对同一活跃 write transaction 执行 backup 的 BUSY 风险 [S1]。实验保留 WAL 中的已提交记录并验证备份包含它，检查 Schema9、外键、版本/读取账本与 FTS 一致性。登记备份通过 manifest/digest/journal 验证，删除后旧 checkpoint 被拒绝，当前合成 checkpoint 可使删除重放到新隔离副本，preflight 返回 `activation_enabled=False`，Storage 仍拒绝启动带 quarantine marker 的候选。

崩溃案例只对合成库启动子进程：未 commit 即退出不留下审计写入，commit 后丢失应用回执仍保留一次写入。空间不足由 `max_page_count` 和 journal open 的 mock ENOSPC 分别注入；只读用 SQLite `mode=ro`，损坏只改新临时备份头。没有填满任何真实磁盘、拔盘、损坏设备或删除用户数据。不同注入互不冒充真实介质资格。

## Portable 信任边界继续保持

遵守已冻结的 [Phase 1 协议](trusted-checkpoint-phase1-protocol.md)、[交接](trusted-checkpoint-phase1-handoff.md) 和 [架构](trusted-checkpoint-architecture.md)。全回滚域包含 SSD 上的软件/运行时、主库/WAL/SHM、privacy journal、checkpoint 缓存、配置、凭据密文、任务和日志；同盘文件不能互相证明“最新”。测试中保留的 Python checkpoint 副本只模拟可信调用方，不构成外部云锚点或独立硬件。

哈希链和备份摘要可以校验所提供 head 的一致性，无法单凭同盘旧镜像证明 freshness；最新可信 journal/删除重放证据丢失时也不能从摘要复原。正式 activate 仍关闭，全 writer 覆盖与外部根未落实。没有网络且没有合格独立硬件时，严格离线边界仍是无私人状态的诊断壳：不读取/解锁角色状态，不调用模型/QQ，不以本地推理或缓存替代新鲜度。该边界是未来准入要求，不宣称当前明文 SQLite 已自动实施全局解锁门。

Windows TPM/普通 DPAPI 是本机辅助，不是跨电脑唯一解锁或检查点根。两台主机的 TPM 不是同一个单调域，普通安全密钥也不自动具有原子、抗回滚 checkpoint 寄存器能力。本轮没有写入 TPM/NV、购买硬件或修改冻结协议。

## 下一步执行与采购

手动 CI 每次只选一个 runner，`contents: read`、15 分钟超时、合成 artifact，无模型、QQ 或 secrets；当前账户额度/实际价格未核验，不自动触发。具体入口及分钟范围见 README。执行后由根负责人核验真实 run URL/SHA/artifact，再更新 Windows CI 状态。Windows Server 评估通过后，仍须借用已有 Windows 10/11 机器和自有空白测试介质分别覆盖卷格式、盘符/迁移、锁、恢复隔离及安全移除；物理故障只能在之后明确授权的专用可丢弃介质上设计。

目前首要缺口是软件可移植性和真实证据，**没有必要先采购**。后续仅在已有设备无法覆盖明确场景、且得到具体预算时考虑补齐；不给未经实证的型号、抗掉电/安全等级、TPM/安全元件资格或总价保证。

## 官方来源与获取状态

固定源、SHA-256、字节数及定位见 [official-sources.json](../../experiments/memory_m4b4/portable/official-sources.json)。本轮在既有允许域上成功读取官方公开 GitHub 镜像，未新增域授权；canonical learn.microsoft.com/sqlite.org 未直接取得（普通 sandbox 的 curl 代理连接失败），不写成官网已现场核验。SQLite master 引用是源码论证材料，不等于本机 Python 链接的 SQLite 版本。

| ID | 核实的官方资料 | 用途 |
| --- | --- | --- |
| W1 | [Microsoft CreateFileW 固定源](https://github.com/MicrosoftDocs/sdk-api/blob/656e9656bfaef34dd29cd7ee9e1146aec17e924c/sdk-api-src/content/fileapi/nf-fileapi-createfilew.md) | 目录句柄、共享及 Unicode 路径语义 |
| W2 | [Microsoft 最大路径长度固定源](https://github.com/MicrosoftDocs/win32/blob/bc82a65f74ef2c4f2f44a3d7db5f7cfebfdc3583/desktop-src/FileIO/maximum-file-path-limitation.md) | Windows 长路径 opt-in |
| W3 | [Microsoft 缓冲 IO flush 固定源](https://github.com/MicrosoftDocs/win32/blob/bc82a65f74ef2c4f2f44a3d7db5f7cfebfdc3583/desktop-src/FileIO/flushing-system-buffered-i-o-data-to-disk.md) | 操作系统缓冲和显式 flush |
| S1 | [SQLite backup.c](https://github.com/sqlite/sqlite/blob/d8371154c887fc190d0d11efc5ec221916fb8911/src/backup.c) | source 写事务的 BUSY 及备份读事务 |
| S2 | [SQLite wal.c](https://github.com/sqlite/sqlite/blob/d8371154c887fc190d0d11efc5ec221916fb8911/src/wal.c) | 提交快照、同机共享内存限制 |
| S3 | [SQLite os_win.c](https://github.com/sqlite/sqlite/blob/d8371154c887fc190d0d11efc5ec221916fb8911/src/os_win.c) | Windows VFS 锁/flush，不能替代 journal 后端 |

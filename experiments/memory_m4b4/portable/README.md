# M4-B4 Windows / SQLite / Portable 独立评估

基线 `beb0f61`，v0.6.0a37 / Schema 9。`probe.py` 只分配合成临时目录，不接受现有库、设备或 SSD 路径。实际生产类名是 `nianqing.storage.Storage`（`SCHEMA_VERSION=9`）；本实验没有复制一个自称 Schema9Storage 的替身。

本地证据：[linux-synthetic.json](linux-synthetic.json)。14 个案例 PASS；[pytest](../../../tests/test_m4b4_portable.py) 另含两个证据边界/错误脱敏检查，共 16 项通过。这个结果只覆盖 Linux 合成案例；Windows CI 为 **NOT_RUN**，Windows 10/11 实机、物理便携 SSD、物理掉电、跨设备新鲜度均 **NOT_VERIFIED**。`production_ready` 始终为 false。

## 复现

在仓库根目录使用已提供的精确 Linux 环境：

```bash
LD_LIBRARY_PATH=/workspace/.nianqing-python/3.12.16-actions/lib \
  /workspace/.nianqing-m4b3-31216/bin/python -m pytest -q tests/test_m4b4_portable.py
LD_LIBRARY_PATH=/workspace/.nianqing-python/3.12.16-actions/lib \
  /workspace/.nianqing-m4b3-31216/bin/python -m experiments.memory_m4b4.portable.probe \
  --output /tmp/m4b4-portable-new-evidence.json
```

报告必须使用新路径，已有报告不会被覆盖。案例自己的库、journal、WAL/SHM、备份和损坏副本都在各自 `TemporaryDirectory` 中；退出后只清理这些临时文件。报告保留运行 Python/SQLite 版本、编译选项、OS 及逐案例结果，不包含合成正文、绝对路径或任意异常字符串。elapsed_seconds 是运行诊断，不是性能基准。

本机普通 sandbox 的 `asyncio.to_thread` 完成后事件循环唤醒停滞，faulthandler 显示主线程停在 selector、worker 空闲。已终止对应实验进程，并在获准外层执行相同本地合成命令后得到结果；这不是 Windows 或 SQLite 死锁证据。不要让挂起进程继续占用资源后重复开跑。

Windows 手动复现不需要 AstrBot integration extra：

```powershell
python -m pip install uv==0.13.4
uv sync --frozen
uv run --frozen --no-sync python -m experiments.memory_m4b4.portable.probe --output test-results/portable-new.json
uv run --frozen --no-sync pytest -q tests/test_m4b4_portable.py --junitxml=test-results/portable.xml
```

## Windows CI 入口及证据准入

[隔离 workflow](../../../.github/workflows/m4b4-windows.yml) 只有 `workflow_dispatch`，不随 push/PR 自动执行，也不改变原 `tests.yml`。每次只选择 `windows-2022` 或 `windows-latest` 一个 runner，默认前者。无矩阵、无 secrets、`contents: read`、15 分钟 job 超时，不下载模型，不运行 QQ，不修改生产开关。

推送后由根负责人先核验账户的 Windows 分钟可用额、适用费率和预算，再从 Actions 手动执行，或在已认证 GitHub CLI 中执行：

```bash
gh workflow run m4b4-windows.yml --ref <reviewed-branch> -f runner=windows-2022
```

第二个标签需要另一次有意发起。配置的 job 运行上界是单次 15 分钟、两次合计 30 分钟；这不是账单美元报价或平台计费硬封顶。当前未取得实际账户额度/价格，没有运行这条命令。不能仅凭 push、workflow 文件存在或 runner 标签，把 NOT_RUN 改成通过。

每次保留 `m4b4-portable-<runner>` artifact（JSON/JUnit，含失败，保留 7 天）。根负责人核验真实 run URL、代码 SHA、runner 实际 Windows build、Python/SQLite 版本、case 结果与 job conclusion；记录失败首先发生于 SQLite、journal 还是 recovery。失败步骤不会被 `continue-on-error`/`xfail` 掩盖。Windows Server runner 与 Windows 10/11 物理机器分别验收。

## 案例与限制

| 案例 | 验证对象 | 证据边界 |
| --- | --- | --- |
| directory_fsync | 当前 journal/recovery 所需的文件及目录 fsync 原语 | 不代表控制器/设备真的抗掉电 |
| sqlite_platform_basics | 独立 SQLite 的 Unicode/空格路径、FTS5、DELETE/WAL | 不受应用 journal 初始化失败遮蔽；不证明 Schema9 可启动 |
| unicode_schema9 | 真 Storage 初始化、MemoryStore 写入/召回、私群 ACL、journal verify | 短 Unicode 路径；长路径、UNC、驱动器换盘符未验证 |
| concurrent_schema9 | 真 Storage 的 8 个 writer 与 MemoryStore 的 8 个 reader | 单进程线程并发，不证明多个 journal writer 进程受支持 |
| delete_lock / wal_lock | 真 Storage 连接的读已提交、SQLITE_BUSY、释放后可写 | 仅临时库切换 journal mode；没有生产调优 |
| uncommitted / committed_process_exit | 子进程 `os._exit(83)` 前后事务及全 Schema9 完整性 | 进程崩溃注入，不能叫物理断电/拔盘 |
| wal_backup | `Storage.backup` 包含尚在 WAL 的已提交记录 | 不直接复制活主库；此为合成一致性案例 |
| managed_quarantine | 真 RecoveryManager 登记备份、拒绝 stale checkpoint、重放删除、preflight、禁止初始化候选 | checkpoint 是测试保留的副本，没有外部 freshness 服务，activate 仍关闭 |
| readonly_uri | SQLite URI `mode=ro` 的 SQLITE_READONLY | 真实只读连接，不代表 Windows ACL/只读介质验收 |
| corrupt_copy | 临时备份头被主动改坏后报 SQLITE_NOTADB | 注入损坏，非 SSD 坏块 |
| sqlite_full | `max_page_count` 触发 SQLITE_FULL 并回滚 | 数据库页数上限模拟，没有填满卷 |
| journal_enospc | mock journal 临时文件 open 抛 ENOSPC，旧 journal 不变 | 显式 IO 注入，没有制造磁盘故障 |

官方资料的固定 revision、SHA-256 与实际获取状态见 [official-sources.json](official-sources.json)。完整判断见 [Windows/Portable 评估](../../../docs/memory-v2/M4-B4-windows-portable.md) 与 [QQ 可替换性复核](../../../docs/memory-v2/M4-B4-transport-review.md)。

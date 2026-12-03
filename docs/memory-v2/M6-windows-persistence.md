# M6 Windows 原生持久化兼容契约

2026-12-03。起始交付 `f348c82f6eead1a18642adb731cf279371a51334`，业务仍v0.6.0a41 / Schema9 / AstrBot4.29.4。本次是正式源码修复与零模型调用的兼容验收，不是DSH副本补丁、Schema迁移或生产Windows资格通过。

## 根因与失败状态

旧 `privacy_journal._write` 完成文件fsync和日志发布后，无条件 `os.open(parent, O_RDONLY | O_DIRECTORY)`、`os.fsync(parent_fd)`。Windows目录打开拒绝时，日志可能已经发布，而SQLite初始化事务回滚到Schema0。原M6封存随后把这个状态和不支持的Schema/WAL合并为 `M6_STATE_DATABASE_NOT_COMPATIBLE`，掩盖了初始化根因。不是DeepSeek调用失败。

已发布但未绑定的旧日志必须保留，现有 `privacy_unbound_journal_requires_review` 拒绝不取消；不自动删除日志、重绑、重置数据库或清空旧失败目录。DSH用新交付Commit的独立目录预检，旧现场继续保存。

## 分层能力与两种策略

| 层次 | POSIX后端 | Windows后端 | 保证边界 |
| --- | --- | --- | --- |
| 临时文件独占创建 | O_CREAT/O_EXCL，0o600 | O_CREAT/O_EXCL/O_BINARY | 失败不继续，不覆盖已有文件 |
| 文件数据刷新 | flush + os.fsync | flush + os.fsync（CPython调用CRT提交） | 成功调用被计数，不等于SSD硬件断电证明 |
| 初始发布，不替换已有目标 | 同目录os.link，随后移除临时名字 | 同目录os.rename，Windows原生拒绝已有目标 | 不使用检查后覆盖、copy/delete或跨卷回退 |
| 完整文件替换 | 同目录os.replace | 同目录os.replace | 观察完整旧/新版本的可见性；不伪装目录持久化 |
| 父目录项刷新 | 原目录fd + fsync，任何错误均失败 | 当前实现无经验证的等价屏障 | Windows明确声明缺失，不吞掉PermissionError |

Python官方语义及实现参考：[os.rename/fsync文档源码](https://github.com/python/cpython/blob/v3.12.10/Doc/library/os.rst)、[Windows rename实现](https://github.com/python/cpython/blob/v3.12.10/Modules/posixmodule.c)。API声明、当前文件系统成功操作和硬件故障保证是三种不同证据。Windows同目录发布/替换的本次资格只限实际测试过的文件系统；不外推到UNC/SMB、FAT/exFAT或所有SSD。0o600/0o700不构成Windows owner-only ACL认证。

`production-strict-v1` 为正式 `Storage` 和 `PrivacyJournal` 的默认策略。Windows当前缺目录屏障时，`PersistenceUnavailable.code=directory_durability_unavailable` 在SQLite连接/初始化和日志写入副作用前拒绝；不会先发布再谎报成功。独立日志只读诊断仍可加载、校验，不能因此取得写权限。Linux原file fsync、link/replace、directory fsync顺序保留，EIO/EACCES/ENOSPC等错误不降级。

`synthetic-windows-file-sync-v1` 只供显式合成隔离测试。不可变策略由 `Storage.for_synthetic_test` 在新建空目录中绑定**一份准确数据库及默认privacy journal路径**和目录身份；不能改用于别的库、重解析路径或非空生产目录。每个Storage和它产生的日志句柄沿用同一策略；计划内插件重建可复用同一token。没有全局变量/环境/Settings开关，原生产实例不会继承该策略。它不是对抗能修改Python源码的恶意操作员的不可伪造凭据。

M6只在隔离插件实例绑定正式 `_make_storage` 依赖入口，并从实际宿主模块取得Storage，避免动态导入产生的类身份混淆；不改AstrBot/QQ驱动、记忆、人格或模型模块。默认M6配置仍strict，只有本次专属授权Profile显式选择合成策略。对话语料及37次调用授权指纹不变，环境策略另有指纹并记录。

`persistence_report` 分开记录原语声明、每种操作实际attempted/succeeded计数、平台、策略与目录能力；`hardware_power_loss_verified=false`、`windows_acl_verified=false`。Windows合成测试允许的缺口只有已声明的目录屏障，任何文件刷新/发布/替换/路径检查失败仍拒绝，不自动换策略。原RecoveryManager目录持久化拒绝与正式恢复关闭状态不变。

## M6 准备检查与记录

原命令默认strict。Windows合成零调用准备须显式：

```text
python -m experiments.memory_m6 prepare --plan minimum --persistence-profile synthetic-windows-file-sync-v1 --output <全新隔离目录>
```

每次初始化独立核对SQLite Schema9、WAL、隐私日志格式/绑定及所选能力策略，记录实际能力与阶段。错误分别为 `M6_SCHEMA_UNSUPPORTED`、`M6_WAL_INCOMPATIBLE`、`M6_JOURNAL_UNAVAILABLE`、`M6_PERSISTENCE_LEVEL_NOT_ALLOWED`、`M6_INITIALIZATION_INCOMPLETE`；原生目录能力缺失保留 `directory_durability_unavailable`。初始化失败时仅以只读SQLite作附加诊断，不运行checkpoint或生成“完整封存”摘要，不能覆盖primary_failure。Schema0由上游失败产生时，不再误归类为Schema升级问题。

本轮DSH先只做零调用Windows预检；源代码中的既有37次对话入口和上限保留，但本次修复、下载或测试不自动消耗模型额度。模型真实效果、Windows实机/SSD与断电仍独立待验收。

## 自动化验收与剩余边界

新增23项原生文件/数据库契约与12项M6诊断测试，Linux联合35项通过；含真实子进程在发布前/后退出、读取完整旧/新文档以及保留未完成临时状态，不把进程退出测试当作物理断电。原隐私/恢复/版本/迁移162项通过。固定源码64e8cf的最终本地完整回归3103 passed、0 failed、0 skipped（750.67秒），309份Python前后冻结；Hosted原生run47102810847 Windows3.12.10/Linux3.12.16各35通过、0失败/跳过。独立完整CI #78失败仅有exit1，仍保留并新增只读JUnit诊断，不宣称其根因或修复。[全部原始记录](baselines/M6-windows/README.md)分开说明。

原生CI独立运行Windows和Linux，不跳过既有失败测试或放宽断言。官方Actions版本清单当前3.12.16仅提供Linux/rhel，Windows原生使用可用3.12.10；不要求DSH降级其已有Python。记录实际Python、SQLite和临时卷文件系统，Windows Hosted CI成功不等于DSH Win10/11、Portable、ACL或SSD掉电认证。

固定源码64e8cf、固定交付227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc已更新 `handoff/dsh/M6/` 的固定源Commit、README、平台限制、测试报告、manifest、全部摘要及ZIP。旧公开提交和失败材料保留；不自动运行真实请求、正式恢复或后续阶段。

DSH固定自动获取与零调用停止规则见[完整指令](M6-windows-DSH-command.md)。

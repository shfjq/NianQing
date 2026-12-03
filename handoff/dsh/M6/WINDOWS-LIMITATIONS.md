# Windows 持久化能力与限制

本次正式源码修复将持久化能力和合成评估策略分开。它不是在 DSH 副本中跳过错误，也不是 Schema 迁移。业务仍为 v0.6.0a41 / Schema 9；Codex 真实模型调用为 0。

## 默认生产策略仍严格拒绝

`production-strict-v1` 是 `Storage`、`PrivacyJournal` 及普通 M6 的默认策略。当前 Windows 后端没有已验证的父目录项刷新屏障，因此以 `directory_durability_unavailable` 在 SQLite 连接/初始化及 journal 写入副作用前拒绝。不得先发布日志，再把缺失目录屏障记作成功。只读 journal 诊断不授予写权限。

POSIX 保持文件 fsync、同目录 link/replace、父目录 fd/fsync 原顺序；EIO、EACCES、ENOSPC 等错误不降级。RecoveryManager 的严格目录持久化要求及正式恢复边界不变。

## 只供本次合成隔离数据的显式策略

`synthetic-windows-file-sync-v1` 必须显式选择，由 `Storage.for_synthetic_test` 在新建空目录中为**一份精确数据库和默认 privacy journal 路径**绑定不可变实例策略及目录身份。每条 M6 序列各有自己的绑定；计划内插件重建可沿用同一 token，不能换库、自定义 journal、重解析目录或套用非空生产目录。

这不是 Settings、环境变量或全局开关；只通过隔离插件的 `_make_storage` 实例依赖入口传递，不修改生产 Provider、权限、来源、版本或提交检查。它防止受信代码意外误用，不宣称能抵御可修改 Python 源码的操作员。

| 操作 | POSIX | Windows 合成策略 |
| --- | --- | --- |
| 临时文件创建 | `O_CREAT/O_EXCL` | `O_CREAT/O_EXCL/O_BINARY` |
| 文件数据刷新 | flush＋`os.fsync` | flush＋`os.fsync`；CPython 调用 CRT 提交 |
| 初始发布，不覆盖目标 | 同目录 `os.link`，随后移除临时名字 | 同目录 `os.rename`，按 Windows 语义拒绝已有目标 |
| 完整文件替换 | 同目录 `os.replace` | 同目录 `os.replace` |
| 父目录项刷新 | fd＋fsync，失败拒绝 | **缺失，明确记录为 unavailable / false** |

没有检查后覆盖、copy/delete 或跨卷回退。唯一获准缺口是已声明的 Windows 目录屏障；文件刷新、独占创建、发布、替换、路径或其他检查失败仍拒绝，不能自动换策略。

## 记录能证明什么

`persistence_report` 分开记录策略、平台、原语能力声明、每项操作的 attempted/succeeded、目录能力。`directory_sync=false` 不是一次成功的目录刷新；`hardware_power_loss_verified=false`、`windows_acl_verified=false` 必须保持。

初始化分别检查 Schema 9、WAL、journal 格式/绑定及策略；失败保留 `primary_failure` 和阶段。Schema 0 可能是上游初始化失败的结果，不能据此自动迁移。失败仅做只读附加诊断，不 checkpoint、不生成“完整封存”摘要，不覆盖首个原因。

操作成功、完整旧/新文档可见、进程退出重开、宿主 CI 和硬件掉电是不同证据。本次不提供目录完全持久化、Windows owner-only ACL、所有文件系统或 SSD 断电保证。`0o600/0o700` 不能认证 Windows ACL；不外推到 UNC/SMB、FAT/exFAT 或其他未测卷。目录须为受控本地私有路径；链接/reparse 检查不构成对抗恶意并发换路径的保证。

## DSH 本轮边界

只执行 [README](README.md) 的原生 Windows 零调用预检，明确传入 `--persistence-profile synthetic-windows-file-sync-v1`，完成后停止。授权 JSON 虽保留既有 37 次字段，本次修复、下载和预检不自动执行模型。

旧 `f348c82f6eead1a18642adb731cf279371a51334` 失败目录和已发布未绑定 journal 原样保留；不删除、不重绑、不重置、不迁移。新交付使用新目录；旧模型请求若已发生或结果未知，先对账，不能重用 37 次额度。失败保留所有材料，不 monkeypatch、不跳过 fsync、不改生产源码、不用 WSL 冒充原生 Windows，通过项目直接通道回传脱敏原始记录。

固定源码 `64e8cf41a62b9e7d15931202a3f9f8830fe9365d` 的原生 CI [run 47102810847](https://github.com/shfjq/NianQing/actions/runs/47102810847) 已 `SUCCESS`：Windows Python 3.12.10（检查 `144240675600`）与 Linux Python 3.12.16（检查 `144240675362`）各 35 passed、0 failed、0 skipped。早次 Windows 5 项失败确认来自测试审计 hook 早于 Proactor 自管道创建；修复只提前创建原生 loop，hook 后连接/DNS 仍拒绝，生产网络权限不变。旧失败记录保留，完整本地回归仍为 `PENDING`。

当前官方 Actions 3.12.16 安装清单没有 Windows 对应构建，因此原生 Windows CI 使用可用的 3.12.10。这不要求 DSH 降级或替换现有 Python 3.12，也不把 Hosted CI 等同于其 Windows、Portable、ACL 或硬件资格。实际测试与待验收项见 [TEST-REPORT](TEST-REPORT.md)。

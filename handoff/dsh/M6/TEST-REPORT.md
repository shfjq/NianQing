# M6 Windows 持久化修复：测试报告

本报告只记软件/框架配合成数据的结果。**Codex 真实模型请求 0；DSH 本次预检和真实对话为 `PENDING_DSH_RESULT`，四维模型质量未评。** 固定源码为 `64e8cf41a62b9e7d15931202a3f9f8830fe9365d`，须与 README / manifest 一致；交付 Commit 单独记录。专项与完整回归有重叠，不能相加成新的总数。

## 已有实际观察

| 范围 | 实际结果 | 证据边界 |
| --- | --- | --- |
| Linux 持久化 / M6 诊断联合专项 | 35 passed | 23 项原生文件/数据库契约＋12 项 M6 诊断；不等于 Windows 结果 |
| 原隐私、恢复、版本、迁移专项 | 162 passed | 保留既有严格门；不证明 Windows 生产可写 |
| Linux 首次完整回归，测试 fixture 调整前 | 3103 passed，740.84 秒 | 是先前实跑记录；不能替代下方最终候选回归 |
| 早次原生 Windows 文件/数据库契约 | 23 passed | 仅此专项；不是整套 Windows / M6 通过 |
| 同次 Windows M6 诊断 | 5 项失败 | 失败发生于测试 fixture 创建 Windows Proactor loop 的 localhost socketpair，被零网络审计门阻止；实际 traceback / annotations 保留，不抹除失败 |

旧 journal 写入在文件发布后无条件打开并 fsync 父目录，Windows 拒绝后可能留下 journal 已发布、SQLite 初始化回滚为 Schema 0。原封存错误把初始化根因合并为 `M6_STATE_DATABASE_NOT_COMPATIBLE`。本次改为默认生产 Windows 在写入前严格拒绝，显式合成策略另行声明缺失目录屏障，按阶段保留初始化和封存诊断。

23 项原生专项覆盖实际文件创建、刷新、初始发布不覆盖、完整替换、独立 journal、精确路径绑定及错误拒绝，含子进程在发布前后退出的检查；不把子进程退出称为物理断电。M6 诊断核对默认 strict、显式策略、Schema/WAL/journal 分项结果和首个失败原因的保留。

## Windows fixture 的局部修复

5 项失败已由实际调用栈证实：测试 fixture 的网络审计 hook 在 Windows Proactor loopback 自管道所需的 socketpair 创建前启用，尚未进入被测插件业务。修复仅让测试 fixture 在加载插件及启用审计封锁前预创建原生操作系统事件循环，随后继续严格拒绝所有连接与 DNS；两项断言明确验证 hook 后 loopback 连接、DNS 仍被拒绝。没有放开生产网络权限、跳过测试或降低业务断言，早次失败 traceback / annotations 继续保留。

此 fixture 修复后的本地联合专项实际为 35 passed。原生 CI [run 47102810847](https://github.com/shfjq/NianQing/actions/runs/47102810847) 已 **SUCCESS**，Windows 与 Linux 分别实际运行 35 项，均 35 passed、0 failed、0 skipped；这不是沿用先前 23 项或 Linux 结果。最终本地完整回归已完成：3103 passed、0 failed、0 skipped，750.67 秒；309 份 Python 源码前后 SHA-256 完全一致。

## 最终候选验收状态

| 检查 | 状态 / 最终实际值 |
| --- | --- |
| 最终源码 Commit、校验前后是否一致 | `64e8cf41a62b9e7d15931202a3f9f8830fe9365d`；309 份 Python 文件前后摘要一致 |
| 最终 Linux 完整回归 | 3103 passed、0 failed、0 skipped；750.67 秒；Python 3.12.16；退出码 0 |
| 新原生 Windows 35 项 CI | SUCCESS；Python 3.12.10；检查 `144240675600`；35 passed、0 failed、0 skipped |
| 新 Ubuntu 原生专项 CI | SUCCESS；Python 3.12.16；检查 `144240675362`；35 passed、0 failed、0 skipped |
| 新 CI run / 检查及原始 artifact 摘要 | [run 47102810847](https://github.com/shfjq/NianQing/actions/runs/47102810847) SUCCESS；Windows artifact `15717365078`，SHA-256 `67db6681b637f0abb4f90327013611da23ac4ea25710fb7df31bf10b4ddaee02`；Linux artifact `15716650760`，SHA-256 `d55b7b164f4ff6b2608ac9a68390d7be00eac4b71226fb58f6b1e844918c23f9`。仅 API 元数据与检查注释已独立读取，未取得签名下载域中的原 artifact 内容 |
| 下载器 / format 2 / ZIP 完整性 | 同版下载器在草稿包上 17/17 离线反例通过；固定源码解压后 241 passed、0 failed、0 skipped（152.09 秒）。最终发布文件摘要、7 项容器检查及 17 项下载器复核以仓库 `docs/memory-v2/baselines/M6-windows/verification.json` 的实际记录为准 |
| DSH 原生 Windows 零调用预检 | PENDING_DSH_RESULT |
| M6 真实连续对话、usage、费用、四维人工质量 | PENDING_DSH_RESULT / NOT_REVIEWED |

3103 是业务源码冻结时的完整回归，含新专项，不与 35 / 162 / 241 重复相加。随后仅升级公开交付容器检查、下载器回归脚本和 CI 诊断，分别单独重核；未在全量测试运行时换包或改源码。

**完整 GitHub CI 的独立失败仍保留**：源码 64e8cf 的 Plugin checks [run 47102810840 / #78](https://github.com/shfjq/NianQing/actions/runs/47102810840) 失败，公开检查最初只有退出码 1，不能据此断言与本次 Windows 代码相关或已经修复。保留 jobs/annotations，并为后续运行补充只读 JUnit 有界诊断；后续 CI 状态须按实际运行单独报告，不抹去这次失败。Native 35 项成功和本地完整成功均不替代该记录。

## 平台与证据保存

官方 Actions 当前 Python 3.12.16 清单只有 Linux/rhel 构建，原生 Windows CI 使用可用 3.12.10，Ubuntu 使用 3.12.16；不是要求 DSH 降级现有 Python。CI 应记录实际 Python、SQLite 和临时卷文件系统；Hosted CI 通过也不替代 DSH 实机、ACL 或 SSD 掉电验证。

原始记录须保留：早次失败的 traceback / annotations、新旧 CI job 和 artifact、专项及全量 XML / 控制台摘要、源码校验、交付与文件摘要。公开交付只存非秘密软件证据；DSH 私有预检保留 receipt、staging、完整 preflight、合成库与 journal，经已有项目直接通道反馈，不让用户手工搬运。不能只返回绿色摘要、截图或删减后的成功记录；缺失项如实注明，不补造。

现有 SDK 的重试上限已经为 0，相关隔离零调用及原 SDK 测试用于验证该边界；本报告没有证据宣称修复了一个已证实的旧版重复请求问题。本轮不发连通性探针、不调用 pro、不启动 91 次方案，也不自动消耗既有 37 次模型授权。

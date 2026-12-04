# M6.2 Windows 与持久化能力边界

工具源码：`2e43e30458592e55880ef39363fe63f6a5726b37`。业务保持 v0.6.0a41 / Schema9，原人格、QQ 配置及 fusion/rank/compact/正式恢复关闭状态不改变。本轮不是生产恢复激活，不扩大 Windows 持久化保证。

## 数据库与 journal

`production-strict-v1` 仍是生产默认。Windows 尚无已验证的父目录项持久化屏障时，生产写入继续严格拒绝，不能捕获 PermissionError 后忽略，也不能用 Linux 的保证替换 Windows 声明。

本诊断复用已有 `synthetic-windows-file-sync-v1`，只对**全新空目录的一份准确合成克隆数据库及默认 journal**显式绑定。先建立绑定，再用 SQLite Backup API 写入新库和复制/核验 journal；不是对既有任意数据库补签。没有 Settings、环境变量或全局生产降级开关。

| 项目 | 本次可声明的能力 |
| --- | --- |
| 文件数据刷新 | 文件 flush/fsync 按实际操作报告，不等于硬件已经落盘 |
| 独占创建 | 新文件 CreateNew / O_EXCL，不覆盖旧现场 |
| 初始发布/原子替换 | 复用原平台实现；失败拒绝，不降级 |
| Windows 目录项持久化 | unavailable，directory_sync=false |
| 物理断电/SSD缓存刷新 | 未验证 |
| Windows owner-only ACL | 未验证，不把 POSIX mode 当作 ACL 认证 |

Backup API 是逻辑一致性复制，目标数据库字节可能与源不同；不能据此改写原 manifest 或说目录完全持久化。原库、journal、失败事件和控制标记不改动。缺失、非空 WAL、pending、来源/版本或绑定无法核验时拒绝，不对原件执行 checkpoint、修复或迁移。

## 事件循环与网络门

Linux 和 Windows 诊断子进程均先创建原生 asyncio 循环所需内部设施，再安装 DNS/socket 审计门；之后新 socket、connect、DNS 等仍硬拒绝，并有单独自检计数。此顺序不是生产网络授权，也不允许本地 HTTP 服务器或外部访问。

本诊断的HTTPX异步客户端创建之前安装非转发传输，真实 Provider/SDK 只构造请求，到传输边界立即停止。只有测试专用无效凭据；不读生产 Key、Provider 文件或代理环境。Python 审计和 HTTPX 拦截不等于操作系统防火墙、恶意 DLL 沙箱或管理员对抗保证，范围是固定且合作运行的 SDK 链路。 不认证全系统、其他进程或任意原生系统调用均已禁止出网。当前SDK链路出现非自检网络尝试或隔离证明不足时仍须拒绝，不能作为合格B继续。

## 运行环境必须分开报告

- DSH 已报告的 M6.1 原环境：原生 Windows、Python 3.12.10、AstrBot 4.29.4、SQLite 3.49.1；不代表 M6.2 已执行。
- Codex Linux 软件测试与 Hosted Windows/Linux 合成 CI 的具体版本、数量、失败和跳过以本次原始记录为准，不填预计通过数。
- PowerShell 7.x/Linux 的脚本执行、静态语法检查都不是 Windows PowerShell 5.1 实机通过。
- DSH 原 Windows M6.2：当前 `PENDING_DSH_NATIVE_CHAIN_DIAGNOSTIC`。须实际运行本次包才能报告结果。

Python非3.12或AstrBot非4.29.4等不合格软件运行时先拒绝。允许进行软件验证并不等于原现场准入：parent未verified/有gaps，或系统不是原生Windows、Python非3.12.10、SQLite非3.49.1时，总体summary/finished/CLI仍C / SOFTWARE_TEST_ONLY，保留逐源观察。不同当前SDK源摘要、原现场变化或安全门不完整也不能作合格两源比较，不把环境差异当原插件根因。M6.2 到达 B 也不意味着原运行环境完全等价或原故障已修复。

本次不验证 Windows/SSD 长期量产、目录掉电持久化、跨设备恢复或整盘回滚可信新鲜度；Trusted Checkpoint 冻结协议及等待授权的云测试不变。没有可靠独立删除登记/信任根时，不能声称旧镜像隐私防复活已解决。

## Git检出字节的一致性修正

前两次Hosted Windows CI报告了严格来源摘要拒绝。真实Git clone使用core.autocrlf=true/core.eol=crlf后，复现两map的LF→CRLF改变摘要而ZIP不变；原四项字节检查4失败。仅增加两map的 `.gitattributes -text` 后，检出字节匹配Git blob、124/99叶节点均核验，3项修复合同检查通过（0.45秒）。这是Linux上的Git行尾模拟，最终源Hosted Native14现已实际Windows/Linux各489通过；仍不是DSH原现场实机。各旧平台失败数量见 [测试报告](TEST-REPORT.md)。

最终工具源2e43相对bb1只有该attributes规则，330份Python、map内容、ZIP及所有固定SHA保持原值。已封存ZIP解包不应用Git文本转换；修正不重新签署或改写原M6、原数据和来源。全量从bb1启动、在2e43结束，330Python未变；实际3562通过/0失败错误跳过（1018.26秒）。只按冻结Python源码兼容性报告，不能补签随后两个出版测试/脚本的改动、新检出测试或实机。

封装软件验证补充：实际解包后的C6源码127份前后哈希一致，7份独立测试文件共346 passed、0 failed/errors/skipped，201.02秒；测试不读取文档，因此最终仅文档重封不能冒充新源码测试。最终下载器在PowerShell7.7/Linux离线夹具27/27通过，0真实模型请求、0外部下载；不等于Windows PowerShell5.1实机。 新仓库Windows检出3项通过（1.00秒）另记、不补签3562全量；当前只读复核无新阻断，77生产+3依赖/许可字节未变。出版static、公开下载及最终交付CI在封存后按固定SHA核验，实际结果由最终交接/基线提供，不预填通过或递归写自身哈希。

# M6 Windows 持久化修复证据

2026-12-03（Asia/Shanghai）。业务v0.6.0a41 / Schema9 / AstrBot4.29.4。

- 固定运行源码：`64e8cf41a62b9e7d15931202a3f9f8830fe9365d`。
- 固定执行包：`227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc` 的 `handoff/dsh/M6/`，后续纯报告提交不重写此交付。
- [验证索引](verification.json)保存逐份原始文件摘要。原始失败不删除，专项、解包和全量有交集，不重复累加。

## 实跑范围

| 范围 | 结果 |
| --- | --- |
| 最终本地全量，309份Python前后冻结 | 3103 passed，0 failed / skipped，750.67秒；`full-final.xml/txt` |
| 最终Linux联合持久化与M6专项 | 35 passed，0 failed / skipped；`special-final.xml/txt` |
| 实际Hosted Windows / Linux原生CI | run 47102810847，分别35 passed，0 failed / skipped；各final-annotations和jobs |
| 明确子集实际解压后专项 | 241 passed，0 failed / skipped，152.09秒；`package-source.xml/txt` |
| 改版公开容器检查 | 7 passed；`delivery-static.xml/txt` |
| 最终下载器原.NET安全提取/拒绝反例 | 17/17；`powershell-final.json`，PowerShell7.7/Linux，非Windows5.1资格 |
| 公开固定HTTPS下载及校验提取 | `public-download-receipt.json`为VERIFIED_EXTRACTED_NOT_RUN；未运行任何模型 |

全量之后仅改交付容器测试和离线PowerShell测试runner两个Python文件，它们各自专项重核；运行源码子集124份及全部生产源码未再变化。原隐私/恢复/版本/迁移162项兼容专项已通过，且包含在完整回归，不额外累计。

## 保留的失败

1. 早期格式检查中断：`full-format-interrupted.*`，不当完整回归。随后格式修正，保留完整前次3103通过记录，不冒充最终候选。
2. 原生Windows最早30通过/5失败：`native-initial-*`；第一次详细注释被4096字符平台限制截断，`native-windows-truncated-annotations.json`保留。后续有界尾部诊断`native-windows-failure-annotations.json`证实Windows事件循环创建本机自管道在fixture审计门下失败，未进入插件。
3. 修复只提前建立原生事件循环，随后拒绝connect/DNS并验证两次拒绝；没有改生产网络权限、阈值或跳过测试。最终35项另行原生实跑。
4. 完整Plugin checks源64 run47102810840 / #78失败，仅取得pytest退出1；原jobs/annotations保留，**原因未确认，不冒认已修复**。后续增加只读JUnit计数/尾部诊断，下一实际CI的通过不抹除此记录。后续run47105296660 / #79与native47105296703的实时状态须查询原平台；本索引写入时仍运行。

原生CI产物API的ID/hash已存`native-final-artifacts.json`，但签名下载域在此环境不可访问，未独立获取其压缩包内容，也未读取临时卷具体文件系统值。原始检查注释由CI本地JUnit生成，API已读取；不能据此推断所有Windows文件系统、ACL、实机或SSD掉电资格。官方Python发布可用性提取及原snapshot哈希见`python-actions-availability.json`。

## 停止边界

Codex模型调用0，真实QQ操作0。生产Windows仍因缺目录屏障在副作用前拒绝，只有新空目录绑定的合成策略获准测试。Schema、QQ、记忆事实、人格、关闭开关和正式恢复不改。DSH本轮只做零调用预检并停止；物理DSH/SSD/断电/ACL和真实对话均待各自原始记录。

固定交付227cb94的再次原生CI run47105296703已实际成功，Windows/Linux各35通过，0失败/跳过；`delivery-ci-*`保存检查注释和产物API元数据。完整Plugin#79当时仍运行，不预填通过。

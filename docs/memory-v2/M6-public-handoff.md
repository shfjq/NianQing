# M6 固定公开仓库交付

## Windows修复后的当前交付（2026-12-03）

固定源码64e8cf41a62b9e7d15931202a3f9f8830fe9365d，固定交付227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc，七文件format2见[当前README](../../handoff/dsh/M6/README.md)、[平台限制](../../handoff/dsh/M6/WINDOWS-LIMITATIONS.md)、[报告](../../handoff/dsh/M6/TEST-REPORT.md)和[新证据](baselines/M6-windows/README.md)。下载器SHA256为`1c58ebd58ff862001f3e5dc5ccfe83c93fc92b3f90c98e4b00ca0a2adf1ba027`，SHA256SUMS独立摘要`4c6640c63edd5a8bee02da9e78da7fece74580fbc2085c6a30fda4a985fd9bf3`，ZIP摘要`4f968378f678792959125042ed55074a84f6f72ff6e38f8d0d23f723715fa424`。

本次正式源码分层持久化修复，不是DSH副本补丁；仅受控合成策略可在Windows缺目录屏障时测试。生产strict、Schema9、恢复门和关闭开关不变。Hosted Windows/Linux各35、本地全量3103、实际解包241、最终容器7、PowerShell离线17及公开固定HTTPS获取/校验/提取均按真实范围记录；完整CI #78独立失败仍保留，不先认定根因。DSH只做新README的零调用预检后停止。下面是此前f348公开交付的原始历史，不代表当前Windows或真实模型验收。


2026-12-03（Asia/Shanghai）。根据用户新规范，所有DSH任务长期固定在 `handoff/dsh/<任务编号>/`，已写入根目录[AGENTS.md](../../AGENTS.md)与[统一入口](../../handoff/dsh/README.md)。本次入口为[M6](../../handoff/dsh/M6/README.md)，含README、manifest、SHA256SUMS、package.zip和自动下载器。不再只给临时工作区链接，也不让用户搬运执行文件。

## 固定版本与完整性

源码Commit为 `a17df3eedabaf4130f8bd4c2000b11137729f05f`，业务v0.6.0a41、Schema9、AstrBot4.29.4。交付Commit由最终GitHub推送实际返回，和源码Commit分开；manifest不伪造自身所在Commit。下载器只接受完整40位交付SHA及最终可信指令中独立提供的校验清单SHA。

`SHA256SUMS`覆盖其余全部4文件，不递归哈希自身；最终指令另钉住下载器和清单本身的摘要。下载器先核验清单信任值，再下载与核验4文件，不信任远端JSON给出的可执行路径或URL。只访问固定GitHub HTTPS、固定任务目录和Commit；拒绝跳转、错误状态、未知条目、重复哈希记录、危险ZIP路径/链接、已有目录和异常解压规模。完整性不是检查点或新鲜度的独立证明。

当前公开ZIP **1,060,261 bytes**，SHA-256 `0d6bbf1293ea6d4986847851407b209034081918c097e2aa44f77745c251e08d`。172文件，其中171份payload被包内manifest哈希；162份源文件逐字节匹配源码Commit，运行/语料/授权没有改变。包内不含无关M4盲评答案、validation/holdout、APK、历史压缩包、生产数据库、独立运行journal或实际Provider配置。

原9MB临时包保留未覆盖，其整仓库副本带有无关的历史合成oracle/holdout，因此本次公开容器改为必要源码子集。没有删除原题、原封存、Git历史或改动黄金答案。既有公开仓库历史中的旧合成答案可见性没有被“恢复为从未公开”；如未来要恢复对应盲评有效性，需另行设计新题，不在本次悄悄处理。

## 执行边界

仍只授权DSH Windows minimum：2×10轮、20聊天+17抽取、总计37请求、单次400输出Token、仅flash、无probe/重试/91次。重新下载不重置额度。下载器只获取、校验、解压及保存非秘密获取回执，不初始化Provider，不调用模型，不自动实测或上传结果。

DSH使用现有Python/Provider安全配置完成零请求预检，再运行一次性入口。Windows journal目录持久化门槛尚未实机通过，失败就保留现场停止，不跳过fsync或换WSL证明。真实记忆、人格、自然度和更新仍 `PENDING_DSH_RESULT` / `NOT_REVIEWED`；真实QQ无授权出站。生产代码、Schema、数据、人格与所有关闭开关未改，Codex真实模型请求0。

DSH直接保留并通过既有项目通道返回记录，不需要用户下载/转交；未配置直接接收通道时只报告待接收，不擅自公开上传运行数据。

## 实际验证

| 检查 | 实际结果与限制 |
| --- | --- |
| 当前容器/清单/授权/源码映射/公开内容 | 7 passed，0失败/跳过；所有包内摘要一致 |
| PowerShell真实解析器及.NET解压，模拟下载 | PowerShell7.7/Linux，14/14通过；172份解压文件逐字节一致；不是Windows5.1实机或真实公网下载 |
| 新公开ZIP实际解压后的M6/Provider专项 | 206 passed，0失败/跳过，121.25秒；真实框架配测试替身，无真实服务调用 |
| 独立只读公开发布审查 | 无阻断项；无真实凭据、私人数据、生产数据库或旧M4盲评材料发现 |
| 原源码完整业务回归/CI | 前轮3061通过、0失败/跳过，Actions#71成功；本轮不重跑全量冒充新结果 |
| 新交付公开访问及CI | 推送后按固定Commit现场核验，在最终交付消息报告，不提前填绿 |

初版PowerShell的BOM检测使用文化相关 `StartsWith`，把无BOM清单误拒绝；改为 `StringComparison.Ordinal` 的精确检测，没有降低编码/重复键/清单安全门。第一次14例中8通过/6失败记录保留；随后测试工具的ScriptBlock作用域导致ZIP计数字段观察不正确，改为执行AST替换后的实际.ps1文件，未改生产提取逻辑。最终14通过，反例包括摘要锚错误、哈希篡改、错误来源/预算、重复清单、ZIP越界/大小写重名/符号链接/Windows保留名/过量条目、已有目录和下载中断。只替换下载函数为本地fixture，保留其余代码和独立提取校验。

PowerShell测试工具从官方发布校验后仅放在临时测试目录；没有新增DSH运行依赖、云服务、硬件或购买。Windows PowerShell5.1执行策略、真实手机/Windows/SSD、实际模型和QQ投递不因这些Linux检查获得通过。

原始软件记录见[验证清单](baselines/M6-public-handoff/verification.json)。新Python完整性检查可执行 `pytest tests/test_dsh_m6_delivery.py`；PowerShell离线复现用 `python scripts/test_dsh_m6_powershell.py --pwsh <已有PowerShell路径> --output <全新测试目录>`。本轮结束后只等待DSH原始记录，不进入其他阶段。

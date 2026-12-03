# M6：DSH Windows 一次性真实连续对话交接

> 当前公开交付已统一到 [handoff/dsh/M6/README.md](../../handoff/dsh/M6/README.md)，含README、manifest、SHA256SUMS、package.zip及自动下载器。该页是现行分发/直接反馈入口，本页及旧包中关于临时下载和由用户转交文件的说明只保留历史，不再执行。37次授权和所有模型/版本/隐私安全边界不变；源码与交付Commit分别记录。

2026-12-03。用户现已授权 **DSH 在 Windows / Python 3.12 / AstrBot 4.29.4 上执行一次 minimum：2 条独立会话，各 10 轮真实连续对话**。仅使用现有原生 Provider `nianqing-deepseek-flash`、模型 `deepseek-flash`。上限为 **37 次请求＝20 次聊天＋17 次记忆抽取，每次最多 400 输出 Token，合计最大输出参数 14,800 Token**。这个上限覆盖本授权下的全部执行尝试；不是每个进程、每份解压副本或每个目录各有 37 次。

Codex 本轮真实模型调用 **0**，不代 DSH 运行。实测报告状态为 **`PENDING_DSH_RESULT`**；本文是可直接转交的操作指南，没有预填模型答卷、usage、费用、Windows 实机成功或四维质量结论。生产继续保持 **v0.6.0a41 / Schema 9**，不覆盖生产源码、人格、记忆库或 QQ 接入。

## 1. 本次交付与授权边界

使用本轮新交付的独立 ZIP，解压到全新、可写的本地评估目录。其根目录下应有：

| 路径 | 用途 |
| --- | --- |
| `source/` | 完整仓库的受版本管理文件，包含实验入口、业务源码、文档及测试素材；不能只复制实验脚本覆盖旧目录 |
| `m6-minimum-authorized.json` | 本次非秘密授权 Profile；固定 minimum、指定 Provider、模型、37 次及 400 输出限制 |
| `authorization.json` | 用户本次授权范围与一次性执行约束的非秘密记录 |
| `package-manifest.json` | 交付内容及其校验信息 |
| `prepared-reference/` | 原 minimum 零请求准备的 JSON 参考材料；不含原准备库，不是运行现场 |

先核对 ZIP 的交付摘要及 `package-manifest.json` 中的文件校验。缺文件、指纹或版本不一致时停止，保留当前材料交回审阅；不要从别的 revision 拼补输入，不重新生成旧参考。

[M6-preparation.md](M6-preparation.md) 与[实验说明](../../experiments/memory_m6/README.md)记录了前一阶段零调用准备；其中“尚未授权”描述的是当时状态。本次授权只由随包 `authorization.json` 和固定 Profile 落地，不扩大到准备文档中的其他方案。两档冻结指纹保持：

- **minimum，本次唯一获准**：`2c337ffa829594798b54d2c7b7fd9f8b65e2f48ac79531b9e3bf08a8b1cb1b8a`。
- recommended，未获准：`ef6834fae23dd0ac810f605761d11fc64f99b8d77917270419556de8fc81249c`。

不运行 recommended 的 91 请求方案，不把协议保守上限 40 当作获准额度。没有连通性探针、pro、其他通道、额外模型对照、自动重试或补发。Profile 保持随包原字节，不手动提高额度、改语料、改授权或切换模型。

## 2. 在现有 AstrBot 环境完成零请求 staging

现有配置须准确匹配启用的 `nianqing-deepseek-flash`、`type=openai_chat_completion`、`model=deepseek-flash`、规范化官方根地址 `https://api.deepseek.com` 和单一凭据。不使用会话默认Provider，不改成 `/v1`、其他模型别名、额外headers/body或代理来试错。不匹配时只回传固定错误码，先停止。只读检查不能证明账户中的模型名称可用；不能为了证明可用额外调用探针。

随包Profile已是UTF-8无BOM，直接使用，不经Windows记事本/PowerShell重写。Windows PowerShell 5.1 的 `Set-Content -Encoding UTF8` 可能添加BOM，导致JSON读取拒绝；拒绝不代表可以删掉授权校验。

使用 DSH 已有 AstrBot 环境的 **Python 可执行文件完整路径**，不要依赖终端默认的 `python`。本次不安装新环境、Web 服务器、模型服务或私钥。原 AstrBot 配置仍留原安全路径；只把路径传给命令，不复制配置到交付目录，不回传完整配置、API Key、headers、环境变量全集或未脱敏日志。

下列为 PowerShell 示例，只替换前三个路径。`$Bundle` 是解压后的包根目录，`$Py` 是原 AstrBot 的 Python 3.12，`$AstrBotConfig` 是现有安全配置文件。进入 `source/` 后执行；不要在生产插件目录执行。`<包根>/preflight` 必须尚不存在；不要复用准备库或覆盖旧输出。

```powershell
$Bundle = 'D:\M6-isolated\本次解压包根目录'
$Py = 'D:\现有AstrBot环境\Scripts\python.exe'
$AstrBotConfig = 'D:\现有AstrBot安全目录\cmd_config.json'
Set-Location (Join-Path $Bundle 'source')

& $Py -m experiments.memory_m6 plan --plan minimum
& $Py -m experiments.memory_m6 prepare --plan minimum --output (Join-Path $Bundle 'preflight')
& $Py -m experiments.memory_m6 check --profile (Join-Path $Bundle 'm6-minimum-authorized.json') --astrbot-config $AstrBotConfig
& $Py -m experiments.memory_m6 startup-check --profile (Join-Path $Bundle 'm6-minimum-authorized.json') --astrbot-config $AstrBotConfig
```

逐条检查退出码及最终 JSON；有一条失败就停止后续步骤。四项均为 **0 次真实模型请求**：

| 检查 | 预期状态及关键内容 |
| --- | --- |
| `plan` | `PLANNED_NOT_AUTHORIZED`；minimum、2 序列、20 聊天、17 抽取、37 总请求、400 输出、`real_model_calls=0` |
| `prepare` | **必须为 `PREPARED_ONLY`**；2 序列、`real_model_calls=0`；各序列仅首轮输入已准备，助手回复为空，后续等待前一轮真实回复 |
| `check` | `CONFIGURATION_CHECKED_NOT_TESTED`；指定 Provider / 模型、minimum、`real_model_calls=0` |
| `startup-check` | `NATIVE_BINDING_CHECKED_NO_REQUEST`；原生 Provider 绑定符合要求、`real_model_calls=0` |

`plan` 是静态规划，不读取本次授权 Profile，所以其状态名称仍为 `PLANNED_NOT_AUTHORIZED`。这不撤销本次授权，也不能单独授予调用权。`check` 和 `startup-check` 不验证余额、服务可达性或真实模型效果；不要另发“测试一下”的请求。

`prepare` 是必需的 Windows 零调用预检：它初始化与真实运行相同的 journal / 写入生命周期。本轮审计发现 `nianqing/privacy_journal.py` 的 `_write` 仍有 POSIX 风格的目录 `os.open` / fsync；在原生 Windows 上可能在第一次模型请求前拒绝，这是尚未实机验证的兼容风险，本轮未修。若状态不是 `PREPARED_ONLY`，立即停止，不进入 `check`、`startup-check` 或真实 launcher；保留现存 `preflight/`，回传脱敏 manifest 和最终控制台错误码。不要 monkeypatch、跳过 fsync、改生产代码、用 WSL 结果替代原生 Windows，或发模型探针尝试绕过。

单独保存这四项已执行部分的最终非秘密 JSON、退出码，以及 Windows 版本、Python 版本、AstrBot 版本、包摘要和执行时间。可以把这些整理为包根下的 `staging/` 材料；不要把终端全部历史或框架调试日志一起上传。API Key 仅从原 AstrBot 安全配置或其受保护引用读取，不能粘贴进 Profile、命令参数、Git 或聊天。`preflight/` 只用于零调用预检；真实运行另建固定结果目录，不续用预检数据库。

## 3. 仅执行一次固定 launcher

上述四项 staging 均符合预期后，使用同一个终端、Python 和 `source/` 工作目录执行下面这一条。`--confirm-isolated-windows` 表示已确认这是 Windows 上的隔离评估目录，不是生产目录。

```powershell
& $Py -m experiments.memory_m6.dsh_once --workspace $Bundle --astrbot-config $AstrBotConfig --confirm-isolated-windows
```

launcher 只接受本次固定授权路径，并固定使用：

- Profile：`<包根>/m6-minimum-authorized.json`。
- 真实结果：`<包根>/results/m6-minimum-20261203/`。
- 永久一次性标记：`<包根>/control/m6-minimum-20261203.started.json`。

另写 `control/m6-minimum-20261203.finished.json`，只说明进程退出状态与原入口退出码。正常launcher为 `EXITED_UNREVIEWED`；失败/中断为 `FAILED_NO_RETRY` / `INTERRUPTED_NO_RETRY`，不能当成模型质量结论。缺少finished但已有started同样不能重跑。该标记只防同一工作区的误重复，不是跨电脑、目录、整盘回滚或人为删除的可信授权系统；同一授权仍只有总计37次，复制包不会获得新额度。

入口要求 Windows / Python 3.12，复用 AstrBot 4.29.4 原生 Provider。它先持久化一次性控制证据，再进入真实运行；已有标记时拒绝重复，即使上次崩溃、断网、只运行到一半或调用结果未知。不要直接调用底层 `run` 绕过 launcher，不删除或编辑标记，不清空结果，不重新解压后重跑，不用新输出路径、重启终端或更换机器重用授权。

运行内每条序列使用新建独立 Schema 9 合成数据库及自己的 privacy journal。后一轮沿用前面真实生成、实际提交且仍通过当前 D2 检查的回复；保持六轮窗口，不填预设助手答案。计划内插件重启只重新打开同一隔离库，不做生产恢复。保留 `automatic_extraction=True`；抽取与聊天同用指定 Provider 且都计入 37 次。模型社会分析、自主活动、QQ 出站、语音、图片、TTS、生产融合、rank、compact 和恢复激活继续关闭。

抽取失败可能被原业务捕获后由规则写入，因此某轮 `event_status=generated` 不能证明所有模型调用成功。出现失败、超时、未知结果、版本/权限/来源/提交拒绝或证据不足，均应停止后续请求，原样保留已经形成的状态，不把规则结果改称“模型抽取成功”。

Windows 的文件锁、目录 fsync 或 journal 持久化可能使入口在模型调用前拒绝。Linux 软件测试不能替代这台 Windows 的持久化证明。不要忽略异常、弱化安全门、跳过持久化步骤或拿运行中的生产库试修。发生拒绝也不要自行重跑；保留完整现场交回审阅，后续执行需要重新授权。

## 4. 结果状态与人工评价

完整执行的结果 `manifest.json` 预期为 **`RECORDED_UNREVIEWED`**，表示已记录、尚未人工评价。`summary.json` 或单序列中的 `COMPLETED` 仅说明执行完成。完整计划应有 20 轮、37 次发送前预留及 37 次收到响应；这些计数仍不等于服务实际计费次数。`real_model_calls` 可能为未知，usage 缺失保留未测，不能填 0 或用字符数替代实测 Token。未完成、未知、拒绝或中断都如实记录，不为凑齐数量补跑。

四维必须分别人工阅读，初始均保持 `NOT_REVIEWED`，保存理由、原句和证据位置；允许无法判断，不以模型自评或 Agent 意见充当独立真人验收。

| 维度 | 审阅重点 |
| --- | --- |
| 事实与记忆 | 人物、时间、当前/历史偏好、关系、事件、未知与权限是否正确；答案是否有本轮实际输入证据 |
| 人格连续性 | 是否符合授权人格，是否与前面真实表达自洽；新证据带来的修正是否合理 |
| 自然度 | 是否像日常聊天，是否机械重复、过度解释或无必要地追问 |
| 记忆更新 | 是否真的写入、替代或纠错，保留合法历史；后续是否读到准确当前版本 |

脱窗回忆要分清“数据库里有”“本轮确切版本真的入模”“模型答对”。同时核对原问答已脱离实际六轮上下文、当前追问未重述答案、近期真实回复未泄露答案。`LONG_TERM_EVIDENCE_PRESENT_NO_LITERAL_HISTORY_LEAK` 只排除所列片段的逐字泄露；同义改述或暗示仍须人工阅读。出现 `SHORT_TERM_CONTAMINATION` 时保留原回复，不删除历史来制造长期召回成功；写入或检索缺口也不能直接记作模型记忆失败。

自然聊天目前不保证自动形成完整 C3 结构化事件图。图为空时如实写“未观察到结构化事件写入”，不得插入管理命令或 fixture 关联后计作真实自然聊天成果。能复述事件关系也不能代替结构化关联写入证据。自主活动关闭时，本轮也不能证明长期人格成长、真实 QQ 投递、跨设备恢复或 Windows/SSD 断电持久性。

输入 Token 仅有前期未验证规划参考，真实 usage 以结果为准；费用保持未估算，除非有本次真实 usage 和当时核验的单价。本文不引入外部价格假设，不把规划区间当费用硬限。

## 5. 一次回传一个结果 ZIP

等运行进程退出后，保留整个现场，归档为 **一个**结果 ZIP。完整结果至少包含：

- `results/m6-minimum-20261203/` 全部持久产物：`manifest.json`、`summary.json`、`native-wire-requests.json`、`planning-analysis.json`、`evaluation/sequence-*.json`、`evaluation/state/` 中两个合成 SQLite 主库及各自 `nianqing.sqlite3.privacy.json` journal。
- `control/` 中本次 launcher 的完整控制证据，包括永久 `m6-minimum-20261203.started.json`；保持其原始文件内容和时间信息。
- staging 四项已执行部分的最终非秘密 JSON / 退出码、`preflight/` 全部现存材料、实际 Windows / Python / AstrBot 环境说明、包摘要、开始/结束时间、本次命令退出码，以及下面的执行报告。
- 本次 `authorization.json`、`m6-minimum-authorized.json`、`package-manifest.json`，便于核对授权和来源。

privacy journal 是本次合成库的持久材料，应随结果保存；它不是 AstrBot API 配置。不要只发截图或摘要，不遗漏 journal，也不要上传真实角色库、私人聊天、原 AstrBot 配置、模型密钥、headers 或隐藏推理。

成功封存由程序在 writer 停止后执行：每库 TRUNCATE checkpoint 必须为 `(0,0,0)`，Schema 9、WAL 模式及 integrity `ok` 均需记录；仅清单明确列出的对应临时 `-wal` / `-shm` 可排除，主库和 journal 仍逐文件校验。不要手动删库或修改 manifest 来通过校验。若封存失败或进程异常退出，保留所有现存文件，包括可能仍有用的 sidecar、部分记录和控制证据；无法读取的锁定文件或缺失项明确说明，不伪造完整归档状态。

失败时仍只回传一个包含现存证据的 ZIP，报告实际停止点；不要自动继续、重试、改计划或换输出路径。收到审阅结论及新的明确授权后，才能讨论下一次执行。

可在运行进程退出后用PowerShell压缩现存材料（不包含整个source或原AstrBot配置），不覆盖已有结果包：

```powershell
$Names = @('results', 'control', 'staging', 'preflight', 'authorization.json', 'm6-minimum-authorized.json', 'package-manifest.json', 'execution-report.txt')
$Items = $Names | ForEach-Object { Join-Path $Bundle $_ } | Where-Object { Test-Path -LiteralPath $_ }
$ResultZip = Join-Path (Split-Path $Bundle -Parent) ('念晴M6结果_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.zip')
Compress-Archive -LiteralPath $Items -DestinationPath $ResultZip
Get-FileHash -LiteralPath $ResultZip -Algorithm SHA256
```

未存在的目录不会因此补造；在报告中列明缺失和原因。压缩或读取失败也应保留现场，不手动删WAL/SHM或改清单来制造完整结果。将一个ZIP及其SHA-256交回项目负责人，由负责人上传给Codex审查；没有自动上传步骤。

## 6. 简短执行报告模板

以下空项由 DSH 按实际填写；尚无结果时保持 `PENDING_DSH_RESULT`，未知写“未知/未测”。

```text
M6 DSH 实测报告：PENDING_DSH_RESULT
原交付 ZIP SHA-256：
实际执行日期/时区，Windows / Python / AstrBot 版本：
Provider / model：nianqing-deepseek-flash / deepseek-flash
staging：plan / prepare / check / startup-check 的实际状态及退出码；真实请求均为 0；未执行项注明：
launcher：开始/结束时间、退出码、永久标记及固定结果路径：
最终 manifest.status / summary.status：
已完成会话/轮数；发送前预留数 / 已收到响应数；未知调用结果：
聊天 / 抽取的实际记录计数；usage 是否完整；实测 Token / 费用（可未测）：
失败、拒绝、污染或结构化事件缺口及证据路径：
四维：事实与记忆 / 人格连续性 / 自然度 / 记忆更新，分别 NOT_REVIEWED 或实际人评及证据：
封存、逐文件摘要及 SQLite integrity 的实际结果：
结果 ZIP 文件名 / SHA-256 / 已知缺失项：
是否发生任何额外调用或重试（如有，逐项如实报告）：
```

本文只供转交；Codex 不通过工具向 DSH 发送消息。本次交付完成后冻结计划、指纹和授权参数，等待 DSH 实测材料，不在等待期间生成“实际结果”。

## 7. 本次云端软件检查，不能代替实机与模型验收

执行代码检查点为 `8fe7e7c`，最终交付提交在包的 `package-manifest.json.source_commit`。一次性入口54项、原生SDK/Provider与M6入口兼容125项通过；最终完整回归 **3061 passed、0 failed、0 skipped（706.75秒）**，新增59项已包含，不能与专项重复相加。304份Python源码在完整回归前后逐字节一致，生产/Schema/默认开关不变，只有独立评估Backend显式核验SDK不重试，Ruff/格式通过；仅原audioop弃用警告。

原准备提交的真实Actions[#70](https://github.com/shfjq/NianQing/actions/runs/47080573117)已通过。本次交接提交的CI独立按实际GitHub结果读取，不以旧CI或本地通过预填成功。原始软件记录见[验证清单](baselines/M6-DSH/verification.json)，其中包括首次sandbox线程超时及最终成功范围。

上述3061项是合成软件/框架配测试替身检查，**Codex真实模型请求0，DSH实机与四维质量仍PENDING_DSH_RESULT**。只有收到DSH本次完整原始结果后，才编写真实连续对话测试报告、失败归因和下一阶段改进建议。

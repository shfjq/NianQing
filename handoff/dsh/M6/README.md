# M6.2：真实插件调用链的零网络诊断

**本次只定位原第六轮，不调用真实模型，不继续真实对话。** 当前结果是 `PENDING_DSH_NATIVE_CHAIN_DIAGNOSTIC`；本轮请求预算为 **0**。原 M6 总预算 37、已用 9、剩余 28 的授权继续保留，但技术资格门没有解除。任何“拦截成功”“未复现”或脚本退出码 0 都不能解锁续跑。

本包复用原 M6 的真实隔离数据库、五轮真实回复、原人物与场景、第六轮输入和实际 MemoryStore / ChatService；原目录保持只读。不得用报告节选或 fixture 补写五轮真实回复。Codex 的软件测试使用明确标注的合成替身素材，与 DSH 原现场分开报告。

## 固定身份

| 身份 | 固定值 |
| --- | --- |
| 本次诊断工具源码 | `2e43e30458592e55880ef39363fe63f6a5726b37`，已固定；330份Python冻结完整回归已实际通过，原生CI已通过，Plugin86及后续交付另报 |
| 本次交付 Commit | 以最终可信交接给定的完整 SHA 为准；本文件不自引用，不使用浮动 main |
| 原 M6 交付 / 业务源码 | `227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc` / `64e8cf41a62b9e7d15931202a3f9f8830fe9365d` |
| 前一诊断交付 / C2 业务源码 | `c8701e30e900bea7dd5d1fd01c98135f5bc675ee` / `2d4bd579491f1cea2e05b1236fbc06c501d44d40` |
| 业务版本 / Schema / SDK | v0.6.0a41 / 9 / AstrBot 4.29.4 |
| Provider ID / 模型标识 | `nianqing-deepseek-flash` / `deepseek-flash`；仅在私有测试宿主内注册同名虚假凭据配置 |

业务源码和诊断工具是不同身份。旧业务源固定 124 文件；C2 固定 99 文件，来源摘要为 `089bc8ef845728692574305d7f30174f222f31df1e79aafad2ab4ba5e0fa21b8`，与 DSH M6.1 报告对应。新增工具使用独立命名空间，不把新模块塞进两个冻结业务源。

外层恰有 10 份文件：`README.md`、`manifest.json`、`SHA256SUMS`、`package.zip`、`Get-M6.ps1`、`WINDOWS-LIMITATIONS.md`、`TEST-REPORT.md`、`INVESTIGATION.md`、`OFFLINE-REPORT.md`、`CONTINUATION.md`。清单为 `nianqing-dsh-handoff/4`，包根目录为 `nianqing-m62-native-zero-dsh-20261204`。旧交付继续在各自固定 Git Commit 中保留；原实机目录不覆盖。

前期工具检查点 `ccf3686d3ab739895500d521007d35077b75acfc` 不作本次最终包源码：plan 增加已知原运行时和历史依赖未知标识后，打包器精确合同尚未同步，专项实际 42 通过、3 失败，已安全拒绝且没有构建正式包。最小修正仅同步两字段及增加四项负例，最新49项通过；四个运行模块及77份生产文件不变。该检查点的全量被人工中断，无完整JUnit，不报通过数，也不把SIGINT产生的async收尾E当产品故障。新冻结330Python完整回归已实际3562项通过，后续出版测试不冒充已包含；详见 [测试报告](TEST-REPORT.md)。

## 这次与 M6.1 的区别

原工具已经构造真正的 AstrBot Context 实例，但使用隔离的 ProviderManager 占位及 `llm_generate` 观察包装器，真实 M6 的适配器直接调用 Provider。M6.1 在观察包装器中提前停止，没有走完原生 Context → Provider 的路由。

本次保留 M6 的观察包装器，再进入真正的 ProviderManager、Context 原生 `llm_generate`、ProviderOpenAIOfficial、OpenAI SDK 和 HTTPX 请求构造。专用虚假凭据路由不会运行付费 NativeBackend 的授权/请求预留钩子，不读取真实 Key 或建立假的 wire 请求账本；它不验收该付费授权层。**本次异步SDK的HTTPX传输对象不向下游网络转发请求，记录后以唯一预期停止信号终止。** 受控诊断子进程内再通过Python审计拒绝已覆盖的DNS/socket操作；这不是全系统原生网络阻断证明。没有模型响应、抽取响应、Token usage 或费用结果。

这些是经过声明的诊断改动，不是完整生产宿主等价证明：虚假凭据、禁用外部平台和未初始化的无关宿主服务、单次失败即退出的原生重试处理均有记录，详见 [调查方案](INVESTIGATION.md)。当前原生 Context 路由也不应反签为原 M6 当时已执行的路由。

## DSH 自动取得交付

DSH 按最终可信指令，从固定 Commit 自动下载 `Get-M6.ps1`，先用独立给定的下载器 SHA-256 校验，再运行：

```powershell
& $Bootstrap -Commit $Commit -Destination $Destination -ExpectedSumsSha256 $SumsSha256
```

下载器只下载、核验、解压及保存回执，不自动执行诊断。`$Destination` 必须是新的绝对路径。脚本摘要及清单摘要不能只从刚下载的同源文件取得。未知格式、身份、预算、摘要或路径一律拒绝，不重试、不覆盖。软件获取会访问公开 GitHub；**诊断子进程**不允许网络，与软件下载阶段分开计量。

## 执行顺序

使用 DSH 已有的原生 Windows / AstrBot 4.29.4 环境。原 M6 的已知运行时为 Python **3.12.10**、SQLite **3.49.1**；正式原现场比较须同时匹配。CLI 允许 Python3.12/AstrBot4.29.4 的 Linux 或其他同系列环境做软件验证，但总分类会保守为 C，不能认证为原现场 B。先确认原 M6 已退出且现场封存。不要启动生产 AstrBot 来代替本工具，不提供或读取生产 API 配置与密钥，不安装模型或服务器。

进入解压后的 `source`，由 DSH 根据本机既有记录设置原 parent 和新的私有输出路径，不让用户找文件或搬运：

```powershell
$ErrorActionPreference = 'Stop'
$Bundle = Join-Path $Destination 'extracted\nianqing-m62-native-zero-dsh-20261204'
$Py = '<DSH已有AstrBot环境的python.exe完整路径>'
$ParentRun = '<原M6 results/m6-minimum-20261203的完整路径>'
$Output = '<源码与原M6整包之外、尚不存在的私有M62诊断目录>'
Set-Location (Join-Path $Bundle 'source')
$Stage = Join-Path $Destination 'diagnostic-launch'
if (Test-Path -LiteralPath $Stage) { throw '已有启动记录，保留后停止，不覆盖' }
New-Item -ItemType Directory -Path $Stage | Out-Null
$Utf8 = New-Object System.Text.UTF8Encoding($false)
$PlanLines = & $Py -m experiments.memory_m6.transport_diagnosis plan
$PlanExit = $LASTEXITCODE
[IO.File]::WriteAllText((Join-Path $Stage 'plan.stdout.json'), ($PlanLines -join "`n"), $Utf8)
[IO.File]::WriteAllText((Join-Path $Stage 'plan.exit.txt'), [string]$PlanExit, $Utf8)
if ($PlanExit -ne 0) { throw 'plan失败，保留记录并停止' }
$DiagLines = & $Py -m experiments.memory_m6.transport_diagnosis diagnose --parent-run $ParentRun --output $Output
$DiagExit = $LASTEXITCODE
[IO.File]::WriteAllText((Join-Path $Stage 'diagnose.stdout.json'), ($DiagLines -join "`n"), $Utf8)
[IO.File]::WriteAllText((Join-Path $Stage 'diagnose.exit.txt'), [string]$DiagExit, $Utf8)
if ($DiagExit -ne 0) { throw '诊断未完整结束，保留所有已有记录并停止' }
```

CLI 实际核验 Python / AstrBot 软件运行门、原库 Schema / WAL / journal 和来源版本，并记录实际环境。即使两源内部都观察到 B，只要 parent 未核验/有 gaps，或系统不是原生 Windows、Python不是3.12.10、SQLite不是3.49.1，summary、finished和CLI总分类均为 C / SOFTWARE_TEST_ONLY。Linux 软件验证不冒充本步骤的原生 Windows 原现场验收。历史 OpenAI/HTTPX 版本未被原记录保存，明确保持未知，不能用今天版本给过去补签；本次版本及七项源码摘要用于比较当前两源。具体门、输出和失败处理见 [DSH 执行说明](CONTINUATION.md)；Windows 保证见 [平台限制](WINDOWS-LIMITATIONS.md)。

## 阅读结果后立即停止

| 类别 | 含义 | 允许后续 |
| --- | --- | --- |
| A | 在 HTTP 硬拦截之前观察到实际插件异常 | 保留安全类型、阶段、输入对照，返回源码审查；不调用模型 |
| B | 正常到达 HTTP 硬拦截，没有复现前置异常 | 记录预期拦截；不能声称原问题已修复或允许续跑 |
| C | 输入、环境、来源、安全边界或收尾无法精确核验 | 保守停止；不猜测、不补造、不修原现场过门 |
| D | 同输入同环境时，仅新业务源出现前置异常的兼容差异 | 保留两源证据进一步审查；不能反签旧故障根因 |

预期 HTTP 停止不是原异常。其传输证据单独记录，不能变成“模型请求成功”“回复成功”或“原异常已复现”。完整规则见 [调查方案](INVESTIGATION.md)，实际测试范围见 [测试报告](TEST-REPORT.md) 和 [网络拦截与离线验证](OFFLINE-REPORT.md)。

先查看 `summary.json` 的总 classification、reconstruction_gaps 和 acceptance_scope，再查看 pair/results 的逐源观察；不要只取某一侧 B。反向源码差异可记录为 SOURCE_DIFFERENCE_REQUIRES_CAUSAL_REVIEW，仍不证明修复。保留原 parent、前五轮、旧失败事件和旧标记；每源独立 Backup API 快照和新 attempt。保留本次全部私有输出、控制标记、环境及源码回执、逐轮输入/参数/传输证据、输入对照和退出码，通过已有项目直接通道反馈。无接收通道时报告“待接收”并保留目录。不要公开数据库、上下文、原五轮完整回复、生产配置或密钥，也不让用户下载转交。

**到此停止。本次真实模型请求必须为 0；不运行旧 `run` / `dsh_once`，不重跑前五轮，不启动剩余 28 次请求。**

## 最终源码的Windows检出修正

最终工具源2e43相对bb1仅增加两份精确source-map的 `.gitattributes -text`，map/ZIP/固定SHA不改，330份Python不变。真实Git autocrlf克隆实验复现并验证了该字节一致性修正，范围仅Linux上的Windows行尾检出模拟；不等于原生Windows验收。旧ccf和bb1 CI的实际失败、全量中断及最新49项打包检查分别保留，详见 [测试报告](TEST-REPORT.md)。最终源Native14现已实际Windows/Linux各489通过，Plugin86仍待实际结果；不借旧记录补签。

## 已取得的封装与独立复核

实际解包后的C6源码127份前后哈希一致，7份独立测试文件共346 passed、0 failed/errors/skipped，201.02秒；测试不读取文档，因此最终仅文档重封不能冒充新源码测试。最终下载器在PowerShell7.7/Linux离线夹具27/27通过，0真实模型请求、0外部下载；不等于Windows PowerShell5.1实机。 新仓库Windows检出测试另有3项通过（1.00秒），不纳入3562的冻结全量。最终只读复核确认77生产文件和3份依赖/许可文件未改、无新阻断；不等于DSH或真实模型验收。出版static、公开下载及最终交付CI在封存后按固定SHA独立核验，见最终交接/基线，不在本页自引用。

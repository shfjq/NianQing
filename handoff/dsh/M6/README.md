# M6：Windows 持久化修复与 DSH 零调用预检

**本次交付只进行 Windows 零模型调用预检，完成后停止并直接反馈原始记录。不要启动真实对话、`run` 或 `dsh_once`。** Codex 真实模型请求为 0；DSH 实机预检及真实对话结果均保持 `PENDING_DSH_RESULT`，直到收到相应实际记录。

本目录是固定仓库交付入口，DSH 自动获取，用户不需要下载、解压或转交文件。生产保持 v0.6.0a41 / Schema 9，复用现有 AstrBot 4.29.4 环境。先阅读 [Windows 能力边界](WINDOWS-LIMITATIONS.md) 和[实际测试记录](TEST-REPORT.md)；旧包中立即启动真实对话的步骤不适用于本次阶段。

## 固定版本、文件与授权

- 固定源码 Commit：`64e8cf41a62b9e7d15931202a3f9f8830fe9365d`。最终发布须核对 `manifest.json.sourceCommit`、下载器固定值及包内 `package-manifest.json.source_commit` 一致，不能拼接不同版本。
- 交付 Commit：使用最终可信交接指令提供的完整 40 位 SHA，它固定 `handoff/dsh/M6/` 全部交付文件，与包内源码 Commit 分别记录；不使用漂移的 main 链接。
- `manifest.json` 为 `nianqing-dsh-handoff/2`，单列持久化能力；`SHA256SUMS` 校验 README、manifest、两份说明、下载器及 ZIP，不自包含。
- `Get-M6.ps1` 只下载、校验、安全解压和生成回执，不启动任何测试。`package.zip` 是本次运行所需源码及测试的明确子集，逐文件保持源 Commit 原字节，附合成参考、非秘密授权、报告材料；不是整仓库导出。

既有授权 `USER-M6-MINIMUM-DSH-20261203` 仍只允许 DSH 的 minimum 2×10 轮：20 次聊天＋17 次抽取，**总计最多 37 请求，每次最多 400 输出 Token，最大输出参数总量 14,800 Token**。仅 `nianqing-deepseek-flash` / `deepseek-flash`，无额外探针、自动重试、pro 或 91 次方案。此次修复、重新发布及下载都不增加或重置额度。任何旧目录已有真实请求或结果未知时，停止并先对账，不从新目录重跑。

授权 Profile 的 `allow_calls=true` / `allow_cloud=true` 保留既有授权记录，新增显式 `persistence_profile=synthetic-windows-file-sync-v1`；**这些字段不意味着本次预检完成后自动进入付费执行**。真实阶段须先审阅本次完整预检记录，再由项目明确安排，本文不提供启动命令。

旧 `f348c82f6eead1a18642adb731cf279371a51334` 交付及其失败目录全部保留，不删除、不迁移、不重置、不重绑孤立 journal。为新交付使用全新目录；换目录只隔离新预检，不恢复模型额度。

## DSH 自动获取

使用最终可信交接指令中的下载器引导命令。执行下载器前先用该指令提供的独立 SHA-256 核验脚本，再传入独立提供的清单摘要：

```powershell
& $Bootstrap -Commit $Commit -Destination $Destination -ExpectedSumsSha256 $SumsSha256
```

`$Commit`、下载器摘要和 `$SumsSha256` 必须来自可信交接指令；不能从新下载的文件反向建立信任。`$Destination` 必须是尚不存在的绝对路径。下载器支持 Windows PowerShell 5.1+，只访问固定 GitHub HTTPS 地址；失败不自动重试、不覆盖目录、不删除现场。下载流量不是 DeepSeek 请求。

成功应为 `VERIFIED_EXTRACTED_NOT_RUN`。保留 `$Destination/delivery-receipt.json`，确认交付与源码 SHA、每份文件摘要和结果。包位于 `$Destination/extracted/nianqing-m6-minimum-dsh-20261203/`。下载器及源码任一校验不符就停止；不手工拼补、不覆盖旧目标。

## 原生 Windows 零调用预检

使用现有 AstrBot 的 Python 3.12 完整路径及 AstrBot 4.29.4，不要求 DSH 更换其已有 Python 补丁版本。API 配置继续留原安全路径；Key 不写进 Profile、Git、命令参数或回传材料。随包 JSON 为 UTF-8 无 BOM，直接使用，不经记事本或 PowerShell 重写。

下列命令在同一个原生 Windows PowerShell 终端执行。仅替换两个已有非秘密路径，`$Destination` 沿用下载步骤。`staging/` 与 `preflight/` 均须尚不存在。

```powershell
$Bundle = Join-Path $Destination 'extracted\nianqing-m6-minimum-dsh-20261203'
$Py = 'C:\现有AstrBot环境\Scripts\python.exe'
$AstrBotConfig = 'C:\现有AstrBot安全目录\cmd_config.json'
Set-Location (Join-Path $Bundle 'source')
$Stage = Join-Path $Bundle 'staging'
if ((Test-Path -LiteralPath $Stage) -or (Test-Path -LiteralPath (Join-Path $Bundle 'preflight'))) {
    throw '已有预检现场，停止审阅；不要覆盖或重跑'
}
New-Item -Path $Stage -ItemType Directory | Out-Null
$Utf8 = New-Object System.Text.UTF8Encoding($false)
function Invoke-M6Stage([string]$Name, [string[]]$Arguments, [string]$Expected) {
    $Raw = & $Py -m experiments.memory_m6 @Arguments
    $Code = $LASTEXITCODE
    $Text = $Raw -join "`n"
    [IO.File]::WriteAllText((Join-Path $Stage ($Name + '.json')), $Text, $Utf8)
    [IO.File]::WriteAllText((Join-Path $Stage ($Name + '.exit.txt')), [string]$Code, $Utf8)
    if ($Code -ne 0) { throw ($Name + '失败，停止并保留现场') }
    $Result = $Text | ConvertFrom-Json
    if ($Result.status -ne $Expected -or $Result.real_model_calls -ne 0) {
        throw ($Name + '状态或零调用计数不符，停止并保留现场')
    }
}
Invoke-M6Stage 'plan' @('plan', '--plan', 'minimum') 'PLANNED_NOT_AUTHORIZED'
Invoke-M6Stage 'prepare' @('prepare', '--plan', 'minimum', '--persistence-profile', 'synthetic-windows-file-sync-v1', '--output', (Join-Path $Bundle 'preflight')) 'PREPARED_ONLY'
Invoke-M6Stage 'check' @('check', '--profile', (Join-Path $Bundle 'm6-minimum-authorized.json'), '--astrbot-config', $AstrBotConfig) 'CONFIGURATION_CHECKED_NOT_TESTED'
Invoke-M6Stage 'startup-check' @('startup-check', '--profile', (Join-Path $Bundle 'm6-minimum-authorized.json'), '--astrbot-config', $AstrBotConfig) 'NATIVE_BINDING_CHECKED_NO_REQUEST'
```

逐条执行；任一步失败、状态不符或结果未知就停止后续命令。`plan` 不读取授权 Profile，其历史状态名称不是撤销授权。`prepare` 明确选择合成策略，初始化真实 journal/数据库生命周期，只捕获两条序列首轮输入，助手回复为空，后续为 `NOT_EXECUTED_AWAITING_PRIOR_REAL_REPLY`。普通命令仍默认 strict；不省略策略参数后临时放宽失败断言。

原生绑定检查不发送请求，也不证明账户余额或模型可达性。现有配置须启用准确 Provider / model、官方根地址 `https://api.deepseek.com` 和单凭据；不改模型别名、额外 body/headers 或代理试错，不追加探针。

预检完成后读取 `preflight/manifest.json`、`summary.json` 及 `prepared/sequence-*.json`：须为 `PREPARED_ONLY`、0 模型请求，两个初始化均完成，Schema 9、WAL、journal 绑定及所选策略检查分别通过。保存 `persistence_reports` 的能力声明和每项 attempted/succeeded。Windows 的 `directory_sync=false` / `directory_durability=unavailable` 是明确边界，不能改成“目录完全持久化”。有 `primary_failure` 时先保留其 stage/reason，不把 Schema 0 或缺文件单独解释成迁移故障。**到此停止，不启动真实对话。**

## 保存完整记录并直接反馈

保留整个私有现场，通过已有项目直接通道向 Codex 反馈；用户不需要搬运文件。未配置接收通道时，报告待接收并保留目录，不提交运行材料到公开仓库。至少提供：

- `delivery-receipt.json`、交付/源码 SHA、文件摘要、Windows/Python/AstrBot/SQLite 版本、本地文件系统类别、开始/结束时间。
- `staging/` 全部 JSON 和退出码，`preflight/` 全部现存材料，包括 manifest、summary、planning-analysis、逐序列记录、两个合成数据库及各自 privacy journal。
- 简短报告：执行过哪些步骤、首个失败 stage/reason、能力声明与操作计数、缺失项，确认真实请求数 0；未执行项如实标明。

初始化失败时不做完整封存或补造摘要；保留临时文件及现存 WAL/SHM，不删除孤立 journal、手工重绑、跳过 fsync、修改生产代码或用 WSL 结果替代原生 Windows。成功封存也只排除清单明确列出的已 checkpoint 临时 sidecar；主库与 journal 仍校验。不得仅返回截图或结论，遗漏原始记录应标明原因。

不回传 AstrBot 原始配置、Key、headers、环境变量全集、真实角色库、私人聊天或隐藏推理。若旧目录存在模型执行，另保留原 `control/`、`results/`、wire 记录和逐轮材料并先对账；不删除一次性标记或借新包补跑。后续模型质量仍按事实与记忆、人格连续性、自然度、记忆更新四维人工审阅，当前均未评；结构化事件图缺口与短期污染也须单列，不能以预检或 `COMPLETED` 代替。

原生 CI [run 47102810847](https://github.com/shfjq/NianQing/actions/runs/47102810847) 已 `SUCCESS`：Windows Python 3.12.10（检查 `144240675600`）与 Linux Python 3.12.16（检查 `144240675362`）各 **35 passed、0 failed、0 skipped**。早次 Windows 5 项失败已证实为测试审计 hook 在 Proactor 自管道创建前启用；修复仅提前创建原生 loop，hook 后连接与 DNS 仍明确拒绝，生产网络权限未改。完整本地回归仍在运行，继续保留 `PENDING`；详见 [TEST-REPORT.md](TEST-REPORT.md)。这些结果不宣称 DSH Windows 实机、生产 Windows、ACL 或 SSD 断电资格通过。

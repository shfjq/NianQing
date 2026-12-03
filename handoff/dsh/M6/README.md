# M6：DSH 固定仓库交付与 Windows 实测说明

本目录是当前交付入口，取代聊天中的临时下载及用户手工搬运流程。**DSH直接自动获取，用户不需要下载、解压或转交文件。** 根目录[Agent规范](../../../AGENTS.md)要求以后所有阶段采用相同结构。

## 1. 固定版本和授权

- 任务：M6 minimum，DSH负责Windows实机，Codex负责源码和结果审查。
- **源码Commit**：`a17df3eedabaf4130f8bd4c2000b11137729f05f`，v0.6.0a41 / Schema9 / AstrBot4.29.4。
- **交付Commit**：使用Agent最终交接消息中的完整40位SHA传给 `Get-M6.ps1 -Commit`。它固定本目录，和包内源码Commit分开；不使用漂移的main链接。
- 授权 `USER-M6-MINIMUM-DSH-20261203`：2组×10轮、20次聊天+17次真实记忆提取，**总计最多37次请求，单次最多400输出Token**。最大输出参数总量14,800 Token。
- Provider：`nianqing-deepseek-flash`，模型仅 `deepseek-flash`。无额外probe、自动重试、pro或91次方案。
- **本次重新发布不是新额度。** 任何旧包/旧目录已经发起的请求仍计入同一37次授权；存在旧实测或结果未知时，先停止对账，不能从新解压目录重跑。

Codex真实模型调用0；真实结果 `PENDING_DSH_RESULT`。下载、解压、零调用预检或COMPLETED均不等于模型质量通过。生产人格、数据库、QQ、Schema及fusion/rank/compact/正式恢复开关保持原状。

## 2. 文件与校验规则

| 文件 | 内容 |
| --- | --- |
| `README.md` | 本操作说明，执行和结果记录以本页为准 |
| `manifest.json` | 任务、确切源码Commit、文件列表、执行要求及37次预算 |
| `SHA256SUMS` | README、manifest、下载器、ZIP的SHA-256 |
| `Get-M6.ps1` | 固定交付Commit自动下载、校验和安全解压；不会执行模型测试 |
| `package.zip` | M6必需源码、专项测试、合成语料/参考、非秘密授权及空白报告模板 |

`SHA256SUMS`不递归包含自身，避免自哈希循环；其独立SHA-256和下载器SHA由最终可信交接指令提供。只从同一服务器下载哈希和文件，不能独立证明真实性。先核验下载器再执行，下载器先核验清单摘要再核验所有文件。

包内源文件是上述源码Commit的**明确必要子集**，逐文件保持原字节；不是整仓库导出。不附带无关M4人工盲评答案、validation/holdout、APK、历史压缩包、生产数据库或凭据。M6运行代码、语料、版本和授权未改变。原完整临时包及原封存材料保留未覆盖，包内 `package-manifest.json` 记录新旧容器关系和源文件摘要。源码中历史说明关于“完整仓库”和“用户转交”的描述不适用于当前容器/交接方式，以本页为准。

## 3. DSH 自动获取

由DSH执行最终交接消息中的固定命令：它通过HTTPS下载并核验 `Get-M6.ps1`，再调用：

```powershell
& $Bootstrap -Commit $Commit -Destination $Destination -ExpectedSumsSha256 $SumsSha256
```

三个值由最终可信指令固定或自动生成，不从main或新下载的清单中反向推导信任。Windows PowerShell5.1+可用；下载器不需要Python或Provider凭据。

下载器只访问固定GitHub静态地址，拒绝跳转/重试/错误响应、未知清单条目、哈希不符、已有目录、链接、危险ZIP路径和异常解压规模；失败保留现场，不覆盖或清空。下载网络请求不属于DeepSeek模型请求。

成功状态为 `VERIFIED_EXTRACTED_NOT_RUN`。`$Destination` 保存5份交付文件、`delivery-receipt.json`和 `extracted/nianqing-m6-minimum-dsh-20261203/`。回执记录交付/源码Commit、实际SHA、时间、阶段和结果；不会保存API配置或自动启动测试。

已有目标目录时不要删除或强行覆盖。静态下载失败可由DSH审阅下载阶段后处理；任何可能的真实模型执行失败/未知，仍遵循本授权不得补跑的规定。重新下载不恢复额度。

## 4. Windows 零调用预检

使用现有AstrBot的Python3.12完整路径；现有AstrBot须为4.29.4。配置只读原安全路径，Key不放到本目录、Profile、Git、命令参数或聊天。只配置下列两个**非秘密路径**；`$Destination`沿用自动获取指令中的值：

```powershell
$Bundle = Join-Path $Destination 'extracted\nianqing-m6-minimum-dsh-20261203'
$Py = 'C:\现有AstrBot环境\Scripts\python.exe'
$AstrBotConfig = 'C:\现有AstrBot安全目录\cmd_config.json'
Set-Location (Join-Path $Bundle 'source')
$Stage = Join-Path $Bundle 'staging'
if (Test-Path -LiteralPath $Stage) { throw '已有预检记录，先审阅；不要覆盖' }
New-Item -Path $Stage -ItemType Directory | Out-Null
$Utf8 = New-Object System.Text.UTF8Encoding($false)
function Invoke-M6Stage([string]$Name, [string[]]$Arguments, [string]$Expected) {
    $Raw = & $Py -m experiments.memory_m6 @Arguments
    $Code = $LASTEXITCODE
    $Text = $Raw -join "`n"
    [IO.File]::WriteAllText((Join-Path $Stage ($Name + '.json')), $Text, $Utf8)
    [IO.File]::WriteAllText((Join-Path $Stage ($Name + '.exit.txt')), [string]$Code, $Utf8)
    if ($Code -ne 0) { throw ($Name + '失败，停止并保留记录') }
    $Result = $Text | ConvertFrom-Json
    if ($Result.status -ne $Expected) { throw ($Name + '状态不符，停止') }
}
Invoke-M6Stage 'plan' @('plan', '--plan', 'minimum') 'PLANNED_NOT_AUTHORIZED'
Invoke-M6Stage 'prepare' @('prepare', '--plan', 'minimum', '--output', (Join-Path $Bundle 'preflight')) 'PREPARED_ONLY'
Invoke-M6Stage 'check' @('check', '--profile', (Join-Path $Bundle 'm6-minimum-authorized.json'), '--astrbot-config', $AstrBotConfig) 'CONFIGURATION_CHECKED_NOT_TESTED'
Invoke-M6Stage 'startup-check' @('startup-check', '--profile', (Join-Path $Bundle 'm6-minimum-authorized.json'), '--astrbot-config', $AstrBotConfig) 'NATIVE_BINDING_CHECKED_NO_REQUEST'
```

四项均不得发真实模型请求。`plan`未读取Profile，所以状态仍为历史命名 `PLANNED_NOT_AUTHORIZED`，不是撤销当前授权。原生绑定检查不证明余额/模型可达性，不追加探针。原生API地址须为 `https://api.deepseek.com`、单凭据、正确启用ID/model；不改模型别名、body、headers或代理试错。随包Profile为UTF-8无BOM，保持原字节。

**已知Windows门槛**：独立privacy_journal仍使用目录open/fsync，原生Windows兼容没有实机通过证明。`prepare`不为PREPARED_ONLY时必须停止，保留manifest/退出码/现存文件；不跳过fsync、不修改生产代码、不用WSL结果替代、不发付费探针。本次发布没有修复或放宽该门槛。

## 5. 仅运行一次

预检全部通过，且DSH确认本授权此前没有真实执行后，在同一终端执行：

```powershell
& $Py -m experiments.memory_m6.dsh_once --workspace $Bundle --astrbot-config $AstrBotConfig --confirm-isolated-windows
$RunExit = $LASTEXITCODE
[IO.File]::WriteAllText((Join-Path $Stage 'real-run.exit.txt'), [string]$RunExit, $Utf8)
```

固定输出 `results/m6-minimum-20261203/`；请求前永久独占记录在 `control/m6-minimum-20261203.started.json`，退出另记finished。不能删除标记、复制包、换目录或直接调用底层run来重用授权。这个本地协作标记不是跨设备防回滚服务；37次总上限依然覆盖所有执行。

每序列从新的隔离Schema9库开始，六轮历史窗口；每轮真实回复和抽取使用同一指定Provider。后续轮次沿用前面真实、已提交且通过D2安全门的回复；不得用准备参考/fixture补答案。计划内重启打开同一隔离库，不启用恢复。任何超时、无效抽取、来源/版本/权限/提交失败或结果未知均停止，不补跑，不为凑齐37次重试。无QQ真实发送。

完整执行通常为 `manifest.status=RECORDED_UNREVIEWED`，launcher为 `EXITED_UNREVIEWED`，仅表示记录完成。保留每轮真实输入/模型参数、记忆来源和精确版本、上游回执、原始可见回复、最终输出、实际写入/更正和Provider真实usage；缺usage保持未测，不推算账单。

## 6. DSH 保存与直接反馈

运行退出后填写 `$Bundle/execution-report.txt`，如实记录Windows/Python/AstrBot、交付与源码SHA、时间、退出码、预留/响应/聊天/抽取计数、未知和失败。事实与记忆、人格连续性、自然度、记忆更新分别NOT_REVIEWED或人工评价，不能用COMPLETED替代。

保留整个私有目录；至少保留交付回执、staging、preflight、control及results全部文件、各合成库/journal、manifest/hash、逐轮JSON和报告。正常封存仅排除明确列出的已checkpoint临时sidecar；异常退出保留现存WAL/SHM，不伪造完整状态。

**DSH通过已有项目直接通道返回记录给Codex审查，不让用户下载或转交。** 未配置直接接收通道时，DSH保留私有目录并报告待接收；不自动把运行ZIP、配置、Key、真实人物库或私人路径提交公开仓库。本次下载器不会上传任何结果。

长期回忆须区分真正长期版本入模、六轮短期历史和近期答案污染；事件图未自动形成就记录缺口；本轮不能证明人格多年成长、Windows/SSD断电、跨设备恢复或真实QQ投递。收到实际记录后再形成四维报告和下一阶段建议，当前 `PENDING_DSH_RESULT`。

## 7. 验证范围

原源码Commit本地完整回归3061通过、0失败/0跳过，Actions #71已通过；不是本次真实M6或Windows验收。当前公开容器、下载脚本和专项验证结果见仓库 `docs/memory-v2/M6-public-handoff.md`，未有实机验证的项目如实保持未验证。

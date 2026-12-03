# M6.1：原现场离线诊断检查点

**本次只做零 API 调用的原现场诊断，停止点是 DSH 返回完整离线记录。M6.1 尚未完成，原故障修复及恢复继续执行均未验收；不要启动真实对话。** Codex 本轮真实模型请求 0，DSH 本次诊断结果为 `PENDING_DSH_EXACT_PARENT_RECORD`。

M6 原运行完成 5/20 轮，第 1 组第 6 轮中断，第 2 组未启动。用户最新授权仍有效：原总量 **37 请求，已用 9＝5 聊天＋4 抽取，剩余最多 28＝15 聊天＋13 抽取**，每次最多 400 输出 Token，仅 `nianqing-deepseek-flash` / `deepseek-flash`，无重试、探针、pro 或 91 次方案。本次交付不消耗该余量，不重跑前五轮，不重置旧授权。旧报告的“30 次余量”和重跑完整 20 轮建议不采纳，原报告保持原字节，见 [CONTINUATION](CONTINUATION.md)。

## 版本和交付内容

- 最终新源码 Commit：`2d4bd579491f1cea2e05b1236fbc06c501d44d40`（C2），已冻结并推送；本地完整回归 **3318 passed、0 failed、0 errors、0 skipped，844.19 秒**，320 份 Python 源码前后逐字节摘要完全一致。首次检查点 `20e3e9c19b5fb178c9945b8cf94dd1c0cee6b770` 的观测兼容问题已作最小源码修复；正式包不采用该中间源码。
- 原运行源码：`64e8cf41a62b9e7d15931202a3f9f8830fe9365d`；原交付：`227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc`，仅作为 parent 身份，不是 M6.1 交付 Commit。
- 交付 Commit：使用调用方最终可信指令提供并固定的完整 SHA；它固定本目录全部交付文件，与包内源码 Commit 分别记录。本文件不写自身交付提交值，也不使用漂移 main 链接。
- 外层共 10 份文件：本页、`WINDOWS-LIMITATIONS.md`、`TEST-REPORT.md`、`INVESTIGATION.md`、`OFFLINE-REPORT.md`、`CONTINUATION.md`、`Get-M6.ps1`、`manifest.json`、`SHA256SUMS`、`package.zip`。manifest 为 format 3，诊断包根名固定 `nianqing-m61-diagnostic-dsh-20261203`。

`package.zip` 包含明确必需的源文件、诊断工具、可独立运行且依赖完整的合成测试，以及审计过的旧版 124 文件源码参考 ZIP，其 SHA-256 为 `b555954f674aa303a928223a1c92b269c90b8107c32604063c75a4129ab734cf`。缺少配套 helper/fixtures 的仓库集成测试不装入运行包；完整框架集成/业务回归在完整仓库及 CI 验证，不能声称包内支持整仓库测试。包不附旧 37 请求授权文件或付费 Profile。

旧 ZIP 仅是独立源码参考，不含原运行库、模型结果或私人检索/上下文，也不自动执行。源码及交付 Commit 分别核对；校验清单不自包含，最终交接另给独立摘要。实际解压源码为 125 文件子集，其测试、最终脚本复核及摘要在仓库 baselines 单列记录；不把完整仓库测试数当作包内文件数。能力边界、已测范围和调查结论分别见其余五份文档。

20e3 的原生 CI [run 47123297392（#9）](https://github.com/shfjq/NianQing/actions/runs/47123297392) 曾在 Windows/Linux 各 248 项通过，但其首次完整本地回归实际为 **3315 passed、1 failed、0 skipped，914.99 秒**；同源 Plugin CI #81 实际为 3314 passed、1 failed、0 errors、1 skipped，共 3316 项，两者分别保留。唯一失败来自新增诊断 audit 类别推进隐私证明 watermark，不能用专项通过掩盖。最小修复使用既有 `model` 类别和固定 `chat_failure_diagnostics_v1` 单键封装，不修改 privacy_proof、reconciliation 或 journal 校验。

C2 最新联合专项 **12 passed、0 failed、0 errors、0 skipped，45.53 秒**，包含原两项隐私对账、8 项框架诊断及两项新 proof 测试。C2 原生 CI [run 47128886263（#10）](https://github.com/shfjq/NianQing/actions/runs/47128886263) 已实际 SUCCESS：Windows Python 3.12.10 / Linux Python 3.12.16 各 **249 tests、0 failed、0 errors、0 skipped**，模型 0。[Plugin CI #82](https://github.com/shfjq/NianQing/actions/runs/47128885963) 也已 SUCCESS：总 3318 项，**3317 passed、0 failed、0 errors、1 skipped**，与本地 3318 全通过分别记录，见 [TEST-REPORT](TEST-REPORT.md)。这是本轮观测兼容修复，**不是原 M6 根因修复**，不解锁剩余请求。

下载器草案在 Linux PowerShell 7.7 的离线夹具中实际 20/20 通过，模型 0；不代表 Windows PowerShell 5.1 资格。文档封存后的最终下载器复核、包内子集测试及 checksum 以仓库 baselines 的独立记录为准，不在本文件写入自身递归摘要。

## DSH 自动获取

DSH 使用最终可信交接中的固定 SHA 指令自动下载并核验 `Get-M6.ps1`，再执行：

```powershell
& $Bootstrap -Commit $Commit -Destination $Destination -ExpectedSumsSha256 $SumsSha256
```

脚本摘要及 `$SumsSha256` 来自独立可信交接，不从新下载的文件倒推信任。`$Destination` 使用全新绝对路径；下载器只下载、校验、解压并留回执，不自动运行诊断或模型。源码、manifest、摘要任一不符就停止；不覆盖旧目录。用户不需要搬运文件。

## 先检查运行环境，再执行两项零调用命令

使用 DSH 现有 AstrBot 4.29.4 环境的 Python 3.12 完整路径，在原生 Windows 执行。原运行应已退出，整个原交付、`results/`、`control/` 和回执保持原位。`$ParentRun` 由 DSH 根据本机已有原报告填入原 `results/m6-minimum-20261203` 的真实完整路径；不要用报告节选、新造 fixture 或仅复制数据库替代，不让用户查找路径或搬运资料。下列本机路径占位符不上传公开仓库。

```powershell
$Bundle = Join-Path $Destination 'extracted\nianqing-m61-diagnostic-dsh-20261203'
$Py = 'C:\现有AstrBot环境\Scripts\python.exe'
$ParentRun = '<原M6结果目录的完整路径>'
$Output = '<源码及原M6整包之外、尚不存在的M61诊断目录>'
Set-Location (Join-Path $Bundle 'source')
$Stage = Join-Path $Bundle 'staging'
if (Test-Path -LiteralPath $Stage) { throw '已有私有预检记录，停止审阅，不覆盖' }
New-Item -Path $Stage -ItemType Directory | Out-Null
$Utf8 = New-Object System.Text.UTF8Encoding($false)
$RuntimeScript = @'
import sys, json
result = {"os": None, "python": ".".join(map(str, sys.version_info[:3])),
          "astrbot": None, "sqlite": None, "ok": False}
try:
    import platform, sqlite3, importlib.metadata
    result.update(os=platform.system(), astrbot=importlib.metadata.version("astrbot"),
                  sqlite=sqlite3.sqlite_version)
    result["ok"] = sys.version_info[:2] == (3, 12) and result["astrbot"] == "4.29.4"
except BaseException:
    pass
print(json.dumps(result, sort_keys=True))
sys.exit(0 if result["ok"] else 2)
'@
$RuntimeRaw = $RuntimeScript | & $Py -
$RuntimeExit = $LASTEXITCODE
$RuntimeText = $RuntimeRaw -join "`n"
[IO.File]::WriteAllText((Join-Path $Stage 'runtime.json'), $RuntimeText, $Utf8)
[IO.File]::WriteAllText((Join-Path $Stage 'runtime.exit.txt'), [string]$RuntimeExit, $Utf8)
if ($RuntimeExit -ne 0) { throw 'Python/AstrBot版本检查失败，停止诊断' }
$Runtime = $RuntimeText | ConvertFrom-Json
if (-not $Runtime.ok -or $Runtime.os -ne 'Windows') { throw '非指定原生Windows环境，停止诊断' }

& $Py -m experiments.memory_m6.continuation plan
if ($LASTEXITCODE -ne 0) { throw 'plan失败，停止并保留记录' }
& $Py -m experiments.memory_m6.continuation diagnose --parent-run $ParentRun --output $Output
```

runtime 脚本仅使用标准库，只输出系统/Python/AstrBot/SQLite 版本和布尔状态 JSON；错误版本以退出码 2 停止，不使用可能被优化移除的 assert，不输出异常栈或配置。它是执行手册的前置检查：诊断 CLI 本身尚未强制 Python/AstrBot 版本，不能把不匹配环境的重放异常归因于原 M6。付费 `run` 的硬拒绝不受此区别影响。

逐条记录最终 JSON 和退出码；失败即停止。`plan` 应显示原 37／已 9／余 28、`paid_calls_enabled=false`。`diagnose` 成功预期 `OFFLINE_RECORDED_NOT_QUALIFIED`、`real_model_calls=0`、`parent_unchanged=true`、`paid_continuation_enabled=false`；这表示诊断已记录，**不是根因修复或续跑资格通过**。任何失败/未知保留现存输出，不自动重试、换目录补跑或修改原文件。

诊断不接受、不读取 AstrBot API 配置，不需要凭据、模型连通性探针、安装 Web 服务或私钥。默认使用包内冻结旧版 ZIP；`--legacy-source` 仅在有完整旧源码并能逐文件匹配 124 项审计清单时选用，不必 Git/gh，也不能填任意旧目录绕过校验。原现场缺失、活跃/非空 WAL、pending 或其他不完整证据均拒绝；不手工 checkpoint 原库以制造合格状态。

## 原样保存并直接反馈

诊断对 legacy / candidate 各建独立、私有的新快照，保留五轮真实 parent 记录及旧失败事件；新第六轮尝试使用新 event ID。旧 failed 第六轮和原一次性标记不清除、不重置、不重绑。当前 D2 已合法裁掉的历史不强行补入。

保留新输出的 `control/`、`parent-verification.json`、`source-verification.json`、`summary.json`、`legacy/` 与 `candidate/` 全部文件，包括各自 `snapshot-verification.json`、`state/` 主库/journal、`replay/` 逐轮记录、五字段元数据、输入对照及窗口格式探针。失败时保留已存在部分、临时文件及副文件，列明缺失；不只交截图或成功摘要。

通过已有项目直接通道返回原始诊断材料及交付回执、源码/交付 SHA、私有 `staging/runtime.json` 及退出码、执行时间和其他退出码。尚无接收通道时报告“待接收”，保留私有目录；不让用户下载转交，不公开原数据库、完整五轮回复、检索/上下文、私人路径或运行资料。公开可提供经核验的非秘密元数据，API Key、配置、headers、异常消息和堆栈文本始终不回传。

到此停止。summary 的 `original_exception_reproduced` 仅由旧源码重放出现 generic 异常而置 true，不证明历史已丢失类型的原异常或同一根因；新 type/stage 也不反签旧 trace。`root_cause_confirmed`、`source_fix_qualified`、`paid_continuation_enabled` 保持 false，无复现、输入缺口或比较未知均不能解锁剩余 28 请求。付费入口当前在读取任何配置前硬拒绝，详见 [CONTINUATION](CONTINUATION.md)。

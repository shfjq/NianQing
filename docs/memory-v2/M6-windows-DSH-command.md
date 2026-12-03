# 给 DSH：固定 Windows 修复包的自动获取指令

此页交给 DSH 执行，不要求用户下载或转交文件。固定执行包 Commit **227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc**；包内正式源码 Commit **64e8cf41a62b9e7d15931202a3f9f8830fe9365d**。业务v0.6.0a41 / Schema9。

## 第一步：原生 Windows PowerShell 自动获取

使用已经获准的正常 Windows PowerShell 环境，不更改组织的执行策略。以下只访问公开固定 GitHub HTTPS 下载，不读取 Provider Key、不运行模型。路径已存在则停止并保留，不删除后重跑；源码、交付、下载都不能重置旧37次总授权。

```powershell
$ErrorActionPreference = 'Stop'
$Commit = '227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc'
$Base = Join-Path $env:LOCALAPPDATA 'NianQing-DSH'
$Destination = Join-Path $Base 'M6-Windows-227cb949'
if (Test-Path -LiteralPath $Destination) { throw '已有交付现场，停止并保留' }
[IO.Directory]::CreateDirectory($Base) | Out-Null
$Bootstrap = Join-Path $Base ('Get-M6-' + [guid]::NewGuid().ToString('N') + '.ps1')
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Invoke-WebRequest -UseBasicParsing -MaximumRedirection 0 -Uri ("https://raw.githubusercontent.com/shfjq/NianQing/$Commit/handoff/dsh/M6/Get-M6.ps1") -OutFile $Bootstrap
if ((Get-FileHash -LiteralPath $Bootstrap -Algorithm SHA256).Hash.ToLowerInvariant() -ne '1c58ebd58ff862001f3e5dc5ccfe83c93fc92b3f90c98e4b00ca0a2adf1ba027') { throw '下载器摘要不符，保留并停止' }
& $Bootstrap -Commit $Commit -Destination $Destination -ExpectedSumsSha256 '4c6640c63edd5a8bee02da9e78da7fece74580fbc2085c6a30fda4a985fd9bf3'
if (-not $?) { throw '交付失败，停止并保留全部记录' }
$Receipt = Get-Content -LiteralPath (Join-Path $Destination 'delivery-receipt.json') -Raw | ConvertFrom-Json
if ($Receipt.status -ne 'VERIFIED_EXTRACTED_NOT_RUN') { throw '交付未完成，停止并保留' }
```

不使用 `iex`，不按漂移 main 下载，不依赖下载文件自身声明的摘要建立信任，不用 ExecutionPolicy Bypass 绕过本机策略。下载器已在 PowerShell7.7/Linux 对17项离线反例及真实公开HTTPS提取验证；Windows5.1下载器仍须DSH本机验证，不能用Linux结果代签。

## 第二步：只做零调用预检

读取 `$Destination\README.md`，按其中四步 `plan` → 显式合成策略 `prepare` → `check` → `startup-check` 执行。现有 AstrBot Python和安全配置路径由DSH使用本地已有值，不回传密钥。授权Profile及JSON原字节保留，不用记事本/PowerShell重写造成BOM。必须使用原生Windows，不能用WSL。

本次唯一允许的目录持久化缺口为显式 `synthetic-windows-file-sync-v1`，严格绑定每条序列的新建空隔离目录。生产默认仍strict，缺目录屏障就拒绝；不能改全局配置或旧数据绕过拒绝。各阶段检查准确状态、退出码及real_model_calls=0。

任一步失败/超时/未知就停止：保留收据、staging、全部preflight、合成库及journal，特别保留primary_failure和分项持久化计数。旧f348失败现场、已发布未绑定日志及已有真实请求标记原样保留。当前包不自动修复旧现场。

**四步结束立即停止，不执行 `run` 或 `dsh_once`，不发API探针。** DSH经已有项目直接通道返回完整记录；通道未建立则保留私有目录并报告待接收，不让用户充当搬运工，不公开提交运行材料。模型质量、DSH实机、目录/ACL/SSD掉电仍分别验收。

完整边界：[平台限制](../../handoff/dsh/M6/WINDOWS-LIMITATIONS.md)、[测试报告](../../handoff/dsh/M6/TEST-REPORT.md)、[原始证据](baselines/M6-windows/README.md)。

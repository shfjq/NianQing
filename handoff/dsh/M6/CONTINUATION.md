# M6.2 DSH 执行说明与原预算保护

**本次不是付费 continuation：先完成真实插件链路零网络诊断，到此停止。** 工具源码为 `2e43e30458592e55880ef39363fe63f6a5726b37`；当前任务预算 0。原剩余 28 请求授权继续保留，技术门关闭。

## 额度没有重置

| 类型 | 原上限 | 原已用 | 原尚余 |
| --- | --- | --- | --- |
| 聊天回复 | 20 | 5 | 15 |
| 记忆抽取 | 17 | 4 | 13 |
| 总请求 | **37** | **9** | **28** |

本轮只使用 `deepseek-flash` 的模型标识准备虚假凭据请求，实际不发送 HTTP，不产生模型回复或 Token usage。每次输出参数仍至多 400；原余量最大输出参数规划为 11,200 Token，不是实际用量或账单。没有 pro、probe、自动重试或 91 次方案。

用户已明确 28 授权继续有效，不需要重复问授权；但它不能替代根因、修复和执行资格证明。报告里的旧授权建议、重新下载、换目录、复制包或新 campaign 都不能增加额度。不得运行旧的 37 请求 `run` / `dsh_once` 入口绕过本任务。

## 取包与环境

1. 从最终可信交接的固定完整 Commit 自动下载并独立校验 Get-M6.ps1 和 SHA256SUMS，再安全提取到全新目录；保存回执。不要使用浮动 main、未校验远程执行或覆盖旧目录。
2. 使用 DSH 已有原生 Windows / AstrBot4.29.4，原报告的已知 Python3.12.10、SQLite3.49.1 须匹配。其他Python3.12或Linux仅软件诊断，即使两源内部都B，总体仍保守C。Linux3.12.16不能冒充原Windows3.12.10；历史未记录的OpenAI/HTTPX版本保持未知。
3. 原 M6 退出且已封存，原 parent 全部文件和标记保持原位。原路径由 DSH 根据本机既有资料处理，不让用户转交文件。
4. 选源码和原 M6 整包之外、尚不存在的新私有输出目录，不使用生产数据库或原 M6.1 diagnosis 目录。

取包示例、两条命令及自动保存标准输出/退出码的完整 PowerShell 步骤见 [README](README.md)。CLI 实际核验软件运行门、原已知运行时及来源条件；任何预检失败都保留记录后停止，不手工删 WAL、改 Schema 号、重绑 journal 或修 parent 使其过门。

## 只有两条诊断命令

```powershell
$ErrorActionPreference = 'Stop'
& $Py -m experiments.memory_m6.transport_diagnosis plan
if ($LASTEXITCODE -ne 0) { throw 'plan失败，停止' }
& $Py -m experiments.memory_m6.transport_diagnosis diagnose --parent-run $ParentRun --output $Output
if ($LASTEXITCODE -ne 0) { throw '诊断未完整结束，保留记录并停止' }
```

其中 `$Py`、`$ParentRun`、`$Output` 由 DSH 在本机设置，具体约束见 README。以上是命令摘要，实际执行应采用 README 完整版本，把stdout/exit保存到全新diagnostic-launch目录（不能预先创建CLI要求尚不存在的Output）；不记录异常消息或堆栈。plan 不应读取 Provider 配置、原数据库或凭据；应显示本次上限 0、原 37/9/28、paid=false。diagnose 只读核验原 parent，每源创建独立快照、新 attempt 和新的 started/finished 标记，执行原第六轮到硬拦截或更早失败为止。

`run` 固定返回 REFUSED / M62_REAL_REQUESTS_NOT_AUTHORIZED；没有 `--force`、真实凭据参数、网络放行、自动解锁或后接的付费命令。不用重新生成五轮，不向 QQ 发送内容，也不改生产人格、Schema 或业务开关。

## 如何处理退出和分类

- 退出码 0 只说明当前工具按合同完成记录，不说明原问题已修复、A/B/C/D 已人工认定，或 M6 已完成。
- 正常完整记录的状态是 ZERO_NETWORK_DIAGNOSTIC_RECORDED_NOT_QUALIFIED；先看summary总体classification/reconstruction_gaps/acceptance_scope，不能只摘逐源或pair的B。parent未核验、有gaps、原Windows/Python3.12.10/SQLite3.49.1未还原时，总体C / SOFTWARE_TEST_ONLY，finished与CLI口径相同。B是预期HTTP拦截仍未复现；C是不可精确核验；两者都不允许续跑。
- A 的类型/阶段来自这次新观察，不能自动反签为原历史异常；D 也只是满足严格比较条件的候选版本差异，须源码审查。
- 程序异常、超时、安全拒绝、缺文件或部分输出：保存已有文件和退出码，停止，不自动换目录补跑，不覆盖现场。

完整规则见 [调查方案](INVESTIGATION.md)。原异常、修复资格、真实连续20轮四维质量都不预填通过。

## 必须保存并直接反馈

保留下载回执、diagnostic-launch中的两份stdout JSON和exit、固定交付/工具/两源身份、环境 JSON 与命令退出码、原 parent 前后哈希、parent/source/快照验证、started/finished、各源新克隆、原五轮与旧失败核验、实际检索及精确版本、上下文/参数/传输证据、五字段、分类、运行时/SDK 源摘要和所有输入对照。以实际输出清单为准，失败时也保留部分、临时和副文件并注明缺项，不能只交截图或成功摘要。

通过已有项目直接通道返回完整私有资料；无接收通道就保留目录并报告“待接收”。不公开上传原数据库、原回复、上下文、生产配置或私人路径，不让用户下载转交。异常消息、堆栈文本、headers、真实 Key 不属于交付内容。

后续由 Codex 根据实际结果决定最小修复；若需再验证，沿用原剩余预算和原五轮，不重新授权或重放前五轮来代替技术治理。**本包没有付费执行能力，本次到这里结束。**

## 本地工程验收范围

冻结330份Python的完整本地回归实际3562 passed、0 failed/errors/skipped，1018.26秒（361项真实框架配替身，原audioop警告一项）。运行从bb1开始，至2e43结束只新增attributes、330Python哈希不变，因此只认证该冻结源码兼容性。后续两个出版测试/脚本的改动及新增Windows检出测试不补签到这个全量数字中，应单独验证并以最终交付CI另报。它仍不代表DSH原现场、真实模型或原根因修复。

本次固定工具源2e43的 [Hosted Native14](https://github.com/shfjq/NianQing/actions/runs/47258385110) 已实际SUCCESS：Windows3.12.10（job144791406367）与Linux3.12.16（job144791406812）各489 passed、0 failed/errors/skipped。本结果不等于DSH原现场、目录掉电或ACL验收；源Plugin86及最终交付CI仍按各自SHA另报。

封装软件验证补充：实际解包后的C6源码127份前后哈希一致，7份独立测试文件共346 passed、0 failed/errors/skipped，201.02秒；测试不读取文档，因此最终仅文档重封不能冒充新源码测试。最终下载器在PowerShell7.7/Linux离线夹具27/27通过，0真实模型请求、0外部下载；不等于Windows PowerShell5.1实机。 新仓库Windows检出3项通过（1.00秒）另记、不补签3562全量；当前只读复核无新阻断，77生产+3依赖/许可字节未变。出版static、公开下载及最终交付CI在封存后按固定SHA核验，实际结果由最终交接/基线提供，不预填通过或递归写自身哈希。

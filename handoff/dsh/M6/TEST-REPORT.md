# M6.1 软件测试报告

**最终源码 Commit：`2d4bd579491f1cea2e05b1236fbc06c501d44d40`（C2），已冻结并推送。C2 本地全量、原生 Windows/Linux CI 及 Plugin #82 已通过；DSH 原现场诊断仍待实际返回。** 20e3 首次全量的 1 项真实失败及兼容修复记录保留。本报告区分软件协议、明确替身与真实运行；Codex 本轮真实模型请求 0，剩余 28 请求未消耗，M6.1 未完成、恢复执行未验收。

## 已核验的局部结果

| 范围 | 实际结果 | 原始记录 |
| --- | --- | --- |
| 安全五字段元数据模块 | 93 passed、0 failed、0 skipped，0.188 秒 | `m61-chat-diagnostics.xml`；最新记录比早先 92 项摘要增加 1 项 |
| 安全模块＋离线 replay engine 联合最终专项 | 125 passed、0 failed、0 skipped，38.49 秒 | 93 项安全＋32 项 engine；与上行有重叠，不重复计数 |
| 真实 AstrBot 框架配明确替身 | 8 passed、0 failed、0 skipped，39.811 秒 | `m61-framework-diagnostics-initial.xml` |
| Parent 只读验证、快照及完整 CLI 端到端 | 39 passed、0 failed、0 skipped，17.16 秒 | 新增完整 CLI；原 38 项 validated、6.658 秒记录保留 |
| Continuation CLI 边界 | 41 passed、0 failed、0 skipped，0.202 秒 | `m61-continuation-unit-final.xml` |
| 新框架 proof 回归＋原两项隐私对账回归 | 3 passed，8.17 秒 | 观测兼容修复后实际联合检查 |
| 跨平台 synthetic 核心 proof 回归 | 1 passed，1.11 秒 | 元数据前后 proof 完全相同；其他状态 audit 仍改变 proof |
| C2 最新联合专项 | 12 passed、0 failed、0 errors、0 skipped，45.53 秒 | `m61-corrected-targets.xml` / 控制台；原两项隐私对账未改、8 项框架诊断及两项新 proof 测试 |
| 实际解包的 C2 独立源码子集 | 302 passed、0 failed、0 skipped，170.31 秒 | 125 份 Git 原字节源码，302 项独立检查；未包含框架 fixtures，不代表全量或实机 |

文件名是非秘密证据标识，由仓库证据资产图固定其位置、SHA-256 及对应源码。专项已包含在完整回归中，不能重复相加。包内只提供依赖完整的独立测试，缺少 helper/fixtures 的集成测试不打包；上述框架集成与完整业务测试在完整仓库/CI 运行，不能由运行包的文件子集冒充完整测试环境。

独立离线服务链审查中，固定合成语料前六轮经真实插件/存储/回执链及替身全部完成，第六轮为六消息、三组问答、三条历史读取回执；1..6 消息窗口的原生构造/JSON 格式探针均通过。另两种已知受控异常都能产出 `calls=0` 的相同失败外观。手动完整 CLI 在明确 `test_double` parent 上，以实际冻结旧源码 64e8 和新源码双子进程重放，均为 `NO_REPRODUCTION`；五维预期输入匹配，parent 文件哈希完全未变，真实模型 0。这些验证观测/继承机制，不是 DSH 原数据或唯一根因验收；详见 [OFFLINE-REPORT](OFFLINE-REPORT.md)。

## 保留的中间失败

源码 `20e3e9c19b5fb178c9945b8cf94dd1c0cee6b770` 首次完整本地回归：**3315 passed、1 failed、0 skipped，914.99 秒**。唯一失败为原 `test_privacy_reconciliation_astrbot[False]`，拒绝码 `online_uncommitted_state_unverified`。新 `chat_failure_diagnostics` audit 类别推进了 `privacy_proof` 的 `audit_watermark`，这是本轮观测补强引入的兼容 bug，不是原 M6 故障根因。

同一 C1 源码的 [Plugin CI #81 / run 47123297446](https://github.com/shfjq/NianQing/actions/runs/47123297446) 实际失败：共 3316 项，**3314 passed、1 failed、0 errors、1 skipped**，仍是未改动的原隐私对账测试。它与本地 3315 passed、1 failed、0 skipped 的运行记录分别保存，不混写通过/跳过数；原始 annotations 为 `m61-source-c1-plugin-*-annotations.json`。

最小修复仅在 Storage 采用既有 category `model`，outcome 使用固定单键 `chat_failure_diagnostics_v1` 封装 validated 五字段；原 terminal 字符串仍在同一事务最后写入。privacy_proof、reconciliation、journal 校验全部字节未改，不新增类别豁免、不删旧日志。SQL 独立实证与原两项对账回归通过，新框架 proof 与原两项联合 3 passed；另显式 synthetic 跨平台 proof 1 passed。新增两份测试后 Python 源码数为 320，最终完整回归前后全部源码摘要一致。

正式包不采用 20e3。若该中间源曾运行写下独立类别日志，不回写、不删除、不豁免；已形成的 uncommitted / pending 仍保守拒绝并单独人工复核。首次全量失败原样保留，不以无源码变化的反复重跑制造通过。

首次诊断/快照/CLI 测试中的失败原样保留，不删除或改成原 M6 故障。Parent 早次 25 项中 9 失败、29 项中 12 失败；随后 35 和 37 项通过，38 项冻结尝试有 1 失败，最新 validated 38 项通过。这些是检查器合同及测试素材在本轮发现的问题，不是原 DSH 异常的根因。

离线 replay 中间记录包括 14 项中 5 失败、14 项中 4 失败、25 项中 4 失败，全部保留；随后 engine 最终 32 项与安全模块联合 125 项实际通过。已知注入与真实故障分开，任何修复后结论绑定实际源码，不把中间失败抹除。

## 最终软件验证与交付记录

| 检查 | 状态 |
| --- | --- |
| 最终源码 Commit / 回归前后校验 | C2 `2d4bd579491f1cea2e05b1236fbc06c501d44d40`；320 份 Python 源码前后精确摘要全部匹配，见 `m61-final-full-verification.json`；20e3 不作正式包源码 |
| 最终离线 replay 套件 | engine 32 项＋安全模块 93 项联合 125 passed，38.49 秒 |
| 完整本地回归 | 3318 passed、0 failed、0 errors、0 skipped，844.19 秒；含 361 项真实框架集成测试；模型 0 |
| C2 原生 Windows CI | [run 47128886263（#10）](https://github.com/shfjq/NianQing/actions/runs/47128886263) SUCCESS；Python 3.12.10；249 tests、0 failed、0 errors、0 skipped；模型 0 |
| C2 Linux CI | 同一原生 run SUCCESS；Python 3.12.16；249 tests、0 failed、0 errors、0 skipped；模型 0 |
| C2 Plugin CI | [run 47128885963（#82）](https://github.com/shfjq/NianQing/actions/runs/47128885963) SUCCESS；总 3318 项，3317 passed、0 failed、0 errors、1 skipped，不能与本地无跳过结果混写 |
| format 3 下载器、10 文件清单、ZIP、独立摘要 | 草案在 Linux PowerShell 7.7 离线夹具 20/20 passed；不是 Windows PowerShell 5.1 资格。最终包 checksum、封存后脚本复核与包内源码子集测试在仓库 baselines 独立记录 |
| DSH exact-parent legacy / candidate 离线记录 | PENDING_DSH_EXACT_PARENT_RECORD |
| 原异常唯一复现、对应源码修复及技术验收 | ROOT_NOT_QUALIFIED |
| 剩余 28 请求的实际执行 | NOT_EXECUTED_TECHNICAL_GATE_CLOSED |

最终发布者依据实际 XML / 退出码 / run 和 artifact 保留旧失败，记录源码 SHA、时间、通过/失败/跳过及文件摘要。实际 C2 解压源码为 125 文件子集，包内测试范围与其独立结果不等同于上述整仓库全量。最终交付摘要另行封存，不在此报告写入自身递归哈希；旧 M6 的 Windows 或完整回归不能补签为 M6.1 通过。

20e3 原生 CI [run 47123297392（#9）](https://github.com/shfjq/NianQing/actions/runs/47123297392) 曾 SUCCESS：Windows Python 3.12.10 与 Linux Python 3.12.16 各 248 tests、0 failed、0 errors、0 skipped，模型 0。原始证据保留为 `m61-native-windows-annotations.json`、`m61-native-linux-annotations.json` 及 jobs/artifacts；它们不能覆盖全量失败或证明 C2 已通过。两平台完整 CLI parent 是明确替身素材，不是 DSH 原 parent。README 的 runtime 版本门是执行手册前置条件，CLI 版本强制尚未内置，不将不匹配环境的异常归为原 M6。

C2 新原生 CI 独立原始记录为 `m61-source-c2-native-jobs.json`、Windows 检查 `144332789267` / Linux 检查 `144332789958` 的 annotations 及相应 artifacts；Plugin #82 的原始检查为 `m61-source-c2-plugin-144332789376-annotations.json`，并保留 jobs/run/artifacts。两平台原生各 249 项、本地全量 3318 项及 Plugin 3317 passed＋1 skipped 均只证明对应软件/合成范围，不是 DSH 原场景验收。

真实 M6 原报告仅支持“已完成五轮、9 请求、后续中断”的运行事实及其局部评价；不代表 20 轮验收。四维质量、长期脱窗召回、事件图与完整连续性需实际证据，不能用软件测试、替身结果或 `COMPLETED` 代替。

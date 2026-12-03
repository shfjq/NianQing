# M6 第六轮中断：调查状态

**根因尚未唯一确定，当前没有获得资格的原故障修复。** 最终诊断源码为 `2d4bd579491f1cea2e05b1236fbc06c501d44d40`（C2），已冻结并推送；本地全量、原生 Windows/Linux CI 与 Plugin #82 已通过，20e3 中间源不作正式交付。本文基于用户原报告、保留原字节的公开版 `M6-public-result.md`、原源码及明确标注的离线实验，不把报告节选补成原始答卷。

## 已知原运行事实

原交付 `227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc`，源码 `64e8cf41a62b9e7d15931202a3f9f8830fe9365d`。DSH 报告原生 Windows / Python 3.12.10 / AstrBot 4.29.4，第 1 组完成五轮，第六轮 `STOPPED_UNVERIFIED_TURN`、`PLUGIN_DID_NOT_COMMIT_EXPECTED_TURN`，第 2 组未启动；无重试、无备用模型或 QQ。

报告列出的第六轮证据是：检索及历史快照已捕获，事件为 failed，固定 audit 为 `invalid_or_failed_response`，没有 `actual_llm_kwargs`、`calls` 或 `chain`；wire 账本仅有前五轮 9 行，第六轮无 wire 行。原通用异常分支没有保存异常类型/消息，所以不能从旧 audit 恢复具体异常。

Schema 9/WAL、journal 绑定及封存检查的已报告结果与本次前派发故障分开。其成功不能恢复缺失的异常证据，也不能独自证明所有可能原因均已排除。

## 需要收窄的原报告解释

源码顺序是：检索与读取捕获 → 生成参数 → M6 `llm_generate` 观察包装器先序列化 kwargs → append `calls` → chain 检查 → 原生 Provider。

因此 **`calls=0` 不能证明从未进入观察包装器**；append 前的序列化失败也会留下同样外观。wire 账本是另一层发送前请求预留证据，不能把逻辑调用记录直接当 HTTP、服务接收或计费证明。第六轮“六条消息”只是首个差异点，不是已证实的历史长度缺陷。

离线反例已展示：捕获快照保存后发生的 `RuntimeError`，以及 kwargs 序列化阶段发生的 `TypeError`，都能留下 failed、calls0、无 kwargs/chain、六消息/三组历史的相同外观。两者均是人为受控注入，用于证明非唯一性，**都不能宣布为原原因**。完整六轮替身运行及窗口 1..6 格式探针也已通过，不支持“六消息必坏”。

## 本次可观测性补强

每轮只增加五个受约束元数据字段：

| 字段 | 含义与边界 |
| --- | --- |
| `exception_type` | 按可信内置/已审计类型身份映射固定标签；未知为 `UnknownException`，不读取任意自定义类名 |
| `failure_stage` | 仅 `retrieval` / `prompt` / `dispatch` / `provider` / `commit` |
| `primary_failure` | 固定原因码，保留首个失败；诊断失败不得覆盖原业务异常 |
| `dispatch_started` | 已进入派发边界，不等于网络请求已发生 |
| `provider_request_count` | 仅来自可信请求尝试计数器；缺失、错误或未知保持 null，不用逻辑 calls 补成 0 |

不保存异常消息、堆栈文本、任意类/模块名称、headers、凭据或异常中的私密正文。新增安全 trace 是诊断增强，不是原故障修复。原型观察器的 `sys.settrace` 只定位已知 `ChatService.respond` 捕获分支，读取安全异常标签与阶段，不遍历或导出堆栈文本。

## 本轮另外发现的观测兼容 bug

20e3 首次本地全量实际 3315 passed、1 failed、0 skipped（914.99 秒）；同源 Plugin CI #81 共 3316 项，3314 passed、1 failed、0 errors、1 skipped，计数分别保留。唯一原隐私对账测试以 `online_uncommitted_state_unverified` 拒绝。原因是本轮新增 `chat_failure_diagnostics` audit 类别推进隐私证明 watermark。该问题来自新观测代码，发生时点晚于原 M6，**不能当作原 M6 根因**。

最小修复只改 Storage 的落库表示：使用既有 `model` 类别，outcome 为固定 `chat_failure_diagnostics_v1` 单键封装及 validated 五字段；原 terminal 字符串仍在同一事务最后。privacy_proof、reconciliation、journal 校验字节未改，没有新类别豁免或旧日志删除。SQL 实证、框架 proof＋原两项对账联合 3 passed，以及显式 synthetic 核心 proof 1 passed 已取得；C2 最新原对账两项＋诊断八项＋新 proof 两项联合 12 passed（45.53 秒）。C2 原生 CI [run 47128886263（#10）](https://github.com/shfjq/NianQing/actions/runs/47128886263) 已 SUCCESS，Windows Python 3.12.10 / Linux Python 3.12.16 各 249 tests、0 failed、0 errors、0 skipped，模型 0。C2 本地全量实际 3318 passed、0 failed、0 errors、0 skipped（844.19 秒，含 361 框架集成），320 份 Python 源码前后摘要全部一致；Plugin #82 则为总 3318 项、3317 passed、0 failed、0 errors、1 skipped，两者分开保存。中间源若已留下独立类别日志，不回写/豁免，已有 pending 继续保守拒绝并单独复核。

## 仍缺的决定性证据

报告和节选不能代替原 DB/journal、完整前五轮真实输出、失败第六轮实际检索与读取版本、历史及源文件身份。本次让 DSH 在本地只读核验原 parent，并对 legacy / candidate 的独立快照离线重放；具体步骤见 [README](README.md)。私有上下文只保存在新的诊断输出，通过直接通道回传，不公开到 GitHub。

CLI summary 的 `original_exception_reproduced` 只是旧源码、稳定输入重放的 engine 状态为 `REPRODUCED_EXCEPTION` 时的 generic 异常观察标志；它**不证明已丢失的原始异常类型或同一根因**。历史类型不能从旧报告恢复；DSH 新重放取得的 type/stage 是新观察，不能反签旧 trace。`root_cause_confirmed`、`source_fix_qualified`、`paid_continuation_enabled` 在当前源码均恒 false。

手动完整 CLI 已在明确 `test_double` parent 上运行，冻结旧源码与当时新源码均 `NO_REPRODUCTION`，五维输入对照匹配、parent 哈希未变、模型调用 0。20e3 原生 CI [run 47123297392](https://github.com/shfjq/NianQing/actions/runs/47123297392) 在 Windows/Linux 各 248 项通过，只验证对应中间源的软件机制，不能补签 C2 或 DSH 原场景验收。实际原 parent 仍仅 DSH 持有；`NO_REPRODUCTION` 不等于原问题不存在，`UNKNOWN` 或对照缺口也不能记为复现通过。停止点仍为 `PENDING_DSH_EXACT_PARENT_RECORD`，原异常及对应修复技术验收完成前，付费续跑硬门关闭。

用户最新口径为 37 已用 9、剩 28；原报告“30 余量”属算术笔误，完整重跑 20 轮建议与当前授权冲突，不执行。公开原报告保持原字，不将其修改成认可本轮结论，也不照搬原私有报告的本机路径或价格估算为本次实测。

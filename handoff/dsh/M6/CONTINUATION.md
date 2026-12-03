# M6.1 续跑预算与技术门

**用户剩余 28 请求的授权仍有效；当前技术资格未满足，不能执行 API。** 本交付是必要诊断检查点，最终源码为 `2d4bd579491f1cea2e05b1236fbc06c501d44d40`（C2），已冻结并推送；本地全量、原生 Windows/Linux CI 与 Plugin #82 已通过，20e3 中间源不进入正式包。M6.1 未完成，原异常修复及恢复继续运行未验收。Codex 本轮真实请求 0。诊断包不附旧 37 请求授权文件或付费 Profile，不影响用户剩余授权继续有效。

## 权威额度

| 项目 | 原总量 | 原真实运行已用 | 尚余上限 |
| --- | --- | --- | --- |
| 聊天回复 | 20 | 5 | 15 |
| 记忆抽取 | 17 | 4 | 13 |
| 全部请求 | **37** | **9** | **28** |

每次输出参数最多 400 Token，余量最大输出参数总量 11,200 Token。仅原 Provider `nianqing-deepseek-flash`、模型 `deepseek-flash`；不重试、不发连通性探针、不调用 pro、不扩为 91 次。wire 预留、响应、逻辑 callback、实际计费分别记录；未知保持 null，不将额度规划冒充 usage 或账单。

原报告的“30 次余量”算术笔误及建议重新跑完整 2×10 轮，均与用户最新要求冲突，**不采纳**。原始公开报告保留原字；这里单独记录现行预算，不篡改报告。新包、新目录、新 attempt ID 或本机标记都不重置原 37 总量。

## 当前硬拒绝

`continuation` 的付费 `run` 当前在任何 Provider 配置读取、Backend 初始化或出站之前返回 `REFUSED`，reason 为 `M61_ORIGINAL_EXCEPTION_AND_FIX_NOT_QUALIFIED`，即 `ROOT_NOT_QUALIFIED` 技术状态。没有 `--force`、配置开关或运行参数可跳过；不要改源码、直接调用旧 `run` / `dsh_once` 绕过，也不要为验证拒绝而尝试付费请求。

`plan` 显示余 28 与 `paid_calls_enabled=false`；`diagnose` 只验证、建新快照及离线观察，不获取真实模型执行资格。即使它记录成功，也必须停止并返回资料。

20e3 原生 CI [run 47123297392（#9）](https://github.com/shfjq/NianQing/actions/runs/47123297392) 曾在 Windows/Linux 各 248 项通过、模型 0；完整 CLI 的替身 parent 也已双源码离线跑通，但其后首次本地全量实际 3315 passed、1 failed、0 skipped；同源 CI #81 为 3314 passed、1 failed、0 errors、1 skipped，两者分别保留。已最小修复本轮观测类别与隐私证明的兼容 bug，未改 proof/reconciliation/journal 校验，不是原 M6 根因修复。C2 原生 CI [run 47128886263（#10）](https://github.com/shfjq/NianQing/actions/runs/47128886263) 已在 Windows Python 3.12.10 / Linux Python 3.12.16 各 249 项通过、0 failed、0 errors、0 skipped、模型 0；本地完整回归 3318 passed、0 failed、0 errors、0 skipped（844.19 秒，320 份源码前后摘要一致），[Plugin #82](https://github.com/shfjq/NianQing/actions/runs/47128885963) 则实际总 3318 项、3317 passed、0 failed、0 errors、1 skipped，均已通过。DSH 原 parent 尚未重放，额度保持关闭。

中间源若曾产生独立类别日志，不回写、不删日志、不增加豁免；已有 uncommitted / pending 保守拒绝、单独人工复核。不能以本次兼容修复清理旧现场或解锁续跑。

## 后续必须先完成的技术验收

需要 DSH 对 exact parent 的完整离线记录、确认可证实的异常类型/阶段与一致因果、对应源码修复及技术验收，随后封存准确新源码及继承预算的执行合同。历史已丢失类型不能从旧报告恢复；新重放的 type/stage 是新观察，不反签原 trace。summary 的 `original_exception_reproduced` 仅表示旧源码稳定输入重放出现 generic 异常，不证明同一根因；`root_cause_confirmed`、`source_fix_qualified`、`paid_continuation_enabled` 当前恒 false。当前条件没有全部完成，不预承诺续跑命令或自动解锁日期，也不用再次授权代替技术证明。

若后续取得资格，设计必须继承 parent 的五轮真实记录及准确版本，在新输出使用有父关联的新 attempt event ID 接续原第六轮；原失败事件和原标记保留。原五轮不能再次提交模型，不能拿节选或 fixture 补成“真实历史”。完整原记录在私有材料保留，但实际上下文仍经过当前 D2，已合法剪掉的 dialogue 不强补。

Parent 必须是只读、已封存的静态现场；新空目录先绑定 synthetic 策略，再用 SQLite Backup API 和核验 journal 构建独立快照。证据缺失、pending、非空 WAL、路径或锚点异常一律停止，不删除、重绑或修复原现场来过门。只读快照一致性是本地合作证据，不是跨设备/整盘回滚防重放或服务器计费证明。

## 本轮停止点

DSH 按 [README](README.md) 自动获取，执行 `plan` 与零调用 `diagnose`，保存全部现存材料，通过已有项目直接通道回传；无接收通道时报告“待接收”，不公开运行资料，也不让用户搬运文件。状态保持 `PENDING_DSH_EXACT_PARENT_RECORD` / `ROOT_NOT_QUALIFIED`，直到实际证据改变结论。

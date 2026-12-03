# M6.1 离线检查报告

**这是零真实模型请求的软件诊断，不是 DSH 原故障已经复现。** 最终源码为 `2d4bd579491f1cea2e05b1236fbc06c501d44d40`（C2），已冻结并推送；本地全量、原生 Windows/Linux CI 与 Plugin #82 已通过，20e3 中间源不进入正式包。原现场完整字节尚未由本轮检查取得；DSH exact-parent 结果为 `PENDING_DSH_EXACT_PARENT_RECORD`，M6.1 未完成。

## 已完成的结构检查

使用原 minimum 第一组前六条固定用户语料，通过真实 AstrBot 4.29.4 插件、MemoryStore、来源/版本/读取回执检查；助手输出是明确编写的替身，不能冒充原五轮模型回复。

| 轮次 | 历史消息数 | 保留问答组数 | 替身回调数 |
| --- | --- | --- | --- |
| 1 | 0 | 0 | 2 |
| 2 | 2 | 1 | 2 |
| 3 | 0 | 0 | 2 |
| 4 | 2 | 1 | 1 |
| 5 | 4 | 2 | 2 |
| 6 | 6 | 3 | 2 |

六轮全部完成，第六轮历史读取回执也为三组；第三轮历史被合法筛减，不能为保持窗口数量补回。前五轮 9 次替身回调仅说明请求结构相同，不是另外 9 次真实请求。

从该第六轮实际捕获上下文截取 1..6 条消息，使用原生 User/AssistantMessageSegment 构造及原 `_json_value` / UTF-8 JSON 序列化，六个格式探针全部通过。它们是组件格式测试，奇数消息切片没有取得正式 D2 读取资格，也未提交模型。

## 非唯一症状反例

| 已知受控注入 | 观察结果 |
| --- | --- |
| 快照保存后，capture artifact 发布观察器抛 `RuntimeError` | 第六轮 failed、calls0、无实际 kwargs / chain、历史六消息三组 |
| kwargs 序列化、append call 前抛 `TypeError` | 同样的失败外观 |

两种注入的敏感哨兵消息均未进入保存产物或用户回复。结果只说明“相同症状可能有不同原因”，不能将任何注入认定为原 DSH 根因。

## DSH 原现场重放的预期记录

`continuation diagnose` 先只读核验 parent 的 manifest/hash、9 个 wire/响应、五轮完成记录、原失败事件、control、Schema 9/WAL、journal 和封存。只允许已 checkpoint、无非空 WAL / pending 的静态 parent；核验不足拒绝，不靠手工修复现场继续。

legacy 与 candidate 在独立子进程和独立新快照运行；默认旧源码来自审计冻结的 124 文件 ZIP（SHA-256 `b555954f674aa303a928223a1c92b269c90b8107c32604063c75a4129ab734cf`），拒绝额外字节码/未列模块混入。该 ZIP 只是源文件参考，不含 runtime 或模型结果。先给空目标绑定 synthetic token，再以只读 immutable 源连接和 SQLite Backup API 复制数据库，核验并原样复制 journal。保留原五轮、原失败事件及版本；诊断第六轮使用有父关联的新 attempt event ID，不将旧 failed 事件重置。

子进程不读 API 配置，网络连接/DNS 明确封锁，前后 parent 锚点须相同。新输出留原始检索、完整上下文及逐轮材料，均为私有证据。重点核对 `parent-verification.json`、`source-verification.json`、两套 snapshot/replay、五字段元数据、`input-evidence-comparison.json`、`history-format-probes.json` 及 summary/control。

诊断入口已把 parent 第六轮保存的 `expected_input` 传入 replay。输入对照只比较原先实际保存的五维稳定证据，原第六轮未保存的 dispatch kwargs 继续未知；不能用新结果补签旧输入。若对照缺字段、不同、UNKNOWN 或非预期地出现 `NOT_REQUESTED`，须保留缺口，不能声称输入等价。窗口格式探针不改变正式读取资格。

## 新的端到端软件结果

在明确 `test_double` parent 上，完整 CLI 已实际运行冻结旧源码 64e8 与当时新源码的双子进程，两者均 `NO_REPRODUCTION`，五维预期输入匹配、parent 文件哈希完全未变，真实模型 0。Parent/CLI 端到端专项为 39 passed；安全 93 项＋engine 32 项联合 125 passed。20e3 原生 CI [run 47123297392（#9）](https://github.com/shfjq/NianQing/actions/runs/47123297392) 在 Windows/Linux 各 248 项通过，但其后首次完整回归有 1 项真实失败。它们包含旧冻结源与新 SDK 的完整 CLI 检查，素材不是原真实五轮，既不能当 DSH 原场景复现，也不能替代 C2 验收。

首次本地全量 3315 passed、1 failed、0 skipped（914.99 秒），同源 CI #81 为 3314 passed、1 failed、0 errors、1 skipped（共 3316 项），各自原记录保留。发现的新观测 audit 类别改变隐私证明 watermark 不是原 M6 异常。最小修复改用既有 `model` 类别和固定单键 `chat_failure_diagnostics_v1`，保留原 terminal outcome 同事务最后写入；proof/reconciliation/journal 校验未改。框架 proof＋原两项对账联合 3 passed（8.17 秒），跨平台 synthetic 核心 proof 1 passed（1.11 秒），确认仅诊断元数据不变更 proof、其他状态 audit 仍改变 proof。C2 最新联合 12 passed（45.53 秒）覆盖原两项对账、8 项诊断及两项新 proof。

C2 原生 CI [run 47128886263（#10）](https://github.com/shfjq/NianQing/actions/runs/47128886263) 已 SUCCESS：Windows Python 3.12.10 / Linux Python 3.12.16 各 249 tests、0 failed、0 errors、0 skipped，模型 0。C2 本地完整回归实际 3318 passed、0 failed、0 errors、0 skipped，844.19 秒，含 361 项框架集成，320 份 Python 源码前后精确摘要一致；[Plugin #82](https://github.com/shfjq/NianQing/actions/runs/47128885963) SUCCESS，总 3318 项、3317 passed、0 failed、0 errors、1 skipped。所有软件结果均不替代 DSH 真实 parent 诊断，不改写中间源旧日志或放行既有 pending。

## 如何解释返回值

- `NO_REPRODUCTION`：所选源码在这份快照准备到了零提交边界；没有证明原异常不存在。
- `REPRODUCED_EXCEPTION`：已知 handler 观察到异常；仍需确认原输入、阶段及唯一因果，不能自动获得续跑资格。
- `UNKNOWN` 或拒绝：证据/观察/输入对照不足，保存现有材料后停止。
- `OFFLINE_RECORDED_NOT_QUALIFIED`：两份离线结果已记录，`real_model_calls=0`；`root_cause_confirmed=false`、`source_fix_qualified=false`、`paid_continuation_enabled=false`。

summary 的 `original_exception_reproduced` 仅表示旧源码/稳定输入重放中观察到 generic 异常，与 engine 的 `REPRODUCED_EXCEPTION` 对应，不证明历史原异常或同根因。原历史类型已丢失，新 type/stage 不反签旧 trace；三个资格字段当前恒 false。

本轮 DSH 新诊断结果待返回，不把上述原生软件 CI 记为 DSH 验收，不预填根因、修复或费用。付费入口保持技术硬拒绝；余 28 请求授权不失效也未因离线检查消耗。

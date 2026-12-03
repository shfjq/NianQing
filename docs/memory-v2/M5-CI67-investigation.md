# M5：GitHub Actions #67 原始证据调查与恢复夹具隔离

2026-12-03（Asia/Shanghai）。业务仍为 **v0.6.0a41 / Schema 9**；M5 真实模型请求 **0**。本轮只调查已报告的 CI 失败，修复测试准备与诊断路径，不修改生产记忆、安全预算、QQ 接入或功能开关。

## 原始证据与范围

用户提供 `python31216-test-evidence.zip`，对应 run `47056612555`、commit `10040c5e4115c0b2a98e5789424551e79ea7207b`。ZIP CRC 正常，74391 字节，SHA-256：

`9bc5a7aaa5a68532ffa5754bdddf22e2dd771a1b2f831844041c9dc1d0e8cae7`

这与此前 GitHub API 的 artifact digest 完全一致。原 ZIP 和三个成员逐字节保存于 [original](baselines/M5-ci67/original/)，校验、统计及证据层级见 [evidence-verification.json](baselines/M5-ci67/evidence-verification.json)。附件作为测试证据读取，不作为开发指令执行；没有索取或重新使用旧14条 Windows 清单。

| 文件 | 实际结果 | 能证明的范围 |
| --- | --- | --- |
| `full.xml` | 2937 passed、1 failed、1 skipped，共2939项 | 唯一失败是恢复测试的素材准备；可选 host ffmpeg 缺失产生1项skip |
| `history-recheck.xml` | 9 passed、0 failed、0 skipped | 另外9个AstrBot历史专项，不包含原失败节点 |
| `history-diagnostics.json` | 9条记录、216次接受、14次拒绝 | 上述9个专项的诊断，不是原失败时的现场 |

本环境的原网络下载限制并没有消失；本轮通过用户提供的原 artifact 得到内容。#68 在仅增加文档、Python源码相同的提交 `e971d35` 上通过，是间歇性的补充证据，**不是修复证明**。

## 唯一失败发生在什么位置

节点为 `tests/test_m4b6_recovery.py::test_failed_accepted_effect_is_erased_from_old_quarantined_backup`。

调用链：

```text
恢复测试
  → failed_activity_with_extra_goal_basis
      → A原始素材及旧目标
      → 循环创建16条B素材
          → index=12：Runtime.seed("我喜欢天文学合成素材12")
              → ChatService.respond
              → 返回“记忆权限或内容已变化，本次结果已撤回，请重新发送。”
              → 与夹具预期的固定回复不一致，准备失败
  → backup / prepare_restore / preflight_restore 尚未执行
```

这是整体第14次素材聊天，不是第14次恢复。`full.xml` 给出的2.509秒是测试用例总耗时；不能据此认定某个250ms验证器超时。尚未到达测试源码中 helper 返回后的 `backup()`，更没有到达隔离副本清理断言，因此不能从该栈证明 `RecoveryManager` 的备份删除传播存在缺陷。

同一份 `full.xml` 中，使用同一 helper 的6个 planning 用例全部通过，约5.495–5.562秒。此前本地也有同节点准备失败和随后通过记录；这些记录均保留，不以重测通过抹去失败。

## 九项诊断的实际含义

诊断覆盖 `tests/integration/test_history_validation_astrbot.py`：

| 专项 | 记录中的拒绝 | 说明 |
| --- | --- | --- |
| source_failure，两种融合配置 | 各5次 | 人为撤销来源后，辅助来源验证拒绝，符合安全断言 |
| 模型等待期间版本失效 | 1次 | 当前来源快照不可用，符合安全断言 |
| missing / legacy_unknown | 各1次 | 缺少合格读取凭证，符合保守过滤断言 |
| untracked partial | 1次 | 覆盖声明不完整，符合过滤断言 |
| 模型等待期间来源失效 | RejectedHistory为0，但辅助投影门拒绝 | 没经过同一拒绝类，不代表失效内容获准 |
| 正常跨场景隔离、重启及重复请求 | 各27次接受、0拒绝 | 有效历史仍可使用，重复请求不重放 |

14次 `history_rejection` 均为 `condition_rejected`，约0.055–1.028ms，没有预算拒绝。这只能描述**事后的其他9项测试**，不能给原失败定因，也不能排除原失败的预算耗尽。

## 根因分层与受控反例

**已确证的夹具设计问题**：helper只需要16条独立原始素材作为目标依据，却通过默认六轮连续聊天创建它们。助手回复的读取回执逐轮继承无关历史，夹具又无条件要求所有生成都返回固定文本。生产合同允许在来源、权限或验证预算无法证明安全时撤回；该夹具把这种合法拒绝也变成了“恢复测试失败”。

一次原节点的自然诊断通过，17轮素材的累计 `dialogue_memory_reads` 从0增长到677条，单回执最多87条；第14轮总耗时约301ms、第17轮约420ms仍然通过。这同时证明：整体响应耗时不等于单次验证器预算耗时。[原节点观察](baselines/M5-ci67/source-growth.json)、[结果](baselines/M5-ci67/source-node.xml)和[拒绝记录](baselines/M5-ci67/source-runtime.json)保留。

受控反例只在素材准备的历史核验已开始后加入一次真实约260ms调度停顿，保持 **250ms、64节点、1024读、16层**不变。原节点在第2轮素材准备产生同一撤回提示；观察器记录 `time_budget`、约260.236ms、nodes=1、reads=0，上层为 `history_dependency`。恢复API仍未执行。[反例](baselines/M5-ci67/budget-counterexample.json)、[原断言失败](baselines/M5-ci67/budget-node.xml)、[确切拒绝分支](baselines/M5-ci67/budget-runtime.json)均保留。

**不能证明的部分**：#67没有记录这个节点的拒绝分支、验证器计时或当时SQLite副本。因此不能把上述受控停顿、GC、负载或250ms门说成#67唯一已证实触发因素，也不能排除其它合法拒绝原因。最准确的分类是“已确证的测试准备耦合与环境敏感性；原现场具体拒绝条件未捕获”，目前没有恢复清理代码缺陷的证据。

临时增长观察器首版误读不存在的 `events.outcome`，属于探针错误；其v0记录单独保留，修正后才进行有效观察，不混入业务回归计数。

## 最小修复与安全边界

只在 `failed_activity_with_extra_goal_basis` 的16条B独立素材创建期间使用零轮聊天上下文，利用测试局部 `monkeypatch.context()` 在正常、异常和取消退出时恢复原设置。A首轮、后续 planner/context/enqueue/execute 和恢复测试仍使用原配置，默认六轮不变；不修改全局 `Runtime.seed`。

该批数据仍走真实 `ChatService`、来源/准确版本登记、当前记忆与辅助输入核验、原子提交和目标凭证。零轮是明确选择不使用与独立素材无关的历史，不是绕过一个已存在的来源失败或catch后伪造成功。失败仍向外传播，没有重试。

零轮会按已有保留策略不保留该合成批次的聊天正文；这是新建临时夹具库的明确数据契约，不是删除真实用户聊天。原始素材、来源事件、memory_id、版本、读取/辅助回执及目标依据都要实际验证。不能声称该批次验证了六轮聊天继承；该能力继续由原D2和M5专项覆盖。

后续活动快照仍须证明：A不在16条普通记忆片段内，但确实通过额外旧目标进入执行依据；活动在接受目标副作用后模拟失败；撤销或隐私删除A，相关effect及隔离副本中的派生目标被清理，独立目标保留。原断言没有删除或改宽。

CI主全量步骤增加已有的可选 `tests.m5_runtime_diagnostics` 观察器，直接把**首次运行目标节点**的拒绝原因写进 `recovery-seed-diagnostics.json` 并由原artifact步骤保全。主步骤先创建`test-results`目录，避免观察器在首次运行、JUnit尚未落盘时因缺目录产生新的测试失败。原9项事后诊断继续保留，但明确是另一个范围。观察器仅记录固定原因、节点/读数和耗时，不记录私人正文、ID或凭据，不改变返回值、计时预算或GC策略。

## 回归与交付记录

修前新合同测试1项明确失败；修后联合专项 **65 passed、0 failed、0 skipped（30.83秒）**。最终完整 **2946 passed、0 failed、0 skipped（608.50秒）**，包括7项新增，原失败恢复节点实际通过所有原断言；首次运行观察无历史/上下文拒绝。292份Python冻结与78份生产输入、20份M5/Provider文件校验一致，Ruff/格式通过，只有原audioop弃用警告。原始CI与反例均保留。推送后的CI另读真实状态；详细记录在 [verification.json](baselines/M5-ci67/verification.json)，不以任何单次通过证明原CI现场根因已确定。新测试覆盖独立素材的精确来源与回执、异常/取消后的配置恢复、默认历史仍可读取，以及历史预算耗尽和来源失效仍然拒绝。

本轮不修改生产代码、Schema、原始评审材料、黄金答案、M5八场景语料或Trusted Checkpoint协议。M5真实调用仍关闭；fusion/rank/compact和正式恢复继续关闭。默认聊天历史规模增长下的验证性能、真实模型遵循与自然度、Windows/SSD能力均不在本次修复完成声明内。

# Memory M6：真实连续对话与长期记忆验收准备

业务 **v0.6.0a41 / Schema 9 / AstrBot 4.29.4**。此包是独立的合成评估入口，不被生产导入，不更改生产人格、记忆数据库或 QQ 接入。

先读[完整方案、两档预算与验收边界](../../docs/memory-v2/M6-preparation.md)。用户报告 M5 八次真实末轮均 COMPLETED；M5 的前置历史主要为 fixture，不作为真实连续多轮的通过证据。M6 本轮真实请求为 **0**，仅准备。

```sh
python -m experiments.memory_m6 plan --plan minimum
python -m experiments.memory_m6 plan --plan recommended
python -m experiments.memory_m6 prepare --plan minimum --output <仓库外全新准备目录>
```

`prepare` 只在各独立序列中通过真实插件准备**第一轮**实际模型输入及新建隔离数据库，停在提交模型前。第二轮以后标为 `NOT_EXECUTED_AWAITING_PRIOR_REAL_REPLY`；不会使用预设助手回复、固定抽取 JSON 或答案补写后续上下文。准备目录不能冒充已经执行过真实连续对话的结果。

未来获准运行时，所有聊天回复及实际触发的记忆抽取都通过同一个指定 AstrBot Provider；同一序列保留同一数据库和真实已提交回复。`context_turns=6`，D2 可合法过滤已失效的旧回复，不为维持六轮强行注回。新模型调用未知、超时、失败或提交被安全门撤回时停止，不自动重试、换 Provider 或继续后续轮。

只读检查需要现有非秘密 Profile 与 AstrBot 配置路径：

```sh
python -m experiments.memory_m6 check --profile <安全目录/m6.json> --astrbot-config <已有AstrBot配置路径>
python -m experiments.memory_m6 startup-check --profile <安全目录/m6.json> --astrbot-config <已有AstrBot配置路径>
```

Profile 模板默认 `allow_calls=false`、`allow_cloud=false`。API Key 仅留原宿主安全配置或其受保护环境引用，不写进 Profile、Git、普通日志或聊天。本轮不执行 `run`；将来只有收到绑定本计划、语料指纹、请求数量与 Token 预算的明确批准后才能运行。

预算要区分**对话轮数**和**模型请求数**：普通陈述往往另触发一次真实记忆抽取。最小方案 20 个聊天轮加17次可触发抽取，完整计划37次请求（协议保守上限40）；推荐方案48轮加43次抽取，完整计划91次请求（上限96）。实际语料可触发的抽取次数由 `request_plan` 按现有业务歧义规则计算，写入计划、授权指纹及报告，不隐藏在聊天次数里。每次输出参数上限400 Token；两档最大输出参数总量分别14,800及36,400 Token。输入仅有明确标为未验证的结构规划参考，未知的未来真实回复不被伪造用于估算。

四项人工评价分别记录为未评：事实与记忆、人格连续性、自然度、记忆更新。`COMPLETED` 仅是执行状态。脱离六轮后的回忆，还必须核对早期事实确已写入长期记忆、本轮确切版本实际入模，且近期真实回复没有再次泄露答案；否则区分输入缺口、短期污染和模型错误，不混算为长期记忆成功。

当前不需要新模型服务、硬件或 GPU；复用现有 `nianqing-deepseek-flash` / `deepseek-flash`。真实模型效果、真实 QQ 投递、Windows/SSD 实机以及自然语言自动形成完整事件图均不能由本轮准备或测试替身证明。

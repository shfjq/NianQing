# Memory M5：隔离多轮输入准备

业务 v0.6.0a41 / Schema 9 / AstrBot 4.29.4。此包不被生产导入；不使用真实用户数据，不启动 QQ，不更换人格，也不启用 fusion/rank/compact/正式恢复。

先阅读[设计、场景与预算](../../docs/memory-v2/M5-preparation.md)、[DSH交接](../../docs/memory-v2/M5-DSH-handoff.md)、[自然度独立评审](../../docs/memory-v2/M5-naturalness.md)和[Windows边界](../../docs/memory-v2/M5-Windows-audit.md)。所有案例是合成材料，前置回复是具名 fixture，不是真实模型结果。

```sh
python -m experiments.memory_m5 plan
python -m experiments.memory_m5 prepare --output /tmp/nq-m5-new-preparation
python -m experiments.memory_m5 compare --output /tmp/nq-m5-new-comparison
```

输出目录必须全新、在仓库之外。默认 baseline；`--variant candidate` 仅影响隔离末轮表达。compare 在同一原始输入上做离线后缀对照，codec 往返是离线对象等价检查，不是生产语义压缩验收。actual_usage/actual_cost 为空，不向控制台打印正文或配置。

查看 prepared/case-*.json 的每轮 input、main_llm_kwargs、actual_llm_kwargs、read_receipt、versions、source_events、上游读取回执、社会状态及管理回执。终态 PREPARED_NOT_SUBMITTED 表示未提交；READY 只说明必需资料实际在原 system/history 里，当前问题和候选后缀不能代替证据。历史窗口为 6，安全过滤可使实际轮数少于 6。

Profile 模板默认禁调用，API Key 只存原宿主安全配置/环境。check 只读明确配置，startup-check 零请求实例化；run 必须另外授权，当前不执行。M5 只接受 nianqing-deepseek-flash/deepseek-flash、最多8次、每次400输出。共享原生 Provider 后端新增显式语料指纹参数，旧 M4 默认合同不改；没有 DeepSeek 专用 HTTP 客户端。

本轮预留8次实际请求只能覆盖每案一次末轮，对完整真实多轮及双提示词16次 A/B 均不宣称已验证。准备失败保留原始记录，换新目录重做零请求准备；任何真实运行的失败或未知结果都不能自动补发。

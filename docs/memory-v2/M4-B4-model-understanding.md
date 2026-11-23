# M4-B4 C：真实模型理解准备与未验收项

基线 `beb0f61` / v0.6.0a37 / Schema9。本轮仅新增隔离实验、测试和文档，不改变生产代码、配置、Schema、原黄金或旧报告。真实模型结果：**`NOT_RUN`**。没有调用真实/付费外部模型，没有读取用户数据库或凭据，没有安装依赖或下载模型。

已实现 [三臂框架](../../experiments/memory_m4b4/model_eval/README.md) 和12领域合成评估，覆盖否定、不确定、新旧变化、稳定身份、时间、因果禁推断、冲突、来源、结果、隐私、承诺及重复证据。A 原始结构、B M3-C codec、C codec加来源/上下文导航共享逐字段相等的权威文档；C 的额外内容仅为现有元数据的重复导航。C 是展示干预，不能当成纯编码效果；未来补入独有证据须标记混淆。问题、答案标签、随机顺序和来源精确匹配分离。

实验复用 `context_codec`，不再实现压缩器。实库测试复用 `MemoryStore.context_valid/capture_reads` 与 `memory_context.validate_manifest`，以精确版本读取回执检查事件证据闭包、范围/身份隔离、版本/权限/来源改变、manifest 篡改和隐私删除传播。输入是临时合成 SQLite；开发者手工设定的12份模型语料不冒充真实检索结果或独立人工标注，来源ID是合成标识，不授予实际权限。

12例中5例实际为 `nq-context/1`，7例按原 codec 的空间收益规则回退 `raw1`。后7例A/B相同，只作为等价控制，不算压缩格式理解证据；没有填充重复事实来制造压缩率。每例实际 codec 与表示是否变化均记入结果。

默认 `Authorization` 禁用所有调用。可替换接口仅为 Protocol，未来可由用户授权的既有本地 Provider/AstrBot 适配注入；没有自动外网客户端。授权必须绑定合成语料 SHA256、Provider、确切模型、目的地、调用数和输出预算。编排替身直接查标签，验证调度/严格JSON/引用/预算和失败隔离，其结果不证明模型理解。

Token 只接受对应模型 tokenizer（包含 chat template）或 Provider 原生 usage；替身 usage 强制忽略。缺失数据均为 `null/NOT_MEASURED`，不以字符/4估计。本轮实际费用为 `null`，不伪造公开价格；可选预算函数只接受用户提供的公开报价、日期、模型、币种及授权规模，输出明确标为计划预算。

审查旧 [M4-B2质量报告](M4-B2-quality.md) 与 [机器报告](baselines/M4-B2-quality.json)：20份固定文档 raw/packed 精确还原20/20，字符49860→24840，只验证可逆性。原状态 `NOT_RUN_NO_AUTHORIZED_MODEL_CONFIGURATION` 保留。M3-C 的“所选文档编码零损失”也不代表召回完整、实际语义使用成功、真实 Token 节约或生产准入；本轮不回填旧结论。

本轮结果及复现见 [offline-results.json](../../experiments/memory_m4b4/model_eval/offline-results.json) 与 [README](../../experiments/memory_m4b4/model_eval/README.md)。真实模型、真实 Token、独立人工评分和开放语义泛化均未验收。未来用户需明确本地模型/Provider/目的地、批准合成语料指纹与36r次调用规模、Token资源与输出上限；不需要把密钥交到聊天。获得这些配置与授权后，仍需独立人工复查原生输出，不能用模型自评分替代。

专项结果：[45 passed，0 failed、0 skipped](../../experiments/memory_m4b4/model_eval/test-results.xml)，1.75秒，确切 Python3.12.16、冻结 integration 环境。覆盖三臂逐字段一致、默认禁用/身份目的地预算、替身Token忽略、严格原生JSON及错误版本/身份引用、失败信息隔离、真实M3-C事件闭包与合法旧版本、范围隔离和隐私删除。沙箱线程会停滞，实库专项在授权的本地非沙箱执行环境完成；未运行真实模型、外网或完整全仓回归。

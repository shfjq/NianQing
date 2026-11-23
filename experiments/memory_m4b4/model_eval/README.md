# M4-B4 C：真实模型理解评估框架（隔离实验）

基线 `beb0f61`，v0.6.0a37 / Schema9。本目录不含模型客户端、网络请求、凭据读取或模型下载。默认命令只生成本地合成评估准备报告，真实模型为 `NOT_RUN`；本轮不授权任何真实 Provider。

从仓库根目录复现，使用已经准备好的确切 Python 3.12.16 环境和冻结 integration 依赖，不执行安装：

```sh
LD_LIBRARY_PATH=/workspace/.nianqing-python/3.12.16-actions/lib UV_CACHE_DIR=/tmp/nianqing-m4b4-agent-c-uv-cache UV_PROJECT_ENVIRONMENT=/workspace/.nianqing-m4b3-31216 uv run --frozen --extra integration --no-sync python -m pytest tests/test_m4b4_model_eval.py -q
LD_LIBRARY_PATH=/workspace/.nianqing-python/3.12.16-actions/lib UV_CACHE_DIR=/tmp/nianqing-m4b4-agent-c-uv-cache UV_PROJECT_ENVIRONMENT=/workspace/.nianqing-m4b3-31216 uv run --frozen --extra integration --no-sync python -m experiments.memory_m4b4.model_eval --output experiments/memory_m4b4/model_eval/offline-results.json
```

`offline-results.json` 是当前离线结果，输入/输出 Token 和实际费用均为 `null`。测试内 `ScriptedProvider` 直接查开发标签，是编排测试预言机；它的“36次标签相符”绝不是模型理解正确率，返回的假 usage 一律丢弃。

专项实测45项通过（1.75秒，0失败/跳过），记录在 [test-results.xml](test-results.xml)。此环境的沙箱线程已知会停滞，实库测试使用经授权的本地非沙箱执行；离线序列化和静态检查不需要模型或网络。本结果不含全仓回归。

`corpus.py` 包含12个领域：否定、不确定、旧偏好/新变化、稳定身份、未知时间、禁止因果推断、冲突、来源性质、结果未知、隐私范围、承诺未完成、同源重复。每例事实和来源均为开发者合成标注，不是独立人工答案或真实聊天。标签与模型消息分离；导出仅接受与冻结合成语料逐字段相等的 Case。隐私题没有插入真实号码或另一个场景正文。

三臂共用相同问题、指令、原句和完整 source/revision/event/时间/范围元数据：

| 臂 | 表示 | 信息差异 |
| --- | --- | --- |
| A_raw | 原始逻辑JSON，`nq-context/raw1` | 完整选定文档 |
| B_structured | 直接复用 M3-C `context_codec.encode` | decode 后逐字段与 A 相等；不省空间时 codec 可退回 raw |
| C_structured_context | B 加来源与上下文导航 | 只重复原文档中来源与非正文元数据，不添加答案或证据 |

因此 A/B 可比较编码；C 是展示干预，长度增加必须单列，不能把 C 的变化归为纯编码效果。任何未来 C 添加 A/B 没有的来源、权限、时间或事实时，都必须记 `CONFOUNDED`，不再作本组因果比较。当前默认报告验证12/12三臂文档严格相等，没有裁剪、召回或预算选择差异。字符长度不转算 Token，也不宣传本语料必有压缩收益。

本语料5例实际使用 `nq-context/1`，7例因短文档无空间收益而回退 `raw1`；报告逐例记录 `codecs/representation_changed_A_B`。后7例的A/B输入相同，只能作为等价控制，不能算作对压缩格式的理解测试。没有为强迫压缩而重复填充正文。

`bound_context` 使用真实 `MemoryStore.context_valid → capture_reads`、`memory_context.validate_manifest` 和原 read receipt，核对完整 `(memory_id, revision_id, source_event, role, via_event)`，不以候选列表代替实际读取。测试只新建临时合成 SQLite，检查已确认事件成员关系的必要版本闭包、实际落库回执、改版/撤权/撤源/篡改拒绝，以及隐私删除传播。该函数不导出传入文档，也不使任意数据库可进入模型语料；未来真实用户数据仍不在本实验范围。

未来真实运行所需的明确配置与授权：

1. 用户指定已安装、无需下载的本地模型，确切模型版本、推理参数、已有本地 Provider/现有 AstrBot 注入方式和目的地标识。当前只预留 `Provider` Protocol，没有新建生产 LLM 客户端；不自动发现 Provider 或环境凭据。
2. 用户明确授权语料 SHA256、Provider/model/destination、调用数量、输出 Token 上限、重复次数及批准引用。`Authorization()` 默认禁用，任何不匹配在首次调用前拒绝；当前接口拒绝 external Provider。12题×3臂×r轮为36r次，r只能1至10。未来应先人工复查语料与题目，再授权本地小规模试跑。
3. 对应模型的真实 tokenizer、准确 chat template、版本/本地资源说明，或 Provider 原生 usage。没有这些数据时 Token 必须 `null/NOT_MEASURED`，禁止字符数除以4。Protocol 测试替身不作为真实测量证据。usage 也不能证明已付款，实际费用保持 `null`。
4. 如果用户以后授权费用预算计算，需要用户提供公开报价链接、日期、模型、币种与输入/输出单价，以及真实输入 Token 和计划输出上限。`public_quote_budget` 无内置价格，只计算用户提供的公开报价计划值，绝不把它标成实际成本。当前没有真实报价或成本数字。
5. 独立人工评审者检查原生输出中的否定、身份、时间、来源、冲突、禁推断和隐私边界；开发标签的精确匹配仅为诊断。任何报告都保留 `human_review=NOT_REVIEWED` 和 `model_understanding_accepted=false`，直到另行独立验收。无需把密钥发送到聊天；本实验不读取或保存密钥。

原生输出必须是唯一JSON对象，严格限定 `status/claims/value/sources`，拒绝代码围栏、重复key、额外字段、自评分、NaN、错误/重复来源、跨版本拼接与无证据的肯定结论。不修复输出，不收集隐藏推理，不把模型自评当人工。开发标签还核对每条结论的确切来源集合。随机臂顺序和固定种子用于避免固定顺序偏差；若模型/模板/推理参数变化，需单独运行，不能合并为同一对照。

人工复核的维度、错误口径与盲审要求见 [review-rubric.md](review-rubric.md)，当前没有人工评审结果。

旧 M3-C codec 的20/20来自 `docs/memory-v2/baselines/M4-B2-quality.json` 的 `codec.documents`，该文件保持原样。它只证明逐字段可逆，旧 `NOT_RUN_NO_AUTHORIZED_MODEL_CONFIGURATION` 仍成立，不能回填为本轮真实模型结果。详见 [阶段文档](../../../docs/memory-v2/M4-B4-model-understanding.md)。

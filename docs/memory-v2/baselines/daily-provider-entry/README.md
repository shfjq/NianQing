# Provider 接入准备：本轮机器证据

业务基线 `9aa0384 / v0.6.0a41 / Schema 9`。这些文件只包含合成资料、测试记录和无凭据元数据。**真实模型、DeepSeek API、真实 QQ 调用均为 0**；事实准确性、自然度、账户可用性和费用都没有进行真实验收。

| 文件 | 含义 |
| --- | --- |
| [verification.json](verification.json) | 最终实际范围、测试与保守边界；未完成时不会预填完整通过 |
| [environment.json](environment.json) | 实际 Python、SQLite 和固定 AstrBot/SDK 版本 |
| [targeted-final.xml](targeted-final.xml) | 安全补强后专项 91 项，包含在完整集合内，不重复累加 |
| [targeted-before-final-fixes.xml](targeted-before-final-fixes.xml) | 旧 89 项结果，不代替两个补强后的验收 |
| [targeted-before-interpreter-fix.xml](targeted-before-interpreter-fix.xml) | 安全补强后的 91 项旧环境通过记录；最终同运行时验收另存，不混用 |
| [full-interrupted-before-final-fixes.txt](full-interrupted-before-final-fixes.txt) | 发现补强项后主动停止的首轮；未完成，不算全量通过，不从其中猜测拒绝原因 |
| [full-final.xml](full-final.xml) / [最终日志](full-final.txt) | 最终完整2821过、0失败/0跳过；专项91已包含其中 |
| [full-first-completed.xml](full-first-completed.xml) / [日志](full-first-completed.txt) | 首次完整 2805 过、16 失败；失败均为新测试子进程未找到 libpython，原 2730 项通过，不删除该失败记录 |
| [tested-code.json](tested-code.json) | 完整最终回归启动前冻结的 275 份项目 Python 文件 SHA-256 |
| [protected-baseline.json](protected-baseline.json) | 1195 份原文件逐字节不变；仅四份入口/进度文档排除在该原文件清单外 |
| [plan.json](plan.json) | 未来未授权的 1 次探测加 12 次评估计划；输出上限不等于实际使用量或费用 |
| [preparation-summary.json](preparation-summary.json) | 新版各领域的实际读取数量、上下文指纹和字符数；字符数不是 Token 测量 |
| [prepared-v1/manifest.json](prepared-v1/manifest.json) | 早期四组各三种问法的原离线包，保持其原指纹与输出 |
| [prepared-v2/manifest.json](prepared-v2/manifest.json) | 新版十二个独立领域各一问的离线包，不能视为已提交模型 |

两份准备包均有 12 条 `PREPARED_NOT_SUBMITTED`，原始回复和最终回复为 `null`；每份 manifest 核验对应产物的 SHA-256。新版语料指纹为 `bf3e03e89200c6fd31e957de487c1336d6e01c274a506833c691eb2b1d80d01e`。种子固定回复明确标为 fixture；它们不是模型成绩，也不是独立人工 gold。

测试环境缺口的独立复现：当前 Python 3.12.16 子进程在清空环境后返回 127，错误为 `libpython3.12.so.1.0: cannot open shared object file`，尚未进入 AstrBot。检查点 `189d6e1` 只为两处测试子进程构造 `sys.base_prefix/lib` 动态库路径，不继承父进程凭据或代理；相同运行时的 91 项随后全部通过（30.95 秒）。[首次全量源码](tested-code-first-completed.json)与[最终全量源码](tested-code.json)仅该测试文件不同。

测试使用真实 AstrBot 类、临时 SQLite 和 `httpx.MockTransport` 或明确的回调替身。新专项位于 `tests/test_daily_provider_entry.py`；其中真实 SDK 也只在隔离子进程内运行，不触达模型服务。旧框架集成测试另按 JUnit 路径统计，不能因为测试文件不在 `tests/integration` 就忽略新专项中的 SDK 覆盖。

可在固定依赖环境运行：

```sh
python -m experiments.daily_provider_eval plan
python -m experiments.daily_provider_eval prepare --output /tmp/nq-new-preparation
pytest -q tests/test_daily_provider_entry.py --junitxml=/tmp/nq-provider-targeted.xml
pytest -q --junitxml=/tmp/nq-provider-full.xml
```

输出目录必须全新且在仓库外。重复准备会产生新的运行时间与事件记录，定义指纹不等于各次瞬时上下文逐字节相同；实际提交证据以该次产物为准。不得直接绕过实时权限检查重发旧 JSON，也不要把 DSH 配置、真实凭据或后续真实答卷加到本目录。

真实 `probe` 与 `run` 当前均不执行。后续必须分别授权用途、Provider/模型/地址、语料、调用次数及 Token 预算，按 [DSH 交接](../../DeepSeek-DSH-handoff.md) 进行。新工具不修改生产 Provider、数据、Schema 或 fusion/rank/compact/正式恢复开关。

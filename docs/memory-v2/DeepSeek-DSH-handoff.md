# DeepSeek Provider：DSH 实机交接清单

2026-12-02，业务仍为 `v0.6.0a41 / Schema 9`，基线 `9aa0384`。这里只交接独立实验的配置与执行步骤，**当前真实调用未授权、调用数 0、真实模型未测试**。没有改生产默认 Provider、业务核心或 fusion/rank/compact/正式恢复开关，也不发送 QQ。

## 首选与对照的配置目标

| 用途 | 用户指定 model 目标 | 独立 AstrBot `provider_id` |
| --- | --- | --- |
| 正式首选聊天方案 | `deepseek-flash` | `nianqing-deepseek-flash` |
| 单独对照 | `deepseek-v4-pro` | `nianqing-deepseek-v4-pro` |

目标 `api_base` 为 `https://api.deepseek.com`。这些名称与地址是本次交接目标，不代表已确认官方支持或账户已可调用。本环境访问[官方快速开始](https://api-docs.deepseek.com/quick_start)及[官方定价页](https://api-docs.deepseek.com/quick_start/pricing)未取得正文，不能推断 ID 有效、无效、支持或不支持。DSH 人员应先对照当时官方文档与自己的账户配置核对；若实际有效 ID 不同，记录差异并重新绑定实验 Profile，不静默替换。

Provider 选择在配置层完成，不把 model 名写死到念晴核心。拟启用时，念晴全局配置 `provider_id` 推荐填写 `nianqing-deepseek-flash`；这里是 AstrBot 已配置条目的 ID，不是 model 名或 API key。空值仍按既有宿主路由选 Provider。本次仅记录交接目标，不替 DSH 修改当前生产配置或全局默认。实验始终显式指定 Profile 中的 `provider_id`，不沿用可能变化的宿主默认，也不失败后自动换对照。

文字主回复及其同轮分析/提取可沿选定聊天 Provider。STT、视觉、语音聊天覆盖和 TTS 仍服从各自已有 Provider 配置与权限，不能将聊天首选解释为多媒体已全部重绑；本实验关闭这些多媒体路径。

## 1. DSH 准备环境与凭据

- 使用已有 Python 3.12 和固定 AstrBot 4.29.4 环境，核对代码基线及锁文件。不采购服务/硬件，不为本步骤下载模型。
- 在 DSH 的既有 AstrBot 配置中准备上述独立 Provider ID，类型为 `openai_chat_completion`；明确模型与 `api_base`，核对 Provider/source 已启用。记录当前全局默认 ID 及拟采用的首选 ID，当前不切换生产。
- API key **只保留在 DSH 实机安全配置或受保护环境变量中**。不向 Codex 提交密钥、含密钥的配置、截图或终端输出，不把 key 放进新 Profile、URL、Git 或实验产物；本任务不会向用户索取真实 key。
- 实验只读显式传入的既有配置。AstrBot 4.29.4 原生支持 `$VAR`、`${VAR}` key 引用；本实验在 SDK 导入前独立解析选定条目，收紧单凭据、已引用变量缺失或空值时拒绝，不读取未选 Provider 的 key，也不写回源文件。
- 在仓库外安全目录保存不含密钥的 Profile 和每次全新的输出目录。目录权限 `0700`，JSON 产物原子写入 `0600`；失败目录保留，复跑另建。

上述权限位在本轮 Linux 环境验证。Windows 实机须另行检查目录 ACL，限制到实际运行用户，并保护原 AstrBot 配置及备份；不能把 `chmod` 参数当作 Windows 权限或便携加密已验收。此工具不新建密钥库，也不替代后续 Portable 凭据方案。

通用字段和可运行命令见[实验 README](../../experiments/daily_provider_eval/README.md)。本轮没有读取 DSH 配置、环境中的真实 key 或用户业务数据库。

可复制的默认禁调用模板为[首选 evaluation](../../experiments/daily_provider_eval/profile.deepseek.example.json)、[首选 connectivity](../../experiments/daily_provider_eval/profile.deepseek-probe.example.json)和[对照 evaluation](../../experiments/daily_provider_eval/profile.deepseek-pro.example.json)。对照 connectivity 须另外建立并绑定对照 Provider，不能复用首选的调用授权。

先运行 `python -m experiments.daily_provider_eval plan` 查看 evaluation/connectivity 的不同指纹及默认预算。它不读取凭据、不导入 SDK，也不授任何真实调用权限。复制 Profile 到 DSH 安全目录时保持 `allow_calls=false`、`allow_cloud=false`，分别命名 evaluation 与 connectivity 文件；只有对应步骤获授权后，才修改该份文件的许可、指纹和 approval reference。

## 2. 按顺序检查，不混合授权

| 步骤 | Profile/授权要求 | 实际动作与边界 |
| --- | --- | --- |
| `prepare` | 无凭据、无调用授权 | 用合成库准备新版 12 领域材料及 evaluation 指纹；不是已提交输入 |
| `check`，纯配置检查 | 显式 Profile 与既有配置；可保持调用许可为 false | 不导入 SDK、不实例化、不请求；只核对字段和绑定 |
| `startup-check` | 明确选定 Provider；不授模型调用 | 在隔离宿主目录中只实例化该原生 Provider，并核对 SDK 地址/模型；零请求 |
| `probe` | **单独 connectivity 授权**，专用指纹及 approval reference，`max_calls=1`、输出不超过 32 Token；云端许可另开 | 最多一次请求尝试，只看连通性；不自动开始 evaluation |
| `run` | **单独 evaluation 授权**，新版 12 领域指纹及自己的 approval reference，完整运行 `max_calls=12`、默认输出每例 512 Token | 12 个独立领域各 1 问；收集可见正文、最终文本、来源/版本和人工未评栏 |

`purpose` 默认 `evaluation`，另一合法值为 `connectivity`。两种目的使用不同 `corpus_sha256`，probe grant 不能用于 run，run grant 也不能冒充 probe 授权。首选与对照的 model/provider ID 也必须分别绑定；实例化成功和 Profile 中允许调用的意图都不代替真实调用授权。当前所有 probe/run 都未获授权，两个 Provider 的实际请求均为 0。

将下例路径替换为 DSH 本地真实路径；不要将配置内容发给 Codex。前三步是离线或零请求检查，后两步当前不执行：

```sh
python -m experiments.daily_provider_eval prepare --output /tmp/dsh-flash-prepared-001
python -m experiments.daily_provider_eval check --profile /secure/dsh/flash-evaluation.json --astrbot-config /existing/astrbot/cmd_config.json
python -m experiments.daily_provider_eval startup-check --profile /secure/dsh/flash-evaluation.json --astrbot-config /existing/astrbot/cmd_config.json
```

probe 需单独 connectivity 授权后运行 `probe --profile /secure/dsh/flash-connectivity.json --astrbot-config /existing/astrbot/cmd_config.json --output /tmp/dsh-flash-probe-001`；evaluation 需自己的授权后运行 `run --profile /secure/dsh/flash-evaluation.json --astrbot-config /existing/astrbot/cmd_config.json --output /tmp/dsh-flash-evaluation-001`，均接在 `python -m experiments.daily_provider_eval` 后。探测固定问句仅为“请只回复：连接正常。”，没有记忆读取，结果不进入事实遵循评估。

## 3. 核对实际原生绑定

纯配置检查核对 Profile 与所选 source 合并后的 ID、model 和规范化 `api_base`。实例化检查再核对原生 `ProviderOpenAIOfficial`、`get_model()` 与 `client.base_url`，必须与同一 Profile 对应；不能只凭名称叫 DeepSeek 或 OpenAI 就算通过。

只有后续显式授权的请求才允许经过请求前 hook：POST 到该确切 base 下的 `/chat/completions`，模型及输出预算一致，非流式、无 tools/functions；每次只预留一次 attempt，未知结果不自动重试。不会静默添加别的 base、换 Provider、用 `/models` 或测试接口代替零请求检查。初始化没有请求也不证明模型 ID 或账户真的可用，仍须以后独立 probe。

`startup-check` 的成功状态为 `NATIVE_BINDING_CHECKED_NO_REQUEST`，同时保留 `service_availability=NOT_TESTED`；它不创建输出包，也不将原生实例变成可调用实例。纯配置 `check` 的 `profile_allows_calls` 只回显 Profile 的允许意图，不代表已获另一目的或模型的授权。

## 4. 首选试跑预算与对照边界

在各自获得授权后，首选的计划上限是 **1 次 probe + 12 次 evaluation = 13 次请求尝试**。按默认输出预算，最多 `32 + 12 × 512 = 6176` 输出 Token。此数是预设上限，不是已消耗 Token；输入 Token、真实 usage 与费用均未测，不按字符推算，也不引用未核验的固定价格。

该预算针对本隔离实验：种子回复为固定 fixture，查询关闭额外分析、提取和多媒体调用，不含生产聊天可能另有的 STT、视觉、TTS 或其他活动请求。若调整每例输出预算或材料，重新审阅计划及授权；不能把默认 6176 当成所有配置的固定限额。

对照 `deepseek-v4-pro` 需要另行绑定自己的 Provider、模型、两种 purpose 指纹及授权。即使首选已完成，也不会自动对照或自动执行 26 次；若额外批准完整对照，才最多再增加 13 次请求尝试。失败、限额或未知结果停止并保留原始状态，不为补齐样本自动加调用。

## 5. 回收产物与验收口径

交回无凭据的状态、参数、语料指纹、来源版本、可见 assistant 正文及最终文本，保留 `wire_request_attempts` 与 `responses_received` 的区别。真实模式 `real_model_calls` 仍为未知 `null`，发送前预留数不能冒充服务实际执行数。`actual_cost=null` 表示费用未测。

“原始回复”仅指可见正文，不采集隐藏 reasoning，不导出 raw completion、headers 或 SDK 对象。后端仅在内存核对原生 usage 存在性；缺失保持 `None/NOT_MEASURED`，不能把适配器补出的零值报成实测。key 单次解析后仍以 `$` 开头会被拒绝，防止 SDK 再引用其他变量。原生日志在导入/实例化前隔离，错误只记录固定类别；若实机输出意外含凭据，不交回该内容，先在 DSH 本地处理。事实遵循与自然度由人分别阅读，初始 `NOT_REVIEWED`；连通、返回正文或 `COMPLETED` 均不代表质量通过。

新版 12 个独立领域与旧四组各三问的 v1 包分开保存，见[机器校验](baselines/daily-provider-entry/verification.json)、[旧 v1 manifest](baselines/daily-provider-entry/prepared-v1/manifest.json)、[新版离线 manifest](baselines/daily-provider-entry/prepared-v2/manifest.json)和[未授权预算计划](baselines/daily-provider-entry/plan.json)；M4-B4 三臂及旧 gold 不变。二次 key 引用与缺失 usage 补强后的[入口终验](baselines/daily-provider-entry/targeted-final.xml)为 **91 passed，0 failed，0 errors，0 skipped，30.95 秒**，均为本地准备/替身。旧 85/89 项不累加，最终完整业务回归 **2821 passed、0 failed、0 skipped（580.58秒）**，含上述91项，详情与保留的失败记录见[进度](../../PROGRESS.md)。真实模型、真实服务兼容、QQ、多媒体、人工自然度及 M4-C 资格均未验收；业务保持 v0.6.0a41 / Schema 9。

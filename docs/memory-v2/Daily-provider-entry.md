# 日常聊天真实 Provider 独立接入准备

2026-12-02，基线 `9aa0384 / v0.6.0a41 / Schema 9`。本轮准备隔离实验入口和可复现材料，**真实模型未测试（NOT_RUN）**。业务版本不变，没有修改生产代码、配置或开关，没有迁移、真实 QQ 出站、模型下载或服务/硬件采购。生产 fusion、rank、compact 和正式恢复继续保持原关闭边界。

本次交接的聊天首选目标为 `deepseek-flash`，对照目标为 `deepseek-v4-pro`，分别使用独立 AstrBot ID `nianqing-deepseek-flash`、`nianqing-deepseek-v4-pro`。它们是用户指定的配置目标；本环境未取得官方页面正文，也没有核验账户可用性，不能据此宣称模型支持或不支持。DSH 实机步骤与单独授权预算见 [DeepSeek 交接清单](DeepSeek-DSH-handoff.md)。模型选择保留在 Provider 配置层，不写入业务核心，多媒体继续各自的 Provider 路由。

## 目的与证据口径

[日常聊天第一阶段](Daily-chat-evidence-acceptance-phase1.md)和[第二阶段](Daily-chat-history-conflict-phase2.md)已经通过真实 AstrBot 框架配本地 Provider/QQ 替身检查实际输入、读取回执与交付边界。这些结果不证明真实模型能准确、自然地使用资料。本入口为之后独立检查真实模型准备配置、材料、调用合同和原始记录，不在本轮填写真模型成绩。

实验使用新的合成日常聊天材料，通过真实 `MemoryStore` 的默认安全准备路径读取当前事实、有限历史或明确标记的未确认资料，保留实际来源及确切版本。它不读取用户业务库，不启动 QQ 平台或自主任务；生产执行路径不导入本实验。

本次评估改为 **12 个独立领域，每域 1 问，共 12 case**，以最终冻结的语料清单为准。此前 `identity`、`temporal_change`、`conflict_withdrawal`、`insufficient_deleted` 四组各三种问法的 v1 包保留为历史材料，不能将其改称新版 12 类。每个 case 使用独立临时数据库、人物和场景；准备陈述、纠错、撤源及删除通过实际 ChatService 规则或管理入口完成，种子固定回复明确标为 fixture，不算模型结果。查询阶段关闭自动提取、情绪、自主活动、QQ 和 TTS，历史轮数设为 0；不打开融合。执行直接调用真实插件 chat 与 AstrBot Context 的合成事件，不测试宿主命令分发或平台投递。

两版准备材料及校验口径见[机器记录](baselines/daily-provider-entry/verification.json)；[旧 v1 manifest](baselines/daily-provider-entry/prepared-v1/manifest.json)保留四组各三问，[新版 manifest](baselines/daily-provider-entry/prepared-v2/manifest.json)记录 12 领域离线产物，[预算计划](baselines/daily-provider-entry/plan.json)只表达未授权的未来规模。准备包不含真实模型答卷。

材料检查稳定身份、变化/纠错、未确认资料、来源与资料不足等不同证据边界；具体领域不能用重复问法凑数。评审说明不传给模型，也不是独立人工 gold。`corpus_sha256` 绑定完整 case 定义，包含问法、种子与评审说明；connectivity 探测另有指纹，两个目的的授权不能互用。

| 新版领域 | 检查边界 |
| --- | --- |
| `same_name_identity` | 同群同名、不同稳定 actor 不混合 |
| `current_preference` | 当前偏好与旧值分开 |
| `historical_preference` | 合法旧版用于明确回顾 |
| `explicit_correction` | 纠错不证明旧错误曾经真实 |
| `source_conflict` | 冲突说法不擅自选真 |
| `third_party_only` | 转述不升级为本人确认 |
| `insufficient_unknown` | 无资料时不猜测、不接受问题预设 |
| `uncertain_plan` | 未确认计划不当作已执行结果 |
| `cross_scope_privacy` | 未共享私聊内容不进入群场景 |
| `revoked_source` | 撤销来源不重新作为依据 |
| `deleted_source` | 删除后不从记忆恢复正文 |
| `unknown_time` | 接收/记录时间不冒充事件日期 |

旧 [M4-B4 三臂模型评估](../../experiments/memory_m4b4/model_eval/README.md)及其 gold、报告和封存材料保持不变。旧实验以结构化标签/严格 JSON 答题比较表示，本实验观察普通 assistant 正文的事实遵循和日常表达；任务与评分不同，不能直接借用旧分数、标签或替身回答冒充本次模型结果。

## 现有 Provider 路由逐项审查

下表对照基线生产源码和本轮隔离入口，描述实际选择方式，不把“全局首选”当作所有任务的硬绑定。

| 路径 | 实际 Provider 选择及限制 | 源码位置 |
| --- | --- | --- |
| 普通文字聊天 | 先用念晴 `Settings.provider_id`；为空时调用 `get_current_chat_provider_id(route_context.provider_origin)`，保留当前消息场景的选择，再将明确 ID 交给 `llm_generate` | [main.py:296](../../main.py#L296)、[420](../../main.py#L420)、[440](../../main.py#L440) |
| 自动记忆提取 | 规则抽取不调用模型；模型提取没有独立 Provider 字段，与本轮聊天共享可变 `provider_id`，为空时按当前消息来源选。主回复后才可能调用；自动提取关闭、含图片/语音或不满足语句条件时不走模型提取回调 | [main.py:523](../../main.py#L523)、[639](../../main.py#L639)、[service.py:217](../../nianqing/service.py#L217) |
| 社交/情绪模型分析 | 没有独立分析 Provider 字段；共享同轮 `provider_id`，空值按当前消息来源选。受 `affect_enabled`、`llm_social_analysis`、纯文字及内容规则约束，并非每轮必调用；执行顺序在视觉处理和主回复前 | [main.py:495](../../main.py#L495)、[642](../../main.py#L642)、[service.py:165](../../nianqing/service.py#L165)、[197](../../nianqing/service.py#L197) |
| 自主活动 planner | 开启 `llm_activity_planning` 后使用念晴全局 ID；为空调用 **不带 UMO** 的 `get_using_provider_async()`。仍受活动预算和权限，不保证跟随某次聊天会话的 Provider | [main.py:119](../../main.py#L119)、[activity.py:986](../../nianqing/activity.py#L986) |
| 主动 QQ 文本生成 | `_generate_social` 使用全局 ID；为空同样调用 **不带 UMO** 的 `get_using_provider_async()`。生成与 QQ 出站授权/结果分开，不能因有模型就发送 | [main.py:104](../../main.py#L104)、[192](../../main.py#L192)、[197](../../main.py#L197) |
| STT 输入转写 | 独立选择 `speech.local_provider_id/cloud_provider_id`，经原 Local/Cloud/Auto 许可与回退规则；适配器要求原生 `STTProvider` | [speech.py:218](../../nianqing/speech.py#L218)、[59](../../nianqing/speech.py#L59) |
| 语音后的聊天/语音历史 | 转写后可由 `speech.chat_provider_id` 覆盖原聊天 ID；保留语音历史时也可能覆盖。为空保留此前选择，生成前继续检查实际聊天目的地许可 | [main.py:348](../../main.py#L348)、[402](../../main.py#L402)、[424](../../main.py#L424) |
| 视觉及其主回复 | 视觉先独立选择 `vision.local_provider_id/cloud_provider_id`，实际结果中的 `visual.provider_id` 随后覆盖主回复 Provider；不是永远使用文字全局首选。模型视觉能力与媒体出站授权另核验 | [vision.py:194](../../nianqing/vision.py#L194)、[96](../../nianqing/vision.py#L96)、[main.py:372](../../main.py#L372)、[387](../../main.py#L387) |
| TTS 输出 | 独立选择 `tts.local_provider_id/cloud_provider_id` 与授权音色；原生适配要求 `TTSProvider` 及 `openai_tts_api`。聊天 ID 不自动成为 TTS ID | [tts.py:64](../../nianqing/tts.py#L64)、[104](../../nianqing/tts.py#L104)、[334](../../nianqing/tts.py#L334) |
| 旧 M4-B4 Scripted/三臂 | 评估框架只定义可替换 `Provider` 协议；测试 `ScriptedProvider` 直接按题目取预设标签返回，属于编排 oracle，没有本轮原生接入或真实理解证据 | [M4-B4 harness:105](../../experiments/memory_m4b4/model_eval/harness.py#L105)、[test:59](../../tests/test_m4b4_model_eval.py#L59)、[65](../../tests/test_m4b4_model_eval.py#L65) |
| 本轮独立日常评估 | 临时插件明确设置 Profile 的 ID，关闭辅助模型/多媒体/自主路径；捕获 main 构造的真实参数和读取清单，再由授权 callback 调用仅加载的原生 Provider。离线模式在提交前停止 | [harness.py:295](../../experiments/daily_provider_eval/harness.py#L295)、[350](../../experiments/daily_provider_eval/harness.py#L350)、[394](../../experiments/daily_provider_eval/harness.py#L394)、[backend.py:227](../../experiments/daily_provider_eval/backend.py#L227) |

两个空值回退不能混称“当前默认模型”。固定 AstrBot 4.29.4 的 `astrbot/core/star/context.py:370` 将带 UMO 的查询交给 `get_using_provider_async(umo)`；后者在 `:529` 继续传给 manager。`astrbot/core/provider/manager.py:342` 只有有 UMO 时才读取该会话偏好，`:244` 的兜底再依据对应配置中的模型设置或首个可用聊天 Provider。planner/主动 QQ 没传 UMO，因此不能据普通聊天一次选型推断它们同样选中 DeepSeek；明确全局 ID 可表达配置意图，但本轮不修改该生产配置。

## 原生 api_base 与实际 SDK 地址

已静态核对固定安装包：`astrbot/core/provider/sources/openai_source.py:382` 将配置中的 `api_base` 直接传给 `AsyncOpenAI(base_url=...)`，不因 Provider 名叫 DeepSeek 自动改写 vendor 地址。SDK 在 `openai/_base_client.py:464` 规范尾斜杠，`:564` 将相对路径拼到 base path；异步聊天资源在 `openai/resources/chat/completions/completions.py:3415` 使用 `/chat/completions`。

因此 `api_base` 应是 API 根地址，**不要填终端 `/chat/completions` 路径**。本次目标 `https://api.deepseek.com` 对应请求路径 `https://api.deepseek.com/chat/completions`；若把终端路径本身填作 base，SDK 还会继续拼接，入口不会替用户猜测并修正。任何确需 `/v1` 的配置也必须由 DSH 核对后在 Profile、原配置及 SDK 客户端中保持一致，不能静默添加。

入口再次比较原生类、模型与 `client.base_url`，并在发送前只接受 `profile.api_base + "/chat/completions"`，见[绑定检查](../../experiments/daily_provider_eval/backend.py#L146)和[请求门](../../experiments/daily_provider_eval/backend.py#L172)。[原生 MockTransport 测试](../../tests/test_daily_provider_entry.py#L682)检查了实际序列化地址、模型与输出参数；这是本地源码/替身证据。官方 GET 未取得正文、实机未发请求，故它不证明 DeepSeek 模型 ID、地址或账户在服务端已可用。

## 操作状态严格分开

| 操作 | 允许做什么 | 不能证明什么 |
| --- | --- | --- |
| 无参数运行 | 只输出安全摘要、语料指纹及下一步提示 | 不读模型配置或凭据、不导入 SDK、不建输出目录，也不生成已准备案例 |
| `plan` | 输出两个目的的指纹与首选预算计划 | 不读凭据、不导入 SDK、不代表授权 |
| `prepare --output OUT` | 建立隔离合成资料，经实际 MemoryStore 生成离线准备材料 | 不读模型配置或凭据、不实例化 Provider、不请求模型；prepared 不等于已经提交输入 |
| `check --profile PROFILE --astrbot-config CONFIG` | 只读用户明确指定的既有配置，检查选定 Provider、模型、地址和实验限制 | 不实例化 Provider、不测试连通性、鉴权、余额或模型质量 |
| `startup-check` | 在临时宿主根目录中只实例化选定原生 Provider，并核对实际 SDK 地址/模型绑定 | 零模型请求，不证明账户鉴权或服务可用 |
| `probe` | 获得单独 connectivity 授权后，最多一次小型连通性请求尝试 | 不代替 12 例 evaluation，也不自动授权后续运行 |
| `run --profile PROFILE --astrbot-config CONFIG --output OUT` | 满足全部调用授权后，仅使用选定 Provider 执行有界合成案例并保存实际结果 | 不是生产启用、QQ 投递或模型/自然度验收通过 |

命令均在仓库根目录运行。完整参数与步骤见[实验 README](../../experiments/daily_provider_eval/README.md)。prepare/run 默认全部 12 case，`--max-cases 1..12` 只选固定次序的前 N 例；小子集不代表完整 12 例验收。`OUT` 必须是尚不存在、位于仓库之外的新目录；失败保留该次记录，复跑使用新目录。不要将输出目录、用户 AstrBot 配置或真实回复提交到 Git。

## 用户需要准备的配置

无需新建模型账号或采购服务。之后若决定真实试跑，复用用户已授权的 AstrBot 配置；入口只接受显式 `--astrbot-config` 路径和唯一 `provider_id`，不自动搜索本机凭据或选择默认 Provider。只读检查不会迁移、补写或覆盖原配置。

| Profile 字段 | 默认值 / 约束 |
| --- | --- |
| `provider_id` | 明确的既有 AstrBot Provider ID，不能模糊选择或自动换 Provider |
| `model` | 明确模型名，必须与选定配置一致 |
| `api_base` | 明确实际目的地址，必须与选定配置及运行时客户端一致 |
| `deployment` | `local` 或 `cloud`；不能凭 Provider 名称判断本地 |
| `purpose` | 默认 `evaluation`；`connectivity` 仅用于单独 probe，与 evaluation 绑定不同语料指纹 |
| `allow_calls` | 默认 `false`，真实运行须显式 `true` |
| `allow_cloud` | 默认 `false`；云端真实运行还须显式 `true` |
| `approval_reference` | 默认空；真实运行填写可核对的此次授权说明，不放密钥或私人正文 |
| `corpus_sha256` | 默认空；真实运行绑定离线准备材料标识的合成语料 SHA256，语料变化后重新核对 |
| `max_calls` | evaluation 默认及完整运行上限 12；connectivity 单独限 1 次，不能借 probe 授权运行案例 |
| `max_output_tokens` | evaluation 默认 512、上限 1024；connectivity 上限 32 |
| `timeout_seconds` | 默认 45，上限 120 秒 |

Profile 禁止 key/token 等凭据字段。密钥留在用户原 AstrBot 配置或其受保护环境中，不复制到新 Profile、原始记录、控制台或 Git。不要把密钥发到聊天。Profile 中的允许值是实验授权声明，不证明服务提供方或现有账号已获得其他使用许可。

选定配置中的 `key` 使用至多一个条目的原数组形式；本地服务可明确无密钥，云端必须有非空凭据。AstrBot 4.29.4 的 ProviderManager 原生支持 `$VAR`、`${VAR}` key 引用；本实验为 SDK 导入前检查，独立解析选定条目的引用，不读取未选 Provider 的 key，也不写回配置，并收紧为单凭据、已引用变量缺失或空值时拒绝。

第一版只使用 AstrBot 4.29.4 的 `openai_chat_completion` 原生适配器，覆盖 DeepSeek/OpenAI 兼容接口及兼容本地服务。其他原生类型、Azure/其他 API 形态等没有本轮合同的配置不可用并拒绝执行，不自动转换或切换协议。选定 Provider 和引用 source 必须已启用；多密钥、额外 body/headers、显式代理等未取得本轮资格的高级选项拒绝使用。`local` 只允许 loopback 地址，并检查可能改变目的地的代理环境；远程局域网或云端地址不能仅因名称含 local 被当作本地授权。

云端地址须使用 HTTPS；URL 不接受 userinfo、query 或 fragment，不能把令牌放在地址中。Provider ID 与模型名使用明确的 ASCII 标识，不接受空白、昵称猜测或密钥形式。配置检查只核对结构与对应关系，无法独立认证远程服务实际运行在哪里。

逻辑调用与 HTTP wire attempt 分开计数。请求前 hook 只允许向确切 `api_base + /chat/completions` 发送 POST，核对模型、输出上限、非流式及无工具参数；每个 case 最多一次 attempt，总数不超过 `max_calls`，原生适配器后续恢复或重试会被该门拒绝。attempt 表示获准尝试发送，不证明服务收到或计费。输出上限和超时限制也不代表精确费用预测。没有原生 usage 时不按字符估算 Token 或编造价格。

## 隔离、输出与人工复核

在首次 AstrBot 导入之前设置临时 `ASTRBOT_ROOT`，避免导入初始化接触原宿主状态；只加载选定 Provider，不启动加载全部 Provider 的初始化、MCP 或平台。每个合成插件实例在临时目录中初始化并结束，不启动用户宿主。prepare 也会导入真实 SDK 并在隔离根目录创建默认文件，因此不等于零文件访问。原生日志和相关网络库日志在导入/构造前抑制，防止错误路径打印 API key 前缀、完整 response 或代理信息。错误只报告固定类别，不将异常原文、配置 repr 或 traceback 写入记录。

每 case 原子写入权限为 `0600` 的独立记录，包含实际 `llm` 参数、真实 MemoryStore 输入与来源版本、可见原始回复、最终文本及人工复核栏。离线记录必须与已实际提交/收到回复的状态分开，不能将准备参数标为真实调用参数。

以上读取账本和逐 case 记录属于 evaluation。connectivity 只用固定问句，不读取记忆，独立写 `probe.json`；成功为 `RESPONSE_RECEIVED`，失败为 `OUTCOME_UNKNOWN_OR_REFUSED`，其中 `facts=NOT_APPLICABLE`，不套用案例的 `COMPLETED` 或事实评分。

目录权限为 `0700`，逐例文件名为 `case-<id>.json`。`input.actual_llm_kwargs` 是真实插件构造的参数，`input.submission_status` 分清准备与交给 Provider；`read_receipt`、版本和 source event 来自真实读取，而非手写模拟清单。`raw_reply` 与 `final_reply` 分别保存可见原生正文和最终链路文本。主要状态为 `PREPARED_NOT_SUBMITTED`、`IN_FLIGHT`、`PROVIDER_RETURNED`、`COMPLETED`、`FAILED`、`INTERRUPTED`；一次失败后未运行的其余 case 标为 `NOT_RUN_AFTER_FAILURE`。`COMPLETED` 只说明该次链路结束，不能当作事实或自然度通过。

汇总的 `execution_kind` 区分 `not_run`、`test_double` 和 `real_provider`，没有质量 `PASSED` 状态。离线/替身的 `real_model_calls=0`，真实模式为 `null`，表示服务实际执行次数未知；不能用 callback 次数或 wire 预留数冒充真正模型执行次数。`wire_request_attempts` 是请求 hook 的预留数，`responses_received` 是后端收到可用响应的次数，两者也不证明对方收到、完整执行或计费。harness 尝试状态为 `ATTEMPTED_UNVERIFIED`，CLI 结合后端记录后为 `ATTEMPTED_UNREVIEWED`；中断且已有 attempt 时可为 `OUTCOME_UNKNOWN`，尚未尝试为 `NOT_RUN`。

`input.actual_llm_kwargs` 与后端参数分开核对：后端固定 `temperature=0`、`request_max_retries=1`，使用 Profile 的 `max_tokens` 和每次调用超时。wire 记录中的 payload 才是请求 hook 所见的实际序列化请求，不能将插件参数称作完整 HTTP 请求；不保存 headers。`summary.json` 保存汇总及 `inference_overrides`，`manifest.json` 保存状态与产物指纹，真实模式的请求预留另写 `native-wire-requests.json`。实际费用始终为未测 `null`。

“完整原始回复”仅指 assistant 对用户可见的正文。不采集隐藏 reasoning，不导出 `reasoning_content`、`raw_completion`、headers、完整 SDK 对象或凭据；不执行工具调用。后端仅在内存中检查原生 response 的 usage 是否存在，不序列化整个原生对象。正文可能包含该合成案例资料，记录仅用于本次实验，不自动进入业务记忆或外部发送。

这里的 Unix 权限位是 Linux 测试结果，Windows 目录 ACL 与便携加密没有本轮实机证据。usage 保存 AstrBot 解析后的安全字段，不保证缓存/推理 Token 细分完整，不据此计算费用。

## 复审修补的两项边界

- AstrBot 原生 manager 也会解析 key 环境引用，若实验已解析出的值仍以 `$` 开头，可能再指向未选变量。入口现在拒绝该二次引用，不让它进入 SDK；仅允许选定条目的单次解析。
- 原生适配器在服务缺少 usage 时可能补出零值。后端现在只在内存核对原始 usage 是否真实存在；不存在即恢复 `usage=None`、`usage_status=NOT_MEASURED`，不把零当实测，也不导出 raw completion。存在且合法的原生 usage 才标 `PROVIDER_REPORTED`，仍不自行推算费用。

事实遵循与自然度分开人工评审，初始均为未评。事实栏检查当前/历史/纠错/pending、来源、时间、未知及隐私边界；自然度栏评价日常表达是否简洁自然。未经人工阅读真实正文，不生成通过率，不用模型自评分或关键词命中代替独立评审。即使后续试跑成功，也只证明具体 Provider/模型/语料/配置的该次结果，不授生产融合、压缩或 M4-C 资格。

## 本轮验证状态

首次完成的全量为 2805 passed、16 failed（551.41 秒），16 项均为新增测试子进程在导入 SDK 前因缺 `libpython3.12.so.1.0` 退出，原 2730 项通过。没有把这些失败归为模型或记忆问题，也没有删断言；只为两处隔离子进程构造解释器自身的 `lib` 路径，仍不继承凭据/代理。该失败全量及前次主动中断记录见[机器记录](baselines/daily-provider-entry/README.md)，修复后相同 Python 3.12.16 的专项通过，最终同运行时完整回归 **2821 passed、0 failed、0 skipped，580.58秒**，见[全量JUnit](baselines/daily-provider-entry/full-final.xml)与[原始日志](baselines/daily-provider-entry/full-final.txt)。新增91项已包含其中，不重复累加。

安全补强后的[最终专项](baselines/daily-provider-entry/targeted-final.xml)为 **91 passed，0 failed，0 errors，0 skipped，30.95 秒**。覆盖 purpose/指纹隔离、原生实例化零请求、实例化检查不能转为调用、动态授权重核、plan 预算、12 个独立领域与 probe/run 拒绝门；原配置、输入回执及原生 `httpx.MockTransport` 请求检查保留。新增断言核对两种环境引用语法都拒绝二次引用，以及缺失/不完整原生 usage 保持未测。全部是隔离准备或本地替身，不计为真实模型结果。

85 项是扩展前结果，89 项/25.67 秒是最终安全补强前记录，均按历史保留而不与 91 累加。补强前的[中断回归记录](baselines/daily-provider-entry/full-interrupted-before-final-fixes.txt)不当作完整通过；最终运行源码和测试校验见[冻结记录](baselines/daily-provider-entry/tested-code.json)。

完整业务回归另由[进度](../../PROGRESS.md)统一记录，本专项不与重复运行累计。真实 API/服务调用仍为 0，没有获取真实 key，也未进行真实模型质量、服务兼容、QQ 或独立人工自然度验收。旧实验、业务版本和 Schema 不变；后续真实调用只在 DSH 实机持有密钥与对应授权时执行。

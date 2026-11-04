# 候选组件调查与选型（P0）

调查日期：2026-11-04（Asia/Shanghai）。以下结论来自实际只读取得的仓库源码、`metadata.yaml`、许可证正文及接口注册表；提交日期是 `git log -1 --format=%cI` 的提交者时间。近期提交是维护活跃的证据，不等于稳定性证明。未安装候选插件，未登录 QQ，未进行真实社交操作或调用付费模型。

## 选型结论

P1 直接复用 AstrBot 的插件加载、消息事件、Provider、配置界面与日志能力；人格管理和会话上下文整合在 P2 评估，P1 的模型请求不传历史。P1 数据库只保存配置快照、念晴运行状态和审计所需数据，不冒充长期记忆系统。优先 SQLite 本地事务，暂不部署向量库或另一套机器人后台。

P2 应先对 LivingMemory 的会话隔离、人物归属、纠错/删除/备份能力做适配验证。P3 可评估 proactive_companion 的小型情绪规则或 self_learning 的结构化关系分析。P4 使用唯一调度入口；不得把多个候选插件的心跳、情绪、记忆同时启用为权威来源。P6 表情包优先适配 meme_manager，而非重写完整管理器。外部插件只通过明确边界提供能力，不能成为念晴核心状态的隐式所有者。

当前仓库未声明这些候选为依赖，未复制其源码。AGPL 候选的改造与分发需要保留相应许可、署名和源代码提供义务；MIT 候选复用时保留版权与许可正文。缺失许可证正文的项目先不复制、不分发，等待作者澄清授权。此处不是完整法律审查。

## 已核实候选

| 组件与证据来源 | 固定 HEAD / 最近提交 | 版本、许可与兼容声明 | 本次核查到的能力 | 取舍 |
| --- | --- | --- | --- | --- |
| [proactive_companion](https://github.com/hongdougao111/astrbot_plugin_proactive_companion) | `a5483f6006431ad557def01ed04896fdd8077eda` / 2026-11-03 14:08 +08:00 | metadata `1.2.11`；LICENSE 为 MIT；`astrbot_version: >=4.16,<5` | `core/emotion.py` 包含 valence/arousal、时间衰减、文本规则增量；`core/affection.py`、`core/atmosphere.py`、`core/dnd.py`、`core/store.py`，有持久化、免打扰与群氛围；有 `tests/test_proactive_companion.py` | P3/P4 小模块适配候选。其会话情绪和好感度不能直接满足念晴单一角色情绪及多维关系；不整套启用第二个主动循环。版本范围是作者声明，尚未执行兼容测试。 |
| [proactive_chat](https://github.com/Pancakes-Labs/astrbot_plugin_proactive_chat) | `95f459ef33208aa2c123c733ba1b5d2188dd0977` / 2026-11-01 03:27 +08:00 | metadata `v1.3.0-beta.1`；AGPL-3.0；`>=4.24.0` | 私聊/群聊主动消息、上下文、持久化情绪、免打扰、TTS 和独立 WebUI；依赖 APScheduler、FastAPI、Uvicorn | P4/P5 行为适配参考。HEAD 是 beta，不能作为已验证稳定发行版；其整体调度与情绪会和念晴核心重叠，P1 不引入。若后续复用应先选稳定标签并停用重复状态权威。 |
| [self_learning](https://github.com/NickCharlie/astrbot_plugin_self_learning) | `6cef5bb0205a8d5f448a7a930c229a456f5f29f5` / 2026-11-04 09:24 +08:00 | metadata `4.7.2`；AGPL-3.0；`>=4.11.4`；README Python 3.11+ | `on_llm_request` 注入、风格/黑话学习、人格演化审查、SQLAlchemy 数据、社交关系分析；源码有 `services/social/`、`services/persona/`、结构化 `SocialRelationAnalysis` 与相关测试 | P2/P3/P4 部分适配候选，不默认开启自动人格修改。官方 README 明确要求先备份原生人格；其收集、学习、关系与记忆系统需要逐项关闭重复功能，避免双写。 |
| [LivingMemory](https://github.com/lxfight-s-Astrbot-Plugins/astrbot_plugin_livingmemory) | `9baad49689a4cdc4ef289d0d3ebcf9178140a6b2` / 2026-11-03 11:42 +08:00 | metadata `2.9.0`；AGPL-3.0；metadata 未声明 `astrbot_version`；README 说明插件视图需要 AstrBot 4.24.2+、Python 3.10+ | 长期记忆整理、关键词/向量/图谱检索、来源、归档/衰减、主动读写工具与管理视图；有 `core/memory_scope.py`、`core/models/memory_atom.py`、`core/memory_transfer.py`、遗忘工具、隔离/迁移/删除相关测试 | P2 长期记忆首要验证候选。README 要求配置 Embedding Provider，不能把“缺省回退”视为免配置。必须验证跨群同人但场景隔离、删除后索引不可召回、导出恢复及版本兼容，再决定正式依赖；本次不宣称这些验收已通过。 |
| [meme_manager](https://github.com/anka-afk/astrbot_plugin_meme_manager) | `275f23baff831a98e5c23bd01b9551bc241ebc88` / 2026-11-04 18:13 +08:00 | metadata `5.3.4`；MIT；`>=4.28.2` | 资源包、WebUI 视图、表情收集/管理、语义检索、AI 发送、可选云同步；有 `backend/semantic/`、`backend/packs/`、`backend/message_tool.py`、事件适配 mixin | P6 优先适配。需要 Pillow/FAISS 等依赖；云同步不是必需项，不应默认上传私人资源。本次未确认 QQ 收藏表情可读取，保留“授权导入资源包”路径，不声称支持读取全部收藏。 |
| [kumavulp/astrbot-plugins](https://github.com/kumavulp/astrbot-plugins) | `f92eb4d43ce070203df51324eed68a46220f2cdd` / 2026-07-11 11:53 +08:00 | README 显示 MIT badge，但所检查 HEAD 根目录与子插件均未发现 LICENSE 正文 | 下列四个候选子目录实际存在 | 仅技术参考，授权不明前不复制/分发，也不直接安装整合集合。不能据 badge 单独判定许可证兼容。 |
| [private_companion（额外替代候选）](https://github.com/menglimi/astrbot_plugin_private_companion) | `527bd907eeb54cb055763cc05432e30158a51a26` / 2026-11-04 10:17 +08:00 | metadata `7.1.0`、`>=4.27.2`；所检查根目录与一级子目录未发现 LICENSE 正文 | 官方插件索引列出的活跃陪伴型插件，包含记忆、日程、主动联系及多种现实/多模态扩展，依赖较多 | 不引入：授权需澄清，且整套角色/记忆/调度体系与念晴高度重叠。本次仅登记替代方案，没有开展完整安全与兼容审查。 |

### kumavulp 合集内的具体候选

所有以下结论固定到同一个合集 HEAD，不能把其 metadata 中的空 `repo` 或另一个作者链接当成已验证独立仓库。

| 子目录 | 真实 metadata 与实现线索 | 判断 |
| --- | --- | --- |
| `astrbot_plugin_kai_proactive` | version `1.4.1`；`astrbot_version: >=4.14`；自循环主动联系；`main.py` 使用 `data/kai_proactive_state.json`，并有与 kai_qzone 数据路径的耦合 | 可研究行为生成策略，但不能直接作为独立、可移植的核心调度器。需统一数据路径、去重与停机恢复，并先澄清许可。 |
| `astrbot_plugin_kai_qzone` | metadata `1.1.0`，README 总表写 `1.3.0`，存在版本不一致；通过 NapCat `get_cookies(domain=...)` 获取会话后请求 QQ 空间网页端点，后台单循环处理说说、评论、点赞 | P5 后备适配候选。先验证 NapCat 原生空间扩展，再考虑网页 API；Cookie 属敏感凭据，不能进配置导出或日志。此方案不是 OneBot 11 标准保证的能力。 |
| `astrbot_plugin_poke_sweetie` | metadata `1.4.0`、`min_astrbot_version: 4.5.0`；`main.py` 有 `group_poke`、私聊不同 action 的尝试、反戳回声和冷却检查 | P5 事件/防循环参考。`min_astrbot_version` 是该候选字段，不能假定当前 AstrBot 与 `astrbot_version` 同样解析；真实加载待验证。人格与“护主”表达必须改由念晴策略负责。 |
| `astrbot_plugin_gpt_image` | metadata `2.1.0`，README 总表 `1.7.0`；无 AstrBot 版本范围；文生图/图生图，使用 aiohttp 调用图片服务 | P6 图片生成后备候选；API、费用、输出和授权需专门适配。无须自建通用绘图模型；授权与版本一致性确认前不复制其代码。 |

## QQ 与 OneBot 能力边界

协议源：[botuniverse/onebot-11](https://github.com/botuniverse/onebot-11)，HEAD `d4456ee706f9ada9c2dfde56a2bcfc69752600e4`（2022-08-12）。该日期说明协议文档快照年代，不能简单判断为应用插件“无人维护”。核对 `api/public.md`、`event/request.md`、`event/notice.md`。

实现源：[NapNeko/NapCatQQ](https://github.com/NapNeko/NapCatQQ)，HEAD `98d781d19815d1625b24d717ce280ecf0a4f6d0c`（2026-10-30 15:06 +08:00）。接口依据 `packages/napcat-onebot/action/router.ts`、`action/index.ts` 及各 action 实现。这里核实的是源码存在和参数语义，未建立 QQ 登录连接，不等于账号、部署版本或风控允许执行。

| 能力 | 标准/实现情况 | 念晴的适配要求 |
| --- | --- | --- |
| 私聊、群聊、@、好友/群列表 | OneBot 11 提供消息及查询能力，AstrBot 已有 aiocqhttp 适配 | 通过 AstrBot 事件和消息链复用；同 QQ ID 的人物身份独立于会话 ID，记忆授权仍按场景限制。 |
| 收到好友申请并同意/拒绝 | 标准 `set_friend_add_request`；NapCat `action/user/SetFriendAddRequest.ts` 通过上报 flag 查实际申请 | 暂缓属于本地待办，不伪造远端已处理；记录 flag、对象与执行结果并去重。 |
| 主动发出加好友申请 | 在本次 NapCat OneBot action 注册和实现中未找到可确认的主动发申请接口 | 当前标为“未确认支持”，不拿处理申请接口冒充主动申请，也不返回虚假成功。未来需对具体部署版本做能力探测，验证成功后才开放。 |
| 删除好友 | NapCat 扩展 `delete_friend`，实现 `action/go-cqhttp/GoCQHTTPDeleteFriend.ts`；支持 friend_id/user_id、可选黑名单/双向删除参数 | 仅删除正确目标；禁止删除名单优先；默认不附加拉黑或双向删除。接口可能返回“好友不存在/不是好友”等业务结果，不能只根据 HTTP/OneBot 外层成功判定完成。 |
| 退出群聊 | 标准 `set_group_leave`；`action/group/SetGroupLeave.ts` | 只执行退群语义，明确不传解散操作；保护群名单、任务取消、结果确认、幂等。无需逐次批准和强制冷静期的需求保持不变。 |
| 拍一拍 | 标准 notice 有 `notify/poke`；NapCat 扩展 `send_poke`、`friend_poke`、`group_poke`，共用 `action/packet/SendPoke.ts` | 包发送能力与部署状态影响可用性；按 notice 去重、忽略自身回声并限制链式反拍。 |
| 个性签名 | NapCat 扩展 `set_self_longnick`，`action/extends/SetLongNick.ts`，入参为 `longNick` | 做长度/内容/频率与权限校验，记录真实结果；不将 `set_qq_profile` 的其他资料字段误当签名。 |
| QQ 空间 | 该 NapCat HEAD 已注册 `get_qzone_feeds`、`get_qzone_msg_list`、`get_qzone_msg_detail`、`like_qzone`、`comment_qzone`、`send_qzone_msg` 等扩展；相关实现在 `action/extends/qzone/` 与 `action/extends/SendQzoneMsg.ts` | P5 优先原生扩展适配；发布返回 tid 后才记录真实作品。接口属版本相关扩展，不能保证全部 OneBot 部署支持。文字/图片发布实现路径不同；需账号实测和独立公开发布权限。 |
| QQ 收藏表情 | 本次未证明有直接读取全部个人收藏表情的稳定接口 | 采用明确授权的资源导入/用户发送后收集；不冒称已同步账号收藏。 |

NapCat 的 LICENSE 正文标题为 **Limited Redistribution License for NapCat**，包括非商业用途及再分发、修改等限制，不是 MIT/Apache 等宽松许可证，也不应笼统称为可任意复用的开源组件。念晴以协议方式连接用户合法部署的 NapCat，不复制、修改或随插件分发其代码。未来便携包若捆绑 NapCat，必须单独处理相关授权；当前不进行便携捆绑。

## 证据、兼容性与后续验收

索引入口：[AstrBotDevs/AstrBot_Plugins_Collection](https://github.com/AstrBotDevs/AstrBot_Plugins_Collection)，本次 HEAD `98b24ed28c6d5347c003614b9bd1045289db76ce`。其 `plugins.json` 用于找到 LivingMemory 和额外候选；索引内旧仓库 URL、简述或版本不优先于已核查仓库本身。proactive_companion 通过 GitHub 仓库搜索找到确切作者后再克隆核实；任务书中的项目名不是自动信任的安装地址。

可以从每个仓库 `blob/<上述完整SHA>/metadata.yaml`、`LICENSE`、对应源码路径复查固定证据。调研副本放在 `/workspace/research/candidates/`，不作为念晴运行时依赖；不依赖这些副本保留才能运行。

正式引入候选前必须完成：

1. 针对固定 AstrBot 版本的真实加载/重载/卸载验证，不能只比较版本字符串。
2. 核实来源许可和具体采用模块，记录保留的版权与修改，锁定可复现版本。
3. 对会话隔离、删除索引、数据迁移、敏感日志和管理端鉴权做行为测试。
4. 保证核心情绪、关系、记忆写入、调度各有唯一权威来源；关闭候选的重复自动写入/主动发消息功能。
5. 用真实授权的 QQ 测试账号验证每个副作用接口、业务返回和重试行为；失败或不支持必须显示为失败/不支持。
6. 网络与模型、Embedding、语音/图片服务凭据按实际选型配置。当前 P0/P1 不为尚未采用的全部候选索要密钥。

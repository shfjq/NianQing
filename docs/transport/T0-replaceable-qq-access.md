# 接入端可替换性 T0：架构审查与兼容规划

审查日期：2026-11-11（Asia/Shanghai）；代码基线 `4f1b81d`，v0.6.0a15 / Schema 8，AstrBot 4.29.4。本轮只修改文档，未实施以下 T1 接口、身份映射或迁移，没有切换接入端、运行真实 QQ 操作或分发第三方客户端。实际检查结果见[进度](../../PROGRESS.md)。

2026-11-13后续：[T1-B2-B](T1-B2-B-record-boundary.md)已封装语音Record及转换后最终核验，原图片路径保持；不代表完成T1-C身份迁移或T1-D切换。以下保留原交付事实。

2026-11-13后续：[T1-B2-A图片统一端口](T1-B2-A-image-port.md)已收敛图片/表情发送，Record仍留T1-B2-B。以下保留原阶段事实，不能据此视为已完成身份迁移或切换。

后续记录：[T1-B1](T1-B1-trusted-ingress.md)收敛受信消息入口与账号发现；T1-B2媒体封装、T1-C/D/E仍未完成。以下保留T0审查时的事实，不覆盖阶段历史。

后续记录：2026-11-12已交付[T1-A合同与兼容封装](T1-A-communication-contracts.md)。本文保留T0审查时的状态，不能将T1-B—E或真实迁移视为已完成。

## 1. 决策与层次

正式要求：念晴的 QQ 行为必须能够通过稳定接口替换接入实现。当前 AstrBot + aiocqhttp/OneBot 接入继续使用；以后新增 QQ 功能优先进入稳定事件/发送/能力接口，专有参数、SDK 类型和平台名判断集中在具体驱动。T0 不重建 QQ 登录或协议客户端，不改核心记忆库，不引入另一套队列、人格、关系、调度或模型客户端。

这里的“接入容器”指提供 QQ 登录、事件和操作的服务/进程，也可能以 Docker 运行；可替换性不能只理解为更换 Docker 镜像。

```mermaid
flowchart LR
    C[记忆 / 人格 / 情绪 / 关系 / 目标] --> P[原权限 / 预算 / 急停 / QQLedger]
    H[AstrBot 插件宿主 / Provider / 调度] --> B[宿主桥接与事件入口]
    B --> I[拟定稳定事件 / 身份与路由解析]
    I --> C
    P --> S[拟定发送与能力端口]
    S --> O[当前 OneBot 驱动]
    O --> N[用户配置的 QQ 接入服务]
    S --> Q[未来官方授权接口驱动]
    Q --> A[获授权的官方机器人 API]
```

标为“拟定”的节点仅为 T1 规划；图不代表已有多驱动运行能力。

| 层次 | 当前实际依赖 | T0 结论 |
| --- | --- | --- |
| 业务与数据 | 同一 SQLite、MemoryStore、社会账本、目标、活动、QQ 策略和持久队列 | 保留权威和数据契约，接口替换不重算旧事件 |
| AstrBot 宿主 | Star 生命周期、AstrMessageEvent、消息组件、Provider、原生调度及 Agent 工具接口 | 换 NapCat 等 QQ 服务不等于换 AstrBot；宿主升级单独测试 |
| 宿主 QQ 桥接 | aiocqhttp 平台实例、`bot.call_action`、OneBot 事件转换 | 可保留为第一个驱动，不把内部 SDK 结构变成领域契约 |
| QQ 协议/平台服务 | NapCat 等实现、登录账号、扩展 API；另一条路线是官方机器人 API | 名称、能力、授权、维护与许可证独立核验，不能互相推定 |

代码中“official OneBot client”表示复用宿主已有客户端，**不表示腾讯已授权个人号协议实现**。

## 2. 当前耦合审查

以下位置固定到上述基线，后续按函数名定位；T0 不改变其行为。

| 模块与位置 | 已有可复用部分 | 需要隔离的依赖 |
| --- | --- | --- |
| `main.py:11–16,99–176` | 插件生命周期、原生调度、配置与服务注入 | AstrBot 宿主接口，应保留；内部 Agent 类型升级需宿主契约测试 |
| `main.py:64,80,219–261` | 同一账号精确选取现有客户端，不新建连接 | `aiocqhttp` 过滤、platform.bot、`get_login_info` 和平台注册 |
| `main.py:_qq_inbound`（263–329） | 原消息去重、请求 flag、拍一拍指纹、忽略自身回声 | 直接解析 OneBot raw_message 的 request/notice/poke、平台名和 ID 结构 |
| `main.py:377–383,648–678` | 安全媒体处理与当前事件 `Image`/消息链发送 | 媒体只对 aiocqhttp 启用；图片发送通过 event.send，与 QQAdapter 是两个宿主入口，但共用原账本 |
| `nianqing/qq_adapter.py:91–149,222–237` | 集中 action 白名单、超时、业务回包验证和 before-dispatch 围栏 | bot.call_action、OneBot 参数、NapCat 扩展名；当前不是传输无关 Protocol |
| `qq_adapter.py:365–385` | 验证后的 WAV、Record/base64，不给远端传本机路径 | 使用内部 `AiocqhttpMessageEvent._from_segment_to_dict`，应移到具体驱动 |
| `nianqing/qq.py:28–46,65,493–670,865–891` | QQInbound、唯一 QQLedger、策略和事件联动、最终结果处理 | 数字 QQ ID、按 platform_id/self_id 注册、公开自身 actor 与 `@qq-public:` scope 硬编码 |
| `voice_send.py:108`、`emote_send.py:34` | 原权限、来源、预算、去重和急停 | 业务层直接检查 `actor == ["aiocqhttp", self_id, user_id]` 及旧 scope 形状 |
| `images.py:18,44–89`、`audio.py:25,82–126` | 域名/HTTPS/大小/重定向限制、文件根和解码检查 | QQ CDN 来源白名单及媒体引用格式要按驱动核验，不能为兼容直接放开任意 URL/路径 |
| `vision.py:46–107`、`speech.py:44–74`、`tts.py:47–95` | 可替换模型 Backend、AstrBot Provider、Local/Cloud/Auto 授权 | 属模型/宿主能力，接入端替换不重写这些服务 |
| `tools.py:258–261` | 原 Agent 执行、权限和预算 | AstrBot 内部 Agent API，属于宿主版本耦合，不是 QQ 协议耦合 |
| `qq_policy.py`、`qq_ledger.py`、`voice_choice.py`、配置模型 | 权限、保护名单、联系偏好、频率、DND、未知结果终态 | 路由/actor/scope 在表和 JSON 中持久化；切换时须适配解析，不能整体重置 |
| memory/persona/social/goals/activity 与媒体 provenance | 已通过 actor/scope/来源事件隔离，未直接导入 NapCat SDK | 身份键虽是字符串，内容仍带宿主/连接命名；不能认为核心已天然跨接入端兼容 |

当前没有 NapCat SDK 导入、自建 QQ 登录连接或第二套消息调度。`QQAdapter.capabilities()` 对标准动作默认 available=True，表示 **OneBot 标准 API 假设**，不是部署探测、账号授权或实机验收证明；扩展名显式开启也不等于该部署实际可用。

## 3. 身份、场景及兼容迁移

### 3.1 当前键的真实性质

- 普通聊天 actor：`[event.get_platform_name(), self_id, sender_id]`；QQ 自主事件固定 `['aiocqhttp', self_id, user_id]`。同个人 QQ 用户跨群一致，但改宿主适配器名或机器人账号会改变 actor。
- scope：`[platform_instance_id, self_id, unified_msg_origin]`；包含宿主实例和会话命名。即使仍用同一个 QQ 号，重建/改名平台实例也可能切断旧场景关联。
- 消息事件 ID：`[scope, native_message_id]`；好友请求和 poke 还有专门的实例/flag/指纹键。它们服务去重与审计，不能在换驱动时整体重写。
- 数字 QQ UIN、官方 `openid`/`group_openid`、频道 ID 是不同命名空间。相同昵称、相同数字形状、用户自述或模型判断均不足以合并。不同机器人/角色的私人数据也不能因同一个联系人而自动混合。

### 3.2 拟定稳定身份与路由分离

T1 先定义逻辑身份、场景与传输路由三个类型，不在 T0 替换任何数据库键：

| 类型 | 拟定组成与约束 |
| --- | --- |
| PrincipalRef | 角色/数据租户 + 服务身份命名空间 + 已核验机器人主体 + 已核验联系人主体；内部引用可为稳定 opaque ID，显示名不作键 |
| SceneRef | 同一租户/机器人 + namespace + private/group/temporary/channel/public 类型 + 已核验场景 ID；私聊、临时会话、群与公开空间严格不同 |
| TransportRoute | driver_id、实例、账号绑定、连接 epoch、原生目标/会话、回复 token 或请求凭据引用、能力版本；仅用于当前发送，不作永久人物身份 |
| VerifiedBinding | 旧 actor/scope 与新主体/场景的显式一对一核验、证据类型/标识、核验时间 UTC、状态、适用范围、版本与撤销记录；不记录密钥和私人证明正文 |

个人号 OneBot 实现之间只有在认证连接确认同一真实登录 QQ 号、相同 UIN 命名空间及准确目标/群归属后，才考虑等价绑定。不能仅相信模型传入的 self_id，也不能把单个未认证 `get_login_info` 回包视为迁移证明。新平台来源和账号控制需独立受信验证；发现多对一、一对多或账号变更则拒绝自动合并。

官方机器人账号及 app 范围 openid **默认新命名空间**，不得去前缀或套用 qq_id 数字正则冒充 UIN。只有平台提供可验证映射且相关访问范围获授权时，才另行设计映射；无法证明等价就隔离建新身份，不暴露旧私聊。未来跨账号数据导入是单独授权任务，不藏在接入切换中。

### 3.3 迁移分步与回退

1. **先盘点后执行**：只读列出 legacy actor/scope、平台实例、账号和群 ID；核对 `persons/memories/events/dialogue/memory_epochs`、历史 owner/origin/scope 快照、persona/社会/目标/活动证据、QQ 联系偏好、保护名单、待办及删除登记。输出无正文冲突报告，不按字符串替换数据库。
2. **最小兼容桥优先**：经过核验的新路由先解析到已存在的 legacy actor/scope，保留 memory_id、事件 ID、来源关系与历史 ACL；不为了“统一格式”重写原记忆。绑定必须逐场景核实，同人不等于场景授权。新建绑定持久化如需伴随表，须使用以后单独的向前迁移，复用同一 SQLite，不修改已发布 Schema 8 历史。
3. **不搬动可信根**：不改独立删除登记的 owner/ID 或链摘要，不把旧恢复检查当迁移许可，不降低 user_version 假回滚。迁移前备份和最新删除 checkpoint 必须可核验；缺失或冲突时拒绝切换。正式备份恢复激活仍关闭。
4. **停出站再切换**：冻结同一逻辑账号新操作、核对目标/保护名单和绑定，确保只有一个驱动拥有出站租约；同账号/场景的新事件也只由一个受信入口提交，旧入口被围栏拒绝或隔离。只有可证明同一原生事件时才能共享去重键；不能仅按文字/时间猜测两条消息相同。新驱动的旧缓存/历史事件无可核验水位时隔离，不作为新经历重放。原 running/unknown 操作不转渠道重发，终态和日预算不清零；尚未派发任务取消或在新驱动重新决策、核权限/TTL后才能新建。
5. **旧凭据不复用**：request_flag、reply token、临时媒体引用及连接级 ID 绑定原账号/驱动/epoch，不能带到新实现执行。未处理请求需从新平台取得有效事件或保留失效审计，不伪报已接受。
6. **验收与回退**：隔离副本上验证一对一映射、拒绝错误身份、私群隔离、稳定 ID、删除/撤权/重启和未知结果不重放。回退只回路由/驱动配置并保留最新删除记录、账本及绑定撤销，不盲目覆盖为旧数据库。不能证明安全时保持出站关闭、核心内部状态可用。

映射和正式切换均未实现；T0 不声称已经支持跨适配器继承记忆。

## 4. 拟定统一契约

| 契约 | 最少字段/语义 | 保留的现有基础 |
| --- | --- | --- |
| IncomingEvent | 来源 driver/epoch、namespace、已核验 bot/principal/scene、message/poke/request 类型、原生 ID、稳定去重键、实际接收 UTC、可未知的远端事件时间、结构化文字/@/媒体、受限回复/请求句柄 | QQInbound + 原事件收件事务；不将 notice 当用户事实，不把猜测写成真实经历 |
| MessagePort | 结构化内容、VerifiedRoute、上下文/来源隐私标签、幂等键、最终权限 guard；reply 与 proactive 两入口共用授权和账本 | QQAdapter.execute、event.send 的兼容桥；驱动负责原生消息段/上传/编码，不再增加发送队列 |
| CapabilitySet | 每个语义动作的 unsupported/unknown/partial/available，场景/格式/大小、是否可查询核实、spec/部署声明/只读探测/授权实机验收的独立来源和时间、驱动版本 | 现有能力表可兼容输出；权限开关与能力分开，未声明/未确认保守关闭，不用破坏性探测 |
| OperationResult | 保留原状态、是否已越过派发边界、阶段、原生对象 ID、验证依据/时间、交付确认程度和错误类别；空 SDK 回包不推断成功 | 原 QQResult/QQLedger，不改旧状态含义和终态 |
| AdapterError | unsupported、permission_denied、identity_unverified/target_mismatch、stale_route、invalid_payload/media、rate_limited、auth_unavailable、transport_unavailable、remote_rejected、timeout、cancelled、unknown_after_dispatch；附 retry_after/可核验信息及是否可能已产生副作用 | 驱动转换为脱敏固定码，日志不含凭据、flag、原始私人正文或敏感路径 |

`sent` 只表明取得消息/对象 ID；`accepted` 只是接口/SDK 接受；`verified` 仅表示特定操作查询核实，不泛指送达/已读。原 `failed/unknown/cancelled/unsupported` 及账本 `denied/expired` 保持。接口状态 ok 但 valid=false 仍非成功；发送后超时、取消或断线保留 unknown，不因驱动切换自动重试。即使新实现宣称幂等，也必须针对真实键范围验收，不能承诺跨平台恰好一次。

能力缺失、权限拒绝和路由不明不得触发模型自行挑另一个账号、群、渠道或专有 action。所有发送继续走原预算、DND、频率、来源撤销、急停和最终 before-dispatch 围栏；模型只提出候选，不签发映射和权限。

## 5. 逐功能替换与降级

| 功能 | 当前实际代码路径/支持边界 | 替换后的最低合同与安全降级 |
| --- | --- | --- |
| 私聊/主动私聊/群聊/@ | OneBot 结构化 send_private_msg/send_group_msg；临时私聊仅部分可用；at 参数需目标 UIN | 区分主动/被动回复与消息窗口/账号限额；目标类型必须匹配。私聊失败不得改为群发；没有授权可发送路由则只记未执行，不换号骚扰 |
| 图片/表情包 | 授权资源安全读取，经 AstrBot Image/current event.send；与主动发送共用 QQ 账本，SDK 返回仅 accepted | 驱动声明上传/格式/大小/URL或字节能力；源权限、摘要与目标复核。不能发送时可仅保留已授权文字，不能复制本机/容器路径或绕开资源授权 |
| STT/视觉 | 模型 Backend 已可替换；QQ 媒体入口及 CDN 读取仍依赖 aiocqhttp | 保留 Provider/Local/Cloud 权限；统一安全媒体句柄和每驱动可信来源。无法安全取得媒体则明确不可处理，不伪造看图/转写结果，不放宽 SSRF/文件边界 |
| TTS/语音发送 | 固定授权音色与 WAV 验证独立，最终 Record 转换依赖 aiocqhttp 内部 API | 编码/上传封装移入驱动；不默认任何实现可转 Silk/Opus。能力不足且确认未派发时，文字替代也需原权限/隐私/偏好；unknown 后不自动补发文字或语音 |
| 拍一拍 | OneBot notice；send_poke/friend_poke/group_poke 为显式扩展；有防回声/限频 | 没有发送能力不改调用名称反复试探；可在独立文字权限下选择一次文字或沉默，不制造已拍回经历 |
| 收到好友申请/处理 | 标准 request/flag 与 set_friend_add_request；暂缓为本地待办 | 驱动提供真实请求对象与同账号有效句柄；不支持则保留未处理状态，不伪报远端同意/拒绝 |
| 主动加好友 | 当前 add_friend 明确 unavailable | 保留需求；未核实接口继续禁用，不拿“处理申请”冒充“发出申请” |
| 删除好友 | delete_friend 扩展，准确 ID/保护名单/预启权限/事件依据，查询好友列表核实 | 保持预授权后无需逐次批准、无强制冷静期；无法执行或核实则 unsupported/unknown，不能用拉黑等不同动作代替 |
| 退群 | set_group_leave(is_dismiss=False)，群列表核实；verified 后取消群任务 | 保持预授权规则、保护群和准确场景；没有退群能力不模拟成功，不改为解散；未知保留待核，不重发 |
| QQ 空间浏览/点赞/评论/回复/文字发布 | NapCat 版本相关扩展，显式声明；无真实账号验收 | 各动作独立声明与权限，读取实际资料才形成经历，有原生作品/评论 ID 才记相应回执。无能力关闭公开动作，不用 Cookie/浏览器/私有协议绕过 |
| 个性签名 | set_self_longnick 扩展，当前仅接口接受级证据 | 未支持时保留内部状态和需求，不以其他资料修改冒充签名成功 |

不支持外部动作时，内部记忆、人格、关系、目标与已授权内部活动仍可工作；不虚构外部经历，不重放情绪/好感或补发过期任务。能力降级不等于删除产品需求。

## 6. 替代路线可行性与证据

| 路线 | 本次证据与可行性 | 不能作出的承诺 |
| --- | --- | --- |
| 保留 AstrBot，换兼容 OneBot 11 服务 | 现有集中 bot.call_action 路径可复用；基础消息标准化，扩展需重新声明/验收 | 同协议不保证相同扩展、临时私聊、编码、请求凭据或账号授权；不能直接全量搬旧队列 |
| AstrBot 官方 QQ API 接入 | 安装的 4.29.4 已有 qqofficial/qqofficial_webhook，注册名 qq_official/qq_official_webhook；读取 group_openid、C2C/频道场景。官方 SDK 有机器人创建、AppID/Secret、回调等说明 | 念晴当前仍过滤 aiocqhttp，尚未适配官方入口；官方机器人不是个人 QQ 登录的全功能替身，好友删除/个人号加好友/QQ空间等不能推定支持 |
| 自有合规驱动 | 在取得官方文档/API/SDK与业务权限后，为稳定端口实现桥接；优先复用宿主已有官方驱动 | 不在 T1 重建登录、抓包或绕过平台限制；自有代码也不自动获得腾讯接口/客户端商业权利 |
| 其他公开实现 | go-cqhttp README 明确表示已无力继续维护，不作长期首选；Lagrange.Core 本轮未核实完整许可，保留候选但不准入 | 未部署、未登录、未证明全部功能/许可；不按知名度或 star 推断可商业量产 |

官方路线需核实应用资质、现行权限/消息窗口/限流、上线审核及身份范围。Webhook、公网回调或 IP 白名单会影响“SSD 换电脑直接运行”的部署承诺；是否需要用户自有回调服务、可信转发或固定出口须后续单独设计和授权，不能默认为本地设备已有。官方 SDK README 中的旧灰度/链路时点描述不作为 2026 年控制台状态保证。

本次只读来源（快照固定，未执行上游程序）：

- AstrBot 固定 `v4.29.4` / `61335414433db721b3f7ecc93f90deafe0a59d78`：[平台源码](https://github.com/AstrBotDevs/AstrBot/tree/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/platform/sources)，与已安装版本核对。
- 腾讯官方 [bot-docs README](https://github.com/tencent-connect/bot-docs/blob/645787a45937e5d9c4f0f61afefdffde0f38696e/README.md)，官方入口为 <https://bot.q.qq.com/wiki/>；[BotGo README](https://github.com/tencent-connect/botgo/blob/fe31c0dfe469001e0f783d2f07e7de7bd08b403f/README.md)。这些材料不授予本项目账号权限。
- OneBot 11 [规范快照](https://github.com/botuniverse/onebot-11/tree/d4456ee706f9ada9c2dfde56a2bcfc69752600e4)；协议年代不代表某个实现正在维护。旧 P5 扩展源码证据继续见[接口复核](../research/p5-qq.md)，本次不重复核验每个扩展的新发行版。
- [go-cqhttp 维护声明](https://github.com/Mrs4s/go-cqhttp/blob/a5923f179b360331786a6509eb33481e775a7bd1/README.md#L46)；Lagrange.Core 本次读取 HEAD 为 `fe789c4a23796fbc82fa09e70a9c44c8a5cf2948`，所查根许可证路径未确认正文，须在实际发行物继续核验。

## 7. 商业 SSD 母版与许可证准入

代码可下载、协议可连接和商业再分发获许可是三个独立问题。进程分离、Docker 打包、用户后装或不复制代码，均不自动解除适用的使用限制。

| 组件/材料 | 本轮核实 | 分发规划 |
| --- | --- | --- |
| 念晴、AstrBot 4.29.4 | 项目与安装包 metadata 为 AGPL-3.0-or-later，完整 LICENSE 存在 | AGPL 不禁止收费；按第4/5/6节履行许可、修改及对应源码等义务，适用时含安装信息；修改版网络交互按第13节核验源码提供要求。不能无条件承诺闭源母版 |
| aiocqhttp 1.4.4 | 安装包完整 MIT LICENSE | 保留版权/许可；客户端库许可不覆盖服务端或 QQ 客户端 |
| Pydantic 2.14.2 / pydantic-core 2.50.2、jieba 0.42.1、已复制 companion 子集 | MIT；vendor 有固定出处及旁置完整许可 | 保留对应许可和署名，实际出厂锁版本及传递依赖仍要做完整清单 |
| NapCatQQ | HEAD `72912f293924f43463b5976b01fc094a8ae11481` 的 [LICENSE](https://github.com/NapNeko/NapCatQQ/blob/72912f293924f43463b5976b01fc094a8ae11481/LICENSE) 为 Limited Redistribution License；含明确许可、来源/许可保留、修改公开发布限制及禁止商业用途条款 | **未取得额外授权，不纳入商业 SSD 母版或承诺商业使用资格。** 不能按 MIT/通用开源许可证处理；即使用户后装也不能据此保证商业部署获许可 |
| OneBot 11 规范正文 | 本次所查 README 无许可声明，LICENSE/LICENSE.md/LICENSE.txt 路径未确认正文 | 不擅自复制/打包规范正文；协议兼容不等于实现源码或腾讯授权 |
| QQ/NT 专有客户端、登录/原生组件 | 未取得本项目商业再分发授权证明 | 不默认随母版分发；开源驱动许可证不替代专有软件/平台条款 |
| Docker 基础镜像、codec/FFmpeg、模型/音色/表情/字体及社区插件 | 本轮未做全发行物授权审计 | P8 按具体构建、权重/资源许可与依赖做 BOM/NOTICE/源码和授权检查，不用一张顶层 LICENSE 覆盖全部 |

出厂准入清单需记录实际发行物的来源、版本、SHA、许可证正文、版权、修改、构建/源码获取方式、再分发和商业用途条件、平台与资源授权状态；缺证据则不打包。AGPL 的具体组合范围按最终集成形式核验，不把所有第三方程序自动改成项目许可证。

标准母版仍不得含开发者/他人的 API Key、QQ 登录/会话、聊天、人格记忆、私人配置或设备秘密；各用户首次运行后独立生成数据。凭据跨电脑安全方案、备份可信根及首次设置继续留 P7/P8，本轮不制作启动器或量产包。

## 8. T1 分片、验收与停止点

以下全部为未实现任务，须新指令逐片实施；稳定接口优先于继续新增专有 QQ 功能。

| 切片 | 最小工作 | 验收门槛 |
| --- | --- | --- |
| T1-A 契约及现有驱动兼容 | 定义事件/路由/发送/能力/错误 Protocol；包装现有 QQInbound/QQResult/QQAdapter；保留原宿主、账本和所有默认开关 | 原事件与结果含义不变，P5/语音/表情契约回归；测试中第二个最小驱动证明业务不依赖 action 名；不声称已有第二个真实 QQ 实现 |
| T1-B 收敛专有入口 | 把 main 的 aiocqhttp 解析、Record 转换与媒体来源限制移至现有驱动；voice/emote/公开 route 通过统一解析器校验 | 主动/被动、私聊/群/@/媒体均走同一权限账本；无新发送循环；未知投递不改渠道重发，内部SDK依赖限制在桥接层 |
| T1-C 身份映射与迁移预检 | 先实现只读盘点、命名空间和受信核验，再设计有备份/删除登记的兼容绑定 | 改实例名、同账号换驱动可验证延续；错号/假昵称/不同app openid/跨机器人/不同群均拒绝合并；稳定ID、历史ACL、隐私删除与重启测试，不直接改真实库 |
| T1-D 能力降级及切换协议 | 部署声明/探测/授权实测分离；单出站租约、旧请求失效、预算/保护名单和unknown处理 | 不支持动作拒绝；断线/超时/切换不重复副作用；原去重和DND不重置，切换失败不损坏数据库或放宽恢复边界 |
| T1-E 候选与发行准入 | 按官方授权或许可明确的候选做隔离契约试验，输出功能/身份/授权/许可证矩阵 | 真QQ实测须另行授权，逐项报告partial/unavailable；合成通过不冒充实机；量产依赖未过许可准入则不捆绑 |

本轮只运行与现状相关的既有契约及框架测试、文档链接/结构和差异检查，不把历史1180项称为T0全量新执行或新接口已实现。Memory V2 后续、D1—D5、P6—P8及未完成恢复安全任务全部保留；仓库尚未检索到 D1—D5 独立编号定义，暂保留名称与待对照位置，不猜测内容、改号或取消。完成 T0 文档提交、推送并核对远端后立即停止。

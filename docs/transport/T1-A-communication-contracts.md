# T1-A：统一通信契约与现有 QQ 驱动兼容封装

2026-11-12（Asia/Shanghai），基线 `6690be1`；交付 v0.6.0a16，Schema 仍为 8。依据[T0审查](T0-replaceable-qq-access.md)第4、8节，仅完成契约和兼容封装；未部署第二种真实 QQ 实现、执行身份迁移或实施 T1-B—E。

2026-11-13后续：[T1-B2-B](T1-B2-B-record-boundary.md)已封装语音Record及转换后最终核验，原图片路径保持；不代表完成T1-C身份迁移或T1-D切换。以下保留原交付事实。

2026-11-13后续：[T1-B2-A图片统一端口](T1-B2-A-image-port.md)已收敛图片/表情发送，Record仍留T1-B2-B。以下保留原阶段事实，不能据此视为已完成身份迁移或切换。

后续记录：[T1-B1](T1-B1-trusted-ingress.md)收敛受信消息入口与账号发现；T1-B2媒体封装、T1-C/D/E仍未完成。以下保留T1-A交付时的事实，不覆盖阶段历史。

## 1. 统一接口

新增 `nianqing/communication.py`，仅依赖已有 Pydantic 和 Python Protocol，不导入 AstrBot/OneBot 客户端，不创建连接、任务、队列或数据库。

| 类型 | 本轮实际合同 |
| --- | --- |
| AccountIdentity / PersonIdentity | namespace、机器人账号、联系人、tenant；个人 qq.uin 严格正整数串，qq.bot.openid 必须有 application_id；相同字符不代表相同跨域人物 |
| ConversationIdentity / PrivacyScope | 私聊/群/临时/频道/公开场景、账号/租户、逻辑会话ID与原 actor_key/scope_key 分开；私群及不同账号/应用/租户不自动合并 |
| TransportSource / TransportRoute | driver、实例、账号、epoch和精确目的地；默认legacy epoch只是数据标签，未实现切换租约或认证映射 |
| IncomingEvent / MessagePart | 来源、sender、conversation、privacy、event/native ID、text/mention/image/audio、接收UTC和可未知的发生时间、受限请求句柄；时间不猜测，敏感引用不出现在常规模型repr |
| OutgoingOperation / OperationOptions | 封闭语义动作、操作ID、路由、来源隐私、结构化内容与已有管理参数；非任意原生API名称 |
| Capability | available/partial/unknown/unsupported；specification/deployment/driver/probe/acceptance_test来源，unverified/declared/probed/tested状态和可未知UTC核验时间，以及消息类型声明 |
| OperationResult / AdapterError | 未执行、拒绝、不支持、失败、接受、对象回执、核实、未知、取消；派发阶段、证据等级、固定错误类别和可选retry_after；不代表自动重试 |
| MessagePort | 受信宿主注入的结构化send和能力接口；每次原生写操作前必须执行调用方live guard，无重试/切驱动副作用 |

模型对象严格拒绝额外字段、类型强转和矛盾结果；成功三态要求 attempted，sent 要求对象ID，accepted 只对应API确认，verified只对应具体状态检查；unknown不能同时声称未派发，派发后取消不得误报确定取消。没有任何送达/已读/已听承诺。

**有效数据不是授权证明**。这些类型不提供“verified=true即可发消息”的开关，也未注册为LLM工具。LLM只提供原策略允许的内容/候选，不能注入驱动、绑定、命名空间、账号映射、请求凭据或权限。直接端口调用属于受信服务器代码；用户/模型输入必须经原业务队列和策略，不能拿任意构造的OutgoingOperation直接发送。

## 2. 实际接线与兼容范围

新增 `nianqing/qq_port.py`：

1. QQSocialService.register将真实QQAdapter包装成OneBotPort，保留原对象、客户端、扩展配置与查询方法，不复制其可变状态。
2. QQSocialService.execute仍先执行原ledger.claim、运行/epoch/来源/权限检查，再由dispatch_qq把已认领行转换为OutgoingOperation。OneBotPort委托原QQAdapter.execute，原参数/SDK转换/每次_WRITES前guard保持。
3. VoiceSendService只替换最后调用入口，仍先验证TTS交接、音色、文件、TTL、权限、预算、偏好和同一QQ队列，再通过相同端口委托原Record路径。没有重写编码、TTS或语音策略。
4. QQInbound.communication_event提供受信转换入口，原actor/scope/event ID不变，保留文本/@自己与请求句柄。main的原生事件解析与实际入站处理仍保持QQInbound，未提前替换为新驱动接收器。
5. QQPortView允许受信测试MessagePort进入同一QQ业务接口。T1-A旧业务只允许个人UIN命名空间；官方openid即使形似数字，也不能注册成旧QQ账号。原有无新接口的受信注入对象保留legacy兼容调用，避免强改旧测试/宿主契约；不是给模型开放动态后端。

| 原功能 | 本轮实际路径 |
| --- | --- |
| 原队列的私聊/群聊/@、主动消息执行 | 经统一端口到原QQAdapter；原私群权限、频率、DND、预算、去重和unknown终态保留 |
| 语音发送 | 经统一端口，原授权WAV/Record/OneBot转换保持 |
| 拍一拍、收到好友申请处理、删好友、退群、签名和空间动作 | 同一执行入口兼容转发；支持与权限仍取原部署，未新增实际平台能力；主动发好友申请仍unsupported |
| 图片/表情 | 旧main注入sender/event.send及原账本照常；合同可表达image，但当前OneBotPort明确不发送image，不把旧event图片链路冒充已经迁入新端口 |
| 视觉/STT/TTS模型、记忆/人格/情绪/关系/目标 | 继续原服务、Provider和数据，不做第二套状态或LLM客户端 |

临时私聊可来自已授权群场景，因此来源privacy与发送目的场景分开，仍必须同账号/租户；原guard核准实际群/用户/消息内容。兼容转换校验原actor、scope前两项和操作目标，不解析或重写旧UMO第三项；官方身份与跨实例映射留T1-C。

## 3. 能力与结果的保守语义

OneBotPort的新capability_set将原标准假设标为partial/specification/unverified，已启扩展标partial/deployment/declared，未启用或缺失动作标unsupported。它不宣称已经探测账号权限或真实验收。原QQ能力管理输出保留，避免改变现有调用方。

dispatch_qq对unsupported/unknown及未声明的消息类型不调用驱动；partial仍必须通过全部原业务许可，不能因有声明而自动开启权限。接口不启用主动探测或驱动切换。模型不能修改声明。

进入send前的结构错误可记失败；一旦进入send，参数类异常、任意异常或损坏回执也可能发生在真实副作用之后，统一保守unknown，旧账本终态阻止重发。CancelledError继续交由原服务记录结果，不因异常类型推测“肯定未发”。新增只读空间调用也检查guard；原删除/退群派发后的只读核实不因急停而被阻断，保留真实操作结果。

统一结果映射回原QQResult的sent/verified/accepted/unsupported/failed/unknown/cancelled；端口not_executed/denied保守映射cancelled，旧策略在认领前写denied的逻辑保持。旧账本字段、过滤和终态不变，不把新状态硬写到旧表；丰富的阶段/错误/证据在统一接口返回，未新增持久化回执表。不能从旧error固定码反推出未提供的更细平台原因。

## 4. 验证与未实施范围

测试最小CapturePort只实现统一合同及必要查询，没有bot.call_action或OneBot action。它经原Runtime/SQLite业务队列验证私群发送、unsupported、媒体类型、unknown跨重启不重放、DND/急停/来源删除拒绝。原OneBot捕获器验证参数不变与成员查询异步间隙后仍执行最终guard；另有真实AstrBot插件加载→原生事件→原队列→新端口→原客户端捕获器集成。

Schema8、memory_id、actor/scope、历史版本、删除登记、QQ账本及原任务不迁移。没有新容器、真实QQ操作或付费API，未改Memory V2代码、恢复激活或原调度。完整测试结果见[进度](../../PROGRESS.md)，不能以接口替身宣称官方QQ/NapCat实机或商业发行准入已验收。

仍直接依赖具体实现、必须留T1-B的部分：main的aiocqhttp筛选、平台账号发现、raw_message解析、媒体入口和event.send；QQAdapter内部OneBot action/Record私有SDK转换；voice/emote的旧actor形状校验；qq.py公开自身route拼接；QQ CDN和媒体引用解析。tools的Agent内部接口与模型Provider属于AstrBot宿主依赖，不随本轮重写。

下一入口T1-B仅收敛这些桥接入口并统一现有图片/表情事件sender，继续同一账本/guard和现有账号；不顺便执行T1-C身份迁移、T1-D切换或T1-E真实接入/许可证准入。Memory V2.1、D1—D5、P6—P8保留。完成提交推送核验后立即停止。

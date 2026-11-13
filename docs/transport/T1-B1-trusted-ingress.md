# T1-B1：受信消息入口、身份与路由解析集中化

基线 `3eb0191`，交付 v0.6.0a17 / Schema 8。依据[T0审查](T0-replaceable-qq-access.md)及[T1-A合同](T1-A-communication-contracts.md)，本轮只集中当前 AstrBot 4.29.4 的入站解析与账号发现，不安装、更换或连接新 QQ 接入端。实际测试数量见[进度](../../PROGRESS.md)。

2026-11-13后续：[T1-B2-B](T1-B2-B-record-boundary.md)已封装语音Record及转换后最终核验，原图片路径保持；不代表完成T1-C身份迁移或T1-D切换。以下保留原交付事实。

2026-11-13后续：[T1-B2-A图片统一端口](T1-B2-A-image-port.md)已收敛图片/表情发送，Record仍留T1-B2-B。以下保留原阶段事实，不能据此视为已完成身份迁移或切换。

## 实际接线

```mermaid
flowchart LR
    H[AstrBot 已配置连接与事件] --> B[host_bridge.TrustedMessageBridge]
    B --> C[T1-A IncomingEvent / 身份与隐私合同]
    B --> L[兼容 QQInbound / 冻结 ReplyContext]
    L --> Q[原 QQSocialService / 权限与账本]
    L --> S[原 ChatService / 记忆与社会状态]
    L --> T[原受控宿主工具绑定]
    Q --> P[原 MessagePort / QQAdapter]
```

`main.py` 的 `_qq_inbound`、事件账号注册和启动账号发现保留为薄委托。所有当前 OneBot 原始字段、平台类型筛选、账号查询和旧键构造收敛到 `nianqing/host_bridge.py`。桥接器同步转换一次调用的事件，不增加监听服务、缓存、队列或数据库。原业务继续接收 QQInbound；同次转换同时构建 T1-A IncomingEvent，以验证账号、人物、会话和隐私合同，而不是提前替换整套业务事件。

`ReplyContext` 冻结 actor、scope、event_id 和 Provider 会话来源。普通聊天、命令和原宿主工具绑定复用该入口；Provider 选择使用已验证来源，异步模型/语音生成后和最终文字交接前复核路由。模型不能指定原生事件、账号、绑定或权限。现有图片/语音提取与发送主体不重写。

## 支持与拒绝

| 事件 | 核验及兼容行为 |
| --- | --- |
| 私聊/群聊消息 | 同时核对账号、发送者、群、宿主消息类型、会话和消息 ID；存在原始字段时再核对 OneBot self_id/user_id/sender/message_type/message_id |
| @自己 | 从宿主 At 组件核对目标 UIN，保留原 at_self；不是新的唤醒或发送授权 |
| 通知 | 当前只支持 notify/poke 且目标为自己，有稳定 time/seq；忽略自身回声、其他目标和其他通知，不猜成普通聊天 |
| 好友申请 | 仅 friend request；核对实际用户、私聊场景和原始 flag，comment 仍只是输入内容，处理仍走原权限 |
| 无原始 payload 的宿主消息 | 允许真实 AstrMessageEvent 已规范化的标准私聊/群聊对象，仍严格核对 UIN/会话；原始 payload 非空但格式未知或矛盾不能退回此路径 |
| 未知、损坏或矛盾事件 | 返回拒绝，被念晴接管的入口停止传播，不调用念晴模型/媒体流程，不回退 AstrBot Agent，也不向未核实目的地回复 |
| 非个人 QQ 宿主命令 | 保留原显式命令兼容分支和原平台 actor，不注册 QQAdapter、不变换为个人 UIN；不是新官方机器人驱动 |

个人 UIN 必须是精确正十进制 ID，拒绝 bool、float、None、昵称、openid 和猜测映射；宿主协议的原始整数可无损转为十进制字符串。消息 ID 是不透明标识，保留负数 ID 或 SDK UUID，不套用 UIN 规则。账号与联系人不能相同。官方 openid 即使是数字也不能从非个人 QQ 平台进入个人 QQ 分支。

群会话保持原 AstrBot UMO 字符串。默认 group 会话与 `_session_isolated=True` 的 `sender_group` 会话分别核对，原 SDK `message_obj.session_id` 仍是群 ID。临时私聊的原始群 ID 仅是来源上下文，SDK 判为私聊时不提升为群场景或继承群权限。

## 数据兼容与信任边界

- 人物键仍是 JSON `["aiocqhttp", self_id, user_id]`，场景键仍是 JSON `[platform_instance, self_id, original_UMO]`，消息键仍是 JSON `[scope, native_message_id]`。不迁移、重写或合并已保存身份。
- 好友申请仍使用 `qq-request / instance / self / flag`；拍一拍仍用原 time/seq/user_id/target_id/group_id 的原始 JSON 指纹，保留 int/str 差异及原随机宿主 ID 不参与去重的规则。
- 同人跨群 actor 相同、scope 独立，不因统一入口而授权跨场景检索。来源撤销、隐私删除、人格/情绪/关系/目标证据和既有去重保持原服务逻辑，不重放历史贡献。
- 原有 SQLite Schema 8、迁移、记忆版本、操作账本、预算、频率、免打扰、急停、未知发送终态及原调度不变。正式备份恢复激活继续关闭。
- 此层信任已配置 AstrBot 连接和宿主事件，做字段一致性检查；不是跨接入账号认证或密码学身份验证，也不能防止同进程恶意插件伪造宿主对象。现有客户端的只读 get_login_info 发现仍复用原连接，不新建 QQ 登录。
- IncomingEvent.received_at 是桥接处理时的 UTC，真实发生时间没有经独立核实，仍为未知。不能将收到消息或规范化通过视为来源陈述客观真实。
- 拒绝日志仅固定提示，不记录原始正文、媒体地址、请求 flag 或凭据；不为未知事件另外保存完整 payload。

## 验证与未覆盖范围

真实 AstrBot 加载/OneBot 转换配合模型和平台捕获替身，验证私聊、群聊、@、通知、申请、旧键、默认/独立会话、临时私聊、歧义拒绝、模型处理后路由改变、去重重启、来源撤销和权限。原命令、图片、STT、TTS、社会状态与 Memory V2 全部回归。一个原 P4 测试的虚构非数字群号改为合成数字群号，保持原隐私测试目的，不放宽正式入口。

未操作真实账号或付费模型，未验证真实 QQ/NapCat 投递、账号身份探测准确性、第二驱动、官方 openid 映射、其他 AstrBot 版本或 Windows/SSD 实机。旧发送/权限机制的自动化通过不等于真实平台验收。

## 停止点与 T1-B2 入口

本轮保留以下耦合：main 的 AstrBot Image/Record/Reply 组件及 event.send；QQAdapter 的 OneBot action、原生 Record 内部转换；images/audio 的 QQ 媒体引用与 CDN 策略；voice_send/emote_send/qq_port 的旧 actor 形状校验；qq.py 的账号公开 route。AstrBot Provider、Agent 执行器和原生调度属于宿主依赖，不与 QQ 协议依赖混同。

下一小阶段 T1-B2 可从 `main.py:send_emote`、`nianqing/qq_adapter.py` 的 Record 转换及现有媒体引用边界继续做驱动兼容封装，保留同一账本、最终 guard 和未知结果不重发。本轮没有提前重构这些发送路径。T1-C 身份迁移、T1-D 热切换和 T1-E 实机/许可证准入须单独指令；Memory V2.1、D1—D5、P6—P8 与安全恢复待办全部保留。提交推送核验后立即停止。

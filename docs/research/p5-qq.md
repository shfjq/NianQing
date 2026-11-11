# P5 QQ 接口与社区实现复核

核实日期：2026-11-05。此文件记录真实源码及接口边界；源码存在、捕获器测试和真实账号验收是三个不同结论。最终代码范围、测试数量和推送状态见[阶段进度](../../PROGRESS.md)。本次调查没有登录 QQ、连接用户 NapCat、发送消息或执行任何账号操作。

## 官方基线与维护证据

| 来源 | 本次核实的固定证据 | 判断 |
| --- | --- | --- |
| AstrBot 固定版本 | `v4.29.4` → `61335414433db721b3f7ecc93f90deafe0a59d78`，2026-10-31 | 继续项目原有锁定版本与真实框架测试，不为 P5 重建宿主。AGPL-3.0-or-later，与念晴一致。 |
| AstrBot 官方默认分支 | `git ls-remote` 得到 `86c24e846c0de78830f6a0bc402049edb0f0c671` | 对比此 SHA 和固定 tag：`aiocqhttp_message_event.py`、`aiocqhttp_platform_adapter.py`、`core/star/context.py` 三个 QQ 关键接口文件完全相同。没有因保留旧依赖而忽略最新接口。 |
| NapCat 官方默认分支 | `98d781d19815d1625b24d717ce280ecf0a4f6d0c`，2026-10-30；本次重新 `ls-remote` 确认 | 核对注册表、每个 action 的 schema、执行实现和返回值，不只读取 README 能力描述。 |
| NapCat 最高已列出的 4.x 标签 | `v4.18.42` → peeled commit `9335843246e3b7a17944861f3ac8731a259732c2` | 另读该 tag 的 action 注册表、Qzone feeds/publish 和好友申请源码，所采用接口仍存在。标签不等于用户部署版本，不推断所有旧版本支持。根 `package.json` 的 `0.0.1` 是工程占位，不当成发行版本。 |
| OneBot 11 协议 | [botuniverse/onebot-11](https://github.com/botuniverse/onebot-11/tree/d4456ee706f9ada9c2dfde56a2bcfc69752600e4)，`api/public.md`、`event/request.md`、`event/notice.md` | 用作标准能力边界；NapCat 扩展必须另标，不称为所有 OneBot 实现保证的能力。 |

NapCat 的实际 LICENSE 是 **Limited Redistribution License for NapCat**，有非商业及修改、再分发限制，不能笼统称为 MIT 或可任意复制的开源库。本项目通过 AstrBot 的 OneBot 客户端连接用户合法部署的服务，不复制、修改或捆绑 NapCat 实现；当前不制作便携包。

2026-11-11 T0补核：上段描述技术连接方式，不构成商业用途许可。当前许可证仍限制商业使用，独立进程、Docker或用户后装也不能推定解除限制；商业SSD母版须取得额外授权或选择许可和平台授权均适合的替代路线。固定新快照、宿主/协议区别及替换规划见[T0报告](../transport/T0-replaceable-qq-access.md)，原P5历史证据保持。

## AstrBot 原生消息与事件入口

- `AiocqhttpAdapter` 已注册 `on_message("private")`、`on_message("group")`、`on_notice()`、`on_request()`，转换后通过官方消息队列和插件过滤器分发。插件不另建 QQ 协议客户端或网络连接。
- `AiocqhttpMessageEvent.bot` 是宿主已有 `aiocqhttp.CQHttp`；扩展操作通过其 `call_action`，保留同一个平台/机器人实例。用准确的平台实例 ID 选择账号，不用“第一个 QQ 平台”猜测。
- `Context.send_message(UMO, MessageChain)` 是原生主动消息入口；返回的布尔值只表示找到匹配平台。`send_by_session` 和 `AiocqhttpMessageEvent.send_message` 不向调用者返回 OneBot `message_id`，不能把 `True` 解释为收件人已收到或已阅读。
- 需要准确执行凭证的统一适配层可在同一 AstrBot `bot` 上调用标准 `send_private_msg` / `send_group_msg`，使用官方消息组件转 OneBot segment；必须检查真实返回的 `message_id`。这不是独立协议客户端。
- 群 `At(qq=准确用户ID)` 是标准消息组件；不将模型返回的任意 CQ 字符串直接解释为 @、全体成员或其他操作。
- AstrBot 把 notice/request 转换成普通事件时会生成随机 `message_id`。好友申请应按原始 `flag` 去重；拍一拍应按原始身份、时间、目标等指纹并配合持久冷却，不能依赖此随机 ID 防重。
- 人物 actor 应继续使用平台类型、机器人账号和 QQ 用户 ID；群号只属于场景授权。相同 QQ 用户跨群是同一人物，不等于可以跨群共享私聊记忆。

源码：[平台适配器](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/platform/sources/aiocqhttp/aiocqhttp_platform_adapter.py)、[消息事件与发送](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/platform/sources/aiocqhttp/aiocqhttp_message_event.py)、[Context](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/star/context.py)。

## 能力与真实参数矩阵

下表的“支持”指上述官方实现存在对应接口；实际账号、部署版本、QQ 风控或 packetBackend 仍可能拒绝。统一适配层不得把异常、未知结果、外层成功或模拟回执冒充真实执行成功。

| QQ 功能 | 真实接口与语义 | 支持范围及验收要求 |
| --- | --- | --- |
| 私聊接收与回复 | 标准私聊事件；`send_private_msg(user_id,message)` | 接收/发送代码可复用官方适配器；发送须有有效消息 ID，不证明对方阅读。 |
| 群消息、回复与 @ | 标准群事件；`send_group_msg(group_id,message)`；`at` segment | 支持准确成员 @；禁止模型自行产生 `@all`。每群频率、人物身份、场景隐私仍由核心服务校验。 |
| 查询对象与成员 | `get_friend_list`、`get_group_list`、`get_group_member_info` 等 | 用作精确 ID 及当前关系/群归属核对，查询失败不能猜测目标后继续破坏性操作。 |
| 群成员临时私聊 | NapCat `send_private_msg(user_id,group_id,message)` | **部分支持**。非好友、给定群号时实现临时 C2C，平台策略可能拒绝。源码在 UID 解析失败时还可能退到群 peer，因此应保守关闭或严查目标；不能将普通群消息伪称私聊，也不能改用 `send_msg` 混合两种目的地。 |
| 被拍与反拍 | 标准 `notice_type=notify,sub_type=poke`；NapCat `send_poke(user_id,target_id?,group_id?)`，别名 `friend_poke`/`group_poke` | **版本及部署相关扩展**。依赖 packetBackend 发包能力；忽略自身回声和拍别人事件，保持指纹去重、冷却、无无限反拍。失败时不自动换多个 action 重发。 |
| 收到好友申请 | 标准 `request_type=friend`，真实 `user_id`、`flag`、comment | 识别并保存待办；暂缓仅为本地状态，不伪报远端已处理。flag 属操作凭据，不写基础审计正文或日志。 |
| 同意/拒绝申请 | `set_friend_add_request(flag,approve,remark?)` | 支持。NapCat 以 flag 匹配实际申请后处理，不存在会抛错；同意后可核查好友列表。成功处理拒绝并不证明对方收到通知。 |
| 主动发送好友申请 | 在上述 NapCat 注册表与 action 实现中均未找到可核实接口 | **不可用/未确认支持**。保留需求，记录未执行决定，不能把 `set_friend_add_request` 当发申请接口。不得编造 endpoint 或调用私有 QQ 协议绕过。 |
| 自主删除好友 | NapCat `delete_friend(friend_id或user_id,temp_block?,temp_both_del?)` | **NapCat 扩展**。默认不拉黑、不双向删除。`data.valid=false`（好友不存在/不是好友）是业务失败，不是成功；操作后查好友列表确认准确对象消失。预先启用权限、保护名单和真实事件依据，不逐次批准或强制冷静期。 |
| 自主退群 | 标准 `set_group_leave(group_id,is_dismiss=false)` | 只退群，不解散群。先查群归属、保护名单与权限，操作后核对群列表并取消该群后续任务；无法确认时记为结果不确定，不自动重放。 |
| 修改个性签名 | NapCat `set_self_longnick(longNick)` | **扩展**，不是 `set_qq_profile` 的其他资料字段。需独立权限、内容/长度/频率检查；返回只证明 API 接受，无法读回时不称为独立核实。 |
| 浏览 QQ 空间 | NapCat `get_qzone_feeds(page_num,count,cursor?)`、`get_qzone_msg_list`、`get_qzone_msg_detail(tid,target_uin,pos,num)` | **扩展、部分支持**。默认 SnowLuma 结构；旧 native 使用 `feed_ref`，不得混用。只有真实取得的动态及来源可输入理解流程，不能捏造浏览经历。 |
| QQ 空间点赞 | `like_qzone(tid,target_uin,abstime?)` 或完整 `feed_ref` | **扩展**。返回通常为 null，只能记 API 确认，不等于独立读回验证；每条动态幂等，不对同目标无限重试。 |
| QQ 空间评论 | `comment_qzone(tid,target_uin,content)` | **扩展**。检查真实 `comment_id`；保护公开场景，不能将私聊资料或其他群事实放进评论。 |
| QQ 空间回复评论 | 同 `comment_qzone`，`comment_id/comment_uin` 必须成对；指定接收者还需 `reply_uin/reply_name` | **扩展**。不将回复作者、动态作者与目标 QQ ID 混淆；未知原评论不能编造目标。 |
| 发布 QQ 空间动态 | `send_qzone_msg(content,ugc_right,target_uins?)` → `{tid,time}` | **扩展**。本阶段可优先纯文字；`ugc_right` 默认 1 是所有人可见，必须显式确定发布范围并独立授权。只有返回有效 `tid` 才有发布凭证，`time=0` 表示未知，不编造时间。 |
| QQ 空间图片/视频及网页兜底 | 上述 NapCat 图片路径涉及下载/上传与账号切换检查；社区另有 Cookie/H5 实现 | 当前不为扩展失败自动降级到网页 Cookie、浏览器自动化或私有协议。图片/视频属于后续媒体能力，本阶段保留需求，不冒称全部支持。 |

NapCat 固定源码：[action 注册表](https://github.com/NapNeko/NapCatQQ/blob/98d781d19815d1625b24d717ce280ecf0a4f6d0c/packages/napcat-onebot/action/router.ts)、[实例注册](https://github.com/NapNeko/NapCatQQ/blob/98d781d19815d1625b24d717ce280ecf0a4f6d0c/packages/napcat-onebot/action/index.ts)、[私聊与临时会话](https://github.com/NapNeko/NapCatQQ/blob/98d781d19815d1625b24d717ce280ecf0a4f6d0c/packages/napcat-onebot/action/msg/SendMsg.ts)、[删除好友](https://github.com/NapNeko/NapCatQQ/blob/98d781d19815d1625b24d717ce280ecf0a4f6d0c/packages/napcat-onebot/action/go-cqhttp/GoCQHTTPDeleteFriend.ts)、[处理申请](https://github.com/NapNeko/NapCatQQ/blob/98d781d19815d1625b24d717ce280ecf0a4f6d0c/packages/napcat-onebot/action/user/SetFriendAddRequest.ts)、[退群](https://github.com/NapNeko/NapCatQQ/blob/98d781d19815d1625b24d717ce280ecf0a4f6d0c/packages/napcat-onebot/action/group/SetGroupLeave.ts)、[拍一拍](https://github.com/NapNeko/NapCatQQ/blob/98d781d19815d1625b24d717ce280ecf0a4f6d0c/packages/napcat-onebot/action/packet/SendPoke.ts)、[签名](https://github.com/NapNeko/NapCatQQ/blob/98d781d19815d1625b24d717ce280ecf0a4f6d0c/packages/napcat-onebot/action/extends/SetLongNick.ts)、[Qzone 参数与返回校验](https://github.com/NapNeko/NapCatQQ/blob/98d781d19815d1625b24d717ce280ecf0a4f6d0c/packages/napcat-onebot/action/extends/qzone/common-snowluma.ts)、[发布](https://github.com/NapNeko/NapCatQQ/blob/98d781d19815d1625b24d717ce280ecf0a4f6d0c/packages/napcat-onebot/action/extends/SendQzoneMsg.ts)。

## 社区候选的真实功能、许可与维护

从官方插件索引继续核查，不将索引名称、README 宣传或版本范围当作兼容验收。以下 HEAD 均在本次通过公开 Git/源码读取复核；提交日期来自公开 patch 的 Date，并不保证持续维护或线上稳定。

| 候选 | 固定提交 / 日期 / 版本 | 许可与实际能力 | 本次取舍 |
| --- | --- | --- | --- |
| [poke_to_llm](https://github.com/muyouzhi6/astrbot_plugin_poke_to_llm) | `307b3709034991ce0e066842c8b2fde2622ce17a` / 2026-10-20 / 2.4.0 | MIT 正文存在。aiocqhttp 拍一拍进入宿主标准 LLM 链；处理 notice 无真实引用消息 ID 的问题，有冷却；管理员可绕过其冷却。 | 可参考 notice 与官方链路边界；不并行启用，以免一次拍触发两份回复。念晴的频率/急停不因对方管理员身份自动豁免。未声称此插件已在本项目真实加载验收。 |
| [llm_poke](https://github.com/0d00-Ciallo-0721/astrbot_plugin_llm_poke) | `6c0f2bb7b4bef7fab3fd1495c6cfc049870cec88` / 2026-05-18 / v1.5 | AGPL-3.0 正文存在；拍一拍通知触发 LLM，最近选定提交修复 notice 传播。 | 同属简单事件扩展，不能取代持久去重与 P2—P4 状态联动；不单独启用另一个回复器。 |
| [Wyc Tools（原 QzoneTools）](https://github.com/Wyccotccy/astrbot_plugin_qzone_tools) | `768792b9d43801466d7d00d798011fce2b85cef3` / 2026-10-05 / 5.9.0 | MIT 正文存在。实际已更名 Wyc Tools；metadata 声明 AstrBot ≥4.24.2、NapCat >4.17.55。110 个工具涵盖空间、消息、戳、调度、记忆、Python 沙箱和 Playwright 浏览器；依赖 Pillow/Playwright 等。 | 不能仅因旧仓库名含 qzone 就作为窄适配器安装。整套会扩大工具权限并重复调度/记忆；优先已核实的原生 action，不复制其浏览器/沙箱与 Cookie 路径。 |
| [QzoneUltra](https://github.com/diaomin66/astrbot_plugin_qzone_ultra) | `4221713b508bf2a88e43e75d1719458d2f69764f` / 2026-07-13 / 0.9.0 | MIT 正文存在，声明 AstrBot ≥4.16,<5。Cookie 管理、本地独立 daemon、发布/评论/回评、定时与自动评论；可联动另一日程插件和自拍生成。 | 不能将其“行程变成仿真生活自拍”当念晴真实经历。独立 daemon、Cookie/Web 链路与自动循环会扩大当前边界，不作为原生失败的自动兜底；可在未来确有必要时单独验收。 |
| [kumavulp 合集中的 kai_qzone / poke_sweetie](https://github.com/kumavulp/astrbot-plugins) | `f92eb4d43ce070203df51324eed68a46220f2cdd` / 2026-07-11 / metadata 分别 1.1.0、1.4.0 | 根目录及子插件没有找到 LICENSE 正文，仅 README MIT badge；空间 metadata 与总表 1.3.0 不一致。空间用 Cookie/H5 与自循环；拍插件会尝试多个发送 action。 | 许可未澄清前不复制/分发。不采用“失败后换多个拍接口”的写操作重试模式，避免结果不确定时重复操作。 |
| [Zhalslar/qzone](https://github.com/Zhalslar/astrbot_plugin_qzone) | 本次远端无法确认 | 官方索引仍有条目，其他插件提到其功能设计，但本次 `ls-remote` 未取得可核实 HEAD。 | 不根据转述填造版本、许可、维护或已验证兼容结论；保留为候选，当前不依赖。 |

本阶段直接复用 **AstrBot 平台/事件/消息/Provider**、**OneBot 标准能力**、**NapCat 已注册扩展接口**和项目原有唯一调度/数据库。没有发现“整套直接启用后仍满足单一状态、权限、持久去重、无离线虚构”的社区插件，因此不为复用而安装重叠的完整角色系统。上述对接只采用公开 API 语义，没有复制社区或 NapCat 实现代码，不新增社区运行依赖。

## 真实验收与失败语义

- 自动化允许使用真实 AstrBot 框架及本地 QQ API 捕获器，验证消息路由、参数、数据契约、权限、去重和故障。捕获器的 `message_id`、好友列表或空间数据属于测试夹具，不能据此报告真实账号操作成功。
- 外部副作用无法与本地 SQLite 组成原子事务。接口超时、进程在发送后中断、回执丢失等必须留下“结果不确定”状态；重启不能自动补执行，避免双发或重复删除。
- 删除好友及退群无需逐项人工审批或强制冷静期；只有用户预先明确启用的权限和范围才有效。准确 ID、保护名单、事件依据及执行前最新权限检查优先于模型候选。
- 删除成功应以好友列表不再包含准确用户为核查；退群应以群列表核查。若操作 API 已接受但后续查询失败，不能称“已验证完成”。消息 ID、评论 ID、动态 tid 是操作回执，不代表被阅读、被公开展示或完全绕过平台风控。
- QQ 空间为公开或广泛可见场景。原本私聊/群聊可见的资料不自动获得公开权限；源数据未授权时保持不操作，不把一个“允许空间操作”总开关当全体秘密公开许可。
- 真实 QQ/NapCat 联调仍需用户提供授权的测试部署并明确许可相关操作。凭据只放宿主受保护配置，不进入聊天、仓库、模型输入或基础审计。当前用户尚未授权任何真实账号副作用，本阶段只完成代码与自动化验证。

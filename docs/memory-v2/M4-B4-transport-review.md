# M4-B4 QQ 接入可替换性复核

2026-11-23 UTC；基线 `beb0f61`，v0.6.0a37 / Schema 9。**当前具备可复用的通信合同和兼容桥，尚无第二个真实 QQ 驱动、身份迁移或切换验收。** 这次只审查和设计未来替换容器方案，没有实现 QQ 协议、改 SDK 路径、启动服务、登录 QQ 或执行出站。

## 当前实际边界

[T0](../transport/T0-replaceable-qq-access.md) 是架构与许可证审查的历史记录；[T1-A](../transport/T1-A-communication-contracts.md)、[T1-B1](../transport/T1-B1-trusted-ingress.md)、[T1-B2-A](../transport/T1-B2-A-image-port.md)、[T1-B2-B](../transport/T1-B2-B-record-boundary.md) 已分别交付合同、受信入站、图片端口和 Record 转换隔离。T1-C/D/E 的身份迁移、实际切换、真实接入/发行准入仍待单独实施。本轮按 a37 源码复核，避免把 T0 文内早期“拟定”或阶段末尾旧待办当成当前代码状态。

| 模块 | a37 可复用能力 | 仍然依赖的具体实现 |
| --- | --- | --- |
| `communication.MessagePort` | binding、capability_set、结构化 send；每个原生写操作前调用 before_dispatch live guard | Protocol 存在不证明所有驱动遵守 guard 或具有真实部署能力 |
| `qq_port.OneBotPort / QQPortView` | 包装原 QQAdapter、结果及路由；受信测试端口能进入既有 QQ 业务 | OneBotPort 是 facade，不是第二客户端；legacy personal UIN 与 official openid 不可混同 |
| `host_bridge.TrustedMessageBridge` | 集中原始事件、账号发现、已核验路由及绑定；输出原 QQInbound 和中性 IncomingEvent | 仍导入 AstrBot AstrMessageEvent、At、MessageType；现有平台识别和发现基于 OneBot/AstrBot |
| `main.py` | _qq_inbound 等薄委托、既有服务生命周期和安全媒体入口 | 仍有 AstrBot Image/Plain/Record/Reply、语音组件预处理及宿主事件类型；不能说业务入口已经完全独立于宿主 |
| `qq_adapter` | 现有 action 白名单、最终 guard、标准结果与账本衔接 | bot.call_action、OneBot 原生参数、图片 AiocqhttpMessageEvent 转换与版本相关扩展 |
| `onebot_record.record_to_segment` | 有界本地 WAV、摘要/最终文件一致性验证；SDK 类型不进入中性音频合同 | 固定 AstrBot 4.29.4 `Record.fromFileSystem` 与私有 `_from_segment_to_dict`，期望特定 base64 Record 输出 |
| Memory/人格/关系/目标/QQLedger | 同一权威库、来源/历史 ACL、撤销、预算、去重及 unknown 终态 | 持久 actor/scope/账号及场景含旧命名，替换容器不能自动完成身份等价证明 |

因此可替换性较 T0 审查时更清晰，但不能概括为“换一个 Docker 镜像即可无损切换”。AstrBot 宿主、QQ 驱动、QQ 接入服务/账号和模型 Provider 是不同边界；更换其中之一不证明其他层或其许可证已合格。

## 未来替换容器的最小方案（未实现）

保持现有 AstrBot 生命周期、Provider、单个角色 SQLite 和唯一 QQLedger。未来新容器仅承担已获授权的接入服务/协议实现；为它提供受信驱动，把原生事件转换为既有 IncomingEvent/VerifiedRoute，把结构化操作交给 MessagePort，并映射能力和错误。优先复用官方 SDK 或已有获许可客户端，不在本项目内重建登录、音频编码或 QQ 协议。

```mermaid
flowchart LR
  H[AstrBot 宿主] --> B[受信桥接 / IncomingEvent]
  B --> C[现有业务 / 单一角色 SQLite]
  C --> G[权限 / 来源 / 预算 / QQLedger / live guard]
  G --> P[MessagePort]
  P --> O[当前 OneBotPort / QQAdapter]
  O --> Q[当前用户配置的接入服务]
  P -. 未来单独验收 .-> N[新受信驱动]
  N -.-> S[获授权且许可合格的新容器]
```

图中的虚线只表示未来方案，不代表已经并行可用。新容器没有另一套人格/关系/调度/发送重试队列；不把主角色库同时挂给多个 writer。容器只得到必要的媒体交接和连接配置，不共享整盘私人数据或 checkpoint authority 凭据。宿主与容器路径不等价：不得把 Windows 本地绝对路径直接传给另一进程/远端；未来应选择受限字节/对象交接并在驱动内验收格式、大小、摘要、TTL、取消和最终授权。当前 Record/SDK 路径本轮保持原样。

实施顺序：

1. **准入清单**：固定实际镜像/源码摘要、依赖及许可证、账号和接口权限。分别列文本、群/@、图片、语音、好友申请、退群/删除好友、空间等能力；未知填 unknown/unavailable，不能按 OneBot 名称假设扩展等价。
2. **隔离契约试验**：先用合成事件/最小测试端口，验证绑定、route、capability、OperationResult、每次原生写前的 guard、超时/取消。真实 QQ 连接需要之后明确授权，本轮不运行。
3. **身份只读预检**：复用 T1-C 规划，逐一核验 bot/principal/scene/namespace。保留旧 memory/event ID、ACL、删除登记和版本来源；昵称、数字形状、相同文字/时间都不是迁移证明。官方 app 范围 openid 不映射成旧个人 UIN。
4. **单入口及单出站交接**：停新任务、围栏旧连接 epoch，验证候选当前账号/目标，再授予新驱动出站；T1-D 未实现前不得热切。running/unknown 不转渠道重发；旧 flag、reply token、媒体引用不能跨连接复用；预算、保护名单、DND 和去重状态不清零。
5. **回退与保全**：回退路由/部署版本时保留最新权威业务库、删除登记和操作终态，不将旧 SSD 镜像当作安全回退。正式恢复 activate、全回滚域防护与外部 checkpoint 准入仍遵循冻结协议。

## 可移植性与发行判断

Windows CI 只运行 [独立 SQLite/Schema9 合成评估](M4-B4-windows-portable.md)，不安装 AstrBot integration extra，不下载/运行接入容器，不验证 QQ 账号或 SDK 语音链。Linux 的本次 portable 测试也不构成新的 QQ integration 回归结果。历史 T1 合同测试和真实 AstrBot 测试是历史/既有证据；第二个最小 MessagePort 仅证明接口可隔离，不是第二个真实协议实现。

OneBot 兼容服务是较小的工程替换面，但扩展、媒体上传/编码、临时会话和授权均须重新验收。官方 QQ API 是另一 namespace/能力模型，不能承诺完整代替个人号或 QQ 空间。T0 保存的特定 NapCat 许可证快照有商业限制；本次没有重核发行版，更不能因“放在容器里/由用户后装”推定有商业资格。未来实际 BOM、镜像、QQ 专有组件、codec/模型资源均需按对应发行物核实；本轮不指定新的接入实现或采购方案。

结论状态：T1-A/B 兼容边界可复用；T1-C/D/E、第二真实驱动、Windows 上的 QQ/Record 链、真实容器替换及商业发行均 **NOT_VERIFIED**。没有改变原有功能开关或把能力缺失当成功。

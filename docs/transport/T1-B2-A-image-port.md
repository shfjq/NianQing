# T1-B2-A：图片、表情包统一通信端口与现有驱动兼容

2026-11-13（Asia/Shanghai），基线 `c60f476`；交付 v0.6.0a18 / Schema 8。复用[T1-A合同](T1-A-communication-contracts.md)、[T1-B1受信入口](T1-B1-trusted-ingress.md)与原 QQAdapter 客户端。本轮只统一已有授权表情资源的图片发送，不增加任意路径/URL发送接口，不改 Record 转换、身份映射、数据库或调度。实际测试结果见[进度](../../PROGRESS.md)。

2026-11-13后续：[T1-B2-B](T1-B2-B-record-boundary.md)已封装语音Record及转换后最终核验，原图片路径保持；不代表完成T1-C身份迁移或T1-D切换。以下保留原交付事实。

## 1. 单一执行路径

```mermaid
flowchart LR
    M[main 受信当前事件] --> H[host_bridge 绑定已注册端口与精确路由]
    H --> E[原 EmoteSendService / 授权目录与资源选择]
    E --> L[原 Tool 预算 / QQ账本认领]
    L --> D[dispatch_qq / OutgoingOperation]
    D --> B[BoundImagePort 实时身份与路由核验]
    B --> P[OneBotPort / 原QQAdapter]
    P --> I[AstrBot 官方 Image 消息转换]
    I --> G[原 _call 最终资源与权限guard]
    G --> C[原 bot.call_action]
```

main 不再构造图片发送组件或调用 `event.send`。它只从原注册表取得精确 platform/account 端口、绑定原事件，再调用原表情服务。QQAdapter 复用 AstrBot Image.fromBase64 和当前版本的 SDK 消息转换；转换后仍经原 `_call` 写前 guard 调用同一个客户端。私群图片目标参数保留原宿主图片发送的整数报文形式，逻辑身份仍是原字符串 UIN；私聊不带群目标，也不回退群发。

无新 QQ 客户端、第二队列、任务恢复器或发送兜底通道。`emote_message`、原 operation_id/dedup_key、Tool 调用预算、频率、免打扰、急停、run/epoch、事件/来源撤销与审计继续使用原机制。原语音/文字/社交动作仍走原路径。

## 2. 图片契约与资源安全

- MessagePart 新增有界 `data: bytes`，默认空，最大 5MiB；隐藏 repr 且排除 model_dump/JSON序列化。带字节的图片要求 image/png、PNG签名、与 reference 中 sha256 完全一致；文字、语音等不能夹带图片字节。原无载荷图片引用仍可表达声明，但当前驱动返回 unsupported，不自行下载或读取引用。
- `operation_from_qq` 只接受既有 SafeImage 内存对象，不把用户路径或 URL 变成发送能力。原 EmoteCatalog 保留精确 actor/scope、许可证和来源、目录/无符号链接/原文件 SHA 校验及解码去元数据规范化。
- 原文件 SHA 与规范化 PNG SHA 分开使用：前者绑定授权资源，后者绑定本次传输字节。驱动再次校验合同与规范化 PNG，拒绝混合图片/语音/文字、多个图片或未经规范化内容。
- 最终 before_dispatch 重载 manifest、重读并验证原文件、比较规范化内容，再核对原策略/预算预留/事件/run/epoch/账本running状态。发送过程中更换或清空 manifest/root 配置会使旧授权失效，不能继续使用旧目录对象。
- BoundImagePort 对绑定账号、原人物/群、scope、事件、临时路由和目标精确比对，SDK转换后再检查宿主事件及端口绑定。结构校验不授予权限；模型不能选择端口、账号映射或路由。
- 图片内容仅在本次调用内存中存在。QQ账本仍只保存授权资源ID/原文件摘要及原权限元数据，回执只保留状态、对象标识和固定提示；不持久化图片字节、data URL、敏感路径或驱动任意返回正文。

该扩展为进程内类型化调用；model_dump 刻意不包含媒体字节，不能将普通日志/持久化快照当作可重放的发送任务。未来远程驱动须单独设计受控媒体交接，不能恢复为任意 URL 或文件读取。

## 3. 回执和安全拒绝

| 情况 | 行为 |
| --- | --- |
| 当前 OneBot 图片调用返回合法消息ID | 记录 accepted 与对象ID，保留原图片提交含义；不宣称对方收到、看过或已核实成功 |
| 新端口给出 accepted/sent/verified/failed 等合法回执 | 按合同与证据映射原状态，不一律覆盖成 accepted；测试驱动的 verified 不能算真实 QQ 验收 |
| 缺图片能力、unknown能力或只有无载荷引用 | unsupported，不调用原生发送、不切换 event.send 或其他驱动 |
| 资源/账号/目标/权限/急停/来源核验失败 | 不执行新的图片写操作；已运行状态遇来源清理时原账本可保守标 unknown |
| 超时、取消、缺失/损坏回执、进入原生写后异常 | unknown 或原安全终态，不自动重试、不换通道、不在重启后重放 |

旧 QQAdapter 中异常类别不能证明图片未发送：原生写已进入后出现 ValueError/API不可用类异常，在新增图片分支保守转 unknown；图片格式等写前校验失败仍可确定 failed。没有修改 Record 或其他旧动作的异常分类。

## 4. 验证边界与后续

合成 SQLite/资源和最小无 SDK 图片驱动通过同一个业务入口，验证私群目标、权限、撤销、能力拒绝、预算/频率/并发去重、状态透传、重启不重放和隐私不落库。真实 AstrBot 4.29.4 的加载、原生事件、官方图片转换和客户端捕获测试覆盖转换后撤销 manifest/配置/文件/权限/急停、账号/群路由改变、未知结果以及不回退 event.send；运行全部原有功能回归。准确数量见进度，不沿用历史通过数量冒充本轮执行。

没有真实 QQ/NapCat、付费模型或第二真实接入端验收；未验证 Windows/SSD 媒体安全能力或商业再分发许可。当前仍信任已配置宿主与驱动，字段检查不是跨接入账号认证，不能防同进程恶意插件。

停止点：提交推送 main、核验远端一致与工作区干净后停止。T1-B2-B 具体入口为 QQAdapter 现有 `record_path` 分支及 AiocqhttpMessageEvent Record 转换、VoiceSendService/OneBotPort 的交接；沿用原 TTS handoff、文件/音色/TTL/取消/guard 与未知终态，不能扩大为新语音策略或新队列。本轮未实施此项。

旧 QQ/voice/emote actor 形状、媒体入站组件/QQ引用、AstrBot Provider/内部 Agent、公开 route 和其他 OneBot action 耦合仍保留。T1-C 身份迁移、T1-D 热切换、Memory V2.1、D1—D5、P6—P8及未完成安全恢复任务全部保留，正式恢复激活仍关闭。

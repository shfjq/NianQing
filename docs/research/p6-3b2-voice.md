# P6.3-B2 原生QQ语音组件与结果边界

日期：2026-11-06。沿用[P5 QQ调查](p5-qq.md)、[P6.3-A音频基础](p6-3a-stt.md)和[P6.3-B1 TTS](p6-3b1-tts.md)，仅复核固定AstrBot4.29.4既有接口，不重新调研插件、克隆项目或增加协议客户端。源码依据仍为`61335414433db721b3f7ecc93f90deafe0a59d78`。

## 官方Record与发送生命周期

官方[`Record`](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/message/components.py#L270)支持fromFileSystem、fromBase64；其convert_to_base64使用MediaResolver并明确target_format="wav"。QQ适配器[`AiocqhttpMessageEvent._from_segment_to_dict`](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/platform/sources/aiocqhttp/aiocqhttp_message_event.py#L38)将Record变为OneBot record+base64，再按当前私聊/群聊精确目标调用官方bot。该版本不会自动将QQ Record编码成SILK。

通用[`MediaResolver`](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/utils/media_utils.py#L689)另支持target_format="tencent_silk"，调用宿主wav_to_tencent_silk及pysilk的tencent=True。但把SILK塞回上述Record链又会转回WAV；本轮不做这种重复转换，也不下载新的转码模型。现有TTS结果已是校验后的单声道16k PCM16 WAV，复用此格式走官方链路。真实NapCat部署是否接受/进一步转码、账号端播放效果仍待授权环境验收，不能仅凭接口文档宣称真实投递通过。

官方[`send_message`及`event.send`](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/platform/sources/aiocqhttp/aiocqhttp_message_event.py#L151)会先读取音频、组装base64并等待bot发送调用，但返回None，不透传QQ消息ID。B2复用上述官方Record转换，再交原P5 `QQAdapter._call`及其发送前guard；保留实际OneBot message_id回执，并在转换后、真正网络写前再次核对权限，不另建客户端或调度。已有WAV在MediaResolver.ensure_wav中直接复用输入路径；to_base64通过as_path读取，正常不会产生额外转换副本。本地发送文件仍保留到SDK调用结束，随后在成功/失败/取消的finally清理。平台接收base64后不再依赖本地路径；这不证明对方已收到或听到。

## 权限与审计边界

P6.3-B1生成许可和固定音色授权不等于QQ发送许可。本轮须独立语音发送开关、统一工具权限、P5精确目标/隐私/免打扰/预算/频率及P4急停，并沿用原操作账本与未知不重发机制。先复查prepare_handoff的来源修订与音色，再复查发送目标与当前权限；音频和TTS正文不得复制进操作审计。

TTS生成状态与QQ操作结果分别记录。OneBot回执含有效message_id时沿用sent状态，含义仅为API分配了消息编号；不能报告为联系人已经收到或听到。缺少message_id、网络异常、超时或中断应标记unknown且不自动补发；明确业务拒绝记failed。真实框架测试可使用官方Record与QQ调用捕获器，不能把捕获结果冒充真实QQ/NapCat语音验收。

## 本轮集成证据

限定的11项真实AstrBot集成测试通过（0失败、0跳过）。复用真实OneBot事件转换、官方Record和TTSProvider子类替身，捕获实际send_private_msg/send_group_msg的WAV base64及精确目标；验证私有目录0700、WAV0600、SDK调用期间文件存在、结束后清理，同事件不重复、独立权限、DND/急停、缺消息ID/网络异常为unknown、私聊结果篡改群目标拒绝，以及Record转换后撤权仍在最终网络写前拒绝。测试音频为预设WAV，QQ客户端只捕获参数；真实账号语音发送、NapCat转码/播放、对方接收或听到均未验收。

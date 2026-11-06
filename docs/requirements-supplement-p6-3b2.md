# P6.3-B2 正式需求：QQ语音发送与独立执行链路

日期：2026-11-06。基线v0.6.0a5、`36efae4`、845项通过。本轮只接通已有固定音色TTS音频的QQ发送，不开发复杂自主语音决策、音乐、绘画、视频或SSD启动器；既有Local/Cloud/Auto和[SSD/P7/P8目标](requirements-supplement-p6-2a.md)保留。

| 要求 | 实现与边界 |
| --- | --- |
| 复用原生Record | 既有QQAdapter.execute增加record_path；创建官方Record.fromFileSystem并沿固定AiocqhttpMessageEvent解析链转WAV/base64，再走原P5 OneBot transport，未添加QQ客户端 |
| 来源与格式验证 | VoiceSendService调用TTS.prepare_handoff，重新校验实际音频及规范化摘要；核对原tool_calls成功生成记录和tts审计摘要、Provider、固定音色与run，拒绝伪造/损坏结果 |
| 私群目标 | 精确QQ ID，actor/scope/event与TTS一致，原qq_contacts中platform/self/user/group/actor/scope全部匹配；当前回复还须真实QQ入站事件。不能换群或联系人而保留原私密来源 |
| 独立权限 | tts.send_enabled默认false，独立工具speech.send和scope、副作用许可、QQ总权限及私群开关；生成许可不等于发送许可。保留TTS及STT/视觉来源的模式与授权边界 |
| 频率、DND与预算 | P5拒绝/DND/对象群配置、唯一队列、持久预算、取消/急停继续有效；每场景默认60秒语音间隔。proactive=True可信接口沿用P5时窗/每日次数/未回应规则，语音与文字共用次数，不实施选择策略 |
| 去重与过期 | 原qq_operations新增voice_message种类而非新表；每来源事件一次、未知/失败不重放。音频默认生成后300秒内可发，重启不恢复或补发。后台普通队列不能把无内存音频的操作当文字执行 |
| 临时文件 | 校验音频写0700临时目录中的0600 WAV，仅在SDK读取/转换及请求期间存在，正常/失败/取消后清理；不在队列、日志或审计保存音频、原文、路径、URL或凭据。B1宿主输出仍由宿主管理 |
| 两阶段结果 | nianqing_tts_result仍表示生成阶段，nianqing_voice_send_result另存发送结果；TTS审计与QQ操作账本分别记录。OneBot message_id只证明API产生回执，sent不表示对方收到或听到；缺ID/网络/超时为unknown，不重试 |
| 框架与真实边界 | 测试真实AstrBot4.29.4及Record/OneBot接口，QQ和TTS为替身；没有真实QQ/NapCat授权，不能声称真实语音播放、转码、投递或用户收听通过 |

固定AstrBot Record链自动规范为WAV/base64，沿用该成熟实现；直接预转SILK会再次被SDK转回WAV，因此本阶段不重复搭建编码框架。部署NapCat是否接受该输入及最终QQ转码/播放质量仍需真实测试，不强行绕过不支持的平台。证据见[接口调查](research/p6-3b2-voice.md)。

主动语音仅提供可信调用入口：生成结果必须绑定目标人物及其原场景，proactive=True受既有主动社交规则约束；不会自行批量联系或根据模型任意QQ ID发送。当前聊天开启发送时，语音之外仍保留正常文字回复。未来若需要选择只发文字/语音或自主时机，须另阶段实现，不在本轮推测用户偏好。

后续入口：先在用户明确授权的QQ/NapCat测试环境验收WAV输入、平台回执、移动端播放、私群/DND及异常；再按新指令把简单语音选择策略接到同一voice_sender.send入口，不能另建调度或将生成成功当投递。完成本阶段提交推送与核验后停止。

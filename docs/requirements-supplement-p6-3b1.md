# P6.3-B1 正式需求：固定授权音色的TTS基础

日期：2026-11-06。基线P6.3-A v0.6.0a4、`09e3e5f`、797项通过。本轮只生成音频与受控交接，不实施QQ语音发送、自主语音策略、声音克隆、音乐、视频、绘画或SSD启动器。原有SSD量产、本地优先、API管理与跨电脑凭据目标仍保留在[P7/P8正式需求](requirements-supplement-p6-2a.md)。

| 要求 | 当前实现与限制 |
| --- | --- |
| 统一TTS接口 | `TTSBackend`协议、`AstrBotTTSBackend`和`TTSService.synthesize`，复用官方TTSProvider.get_audio，无新模型客户端或模型下载 |
| 固定且明确授权的音色 | `tts.voice_authorized`与`voice_id`默认未授权/空；调用前后核对配置与实例音色，不接收模型生成的音色、不修改共享Provider。原生实现先支持已核对的`openai_tts_api`，其他适配器未验证则拒绝 |
| 可替换本地/云端 | Local核对受控api_base及已初始化client.base_url；Cloud需TTS云授权及工具副作用许可；Auto另需云回退开关。两端必须匹配同一固定voice_id，不猜测跨服务音色对应 |
| 聊天实际接入 | `ChatService.respond`在正常文字成功提交后调用可选钩子，绑定该次提交的隐私修订；`tts.chat_enabled`默认关闭。只合成当次回复文字，不额外上传完整人格/记忆快照；TTS失败不撤销已提交文字 |
| 生成结果 | frozen `TTSResult`含状态、音频、Provider/voice、actor/scope/event、修订和run；`SafeAudio`为校验后的mono16k PCM16 WAV。状态generated只代表生成音频，delivery_status恒为not_attempted |
| 状态、来源与审计 | 沿用tool_calls和audit，记录生成/失败/未知/拒绝、来源事件、文字或聊天来源类别、Provider/voice、摘要与时长；不复制文字/音频/路径/URL/API Key或原始异常到审计。无新表或schema迁移 |
| 音频与交接安全 | 复用P6.3-A真实音频校验和安全目录读取，拒绝坏音频、超限、任意网络返回地址及未授权路径；`prepare_handoff`复查身份、运行、来源修订、音色、模式及权限后交出内存音频，不发送QQ |
| 权限与资源 | 统一工具`speech.synthesize`、精确scope、真实事件、每日/事件预算、取消和持久急停；每次实际后端尝试占额度，重复事件不再合成。超时/取消/未知结果不重放且不回退，明确失败时才可按授权及剩余额度回退 |
| 隐私联动 | 当次STT/语音历史及当次视觉派生文字还需来源权限与TTS权限交集，开启云TTS不扩大Local来源的出站权限；不触发第二套记忆、人格或关系更新 |
| 保留原功能与真实边界 | 运行P0—P6.3-A回归及真实AstrBot框架集成；Provider用测试替身返回预设WAV，不宣称真实音色、识音、QQ语音投递、费用或Windows/SSD通过 |

原生OpenAI兼容Provider以WAV返回，因此B1不为其他TTS格式新增转换框架。现有WAV/SILK/AMR安全检查可复用；例如MP3/OGG输出仍明确不支持。生成音频仅在内存结果中交接，重启后不恢复或补发；元数据与去重账本持续保存。宿主Provider自行产生的临时输出文件由宿主管理，本插件不擅自删除共享文件；管理员需保护临时目录、容量及清理策略。读取/时长限制作用于返回音频校验，不能宣称限制了Provider内部流式落盘的总大小。

音色授权配置是使用者明确声明，不证明现实人物授权或真实声音效果；本轮不调用克隆接口、不提供参考人声音频。密钥继续仅由受保护宿主Provider管理，不能写入插件配置、Git或审计。

验收证据见[进度](../PROGRESS.md)、[验收](acceptance.md)与[原生接口调查](research/p6-3b1-tts.md)。下一阶段P6.3-B2需另行授权：从`prepare_handoff`和当前事件内`nianqing_tts_result`接入官方Record发送，补独立QQ发送权限、目标核验、过期/去重、频率与真实回执；生成授权不能代替发送授权。本轮交付后停止。

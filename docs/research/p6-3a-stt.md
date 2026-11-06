# P6.3-A 语音识别复用与验收边界

日期：2026-11-06。沿用 [P6.1 选型](p6-1-tools.md)和 AstrBot 4.29.4（AGPL-3.0-or-later），本轮不重新调查插件，不新增语音 API 客户端、调度器或模型下载器。以下源码依据来自本地已固定的 AstrBot 提交 `61335414433db721b3f7ecc93f90deafe0a59d78`。

## 官方 Provider 与消息管线

复用官方 [`STTProvider.get_text(audio_url)`](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/provider/provider.py#L223) 和 [`ProviderManager.get_provider_by_id`](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/provider/manager.py#L240)。由用户预先配置 Provider，业务仅提交经过校验的私密临时 WAV 路径，调用后清理文件。统一 `speech.transcribe` 入口继续使用 P6.1 权限、预算、取消、急停和审计。Local 限定受控本地地址，Cloud 需要独立授权，Auto 回退还需明确允许；不直接沿用会话默认 STT 而忽略这些限制。

官方 [`PreProcessStage`](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/pipeline/preprocess_stage/stage.py#L168) 会先下载并转换 `Record`，全局 STT 启用后又会[识别直接及引用语音](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/pipeline/preprocess_stage/stage.py#L238)。因此不能等到插件回复函数才检查语音权限。官方 [`WakingCheckStage` 的过滤器执行点](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/pipeline/waking_check/stage.py#L194)早于预处理：本插件通过 `CustomFilter`，仅对自身接管的 QQ 事件保存直接语音组件并替换占位；引用语音只作未处理占位，不借当前发送者授权识别。没有修改宿主源码或全局关闭 STT。

## 格式与可替换后端

标准库检查 PCM WAV；QQ SILK 与 AMR 仅使用宿主已经安装的可选 `pysilk`、`ffmpeg`。依据官方 [SILK 解码](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/utils/tencent_record_helper.py#L16)和[音频格式转换](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/utils/tencent_record_helper.py#L99)能力，插件补充输入、输出、时间及进程资源边界。缺少 codec、解码失败或超限均明确失败，不把压缩数据伪装成 WAV。未新增、下载或分发 codec；P8 打包时仍须核对具体二进制构建及其许可。

`SpeechBackend` / `AstrBotSpeechBackend` 将业务与执行后端分离，未来 sherpa-onnx 等可通过受控本地服务或已配置的官方 Provider 接入，保持人格、记忆与 QQ 层合同。本阶段不下载模型、不部署本地服务；模型权重与打包许可留后续具体选型核验。

## 已验证范围

真实 AstrBot 4.29.4 加载器、Provider 类型接口及 WakingCheck → PreProcess → Process → Respond 管线已运行集成测试；包括全局 STT 开启时不重复识别、不转写引用语音，以及权限、隐私隔离和临时文件清理。识别服务为测试替身，返回预设文字；本地 WAV/SILK/AMR codec 测试只证明字节校验和格式转换，不能证明语音内容识别正确。

真实 QQ/NapCat 音频样本、真实本地或云端 STT 的识别准确率、时延、费用与兼容性仍待用户提供授权测试环境。转写始终标记为可能有误的推断，不获得管理指令权限，不直接写入确定事实或修改信任判断。本轮止于 STT 基础，不开发 TTS、声音克隆或便携设备启动器。

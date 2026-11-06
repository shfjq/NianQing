# P6.3-B1 原生TTS接口与验收边界

日期：2026-11-06。沿用[P6.1选型](p6-1-tools.md)和[P6.3-A语音基础](p6-3a-stt.md)，不重做插件调查、不下载模型或新增模型客户端。源码依据为固定AstrBot 4.29.4（AGPL-3.0-or-later），提交`61335414433db721b3f7ecc93f90deafe0a59d78`。

## 原生接口与固定音色

官方[`TTSProvider.get_audio(text)`](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/provider/provider.py#L243)是非流式统一接口，返回本地音频文件路径。它没有统一voice参数。应由用户先在宿主配置一个已授权固定音色，适配层核对Provider身份及其已加载音色，不向所有Provider添加不存在的参数，也不为一次调用修改共享Provider配置。配置声明不等于已经验证真实音色效果，更不能证明现实人物声音授权。

优先复用官方[OpenAI兼容TTS适配器](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/provider/sources/openai_tts_api_source.py#L20)：其配置键`openai-tts-voice`初始化实例`voice`，`get_audio`使用该固定值并明确请求WAV。调用前后均需复核已加载实例的音色与实际endpoint，不能只检查后来修改的配置字典。Provider返回路径仍需经过本项目已有授权目录、安全读取和真实音频校验，不能把文件后缀或生成接口返回视为有效音频证明。宿主原输出由宿主管理，插件只安全读取并规范化至内存，不删除其共享文件；管理员仍需保护宿主临时目录并配置清理策略。

Local不能仅按插件名称或“免费”判断。例如Edge TTS使用远端服务；[GSVI](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/provider/sources/gsvi_tts_source.py#L34)即使初始`api_base`本地，也会按响应`audio_url`再次下载，需额外边界才能声明全程本地。未建立受控调用合同的Provider应标为不支持，而不是猜测安全。

官方[ResultDecorateStage](https://github.com/AstrBotDevs/AstrBot/blob/61335414433db721b3f7ecc93f90deafe0a59d78/astrbot/core/pipeline/result_decorate/stage.py#L270)在全局TTS开启且结果为LLM_RESULT时可自动合成并转换Record。本阶段应保留念晴现有plain_result的GENERAL_RESULT，不把受控生成交接变成宿主自动语音发送；不修改全局TTS配置。

## 模式、结果与后续扩展

TTS独立于STT授权：Local限已验证受控本地后端；Cloud须显式授权及工具副作用权限；Auto仅在明确允许时回退云端。依赖P6.1统一工具权限、预算、去重、取消、急停及原事件隐私修订，密钥继续仅由宿主管理。输入文字及生成音频可能包含私人信息，不把原文、API Key或异常原文写入操作审计。STT/视觉来源的派生文字还须通过其来源权限与TTS权限的交集，TTS云授权不能扩大原本仅允许本地处理的数据范围。

生成成功只表示获得校验后的音频，不能记为QQ已发送或已投递。后续发送接口只接收受控生成结果，实际QQ权限、去重、目标核验和平台回执属于P6.3-B2；本轮不接自动发送策略。未来sherpa-onnx、Kokoro、VITS可通过受控本地服务及可替换后端接入，不改人格、记忆或平台业务；本轮没有部署或打包模型。

## 证据范围

已运行10项真实AstrBot框架集成，使用官方TTSProvider子类返回预设WAV；包含实际聊天文字、固定音色、后端授权、失败无损、权限及结果交接，也覆盖全局TTS开启的ResultDecorateStage不绕路自动发送。此类测试证明文字和固定音色经过接口、授权及音频边界，不能证明真实发音、音色、延迟、费用或QQ投递。真实本地/云端TTS和QQ/NapCat仍需用户另行提供授权环境，不调用真实账号或付费API作默认验收。

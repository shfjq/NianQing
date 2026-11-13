# T1-B2-B：语音 Record 转换与 QQ 驱动边界隔离

2026-11-13（Asia/Shanghai），基线 `39c93b3`；交付 v0.6.0a19 / Schema 8。复用[T1-A合同](T1-A-communication-contracts.md)、[T1-B1受信入口](T1-B1-trusted-ingress.md)及[T1-B2-A图片端口](T1-B2-A-image-port.md)。本轮只封装现有语音驱动转换和补强最终核验，不更换宿主、QQ接入或TTS后端，不开发身份迁移/驱动切换。实际测试数量见[进度](../../PROGRESS.md)。

## 1. 实际边界

```mermaid
flowchart LR
    T[原 TTSService / 授权固定音色及来源] --> V[VoiceSendService / 原预算与QQ账本]
    V --> W[中性WAV校验与私有临时交接]
    W --> P[MessagePort / 结构化音频及预期SHA]
    P --> O[原OneBotPort / QQAdapter]
    O --> R[onebot_record / 官方Record转换]
    R --> G[原_call最终权限与任务核验]
    G --> C[同一个已配置QQ客户端]
```

- 新增 `nianqing/onebot_record.py`，集中 `Record.fromFileSystem` 与当前 AstrBot `AiocqhttpMessageEvent._from_segment_to_dict` 依赖。QQAdapter只委托转换函数，不向业务层传SDK类型。没有自写音频编解码器、上传服务或QQ协议。
- `audio.validate_wav` 为既有有界WAV校验/规范化提供中性入口，复用原 `_normalize_wav`。VoiceSend不再为校验构造Record名称的伪组件或中间base64；业务仍持有原安全WAV交接及私有临时文件生命周期，不承担协议编码。
- 固定授权音色、Local/Cloud/Auto、Provider授权及回退规则保持；没有新模型调用、付费服务测试或大型模型下载。

## 2. 合同及兼容

原音频仍是 `MessagePart(kind="audio", reference=private_wav_path, media_type="audio/wav")`。新增可选 `sha256` 元数据，只允许音频使用；默认空值不改变图片/文字合同序列化，不把音频字节放入消息队列。VoiceSend总是传递实际已验证WAV摘要，沿 `record_sha256 → MessagePart.sha256 → record_to_segment(expected_sha256)` 绑定到最终SDK载荷。

当前OneBotPort对缺摘要的音频引用返回unsupported，不从裸路径推定其具备TTS来源授权；真实VoiceSend路径提供摘要，旧业务私群目标、消息类型与原WAV交接保持。旧服务注入与接口仍可表达无摘要引用，但数据描述不是发送能力。未迁移历史任务，重启仍不重放缺少活体音频的语音任务。旧数据库未保存这些进程内合同，Schema8及已有迁移、人物ID和记忆键不变。

最小测试驱动只实现MessagePort，接收WAV引用/摘要并执行live guard，无需导入AstrBot、Record或OneBot action。未来驱动可在同一业务/权限入口内采用不同编码或上传方式，但须重新验证对应实现；本轮没有第二个真实QQ驱动。

## 3. 转换与最终发送安全

1. 原VoiceSend保留固定音色、TTS实际生成账本/摘要/来源、actor/scope/event、run/epoch、联系人、私群权限、预算、免打扰、偏好、频率及急停核验。临时目录700、WAV文件600，文件存活到SDK和发送await完成，失败/取消也清理。
2. 转换模块只接受绝对本地WAV路径，复用有界、无符号链接读取及原WAV大小/时长/格式校验；核对预期SHA。官方转换输出仅允许record及有界base64，实际解码字节须等于核验原件；拒绝URL、路径型输出、额外协议字段或另一段有效音频。SDK转换后复读文件发现变化则拒绝。
3. 最终guard再次核对实际临时文件原始SHA、规范化SHA和当前大小/时长限制，并复用TTS同步handoff_allowed核对当前音色、模式、云端/来源权限及依赖ACL。不能只验证内存原件而忽略SDK实际读取的文件，或在异步文件校验期间撤销授权后仍发送。
4. 固定的任务expires_at必须仍有效，不能通过转换期间调大TTL延长已创建任务；run/事件/来源/队列认领状态保持原检查。原账号、注册对象、端口及实际客户端绑定在guard前后重新核对，不允许转换期间改账号或客户端继续发。
5. 编码转换完成后，实际写仍经过原QQAdapter._call及最终before_dispatch；没有另一队列或event.send兜底。缺语音能力明确unsupported；超时、取消、损坏回执、缺消息ID、进入原生写后参数/API异常保守unknown或既有安全终态，不重试、不换通道、不在重启后补发。

TTS generated仍是生成阶段成功；sent只表示原生消息对象ID，accepted只表示接口接受，均不是对方收到、播放或听完。审计/账本不保存正文、音频字节、临时路径或API Key，不保存模型隐藏推理。图片/表情的载荷、转换、权限与执行路径不重写。

## 4. 测试边界及遗留工作

使用合成WAV、SQLite及真实AstrBot框架配平台/模型捕获替身，覆盖原私群发送、文件清理、音色与三模式授权、最小驱动、转换后撤销/急停/来源删除、音频及SDK结果篡改、替换后还原文件、账号/client/binding改变、固定任务过期、原生写后未知结果、去重与重启。完整回归及准确数量见进度，不用历史1291项替代本轮执行。

仍依赖AstrBot宿主Provider/生命周期/Agent接口；OneBot原生action及官方私有转换方法分别留在QQAdapter和onebot_record边界，其他接入实现须单独编写并验收驱动。此处验证固定AstrBot4.29.4的Record输出，未来SDK改用不同音频编码或输出格式需调整并重验该模块，不静默接受未知载荷。

当前信任宿主/已配置客户端与本地进程，不提供密码学账号认证，也不能防同进程恶意插件或整块SSD镜像回退。Windows/SSD文件安全、真实QQ/NapCat/云模型/实际音色播放、第二驱动和商业再分发未验收。正式数据库恢复激活继续关闭，跨设备可信删除登记等安全待办保留。

已知平台限制：安全读取复用现有 `_local_bytes` 的O_NOFOLLOW/dir_fd能力；缺少这些能力的平台会拒绝本地WAV交接。Windows等价安全读取尚未实现，不能将本轮Linux测试解释为Windows可用；后续P7/P8需实现并验证相同保护，不能通过放宽路径校验兜底。

停止点：提交推送原main、核验一致与干净后立即停止，不自动实施T1-C。后续建议先限定身份映射/旧键兼容的核验预检，再由新指令决定是否进入T1-C；不直接执行正式身份迁移或T1-D切换。Memory V2.1、D1—D5、P6—P8全部保留。

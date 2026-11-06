# Memory V2 M1-A：现有记忆写入入口登记

基线：`48e8cc2`（运行代码v0.6.0a7/schema6）。本清单登记现有写入点与未来接入责任，不把登记等同于M1-B已实现全量版本化。M1-A不修改事实提取算法、不改变现有kind和14列memories/2列persons契约；精确行号指向基线，后续源码增加行数时按函数名定位。

## 1. 主记忆写入点

| 入口 | 基线SQL位置 | 现实用途与必须保留的契约 | 后续版本化接入责任 |
| --- | --- | --- | --- |
| `MemoryStore._commit_turn` | memory.py:395 UPDATE、409 INSERT；360 persons INSERT | 聊天明确证据、同槽当前值、来源事件、去重和epoch；同事务社会/媒体回调 | 在原写事务登记旧/新版本及明确变更意图；不把普通变化全当纠错，语义切换另阶段完成 |
| `MemoryStore._correct` | memory.py:532 UPDATE | 明确用户纠正、依赖/人格/社会/目标撤回、FTS及历史清理 | 原ID不变；错误版本不得参与当前召回，隐私删除不能借历史版本复活 |
| `MemoryStore._share` | memory.py:577 UPDATE scope | 同人物显式共享/撤销、origin_scope、派生清理和epoch | ACL改变不是新增事实；冻结旧版本的捕获scope，新共享不自动授权全部历史 |
| `MemoryStore._summarize` | memory.py:627 INSERT；645来源依赖 | 2—8个授权来源、摘要集合去重、min confidence和memory_links | 派生版本关联全部实际来源；不能凭摘要生成提高来源可信度 |
| `MemoryStore._observe_interaction` | memory.py:685 INSERT；683 persons INSERT | 已生成/真实审计来源的自身交流经历 | 记录实际处理/执行性质，不能虚构外部投递或停机经历 |
| `ActivityEngine.observe_chat` | activity.py:269 INSERT；266 persons INSERT | 兴趣触发实际用户陈述与目标/活动依据 | 保留来源去重，不重复创建兴趣或推进目标 |
| `ActivityEngine._complete` | activity.py:1214 INSERT；1212 persons INSERT | 真实内部活动完成后的自身经历与来源链接 | 原执行事实与活动状态保持，版本登记不等于重做活动 |
| `QQSocialService._observe_experience` | qq.py:284 INSERT；280 persons INSERT | 真实群聊旁听/互动，独立来源事件与场景 | 保留观察来源、当前actor/scope，不把旁听当主动发言 |
| `QQSocialService._receipt` | qq.py:694 INSERT；691 persons INSERT | 经过原平台结果核验的操作经历 | 严格区分API回执/投递/已读；不能把版本回填作为新社交事件 |
| `VisionService.persist` | vision.py:398 INSERT | 视觉`context/inferred`、哈希/Provider/事件；不存原图或URL | 认识性质不升级，保留云出站限制及当前场景 |
| `SpeechService.persist` | speech.py:322 INSERT | 可能错误的STT转写与来源 | inferred仍非确定人物事实/管理命令，不扩大共享 |
| `SpeechService.persist_history` | speech.py:358 INSERT；来源链接 | 不复制转写的语音派生历史标记，依赖删除闭环 | 版本/依赖失效均需覆盖后续对话，不能间接上传本地语音资料 |
| `VoiceChoiceService.observe_inbound` | voice_choice.py:99 UPDATE、115 INSERT；113 persons INSERT | 单actor `voice:preference`权威行，随实际最近明确来源scope移动 | 控制偏好不可普通衰减；每版冻结来源scope，拒绝仍约束最后发送guard |

主表共有11处INSERT、4处UPDATE和1处集中DELETE语句（不同用途可能位于同一函数）；persons有多处2值INSERT。不得直接给这些表加列后继续沿用位置INSERT。以上入口均应在未来统一写事务内登记版本，不能只改`commit_turn`。

## 2. 删除、失效及依赖写入

| 入口 | 当前行为 | M1-A及后续必须保持 |
| --- | --- | --- |
| `MemoryStore._purge`（memory.py:153—158） | 删除前调用成长/QQ清理、社会撤回及人格证据回收，集中删除memories | 新伴随版本/关联须随真实来源删除；不额外删除人物、社会或目标原表 |
| `_dependent_ids`（memory.py:140）、`_invalidate`（132） | 递归来源派生闭包；清人物历史并推进epoch | 历史与关联不能绕过原scope/epoch；旧草稿不重新签新授权 |
| `_purge_growth`（161）、`_withdraw_social`（206） | 清除失效目标/活动/决定影子；撤销错误社会解释；取消脱敏QQ待执行任务 | 不因为迁移/快照回填重放事件或重复累计心情/好感 |
| 摘要、活动、QQ回执和语音历史的`memory_links`写入 | 来源→派生是真实失效依赖 | 新语义边不替代此表；about/before并不意味着删除所有邻居 |
| FTS触发器`memory_insert/update/delete` | 当前行与memory_fts同事务同步 | 原触发器行为保留；新历史内容不进入普通FTS或Provider上下文 |

## 3. 相关模块不是第二套记忆写入者

- `PersonaService`（persona.py:139、247）：写persona/persona_history，并校验memory ID、owner/scope、epistemic及完成来源；不另建人格事实库。
- `SocialService.apply/_project`（social.py:294、337）：写唯一event_id社会账本，读取有效证据投影关系情绪。迁移不能再次apply旧事件。
- `GoalService`（goals.py:120等）、`ActivityEngine.context`：写目标/活动并引用原memory ID；兼容迁移不得重建这些ID或重新安排过期动作。
- `ToolService`、TTS/VoiceSend及QQ适配：读取events、memory_epochs和来源记录进行权限/预算/最终写前检查；模型切换不应删除或复制记忆。
- `TimelineService`：管理真实UTC/恢复幂等，不是外部历史事件时间生成器。

## 4. 后续接入门槛

M1-A只提供结构、迁移快照及安全失效基础。M1-B应逐一给上表入口补写入意图和同事务版本记录，并以每个入口的实际写入测试覆盖；未接入的writer不得被宣称已完整保存未来历史。原检索接口继续以memories当前值为准，历史内容接口在完整版本ACL就绪前不开放。M1-A迁移会为现存条目种一份legacy快照；新legacy INSERT仅登记untracked，UPDATE将快照标legacy_invalidated并清空head/撤回关联，DELETE以外键级联清除伴随版本与边。这是安全失效屏障，不是自动保存所有未来历史，也不对聊天开放历史内容。结构的versioned状态仅用于表达未来受控写入；真正全入口追加版本留M1-B。实际交付及测试以[M1-A进度](../../PROGRESS.md)为准。

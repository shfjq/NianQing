# P3 情绪与人物分析组件复核

调查日期：2026-11-04（Asia/Shanghai）。本文件补充 [P0 候选调查](components.md)，只说明已取得的源码、针对性测试和适配取舍，不将候选自检等同于念晴的真实 AstrBot、QQ 或 DeepSeek 验收。

## 1. 固定来源与许可

| 候选 | 本地及本次远端 HEAD | 维护证据与兼容声明 | 许可 |
| --- | --- | --- | --- |
| [proactive_companion](https://github.com/hongdougao111/astrbot_plugin_proactive_companion) | `a5483f6006431ad557def01ed04896fdd8077eda` | 最近提交 2026-11-03 14:08:24 +08:00；metadata 1.2.11；声明 AstrBot `>=4.16,<5` | MIT，正文版权为 `Copyright (c) 2026 MiniMax261745` |
| [self_learning](https://github.com/NickCharlie/astrbot_plugin_self_learning) | `6cef5bb0205a8d5f448a7a930c229a456f5f29f5` | 最近提交 2026-11-04 09:24:15 +08:00；metadata 4.7.2；声明 AstrBot `>=4.11.4` | AGPL-3.0 |

两者本次均通过已有 HTTPS Git 代理执行 `git ls-remote origin HEAD` 核对，没有修改远端或安装第二套插件。近期提交说明仍维护，不保证所有功能稳定或在 AstrBot 4.29.4 上整体兼容。MIT 小模块可轻量适配；复制其代码时需保留完整版权和许可正文。AGPL 候选与本项目许可证方向兼容，但不能摘取代码而忽略署名及相应源代码义务。

## 2. proactive_companion：可复用的纯函数与边界

`core/emotion.py` 仅依赖标准库 `math`、`time` 和 dataclass，适合局部适配，无需加载其数据库、巡检循环、WebUI 或主动发送能力。

| 能力 | 源码及本次核验 | 念晴适配决定 |
| --- | --- | --- |
| 效价/唤醒度 | `EmotionState(valence, arousal, updated_at)`；状态可序列化 | 复用二维表达思想，不把一个好感数字当作完整情绪 |
| 时间缓和 | `decay()` 以 `baseline + (current-baseline) * exp(-rate*hours)` 返回新状态，不修改输入；时间倒退取零增量 | 可轻适配指数衰减纯函数；每个有依据的事件应保留发生时间及重要度，再按轻重选持续参数，不能用一次普通消息重置全部历史 |
| 文本预筛 | `analyze_text()` 用正/负/悲伤词命中生成增量 | 只能作为受限候选信号，必须经过来源、否定、引用、疑问与重要性规则；不得直接作为严重信任裁决 |
| 自然语气 | `label_for()`、`tone_hint()` 根据二维状态输出文字提示 | 可参考自然语气的映射，回复不机械向用户展示数值；不可照搬制造依赖或愧疚的表达 |
| 关系 | `core/affection.py` 为单个 0—100 好感分及等级；`decayed()` 按无互动天数每日减 1.5 | 不整套采用：不足以表示熟悉、好感、亲密、信任、趋势与长期损伤；不将普通未回复推定为恶意或惩罚原因 |
| 数据与场景 | `core/store.py` 的情绪放在 `sessions(session_key)`，人物画像主键为 `(session_key,user_id)` | 不替代念晴既有稳定 actor 与单一数据库。统一人物身份和隐私投影由念晴契约负责 |

动态纯函数观察：

```text
analyze_text('谢谢你')          -> (0.12, 0.06)
analyze_text('我不喜欢你')      -> (0.12, 0.08)
analyze_text('他说“谢谢你”')    -> (0.12, 0.08)
analyze_text('我喜欢什么？')    -> (0.12, 0.08)
```

后三项说明词命中不等于语境判断。念晴不能因为文本中出现“喜欢”“谢谢”，就在转述、否定或提问场景无校验加好感。

默认 `rate=0.15/hour` 对应半衰期约 4.62 小时。以效价 -0.8、唤醒度 0.8 为例，4 小时后约为 -0.439/0.574，72 小时后约为 -0.000016/0.300010，输入对象保持不变。它确实提供连续缓和，但默认参数不能直接承担“严重事件长期保留”要求：重要事件应有独立、可撤回且可追溯的贡献。

`main.py::_apply_mood_event()` 将会话读出后衰减、叠加文本增量并保存；`_session_mood()` 负责读取时间衰减结果。该流可作为接口参考，但整套引入会产生第二份会话情绪、事件库和调度循环，因此本阶段不安装或启动它。

## 3. self_learning：多维模型可参考，不能整套替换

| 源码 | 已核实能力 | 与念晴 P3 的差异 |
| --- | --- | --- |
| `services/state/affection_manager.py` | 交互分类包含感谢、安慰、道歉、帮助、侮辱、威胁等；维护 BotMood、好感及变化规则 | 好感和情绪有独立缓存；可选启动随机情绪、每日情绪 updater，不能直接带入念晴的连续事件模型 |
| `services/social/enhanced_social_relation_manager.py` | 多关系组件、变化难度系数、旧值/新值历史；规则对不同关系施加不同变化难度 | profile/cache 以 `(user_id,group_id)` 为范围；不是念晴同人跨群的统一档案加场景授权投影 |
| `models/orm/social_relation.py` | 关系组件、用户社交档案和 `SocialRelationHistory` 持久化 | 未从这些合约确认“重大信任事件的可变恢复上限”“事实纠正撤销原判断”“双方明确同意与排他性”的完整机制 |
| `utils/guardrails_manager.py::SocialRelationAnalysis` | Pydantic 关系分析，`RelationChange.value_delta` 限制 [-1,1]，最多 5 个关系项 | 结构和区间验证不能替代证据、权限、事件重要性和已同意关系类型检查；不能把任意模型 delta 直接当关键状态更新 |
| `services/state/emotion_learning_gate.py` | 好感、消息情感、心情与情绪稳定性加权参与学习闸门，故障有中性回退 | 可以参考多因素决策和安全降级；这不是持续情绪本身，也不是 P3 的信任修复规则 |
| `tests/unit/test_affection_scope.py` | `per_group` 与 `per_user` 配置；后者将群/私聊映射至固定 `__user__` 存储键 | 两种模式都不能自动满足“同人统一关系，但私群敏感依据只在授权场景使用”，仍需念晴过滤 |

此处没有宣称候选没有多维关系能力。差异在于数据所有权、范围、重大事件依据、纠错和同意规则合约不同。直接启用其整套学习、情绪、人格、数据库与调度，会重复已有 P2 权威状态，因此只参考成熟分类与校验方式，不引入第二套状态源。

## 4. 实际运行的候选测试

### proactive_companion 离线自检

固定源码目录内执行：

```bash
/workspace/NianQing/.venv/bin/python tests/test_proactive_companion.py
```

结果：**330 个检查通过，0 个失败，进程退出码 0**。脚本内部提供完整 AstrBot mock，运行真实候选业务逻辑，包括情绪、好感、存储、命令和发送熔断。这是自检检查数，不是 pytest 测试数，也不是官方框架、真实 QQ 或模型连通性证明。

### self_learning 选定单元测试

检查了范围映射、情绪学习闸门、结构化解析和好感排序，最终命令：

```bash
PYTHONPATH=/workspace/research/p3-validation:/workspace/research/candidates/astrbot_plugin_self_learning \
ASTRBOT_ROOT=/tmp/nianqing-p3-selflearning ASTRBOT_DISABLE_METRICS=1 \
/workspace/NianQing/.venv/bin/pytest -o addopts='' \
  tests/unit/test_affection_scope.py \
  tests/unit/test_emotion_learning_gate.py \
  tests/unit/test_guardrails_json_parsing.py \
  tests/unit/test_affection_status_ranking.py -q
```

结果：**47 passed，0 failed，1 skipped，3.42 秒**。跳过项为可选 `json_repair` 不可用时的截断 JSON 修复测试；有 AstrBot 上游 `audioop` 弃用警告及候选 pytest-asyncio loop-scope 配置提示。

候选测试固定导入包名为 `self_learning_EterU`，因此在研究目录建立指向原 checkout 的包名别名，并加入其使用的顶层 utils 路径。候选默认附加 pytest-cov 输出参数，而当前环境没有该插件，故仅用 `-o addopts=''` 去掉覆盖率输出参数；原测试断言及异步配置仍执行，没有改测试代码、禁用断言或改变念晴依赖。

候选依赖可控数据库和模型边界。上述所有计数独立于念晴 P3 自身的单元和真实 AstrBot 集成套件，不应合并成念晴通过数。

## 5. 本阶段选型约束

1. 唯一情绪与关系权威来源仍为念晴现有 SQLite 及事件依据，不启用候选第二个状态库、LLM 客户端或 scheduler。
2. 优先局部适配 MIT 的纯衰减与自然语气函数；如复制实际实现，保留其完整版权和许可。简单数学模型不提供严重事件和授权判断，后者由念晴验证的领域规则承担。
3. 模型只提出有来源的交互分类，不能直接选择任意信任值、上限、关系类型或同意状态。普通偏好分歧、无回应与实质欺骗分别处理。
4. 情绪与关系应由同一真实事件更新，重复事件不能重复累计；重要错误判断必须能依据事实纠正撤回，而不是把长期伤害永久固化。
5. 单一事件账本可以产生统一档案和受权限过滤的回复投影；投影不是又一份独立状态。任何进入群聊的依据、第一印象、历史摘要与语气都须检查当前场景权限。
6. P3 完整兼容与回复联动由念晴自己的真实 AstrBot 4.29.4 加载/Provider/管线测试证明；这些候选自检不能替代真实 QQ/NapCat 或 DeepSeek 验收。

## 6. 实际复用的最小代码

本次已将上游 `core/emotion.py` 中 `EmotionState` 数据对象、`clamp()` 与 `decay()` 纯函数适配到 [companion_decay.py](../../nianqing/vendor/companion_decay.py)。保留原始数学和时间语义，翻译文档说明；没有复制词典、数据库、人物档案、主动消息或调度逻辑。

同目录 [COMPANION_LICENSE.txt](../../nianqing/vendor/COMPANION_LICENSE.txt) 保存与上游 LICENSE 逐字相同的完整 MIT 正文，模块头记录原作者、固定提交和来源。念晴其余代码继续使用项目 AGPL-3.0-or-later，MIT 复用部分保留原许可。

以 3 个效价、3 个唤醒度和 5 个时间偏移组合，对适配函数与固定上游实现进行了 **45 组结果一致及输入不变检查**，均通过；Ruff 和格式检查通过。检查包含时间倒退、零时差、1 小时、1 天和 7 天。使用事件严重度半衰期时，可向该纯函数传入 `rate=ln(2)/half_life_hours`；事件贡献基线设为零。上游的 `updated_at=0` 表示未初始化时刻，不应将其冒充一条发生在 Unix epoch 的真实事件。

这部分复用没有引入新的情绪权威状态、额外持久化文件或第三方插件运行实例。

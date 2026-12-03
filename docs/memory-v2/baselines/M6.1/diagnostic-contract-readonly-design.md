# M6.1 只读观测与测试设计审查

审查基线：09bf8105eb565f03c6c4d6047cedd66f4b471f23；v0.6.0a41、Schema 9。本文未执行真实模型或QQ调用，未把结构替身当作DSH真实数据。

## 已定位的观测边界（不等于根因）

1. `ChatService.respond`依次prepare →辅助prompt/权限→`memory.capture_reads`→`generate_contextual`。
2. M6替换的capture先完成原capture，再设置`captured_context`、`row.input`、`retained_history_rows`，然后写artifact。
3. 主程序`main.generate`在调用`self.context.llm_generate`前，执行媒体/来源核验、system_prompt join、AstrBot User/AssistantMessageSegment历史构造。
4. M6替换的`context.llm_generate`进入后，先构造`actual_llm_kwargs`，然后`row.calls.append`，随后才给input补`actual_llm_kwargs/chain/long_term_probe`，再调用真实backend。
5. 故`input`存在而`calls=0`且`actual_llm_kwargs/chain`缺失，只能确定失败位于capture尾部至context.llm_generate进入前，也可能是该回调入口内第一次序列化。不能仅凭这些字段断言Provider或数据库根因。

## 真实计数来源

- `record.provider_calls`是在`complete(kwargs)`前增加，是逻辑交接数，不是HTTP请求。
- `NativeBackend.logical_calls`是在`provider.text_chat`前增加，也不是wire数。
- `NativeBackend.before_request`验证目的地/参数/预算后，给`wire_requests`追加一条，是现有逐请求尝试权威观测点。它证明已获准进入transport，不证明对端处理或计费成功。
- 生产`ChatService`没有通用wire计数器，不能在调用generate时自动写`provider_request_count=1`。应让受信宿主/隔离Backend提供计数；未接入计数时保持unknown/null，不把未测量写成0。
- 测试替身的真实外部请求数始终0；另可记录模拟交接次数但不得混淆。

## 最小安全诊断合同

恰好五个字段：

- `exception_type`：受控异常分类。允许安全内置类型、显式可信框架类型；未知或恶意自定义类映射`UnknownException`/安全基类。不要直接记录任意`type(exc).__name__`、`__qualname__`、module（这些字符串同样可能携带秘密）。
- `failure_stage`：固定枚举`retrieval/prompt/dispatch/provider/commit`。
- `primary_failure`：固定代码，例`PROMPT_PREPARATION_FAILED`，不来自`str(exc)`、`repr(exc)`、`.args`或traceback。
- `dispatch_started`：严格定义为已进入受信模型派发边界；主程序完成参数构造后、调用`llm_generate`前置位。不要在进入`generate_contextual`前就置true，因为它仍包含prompt构造。
- `provider_request_count`：有受信wire观察器才记非负整数，否则unknown/null。

诊断应按单次respond局部存储，不能放在跨人物共享、可被下一轮覆盖的`last_failure`全局槽。初始失败一旦登记不能被`finish`或artifact写入的次生失败替换。复用现有audit表/受信observer，不新增Schema。

阶段建议：prepare期间retrieval；辅助prompt、读取冻结、main参数构造期间prompt；进入llm_generate但未进入真实provider时dispatch；真实provider/回复协议验证期间provider；进入commit_turn后commit。提取失败现有保留合法回复的语义应保留，不应把可恢复提取错误改为整轮失败。

## 必需回归

### 诊断不泄漏

- 注入异常消息/args含合成秘密标记，确认日志、audit及5字段均无标记。
- 自定义异常`__str__`/`__repr__`直接抛AssertionError，证明诊断不调用它们。
- 动态自定义异常类名/模块含秘密标记，确认仅输出白名单或UnknownException。
- payload不能新增message/stack/traceback/prompt/body/raw_error等字段。
- 多个不同人物/会话并发失败，诊断不串轮；不输出人物原文或scope正文。
- 观察器/finish本身失败时，首个异常分类仍是原始失败，不掩盖primary。

### 准确阶段

- `memory.prepare`抛AttributeError：retrieval，dispatch=false，wire=0。
- 受信prompt/历史MessageSegment构造抛TypeError：prompt，false，0。
- llm_generate入口在Backend前拒绝：dispatch，true，0。
- wire钩子已记录后Provider失败：provider，true，1（结果未知不重试）。
- commit_turn抛SQLite错误：commit，true，实际wire值，不产生generated回执。
- CancelledError在dispatch前/后分别保持计数与取消终态，不自动重放。

### 历史窗口1..6

- 用正式插件流程提交三组隔离合成问答及读取回执；不直接往dialogue填无证据的历史。
- 对`context_turns`从1到6分别核对实际`context.history`条数、role/content、retained_history_rows与receipt.history；记忆/权限过滤后少于窗口是合法，不应强填失效历史。
- 注意当前`_chain`要求`len(history)==2*len(retained_rows)`，即整对保留；单数窗口应核对既有保留策略而非硬造奇数孤立消息。
- 核对传给SDK的`UserMessageSegment/AssistantMessageSegment`及其`model_dump(mode='json')`与history一致；不能仅核对DB存在。
- 若要“原第六轮真实历史结构”，需要DSH原始artifact/数据库只读证据。结构同构的合成复现只能标为结构复现，不能冒称读取了未提供的真实回复。

## 未决

本审查没有从已存在的云端材料中发现M6真实第六轮完整原始输入/数据库；根因由独立复现或新的受控诊断决定，不能以猜测替代。

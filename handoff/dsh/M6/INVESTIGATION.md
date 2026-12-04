# M6.2 故障定位方案与判断边界

工具源码：`2e43e30458592e55880ef39363fe63f6a5726b37`。业务仍 v0.6.0a41 / Schema 9；本包真实模型请求上限 0。原故障尚未确认，M6.1 不能标成修复成功。

## 已收到的证据

用户补充的 M6.1 报告为 9057 字节，SHA-256 `1d6fd39d6575542c18063c8ac94845a952290904f8b97d4850227a9017d749d9`。报告原文含本机路径，执行包不包含其全文或原数据库；公开文档只记录必要元数据与证据解释。

按报告，DSH 在原生 Windows / Python 3.12.10 / AstrBot 4.29.4 / SQLite 3.49.1 完成 M6.1 原现场零调用诊断：parent verified=true、gaps=[]、原五次回复和四次抽取保留；10 个原文件前后 SHA-256 不变。旧源和 C2 的稳定派发前输入匹配，均 NO_REPRODUCTION、dispatch_started=true、provider_request_count=0。原异常类型仍 UNKNOWN，paid 门未开。

这些是 DSH 报告事实，不能替代 Codex 直接取得原现场字节。报告给出的“依赖未捕获运行时状态”是可能解释，尚不是唯一根因；当前未知包括原始异常、当时瞬态与完整 Provider 包装执行情况。报告末尾的授权建议不能覆盖用户最新决定：原剩余 28 授权继续有效，但技术资格仍关闭，无需用重复授权代替根因证据。

## 精确定位本轮新增边界

原 `_context()` 是实际 AstrBot Context。被替换的是 ProviderManager 和后来安装到实例的 `llm_generate` 观察包装器。原真实 M6 的完成回调经 NativeBackend 直接调用 Provider.text_chat；M6.1 又在包装器中提前停止。因此本次不能简单称为“把假 Context 换真”，也不能把 M6.1 的 dispatch=true 当作原生 Provider 路由已完成。

本轮链路：

```text
原M6人物/场景/第六轮输入
  → 既有宿主入口及消息对象
  → 实际MemoryStore、D2历史验证、ChatService、来源/版本/权限检查
  → 原M6参数观察与序列化包装器
  → 保存的真实Context.llm_generate方法
  → 真正ProviderManager查找、ProviderOpenAIOfficial、OpenAI SDK
  → HTTPX非转发传输硬拦截 → 预期停止，不发送HTTP
```

原 M6 事件本来就是合成平台上的 AstrMessageEvent。保持该消息类型、原 actor/scope、bot/会话及输入，不擅自换成 OneBot/QQ 事件或建立新的 QQ 发送路径。真实框架调用不等于真实 QQ 验收。

## 三种源码身份

1. 原业务源 `64e8cf41a62b9e7d15931202a3f9f8830fe9365d`，124 文件，归档 SHA-256 `b555954f674aa303a928223a1c92b269c90b8107c32604063c75a4129ab734cf`。
2. C2 业务源 `2d4bd579491f1cea2e05b1236fbc06c501d44d40`，99 文件，归档 SHA-256 `a437c9ae0ccffa776fca1e17047d82001be466d0992ba91585877ded409affef`；99 文件来源摘要 `089bc8ef845728692574305d7f30174f222f31df1e79aafad2ab4ba5e0fa21b8` 与 M6.1 DSH 报告对应。
3. 本次新诊断工具，独立固定 Commit，使用独立已核验命名空间。它不能污染旧业务源、复用旧 `.pyc` 或将当前文件冒充旧代码。

每源独立子进程及新快照。两源共用的仅是当前诊断合同和同一已核验原 parent，不共享运行中的 Context/Provider 对象、SQL 连接或可变任务状态。运行时版本与已安装 SDK 代码摘要记录，不能只凭“4.29.4”字符串认定热补丁完全相同。

## 受控差异必须登记

- 测试专用无效凭据，明确给定模型、ID 和 API Base；不读取生产配置、Key 或环境引用。实际 Provider 对象会执行请求构造，但没有请求发送到模型服务。
- 实际 Context/ProviderManager/Provider/SDK 保留；QQ/平台连接、WebUI、cron 和不需要的宿主子系统不启动。这不是整个生产宿主等价复刻。
- HTTPX 客户端创建前安装非转发传输，禁止代理、挂载或其他传输回退；新 socket/DNS 被进程内审计硬拒绝。
- 原生 SDK/Provider 的多层重试被限定为一次尝试；实例专用错误处理只重新抛出首个原异常，不改消息或生成假响应。预期 HTTP 哨兵位于 BaseException 分支，不走普通 SDK 重试。
- 仍执行原权限、精确版本、历史依赖和实际参数构造；不关闭检索、不强灌记忆、不修改人格、Schema 或 QQ。

专用路由刻意不运行付费 NativeBackend 的授权/请求预留钩子：没有真实凭据、付费批准或实际 wire 预留，不用假账本冒充一次真实请求；因此本次不验收该付费授权层，也不声称完全还原原 M6 历史运行。原有付费入口的硬拒绝不变。这些差异只适用于本诊断子进程和新快照，不改生产配置或降低其他安全门。

本次边界到请求传输停止为止，不验证 Provider 响应、模型事实遵循/自然度、回复后的抽取与事务提交或 QQ 最终发送。不得用“真实框架链路”措辞扩大为完整真实连续对话验收。

## 总体原现场准入与逐源观察分开

CLI 软件运行门接受 Python3.12、AstrBot4.29.4 的 Windows/Linux；这只是允许收集软件诊断。正式总体分类还要求 parent verified=true、gaps为空，以及原已知 Windows、Python3.12.10、SQLite3.49.1 全部还原。任一不满足，总 classification 固定 C，acceptance_scope=SOFTWARE_TEST_ONLY；内部 pair/results 的 A/B 观察仍完整保存，不能冒充正式原现场结果。summary、finished、CLI 三处总体分类一致。

当前两源的 OpenAI/HTTPX 版本及七项 SDK 源码摘要必须一致，才允许有依据的源码差异比较。原运行没有记录的 OpenAI/HTTPX 身份保持 NOT_RECORDED_NOT_BACKFILLED，不用今天安装的版本补造旧凭据；B 也不表示完整历史运行时等价。

环境继承只逐项读取 PATH / SYSTEMROOT / WINDIR / TEMP / TMP / LD_LIBRARY_PATH 六个固定名称，不遍历所有环境项或读取未选变量值。原生路由在导入前按名称拒绝 Provider、OpenAI/DeepSeek 和宿主面板凭据绑定，不读取其秘密值。

## 五字段与预期停止

沿用安全五字段：exception_type、failure_stage、primary_failure、dispatch_started、provider_request_count。阶段范围 retrieval / prompt / dispatch / provider / commit；异常类型只映射可信固定标签。不记录异常消息、堆栈文本、凭据、headers 或任意异常类名。

dispatch_started 表示进入派发边界，不是网络或计费证明；Provider 逻辑入口、HTTP 传输拦截数和实际发出请求分开。B 的失败三字段保持 null，dispatch=true、provider_request_count=0；预期 HTTP 信号和最后观察阶段在单独传输证据中记录，不伪装成原异常或已生成回复。

## A/B/C/D 判定

| 类别 | 必要依据 | 不允许的结论 |
| --- | --- | --- |
| A_PRE_HTTP_PLUGIN_EXCEPTION | 原输入/人物/场景/版本/依赖精确匹配；在 HTTP 拦截之前，从实际插件/调用链观察到安全异常类型及阶段 | 仅凭类型相同就反签原历史异常；忽略观察器自身错误 |
| B_EXPECTED_HTTP_INTERCEPT_NO_REPRODUCTION | 输入、环境、源码和隔离均核验；原生路由实际进入；唯一预期传输信号发生且 HTTP 未发送 | 已修复、模型成功、可续跑、完整生产等价 |
| C_EXACT_RECONSTRUCTION_UNVERIFIED | 输入/身份/运行时/来源/安全门/观测/收尾存在缺口或不同 | 把缺口归为原插件缺陷；猜补旧证据或默认成功 |
| D_CANDIDATE_ONLY_PRE_HTTP_FAILURE | 同输入、同运行时/SDK 和同隔离证据下，legacy 到达 B，而 candidate 出现 A | 原64故障已解释或已修复；无视新工具引入的差异 |

D 是两源比较结论，不是另一次模型执行。legacy A / candidate B 的反向差异只记录 SOURCE_DIFFERENCE_REQUIRES_CAUSAL_REVIEW，不能自动认证为原问题修复。若源码或环境不匹配、某侧 C、只有普通异常文字、或拦截证据不足，不能自动给 D；保持 C 或逐侧事实待源码审查。两源均 B 和均 C 都不解除原根因未知状态。若两源异常不同，也保留各自证据，不强行合并成同一根因。

## 原数据与状态保护

只读核验原 parent 的完整清单、Schema9、WAL、独立 journal、请求账本、五轮、失败6th、精确版本和来源。必须是已封存现场；缺失、非空 WAL、pending、版本/来源缺口时拒绝，不对原库运行 checkpoint、初始化、迁移或完成登记。

每源新空目录先建立显式合成持久化绑定，再由 SQLite Backup API 创建独立快照并核验 journal。使用新 attempt ID，原失败6th及旧标记不重置。前五轮不提交模型，不依据今天最新 revision 补签旧记录。

前后比较原文件哈希及克隆中的五轮、旧事件、记忆/历史版本、人格、情绪/关系贡献和目标等持久状态。只允许本诊断的新 attempt、必要运行生命周期和脱敏审计变化；拦截时没有模型回复，不能提交新记忆或重复累计贡献。异常收尾只处置新快照的新 attempt，不修原库。

## 停止条件

本轮收到完整 DSH 私有记录后再决定最小修复；当前不预填根因、修复资格或真实模型质量。原 28 授权保留但执行门关闭。任何类别都不自动调用模型、不扩大任务或进入其他阶段。

## 本地工程验收范围

冻结330份Python的完整本地回归实际3562 passed、0 failed/errors/skipped，1018.26秒（361项真实框架配替身，原audioop警告一项）。运行从bb1开始，至2e43结束只新增attributes、330Python哈希不变，因此只认证该冻结源码兼容性。后续两个出版测试/脚本的改动及新增Windows检出测试不补签到这个全量数字中，应单独验证并以最终交付CI另报。它仍不代表DSH原现场、真实模型或原根因修复。

本次固定工具源2e43的 [Hosted Native14](https://github.com/shfjq/NianQing/actions/runs/47258385110) 已实际SUCCESS：Windows3.12.10（job144791406367）与Linux3.12.16（job144791406812）各489 passed、0 failed/errors/skipped。本结果不等于DSH原现场、目录掉电或ACL验收；源Plugin86及最终交付CI仍按各自SHA另报。

封装软件验证补充：实际解包后的C6源码127份前后哈希一致，7份独立测试文件共346 passed、0 failed/errors/skipped，201.02秒；测试不读取文档，因此最终仅文档重封不能冒充新源码测试。最终下载器在PowerShell7.7/Linux离线夹具27/27通过，0真实模型请求、0外部下载；不等于Windows PowerShell5.1实机。 新仓库Windows检出3项通过（1.00秒）另记、不补签3562全量；当前只读复核无新阻断，77生产+3依赖/许可字节未变。出版static、公开下载及最终交付CI在封存后按固定SHA核验，实际结果由最终交接/基线提供，不预填通过或递归写自身哈希。

# M6.2 只读链路审查与反例矩阵

审查基线：`c8701e30e900bea7dd5d1fd01c98135f5bc675ee`，旧源码 `64e8cf41a62b9e7d15931202a3f9f8830fe9365d`，M6.1 诊断源码 `2d4bd579491f1cea2e05b1236fbc06c501d44d40`。审查未修改仓库、未读取生产配置或密钥、未调用任何模型/API、未触碰 DSH 原现场。

## 1. 已核实的边界

- `experiments.daily_provider_eval.harness._context()` 已经构造 AstrBot 的真实 `Context`，但其 ProviderManager 是局部占位对象。
- 原 M6 `_turn` 随后覆盖该实例的 `llm_generate`，先执行 kwargs 序列化、calls 登记、chain 检查，再调用 `NativeBackend.complete`。
- `NativeBackend.complete` 直接调用真实 `ProviderOpenAIOfficial.text_chat`。它没有执行原生 `Context.llm_generate` 路由。
- M6.1 仍在 `_turn(complete=None)` 边界以 `PreparationFinished` 停止，因此没有覆盖实际 Provider 参数准备、SDK 请求生成及 HTTPX 传输。
- AstrBot 4.29.4 的 `Context.llm_generate` 本身只进行真实 ProviderManager ID 查询、Provider 类型验证及 `text_chat` 调用；不自动执行模型工具。
- 4.29.4 `text_chat` 有外层最多十轮的 `except Exception` 密钥/错误处理，`_query` 又调用 `retry_provider_request`，OpenAI SDK 还独立有 max_retries。预期拦截信号必须是唯一 `BaseException` 哨兵，不继承 Exception/CancelledError，避免被转换或重试。

因此 M6.2 的准确说明应是：保留原 M6 观察包装器，接入真实 Context 原生方法、真实 ProviderManager 及原生 Provider/SDK，推进到非委派 HTTPX transport 边界。不能宣称 M6.1 的 Context 实例本身是 SimpleNamespace，也不能把当前隔离 Context 宣传为启动了全部生产宿主。

## 2. 最小受控差异

| 部分 | 采用方式 | 必须披露 |
| --- | --- | --- |
| 原用户输入、五轮真实回复、memory_id/revision/read receipts | 从可信 parent 只读验证后通过 SQLite Backup API 各源独立克隆 | 不从报告节选补正文，不生成 fixture 前五轮 |
| 消息事件 | 原 M6 的真实 AstrMessageEvent + 合成平台及消息结构 | 不改造成 OneBot/QQ 事件，actor/scope 必须对照 parent 原第六轮 |
| 新 attempt | 独立 UUID/event_id | 原 failed 第六轮及 started/finished 永不清除 |
| Context | 实际 AstrBot Context 实例；保持原生绑定 `llm_generate` 可追踪 | 未用 platform/conversation/history/persona manager 等依赖应隔离禁用；不是完整生产宿主启动 |
| Provider | 实际 ProviderManager + ProviderOpenAIOfficial + OpenAI SDK | 只使用代码内已知 fake credential；不读 cmd_config、真实 env key 或当前 Provider 配置 |
| 参数 | 原 M6 prompt/system_prompt/contexts 映射及 retries=1、输出≤400、无工具 | Context 会显式补 None image/audio/func_tool，语义等价但应在 receipt 登记 |
| 传输 | AsyncClient 初始化之前注入不委派的 AsyncBaseTransport | 不创建可发送的默认连接池再事后替换，不返回假模型回复 |
| HTTP 停止 | 唯一预期 BaseException 哨兵 | 不是模型失败、不是原异常、不是成功回复 |

不能为了达到 HTTP 点而调用付费 `NativeBackend.complete` 的原授权 gate 或改动其生产行为。M6.2 可以独立复用原生 Provider 构建及参数映射；其零发送权限由硬 transport + socket/DNS 双屏障限定，而不是把旧 paid allow_calls 改为 true。

## 3. 两层阻断及证据

1. Windows 原生事件循环必须在审计钩子前创建；此后测试 loopback connect、DNS 等已知调用仍应在 OS 前拒绝。
2. 子进程安装不可撤销的 Python 审计屏障，至少覆盖 connect/connect_ex、getaddrinfo/gethostbyname/gethostbyaddr、bind/sendto 等实际可用网络路径。不得保存参数、hostname、地址、headers、异常正文或堆栈。
3. 在任何原生 Provider/SDK HTTP client 构建之前，强制安装非委派 transport；拒绝未批准 mounts/proxy/transport，不能留 fallback 真连接池。
4. transport 要核验固定 POST/目的地/模型、stream=false、无 tools/functions、输出≤400、有限 body；只在私有记录保留经过验证的 JSON payload，公开元数据仅固定状态、计数、结构及哈希。
5. transport 第一次到达就保存安全记录并抛唯一哨兵；后续请求不能继续。SDK retries=0、native request_max_retries=1，同时由哨兵穿透外层十轮错误重试。
6. `transport_intercept_count=1` 和 `provider_request_count=0` 是不同事实；逻辑调用不能算实际出网、服务收到或计费证明。
7. 额外 socket/DNS 拒绝意味着异常路线被尝试，应保守归 C，而不是仍当 B 通过。

该组合证明受控 Python/HTTPX/SDK 路径不发送，不等于 Windows 内核级防火墙或抵御恶意 native DLL/另起系统进程。不得声称 OS 级隔离已经实测；不应擅自改系统防火墙或生产 QQ 设置。

## 4. 结果分类及保守优先级

环境/身份/来源/稳定输入/文件或诊断证据有缺口时优先 C。只有对应证据完整时才判断 A/B。

| 分类 | 必需证据 | 不得作出的结论 |
| --- | --- | --- |
| A_PRE_HTTP_EXCEPTION | 同稳定输入，实际插件/Context/Provider 路径出现安全类型与阶段，transport 未到达，已排除安装/观测失效 | 不能仅凭同类型就反签原异常根因；需标明 origin 为 plugin、observer、Context 或 Provider |
| B_EXPECTED_HTTP_INTERCEPT | 同稳定输入、原生路由身份、唯一有效 transport 记录、明确哨兵身份、零额外网络尝试、零真实请求、无成功回复/写入 | 不能说原故障已修复、真实模型可用、完整生产环境等价或28请求已解锁 |
| C_NOT_EXACTLY_RECONSTRUCTED | runtime/source/config 来源未知、parent/input mismatch、guard 未装好、意外网络路径、观察器/记录失败等任何缺口 | 不能把未知当没有复现，不能用 fake 资料补成完整证据 |
| D_CANDIDATE_COMPATIBILITY_OBSERVED | 两边同 parent、同稳定输入和 SDK 环境，legacy=B，而 candidate=A，差异可定位 | 只能说新版本兼容问题候选；除非有对应代码因果证明，不自动认定根因，也不关联原旧64故障 |

若 candidate 的来源/输入无法确认，不能拿 legacy=B 与 candidate=C 推导 D。若两边均 B，结论是当前真实 Provider 前链路没有复现。补充报告第12节“说明依赖了未捕获运行时状态”只是解释候选，不是排除了所有暂态、环境及路径差异后的唯一结论。

## 5. 五字段与新克隆清理

- A 才记录真实非预期异常的固定安全类型、失败阶段和原因；不得导出异常消息或堆栈。
- B 的预期哨兵放入独立 `expected_termination`/`transport_interception` 字段，五字段可保留 failure 三项 null、dispatch=true、provider_request_count=0；最后到达 provider 可在独立固定枚举记录。不把哨兵归为原故障。
- 实际 ChatService 在模型回复前主要执行 prepare/render/social.preview/bind/capture；状态贡献只在回复后的 commit_social 事务写入。无模型回复就不应产生新记忆、对话、关系、情绪或人格贡献。
- 对 BaseException 哨兵可在外层为新克隆中的新 attempt 做固定 cancelled 终态/最小 model 审计，保持旧 source64 与新源码各自 finish 签名兼容。原 failed6及原五轮所有行不动。
- 不引入新的权威 audit 类别，避免再次推进 privacy proof 水位。沿用现有 model 观察通道，但不能伪造 generated/真实模型成功标志。
- 记录生成前后原五轮、当前 memory/revision、persona/social/goal/consent 等实际 SQL 行摘要，验证没有重复累计或新内容写入。只允许明确的新 attempt/lifecycle/诊断终态差异。

## 6. 工具命名空间与旧源码

legacy 子进程 sys.path 选择旧124份业务源码时，旧 `experiments.memory_m6` 中没有 M6.2 的 native_route/network_barrier。不可把新文件写入旧树，否则破坏冻结参考。

建议建立独立工具 namespace，其 __path__ 指向已校验的当前工具目录，统一加载 native_route/network_barrier/real_chain；业务模块仍从选定 source 加载。哨兵和 guard 必须只有一次模块身份，使用同一 sentinel 对象判断；不能分别 spec_load 出两种同名 BaseException 类。candidate 与 legacy 必须独立进程、独立快照、独立私有 host root。

## 7. 对抗验收矩阵

| 反例/正常例 | 预期核验 |
| --- | --- |
| 两边正常同输入到 transport | B/B，拦截各1，真实请求均0，原异常UNKNOWN |
| 捕获快照后 kwargs serializer TypeError | A，phase prompt或dispatch依准确标记，Context/HTTP未到达 |
| Context 真实查找缺少 Provider | C setup失败，不能当原插件根因 |
| Provider payload 格式错误 | A-preHTTP并标 Provider origin；不能假称已发生HTTP |
| 哨兵被 SDK 常规except Exception截走/重试 | 测试失败；预期恰好一次transport，无普通重试日志/成功回复 |
| 人工伪造同名 ExpectedHTTPStop | 不接受为B，必须同 guard singleton 身份 |
| 备用HTTPX client/代理/mount | 构造拒绝，或意外网络尝试C，绝无默认连接池发送 |
| socket DNS/UDP/TCP路径 | 屏障在OS前拒绝，不打印原地址/域名 |
| 缺 guard / guard建于SDK client之后 | 拒绝启动，不为了诊断继续 |
| 真实环境密钥/配置诱饵 | 不访问诱饵，只有固定fake凭据，输出无headers/key |
| parent非空WAL、坏journal、未知版本或缺回执 | C，原现场不checkpoint/修复/重签 |
| 输入/actor/scope/history/revision任一不等 | C，保留明确gap，不补造前五轮 |
| candidate-only TypeError / legacy正常B | 条件完整才D；原64故障仍未知 |
| source模块缓存/不允许额外pyc | 旧124原字节、编译缓存不复制；source不符拒绝 |
| 哨兵后收尾/文件保存失败 | C，不把半份transport记录当B；部分产物隔离保留 |
| 重复输出目录、并发同输出 | O_EXCL/新目录拒绝，不能覆盖或默默清旧标记 |
| 诊断中断/进程被杀 | 原parent文件/行hash不变，新半成品隔离，真实请求0 |
| Windows/Linux/真实DSH差异 | 各自单列，Linux替身成功不补签Windows实机；真实ProviderSDK但零网络不冒充真实模型结果 |

用户最新约束是原37已用9、余28授权仍有效但技术门关闭。报告中“续跑需要新的明确授权”不覆盖该决定；不重问、不消费、不重置预算，不自动进入后续阶段。

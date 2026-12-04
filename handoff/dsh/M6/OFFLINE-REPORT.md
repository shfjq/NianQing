# M6.2 网络拦截与离线诊断验证

工具源码：`2e43e30458592e55880ef39363fe63f6a5726b37`。本文件区分计划、软件测试和 DSH 原现场；尚未取得的结果不能标为通过。实际计数与原始失败记录见 [测试报告](TEST-REPORT.md)。

## 两层网络隔离

**第一层：HTTPX 非转发传输。** 在 SDK 创建任何用于诊断的异步客户端之前安装诊断构造边界，本诊断构造的HTTPX异步客户端持有同一非转发传输，trust_env=false，不允许自定义代理、mount 或备用传输。真正的 Context → Provider → SDK 仍准备请求；到达 handle_async_request 时检查固定目标、POST、模型、max_tokens≤400、禁用 tools/stream 及有界正文。只用专用虚假凭据，不把其内容或 Authorization/header 写入证据。

合格请求被拦截后记录一次安全、无正文传输摘要，并以唯一 ExpectedHTTPStop 对象停止。传输不调用下游，不创建 HTTP 响应，不建立连接；第二次尝试、错误目标、错误凭据或畸形/过量正文属于安全拒绝，不是合格 B。实际 JSON 请求正文如需保留，仅写入新的私有诊断目录，不能进入公开 GitHub 或控制台。

**第二层：进程内 DNS/socket 审计。** 专用子进程先创建其原生事件循环，再安装不可撤销审计门；之后拒绝新 socket、connect/connect_ex、DNS、bind/sendto 等。Linux 和 Windows 均预先创建必要事件循环内部设施，随后验证数值 DNS 和新 socket 的拒绝。自检拒绝与运行中意外请求分别计数；不能用自检 2 次冒充 Provider 请求或计费。

诊断请求已在第一层停止，第二层用于阻止绕行、SDK 隐式连接和错误回退。SDK 导入与客户端创建期间也保持隔离。子进程不继承 Provider 凭据或代理环境变量，不加载生产宿主配置；ASTRBOT_ROOT 指向新私有测试目录。启动器只读取六个固定允许环境名称，不遍历未选变量值；原生路由仅按名字拒绝环境中的模型/面板凭据。未知、损坏或不能证明安装成功时拒绝执行。

这是对已固定、合作运行的 Python/AstrBot/OpenAI/HTTPX 链路的双重证据，**不是 Windows 内核防火墙、恶意 native DLL/ctypes 沙箱或管理员对抗保证**。 不覆盖其他进程、恶意原生扩展直接系统调用或预先取得的外部网络句柄；不能据此承诺“完整阻断所有外部原生网络”。对当前受控链路，任何非自检网络尝试、安全门篡改或证据缺口仍必须拒绝，不能用这些边界说明放行真实请求。不以无效 Key 代替网络隔离；即使 Key 恰好被替换，错误凭据和网络绕行也必须拒绝。

## 预期拦截不等于原故障

预期 HTTP 停止不是普通 Exception，不进入 SDK 的普通重试/错误重写循环。它通过唯一对象身份识别，不通过匹配异常文字。B 的失败三字段为 null，实际请求数为 0；HTTP 拦截次数另记为 1。没有模型响应、usage 或账单，不估算“实际费用”。

普通插件异常应由已知实际捕获点记录安全类型和阶段；guard 安装、环境、工具观察、未知输入或收尾失败属于 C，而非自动认定 A。拦截后新快照 attempt 的取消终态是本次收尾，不是原 M6 失败的新解释。

## 必须覆盖的软件反例

| 检查组 | 预期断言 |
| --- | --- |
| 正常真实 SDK 路由 | actual Context/ProviderManager/Provider 进入；一次 HTTP 硬拦截；0 网络、0 模型回复 |
| 双层门失效/篡改 | 停止并分类 C；不允许默认真实 transport 或代理回退 |
| DNS/socket 绕行 | 硬拒绝，不保存地址、参数或秘密 |
| 错误 URL/方法/模型/输出上限 | 拒绝；不能算合格 B |
| 重复调用和 SDK 重试 | 第一轮已停止；后续不允许继续，不重放新 attempt |
| 预期停止 | 不写成原异常、取消原因或生成成功 |
| RuntimeError / TypeError 受控前置故障 | 精确记录实际已知注入类型及阶段，不声称原 DSH 根因 |
| 输入/人物/场景/版本不同 | Provider 之前保守停止 C；不能猜测或补签 |
| 两源命名空间和哨兵身份 | 新工具不混进旧业务源；同一个 guard 和 stop 身份 |
| 原 parent / 五轮 / 原失败事件 | 原哈希、ID 与内容不变；每源独立 Backup API 快照 |
| 人格/关系/情绪/目标贡献 | 不重复累计，不生成新模型回复或派生认知 |
| 不支持的 Python / SDK | 在合格比较前拒绝；不把环境异常当原故障 |

已完成的局部软件检查：网络门63 passed（9.05秒）、原生路由22 passed（46.26秒）、双源实际插件链19 passed（108.72秒）、固定源码打包器49 passed（1.97秒）；均为0失败/错误/跳过，使用隔离合成数据，没有真实请求。controller v3专项87 passed（17.99秒），0失败/错误/跳过，绑定本次固定工具源码。不同运行有重叠，不累计为独立总数。冻结330份Python的本地完整回归已实际完成：3562 passed、0 failed/errors/skipped，1018.26秒，含361项真实AstrBot框架配替身测试，只有原audioop弃用警告；330份Python前后哈希一致。最终源Native14两平台各489通过；Plugin86、实际封装和DSH原现场仍待实际记录，不预填通过。

## 三种环境分别记录

1. Codex 本地固定 Python / SDK 软件测试：合成数据、合成替身 parent，仅证明工具机制；不冒充原五轮真实回复。逐源 B 只表示该软件素材到了拦截；parent 未核验、gaps 或已知原 Windows/Python/SQLite 未还原时，正式总结果仍为 C / SOFTWARE_TEST_ONLY。
2. GitHub Hosted Windows/Linux CI：原生运行时、隔离合成数据库；不等于 DSH 设备、真实 SSD 或断电验收。
3. DSH 原 Windows + 原 M6 parent：当前 `PENDING_DSH_NATIVE_CHAIN_DIAGNOSTIC`。只有实际执行并反馈完整私有证据后才能报告其 A/B/C/D，不预填结果。

软件下载阶段可以访问固定公开 GitHub HTTPS；上述“零网络”只描述已安装隔离门的诊断子进程，不能把下载 HTTP 计成 DeepSeek 调用，也不能说整次软件获取完全没有网络活动。

## 公开与私有材料

公开包只含必要源码、固定来源映射、测试和说明，无原数据库、WAL/journal、真实五轮回复、Provider 配置、真实 Key、无关盲评答案或保留测试集。原旧包和历史代码由固定 Commit 保留。

私有输出应保留实际输入、MemoryStore 读取、精确版本/依赖、原参数序列化、传输请求正文、传输无正文摘要、各源五字段、环境/源码摘要、状态前后核验和控制标记。完整异常消息、堆栈文本、headers 和真实密钥始终不记录。传输正文是待发送请求的本地证据，不是“已披露给模型”。

测试过程中产生的合成 pytest 失败堆栈可作为软件失败记录保留，必须与真实诊断输出分开，不把合成故障注入当真实原故障。

## 实际输出结构

新输出顶层保存 `runtime.json`、`parent-verification.json`、`source-verification.json`、`verified-business-source/`、`control/diagnostic.started.json`、`control/diagnostic.finished.json`、`legacy/`、`candidate/` 和 `summary.json`。每源包含私有 `host/`、新 `state/` 数据库/journal、`snapshot-verification.json`，以及 `diagnostic/` 内以下实际文件：

- `attempt.private.json`：原五轮真实材料继承、新第六轮、实际参数和逐轮记录。
- `input-evidence-comparison.json`、`state-comparison.json`：输入/身份、旧事件及持久认知状态的前后对照。
- `transport-receipt.json`、`native-route-receipt.json`：无正文/headers 的门、路由和运行时证据。
- `diagnosis.json`：逐源五字段、分类及来源/状态验证。
- `blocked-http-payload.private.json`：只有确实到达拦截并取得合格正文时保存，不在缺失时补造。

早期环境/构造失败可能只有 `setup-unverified.json` 和 `setup-safe-diagnostic.json`；后者只有固定安全异常类型与setup阶段，不含消息或栈，也不标成原插件异常。缺失文件是诊断事实，不能为使清单完整而生成假内容。

## 工具检查点修正与结果绑定

旧工具ccf的打包合同对新增已知运行时/历史依赖标识缺少精确预期，42通过/3安全拒绝的原记录已保留；只补齐两字段和四项拒绝负例后，最终工具bb1的打包器49通过（1.97秒）。不是运行链路放宽或原M6根因修复。旧全量人工中断无完整JUnit，不能拿中断输出推算测试数量；新冻结330Python完整回归已取得3562通过/0失败错误跳过结果，后续出版与检出测试单列。

## Windows精确来源字节的检出修正

此前bb1源码的Hosted Native13 Linux实际489项全通过，Windows实际445通过、4失败、40错误、0跳过（共489）；旧ccf Native12 Linux为482通过、3失败、0错误/跳过（共485），Windows为438通过、7失败、40错误、0跳过（共485）。原run/job/annotations保留；Windows已取得的错误显示 M62_FROZEN_SOURCE_CHANGED；Linux真实Git检出模拟精确复现四个原断言：两个controller归档提取、两个builder叶节点核验。它不冒充取得远端完整JUnit。

在Linux上用真实Git clone、core.autocrlf=true/core.eol=crlf模拟Windows检出，确认ZIP二进制字节不变，但两份source-map JSON仅因LF→CRLF转换而改变摘要；原始四个精确字节检查实际4失败。加入仅针对两份map的 `.gitattributes -text` 后，map检出字节与Git blob精确一致，124/99叶节点全部核验，3项修复合同检查通过（0.45秒）。这是Git检出实验，不是原生Windows或DSH实机通过。没有改map内容、ZIP、固定SHA或降低hash核验。

最终工具源码改为 `2e43e30458592e55880ef39363fe63f6a5726b37`，相对bb1仅新增该attributes规则，330份Python逐字节不变。完整回归已由bb1启动、至2e43结束，330Python前后不变，实际3562通过/0失败错误跳过（1018.26秒）；只报冻结源码兼容，不补签后续出版代码和新增检出测试。最终源Native14已实际通过，不能沿用前两次失败替代本次结果。该Windows工具检出问题不是原M6第六轮根因，不解锁28请求。

封装软件验证补充：实际解包后的C6源码127份前后哈希一致，7份独立测试文件共346 passed、0 failed/errors/skipped，201.02秒；测试不读取文档，因此最终仅文档重封不能冒充新源码测试。最终下载器在PowerShell7.7/Linux离线夹具27/27通过，0真实模型请求、0外部下载；不等于Windows PowerShell5.1实机。 新仓库Windows检出3项通过（1.00秒）另记、不补签3562全量；当前只读复核无新阻断，77生产+3依赖/许可字节未变。出版static、公开下载及最终交付CI在封存后按固定SHA核验，实际结果由最终交接/基线提供，不预填通过或递归写自身哈希。

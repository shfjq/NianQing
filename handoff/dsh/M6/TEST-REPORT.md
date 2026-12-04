# M6.2 测试报告

**工具源码：`2e43e30458592e55880ef39363fe63f6a5726b37`。源码已固定；以下局部结果已实际取得，冻结330份Python的本地完整回归已实际完成：3562 passed、0 failed/errors/skipped，1018.26秒，含361项真实AstrBot框架配替身测试，只有原audioop弃用警告；330份Python前后哈希一致。最终源Native14两平台各489项已实际通过；Plugin86及后续交付核验仍待结果，不预填通过。** 业务保持 v0.6.0a41 / Schema9；原故障类型仍 UNKNOWN，paid 门关闭。本次真实请求上限 0，原剩余28授权未消耗。

## 测试范围与真实结果

| 范围 | 实际结果 | 证据/限制 |
| --- | --- | --- |
| HTTPX 非转发传输与 DNS/socket 审计门 | 63 passed，0 failed/errors/skipped，9.05秒 | 仅合成输入，预期停止与安全违规分开；不应发生实际 HTTP |
| 实际 Context/ProviderManager/Provider/SDK 路由 | 22 passed，0 failed/errors/skipped，46.26秒 | 使用专用虚假凭据，不加载生产配置 |
| 双业务源的原第六轮软件链路与 A/B/C/D | 19 passed，0 failed/errors/skipped，108.72秒 | 单元素材明确是合成替身 parent，不冒充 DSH 原五轮 |
| CLI、源码归档与异常输出安全 | 87 passed，0 failed/errors/skipped，17.99秒 | 缺失、篡改、预算、环境、取消及收尾均需断言 |
| 固定源码归档/打包器 | 49 passed，0 failed/errors/skipped，1.97秒 | 本地合成Git/staging，不是最终发布包或实机验收 |
| 专项合计 | 未另作无重复合计 | 上述专项互有重叠，与完整回归重叠，不能相加 |
| 完整业务回归（冻结330Python） | 3562 passed、0 failed/errors/skipped，1018.26秒 | 361框架集成，330Python前后哈希一致；后续出版测试/脚本及新增检出测试另行验证 |
| Hosted Windows / Linux 原生 CI | 最终2e43 [Native #14](https://github.com/shfjq/NianQing/actions/runs/47258385110) SUCCESS；Windows3.12.10、Linux3.12.16各489 passed、0 failed/errors/skipped | job144791406367 / job144791406812；合成运行，不是DSH现场/SSD/掉电/ACL |
| 实际解包源码子集 | 7份测试文件346 passed、0 failed/errors/skipped，201.02秒 | C6的127源文件测试前后SHA不变，测试不读docs；不是整仓库/DSH原现场 |
| 下载器/ZIP拒绝测试 | 最终C6 Get在PowerShell7.7/Linux离线27/27 PASSED；0真实模型、0外部下载 | 独立摘要、路径、旧格式/旧授权与反例拒绝；出版static检查在最终封存后另记基线，不预填数量 |
| 固定公开Commit实际HTTPS获取 | 发布后按固定交付SHA核验，实际结果见最终交接与公开基线 | 封存时尚未执行，不预填通过；只下载/核验/提取，不执行模型 |
| DSH 原M6 parent的本次原生链路 | PENDING_DSH_NATIVE_CHAIN_DIAGNOSTIC | 尚无本次私有原始资料，不预填 A/B/C/D |

最终封存时只用实际 XML、退出码、源码摘要和 GitHub run 结果替换对应格。未执行应明确标为未执行；不得将 M6.1 的 3318/302/249/20 等历史数字搬作 M6.2 结果。软件测试的模拟/合成范围、Hosted 原生、DSH 实机和真实模型必须分开。

## 不可改写的既有事实

M6.1 DSH 报告原 parent verified=true、gaps=[]，原五回复四抽取和失败6th保留；10个原文件前后哈希不变。旧源与 C2 的派发前输入匹配，均 NO_REPRODUCTION、dispatch=true、真实请求数0，原异常仍 UNKNOWN。它没有证明真实 Provider 路由已执行或原问题已修复。

原 M6 总37、已9、剩28的授权和既有源/交付身份保留。新工具、下载、测试和 CI 不能增加或重置额度。本次到达 HTTP 传输只记录拦截，不保存真实响应或假装 Token usage/费用可测。

## 重点安全断言

- 拦截在客户端构造时已安装，网络审计不可撤销，自检与运行期违规分别计数。
- 专用无效凭据、固定 Provider/模型，不从环境或真实配置取得 Key；不保存 headers、异常消息、堆栈或任意类型名。
- 预期唯一 BaseException 停止不会被普通 SDK 重试转换成原故障，也不生成伪造模型响应。
- A/B/C/D 前必须核对实际人物/场景、MemoryStore 来源和精确版本、历史与实际输入；缺口拒绝，不以当前最新 revision 补签过去。
- 每源独立快照和新 attempt；原parent/失败6th/五轮不改，前五轮不调用模型。
- 源码与 SDK 摘要、克隆的记忆/关系/情绪/人格/目标等状态前后核验；不重复累计历史影响。
- 无 Schema 迁移、生产行为/人格/QQ/Trusted Checkpoint 修改，fusion/rank/compact/正式恢复不启用。

## 旧工具检查点的真实拒绝与中断

前期工具检查点 `ccf3686d3ab739895500d521007d35077b75acfc` 的 plan 新增 `original_runtime` 和 `historical_openai_httpx_identity` 后，打包器精确预期尚未同步。专项 `/tmp/m62-builder-contract-drift.xml` / `.txt` 实际 **42 passed、3 failed，1.62秒**；三项均为严格合同的安全拒绝 `M62_PACKAGE_PLAN_BUDGET_REFUSED`，没有正式包产生、没有真实请求。该标签不能解释为用户28额度失效，也不是原M6或C2业务插件根因。

ccf→bb1这一步只修改 `scripts/build_m62_handoff.py` 的精确两字段合同和 `tests/test_m62_package_builder.py` 的四个负例；最终2e43再仅新增两map的attributes规则。没有放宽预算、来源或权限。`m62-builder-contract-final.xml` / `.txt` 实际 **49 passed、0 failed/errors/skipped，1.97秒**。四个运行模块及77份生产文件在两个工具检查点间逐字节不变，旧45项结果仍保留为早期局部记录，不能冒充本次最终49项。

旧ccf本地全量状态为 **MANUALLY_INTERRUPTED_NOT_COMPLETED，exit143**：为修正已证实的打包合同缺口主动中断，SIGINT造成async夹具收尾E，随后只停止本轮pytest进程。`m62-full-interrupted.txt`、其源码冻结和`m62-full-interruption.json`保留；没有完整JUnit，**不推算全量通过/失败/跳过数，不将该收尾E认作产品缺陷**。新bb1工具源码已独立完成冻结330Python完整回归，3562项通过、0失败/错误/跳过；结束时2e43仅新增attributes、330Python未变，不补签后续新增测试/出版代码。

旧ccf的 [Plugin CI #84](https://github.com/shfjq/NianQing/actions/runs/47255798542) 已实际失败：3558 tests、3554 passed、3 failed、0 errors、1 skipped；三项失败同打包器精确合同缺口，原annotations检查144782656729保留。bb1的 [Plugin CI #85](https://github.com/shfjq/NianQing/actions/runs/47256782456) 已实际SUCCESS：共3562项，3561 passed、0 failed/errors、1 skipped，job144785933263；与本地3562全通过分开记录，不补签最终2e43的Plugin86。[Native CI #12](https://github.com/shfjq/NianQing/actions/runs/47255798544) / [#13](https://github.com/shfjq/NianQing/actions/runs/47256782461) 的平台失败计数及Git检出实验另列，原始结果不补签最终源。最终2e43的 [Native #14](https://github.com/shfjq/NianQing/actions/runs/47258385110) 已实际SUCCESS（两平台各489项）；[Plugin #86](https://github.com/shfjq/NianQing/actions/runs/47258385048) 仍在执行，不预填通过；最终外发交付Commit的CI在发布后另按固定SHA核验，实际结果见最终交接/基线，不在本文件自引用。

## 失败记录必须保留

首次测试失败、夹具错误、构造/序列化错误、超时和 CI 失败均单独保存，修复后新运行另记。本轮已保留冷SDK导入11失败、错误原始来源映射1失败、跨字段证据不一致/总体分类和已知运行时不匹配的红测试，以及环境值遍历拒绝等原始记录；修正后结果绑定各自实际源码，不抹去初版失败。不能删除失败检查、修改原黄金答案、跳过安全测试或反复无改动重跑来制造全绿。

受控 RuntimeError/TypeError 注入只证明观察器能识别已知软件异常，并不证明原 M6 原因。合成 pytest 堆栈是测试失败证据，与真实诊断严禁记录异常消息/堆栈的约束分开；公开证据不包含 DSH 私有 DB、原完整回复或上下文。

## 当前未完成结论

原始异常唯一根因、修复资格及 M6 连续20轮质量均未验收。本次工程和 CI 即使通过，也只能交付合格诊断工具；须 DSH 返回完整私有证据再决定最小修复。B、C 或退出码0不得标为原故障修复成功。

传输后没有响应，因此本轮不验收模型事实遵循/自然度、回复后处理、记忆提取提交和真实 QQ 投递；也不将 HTTPX 请求正文存在当作正文已经发送给模型。

## 总体范围和缺口回归

软件测试明确验证：逐源两侧B并不自动给总体B；parent未核验、gaps、非原Windows或已知Python/SQLite不匹配时必须总体C。summary/finished/CLI统一scope，不得由顶层摘要绕过。原历史OpenAI/HTTPX未记录，不能补签；本次七项源码摘要仅作当前两源严格比较。

实际付费NativeBackend授权/预留钩子没有在此虚假凭据路由运行，本轮不验收该层；原技术门不变。真实模型请求/回复、post-reply提取及正式发送仍未测试。

## 网络保证不能越界

63项网络门测试与真实SDK链路检查针对固定合作Python进程及目标异步HTTPX客户端，不认证Windows内核、其他进程、恶意native DLL/ctypes直接调用或预存外部网络句柄的全系统隔离。不能把“软件测试覆盖”写成“完整阻断所有原生网络”。当前受控链路仍以0真实请求为硬要求，非自检网络尝试、篡改或证据不全即拒绝，不会据边界说明自动降级。

## Windows精确来源字节的检出修正

此前bb1源码的Hosted Native13 Linux实际489项全通过，Windows实际445通过、4失败、40错误、0跳过（共489）；旧ccf Native12 Linux为482通过、3失败、0错误/跳过（共485），Windows为438通过、7失败、40错误、0跳过（共485）。原run/job/annotations保留；Windows已取得的错误显示 M62_FROZEN_SOURCE_CHANGED；Linux真实Git检出模拟精确复现四个原断言：两个controller归档提取、两个builder叶节点核验。它不冒充取得远端完整JUnit。

在Linux上用真实Git clone、core.autocrlf=true/core.eol=crlf模拟Windows检出，确认ZIP二进制字节不变，但两份source-map JSON仅因LF→CRLF转换而改变摘要；原始四个精确字节检查实际4失败。加入仅针对两份map的 `.gitattributes -text` 后，map检出字节与Git blob精确一致，124/99叶节点全部核验，3项修复合同检查通过（0.45秒）。这是Git检出实验，不是原生Windows或DSH实机通过。没有改map内容、ZIP、固定SHA或降低hash核验。

最终工具源码改为 `2e43e30458592e55880ef39363fe63f6a5726b37`，相对bb1仅新增该attributes规则，330份Python逐字节不变。完整回归已由bb1启动、至2e43结束，330Python前后不变，实际3562通过/0失败错误跳过（1018.26秒）；只报冻结源码兼容，不补签后续出版代码和新增检出测试。最终源Native14已实际通过，不能沿用前两次失败替代本次结果。该Windows工具检出问题不是原M6第六轮根因，不解锁28请求。

## 最终封存前已取得的独立结果

实际解包后的C6源码127份前后哈希一致，7份独立测试文件共346 passed、0 failed/errors/skipped，201.02秒；测试不读取文档，因此最终仅文档重封不能冒充新源码测试。最终下载器在PowerShell7.7/Linux离线夹具27/27通过，0真实模型请求、0外部下载；不等于Windows PowerShell5.1实机。 `m62-c6-package-sdk.{xml,txt}`、其verification及`m62-powershell-c6-27/summary.json`保留实际结果。新的仓库Windows检出回归3 passed（1.00秒）独立记录，不纳入冻结330源码的3562全量；早期Linux Git语义暂存3 passed（0.45秒）也保留，两个运行不混写或累加。

最终只读复核`m62-final-readonly-review.{json,md}`针对当前controller与C6工具源，77生产文件及3份依赖/许可文件未变，未发现本声明的零请求诊断范围内新阻断项；旧审查报告单独保留，不用旧controller摘要补签。它不是DSH执行、模型或硬件验收。

出版static检查在最终封存后另记基线；公开下载和最终交付CI在封存前尚未执行，发布后按固定交付SHA核验，实际结果见最终交接/公开基线。不要把这些未来结果或文件自身摘要填回文档造成递归重封，也不要预填未执行数量。

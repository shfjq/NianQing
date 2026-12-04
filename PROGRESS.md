# 念晴开发进度

## 2026-12-04 · M6.2 原生调用链零网络诊断交付，等待 DSH 原现场结果

补充M6.1报告确认两源均NO_REPRODUCTION，原parent已核验、gaps为空、五次真实回复及四次真实抽取、旧失败第六轮和十份原文件均保留。**原异常仍UNKNOWN，M6.1不能标为原故障修复成功。** 本次停止扩大普通窗口重放，新增[实际Context/Provider/SDK链路诊断](docs/memory-v2/M6.2-native-zero-diagnosis.md)，工具源码固定 **2e43e30458592e55880ef39363fe63f6a5726b37**；旧64业务源124文件、C2业务源99文件独立冻结，不用fixture补写原五轮。

专用子进程先安装DNS/socket审计门，在HTTPX构造时绑定非转发传输；保留原M6消息、MemoryStore、ChatService和观察包装器，再进入实际AstrBot4.29.4 Context、ProviderManager、Provider及OpenAI SDK。只用虚假凭据及私有宿主根，不读生产Key/配置、不自动重试或生成伪响应。新增原生Context路由、未运行付费NativeBackend授权预留钩子和实例级fail-fast均是明确记录的受控差异，不认证完整生产宿主/付费层或Windows内核沙箱。

每源独立Backup API快照、新attempt，原parent只读、旧失败不重置；认知表及原事件前后核验。五字段诊断不含异常消息、堆栈、凭据或私人正文。A/B/C/D按证据区分，预期HTTP停止不是原异常。parent缺口或原Windows/Python3.12.10/SQLite3.49.1不匹配时，总分类必须C，不能由某一侧B绕过；历史未记录的SDK版本保持未知，不补签。

本地冻结330份Python完整回归实际 **3562 passed、0 failed/errors/skipped，1018.26秒**，其中361项在真实AstrBot集成目录；开始bb1、结束2e43仅新增attributes，330源码摘要不变。实际解包子集 **346 passed、0 failed/errors/skipped，201.02秒**，127源文件前后不变；计数不相加。最终工具源Hosted Windows3.12.10/Linux3.12.16原生各 **489 passed、0 failed/errors/skipped**。初期plan/打包合同漂移及Windows Git换行失败均保留；仅同步严格合同并对两份map加`-text`，不降低hash或权限。后续交付测试/脚本及新增检出测试另行验证，最终交付CI按实际SHA核验，不补签到先前全量。

[handoff/dsh/M6](handoff/dsh/M6/README.md)升级为format4，十份材料、双历史源码参考、独立下载器均按完整交付SHA获取/核验/新目录解压，用户不搬运文件。PowerShell7.7/Linux最终下载器离线 **27/27**，不是Windows5.1实机。原始红绿、CI、冻结和审查见[本轮证据](docs/memory-v2/baselines/M6.2/README.md)；公开获取和最终交付CI在提交后核验，不制造自引用。

当前 **PENDING_DSH_NATIVE_CHAIN_DIAGNOSTIC / ROOT_NOT_QUALIFIED**。本阶段预算和真实模型调用均 **0**；原37已9余28（15聊天＋13抽取）授权有效，技术门保持关闭。DSH仅plan/diagnose并直接返回私有证据后停止，不重跑五轮或自动续跑。业务v0.6.0a41/Schema9，77份生产文件及额外3份依赖/许可与基线同字节；人格/关系/情绪、QQ边界、fusion/rank/compact/正式恢复及Trusted Checkpoint不变。原根因、实机/ACL/物理掉电/SSD与所有后续计划保留，本轮完成后停止。

## 2026-12-03 · M6.1 原现场诊断检查点，恢复尚未完成

原 M6 第六轮的异常类型仍无法由两份 Markdown 唯一确定。已审查固定旧源码、实际服务链路及六消息/三问答结构，增加五字段脱敏诊断、首要失败保留、真实请求计数与逻辑回调分离；只读原 parent 核验、SQLite Backup API 双快照及固定旧/新源码零网络重放均已实现。不会用替身回复或报告节选补成原五轮真实历史。原失败事件、标记及已有版本不重置。完整[调查与边界](docs/memory-v2/M6.1-fault-diagnosis.md)和[DSH交接](handoff/dsh/M6/README.md)提供进一步取证路径。

修正源码固定 **2d4bd579491f1cea2e05b1236fbc06c501d44d40**，业务仍 **v0.6.0a41 / Schema9**。首次中间源20e3全量实际3315通过、1失败，暴露新增观测类别推进隐私证明水位；已改为既有model审计的固定五字段envelope，原终态同事务最后写入，原proof/reconciliation/journal规则不改，也不删改旧日志。完整本地3318通过/0失败/0跳过（844.19秒），361框架测试，320Python前后哈希一致；源CI#82为3317通过/1跳过/0失败，两平台原生各249通过。实际解包子集302通过、容器11通过、PowerShell7.7/Linux最终20/20。两份后续Python改动只限交付脚本/测试，单独重核，不重复累加。完整回归及最终交付校验以[证据](docs/memory-v2/baselines/M6.1/README.md)实际记录为准。

本次包为 **diagnostic-only / 0 API请求**。剩余28请求授权继续有效（37已用9，15聊天＋13抽取），技术资格未满足，付费run在配置/Provider加载前硬拒绝，没有force；不重跑前五轮、不重新计算人格/关系/情绪，不自动续跑。Codex真实请求0。须DSH使用固定交付Commit直接获取，运行本地原现场离线诊断后停止。当前 **PENDING_DSH_EXACT_PARENT_RECORD / ROOT_NOT_QUALIFIED**，不能宣称原根因已修复、M6.1完成或真实连续20轮验收通过。

生产strict、来源/历史安全门、QQ容器边界、fusion/rank/compact/正式恢复关闭状态及Trusted Checkpoint协议不变；Windows目录持久化、ACL、物理掉电和SSD真实验收继续保留。所有其它计划保留，不启动下一阶段。


## 2026-12-03 · M6 Windows 原生持久化契约与固定零调用交付

针对f348交付Windows父目录open/fsync失败，正式新增不可变JournalPersistence能力/策略契约，区分文件fsync、独占创建、不覆盖初次发布、完整原子替换与目录持久化。POSIX原link/replace+目录fsync保留、错误不降级；Windows用原生rename/replace，**目录屏障缺失明确记录，生产默认strict在SQL/文件副作用前拒绝**。仅全新空目录的一份精确合成库/default journal可显式绑定测试策略，非Settings/环境/全局生产开关，不把0o600当Windows ACL证明。旧失败现场和未绑定journal不自动清除或重绑。

M6按Schema9、WAL、journal绑定、平台策略和初始化分项诊断；失败只读检查、不完整封存、不覆盖primary_failure，不再把目录能力问题统称Schema不兼容。原生产_make_storage只是依赖入口；memory/人格/QQ/Schema迁移/恢复及fusion/rank/compact不改。隔离测试沿用本机宿主Storage类型，计划内重启复用精确token。对话语料和37/400授权不改，环境合同另记指纹。

固定运行源码**64e8cf41a62b9e7d15931202a3f9f8830fe9365d**；最终本地完整回归**3103 passed、0 failed、0 skipped（750.67秒）**，309份Python前后摘要一致。真实Hosted原生CI run47102810847 Windows3.12.10/Linux3.12.16各**35 passed、0 failed/skip**；其中Windows默认strict验证拒绝，显式合成初始化通过，不等于生产可用。Windows5个夹具失败及原始栈保留，原生loop在审计前创建后仍严格拒绝connect/DNS；没有放宽业务安全门。完整Plugin checks #78源64独立失败仅知exit1，保留原记录并补有界JUnit诊断；后续实际状态单列，不能抹去失败或先猜根因。

DSH固定交付**227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc**：[handoff/dsh/M6](handoff/dsh/M6/README.md)，format2清单+平台限制+测试报告+ZIP+下载器+全摘要。124源文件原字节、132包文件、805610字节，不含无关盲评答案/保留集/数据库/凭据；实际解包241专项通过，容器7、PowerShell7.7/Linux离线17/17及真实公开HTTPS获取/校验/提取通过，均无模型。随后Python只改两个交付测试文件并各自重核。完整[契约](docs/memory-v2/M6-windows-persistence.md)与[原始证据](docs/memory-v2/baselines/M6-windows/README.md)保留范围和未验项。

**本次只交DSH零调用Windows预检，完成后停止**。旧37次授权不因下载/新目录重置，Codex真实调用0；不启动dsh_once/run，不把HostedCI/进程退出当作实机/目录持久化/物理掉电/ACL通过。继续等待DSH完整原始记录，Windows/SSD及所有后续计划保留。

## 2026-12-03 · DSH 交付规范固定入库，M6 公开自动获取

用户正式要求所有实机交付统一 `handoff/dsh/<任务编号>/`，已写入根AGENTS及[统一入口](handoff/dsh/README.md)，以后沿用。M6已整理README、manifest、SHA256SUMS、package.zip和Get-M6.ps1，源码Commit固定`a17df3eedabaf4130f8bd4c2000b11137729f05f`，交付Commit按实际推送另外提供。下载器按完整Commit自动获取、先独立核验清单再核验所有文件，安全解压到新目录并保存回执；不使用漂移main链接、临时沙盒作为唯一入口、未经校验的远程执行或用户搬运文件。

新公开容器1,060,261字节，172文件/162源文件，源字节逐一匹配原Commit，去掉无关M4盲评答案/holdout/APK/旧压缩包；原9MB临时包与原封存/历史保留。没有重写旧答案或宣称既有公开历史恢复为未公开。公开检查未发现真实凭据、私人数据、生产数据库或运行journal。必要子集不是整仓库，实际解包后的M6/Provider专项**206 passed、0 failed、0 skipped（121.25秒）**，容器专项7通过，PowerShell7.7/Linux模拟下载+真实.NET提取14/14通过；初版BOM比较缺陷及测试作用域问题的记录均保留。不是Windows5.1或真实模型验收，本轮未重跑全量；原源码3061及Actions#71通过按历史范围记录。

37次授权仍仅DSH：20聊天+17抽取、单次400、flash、无重试/probe/91次。重新下载不重置额度，Codex真实请求0。先过Windows零调用预检，journal目录持久化失败停止不放宽；真实四维仍PENDING_DSH_RESULT。生产代码/人格/数据库/Schema/QQ/关闭开关均未改。DSH直接执行和返回记录，不让用户充当搬运工，运行记录不自动提交公开仓库。完整[交付报告](docs/memory-v2/M6-public-handoff.md)及[固定目录](handoff/dsh/M6/README.md)提供执行与停止规则。推送后按固定Commit核验公开下载和CI真实状态；完成即停止，所有后续阶段保留。

## 2026-12-03 · M6 最小方案获授权，交接 DSH Windows 一次性执行

用户明确授权**仅由DSH执行2×10轮、最多37次总请求（20聊天+17真实记忆抽取）、单次最大400输出Token、仅deepseek-flash、无重试/额外probe**。Codex负责云端代码及结果审查，本轮真实模型/QQ请求0；真实结果为`PENDING_DSH_RESULT`，不预填事实、人格连续、自然度或记忆更新评分。先前准备提交`10b3083`与远端main一致、Actions[#70](https://github.com/shfjq/NianQing/actions/runs/47080573117)实际成功已核验。业务仍v0.6.0a41/Schema9，生产人格、数据库、QQ与开关均未改。

新增本次专属非秘密授权材料及[DSH操作清单](docs/memory-v2/M6-DSH-handoff.md)。原默认关闭Profile不变，91次推荐方案没有授权。独立`dsh_once`只在Windows/Python3.12及原AstrBot4.29.4进入，固定37/400/flash/语料指纹/授权引用与输出路径；任何模型请求前永久独占登记started，重复/并发/崩溃后重跑拒绝，finished只记退出不认定质量。登记只是同一工作区的协作防误用，不能抵抗复制/手工删标记/跨域回滚，授权总量不因换目录重置。仍由原NativeBackend逐请求预留、限额和阻断未知重试。

原生4.29.4本来已设置SDK重试0；本轮只在隔离实例显式设定并核验该契约，增加保留原SDK与HTTPX对象的离线传输反例，不声称此前发生了重复发送。Windows预检必须先零调用`prepare`达到PREPARED_ONLY；现有privacy_journal目录open/fsync兼容仍未实机验证、未在本轮改造，拒绝时不得绕过持久化或发模型探针。准备参考与真实run分目录，新建两个空白合成库，不导入原首轮快照。

一次性入口专项54项通过；原生传输/Provider与M6入口兼容联合125项通过（含5项新增），均是测试替身/无网络检查。最终完整回归**3061 passed、0 failed、0 skipped（706.75秒）**，新增59项已包含，不与专项重复相加；352项位于真实AstrBot框架集成目录。304份Python前后冻结一致，原97份受保护输入不变，唯一独立Backend改动已单列；Ruff/格式通过，仅原audioop警告。早期sandbox线程超时及后续诊断保留，不当作模型失败或Windows通过。M6真实四维质量、usage、费用与Windows运行仍待DSH回传单个完整ZIP后审查。包与实测边界见[本次机器记录](docs/memory-v2/baselines/M6-DSH/verification.json)。完成本次交接后停止，不代DSH执行或扩大91次方案；所有后续阶段保留。

## 2026-12-03 · M6 真实连续对话与长期记忆验收准备

起始本地/远端`fdc84e4`及Actions#69成功已核验，工作区原干净。业务保持**v0.6.0a41 / Schema9 / AstrBot4.29.4**。用户报告M5八次真实末轮均COMPLETED；本轮不重评其答卷，也不把fixture前置算作真实连续对话。**M6真实模型请求0，调用尚未授权。**

新增独立`experiments.memory_m6`，复用真实main/ChatService/MemoryStore、AstrBot原生Provider与D2门，不改生产。最小2×10=20聊天轮，另17次可触发真实记忆抽取，共37请求；推荐4×12=48轮+43抽取，共91请求。每次最大输出400，合计14800/36400。不能把20/48聊天轮误作总请求数；抽取也必须真实，不能以固定空JSON省请求。两档有独立语料与授权指纹，旧M5授权不可复用，默认禁调用、无probe/pro/自动重试。

真实运行时同一序列使用同一独立数据路径，计划重启后重开同库；保留每轮实际模型参数、先前真实且仍获准的回复、准确读取版本、写入/更正版本、来源和人格/社会投影。提交后的最终文本再次用原delivery证明验证，安全撤回不当COMPLETED。每轮失败、抽取异常或未知后停止，不把规则fallback提交冒充模型抽取成功。事实/人格连续/自然度/记忆更新四维分开，全部未评。默认自然聊天不保证自动建立C3事件图，空图如实记未观察；关闭自主活动不验人格成长。

零调用准备只到各序列首轮实际Provider提交边界，未来行均未执行、没有虚构助手回复。最终2/4个隔离Schema9库在进程退出后完整性和逐文件hash通过；首版误hash临时WAL/SHM问题已留原包并修复：writer停止后严格TRUNCATE(0,0,0)/integrity，只有匹配临时文件排除，主DB/journal仍封存；不当作生产恢复或断电保证。实际准备校准后输入规划：最小24404/52143/128091、推荐60895/130661/321161 Token（低/点/高是假设，非实测或硬界），没有即时费用结论，不需要新服务/硬件。

检查点`0e4b582`保存；统一专项**56 passed、0 failed/0 skipped（68.65秒）**，包含29入口/封存、16真实框架配明确替身、11预算检查；旧黄金答案没有改动。301份Python已冻结、98份生产及既有Provider/M5输入逐字节保持，Ruff/格式通过。最终完整回归**3002 passed、0 failed、0 skipped（675.49秒）**，其中352项在真实AstrBot框架集成目录；新增56项已包含，不与专项重复相加。完整前后301份源码、98份受保护输入一致，只有原audioop弃用警告。原始JUnit与范围见[机器记录](docs/memory-v2/baselines/M6/verification.json)，推送后另核验真实CI，不以本地通过代替远端。中间测试对齐错误和首版封存问题均保留。

[完整M6方案与预算](docs/memory-v2/M6-preparation.md)、[执行入口](experiments/memory_m6/README.md)和[准备证据](docs/memory-v2/baselines/M6/README.md)提供具体场景及准入边界。普通历史可能被D2合法过滤，不强补；脱窗需区分实际长期写入/读取、近期逐字或语义污染，结构状态不能自动计模型质量通过。生产人格/数据/QQ、Schema和fusion/rank/compact/正式恢复均不改；本轮交付后停止等待计划选择及明确真实调用授权，所有后续规划保留。

## 2026-12-03 · M5 CI #67 原始证据分析与恢复测试夹具隔离

用户提供的原`python31216-test-evidence.zip`已读取，SHA-256与GitHub摘要完全相同。#67真实结果为**2937 passed、1 failed、1 skipped**；唯一失败在`failed_activity_with_extra_goal_basis`的第14次合成聊天（index12），尚未调用backup/restore。后续9项历史专项全部通过，但不是原节点重测；216次接受、14次预期拒绝均属于其故障注入，不能据此给原失败定因。原ZIP/XML/诊断均不改写，见[调查报告](docs/memory-v2/M5-CI67-investigation.md)和[原证据校验](docs/memory-v2/baselines/M5-ci67/evidence-verification.json)。旧14条Windows清单已在前轮核对，无需重发。

已确证夹具把16条独立目标素材串成六轮连续聊天，读账本增长到677条边，并无条件期待每次生成成功。受控260ms停顿在原250ms门下产生同一准备失败，实际恢复API未执行；这证明不必要的历史/预算耦合，不能倒推#67一定发生GC或该停顿。原现场具体拒绝分支未记录，继续保留未定。#68同Python代码、仅文档不同而通过，也不能充当修复证明。

最小修改仅限该helper的16条独立B素材，局部context_turns=0后自动恢复原6；真实ChatService、来源/版本、辅助输入、目标和任务执行及所有恢复删除断言保留。零轮合成批次不保留聊天正文，但原始素材、来源与版本凭证实际存在；不动真实数据，不修改全局Runtime或生产默认。新增7项检查完整来源、异常/取消恢复、正常历史及预算/撤源拒绝。CI主全量首次运行增加已有只读观察器，原事后9项诊断继续保留，不再混称其范围。

检查点`c2b209f`已保存；专项**65 passed、0 failed、0 skipped（30.83秒）**，含7项新增及原恢复/规划/历史/时钟检查，原失败节点实际通过所有原恢复断言。修前新合同测试明确失败，受控原断言失败及观察器首版错误亦单独保留。最终完整回归**2946 passed、0 failed、0 skipped（608.50秒）**，352项在真实AstrBot框架集成目录，7项新增已包含，不与65专项重复累计。292份Python源码冻结一致，78份生产输入及20份M5/Provider文件未变；Ruff/格式通过，仅原audioop警告。原失败节点在此次全量实际执行完所有恢复断言，首次观察无拒绝；不倒推原CI现场唯一触发。结果见[本轮机器记录](docs/memory-v2/baselines/M5-ci67/verification.json)，推送后另核验真实CI状态，不用本地通过代替远端。

业务仍**v0.6.0a41 / Schema9**；生产Python、迁移、QQ、人格和开关均未改，M5八场景与授权指纹不变、真实调用0，fusion/rank/compact/正式恢复继续关闭。完成本次调查后停止，不自动执行M5真实请求或其它阶段。

## 2026-12-03 · M5 真实多轮输入与表达验收准备

基线与远端核验 `446bdc54`，业务仍 **v0.6.0a41 / Schema9 / AstrBot4.29.4**。用户新增的 M4 报告与12行CSV逐条阅读，COMPLETED/可见正文/usage汇总一致；原文件未修改、未提交Git，不把外部结论当独立人评或完整wire审计。本轮M5真实请求 **0**。

新增独立 `experiments.memory_m5`：8场景、原ChatService/MemoryStore/社会账本/受信事件及D2读取，context_turns固定6，逐轮保存实际参数、精确版本、来源、上游回执与辅助提示。八案离线均READY、未提交；实际安全历史为4/6/6/6/6/6/6/6，首案准确旧/新版均入模。当前问题和候选后缀不能伪充历史证据。前置是具名fixture，8次仅预留每案1次真实末轮，不宣称完整真实连续对话或图自动召回已验收。

baseline/candidate只在隔离环境比较；后缀不含答案，不改生产人格。可逆codec对照完整保存上下文与凭证，但不发送编码包、不声称模型压缩理解通过。真实入口锁定nianqing-deepseek-flash/deepseek-flash，最多8请求×400输出，默认禁调用、无额外probe/自动重试，pro禁用。两臂完整真实AB需16，不在当前预算内。

baseline输入粗估7152（4652–14300，未验证启发式，非DeepSeek tokenizer），输出上限3200；沿用用户报告中未核验单价的条件估价约USD0.00299（约0.00262–0.00407），非账单或费用硬界。candidate另有独立指纹与估算。授权指纹及完整限制见[M5方案](docs/memory-v2/M5-preparation.md)、[DSH清单](docs/memory-v2/M5-DSH-handoff.md)、[自然度标准](docs/memory-v2/M5-naturalness.md)。当前不发真实请求，等待选择变体与明确预算授权。

M5-D仅修恢复目录持久化预检及固定诊断：Linux文件/目录fsync不降级；Windows缺已验证原语时在SQL/journal/文件副作用前明确拒绝，**未交付Windows成功备份/恢复**。不改privacy_journal、portable探针或Schema。11份已知夹具原本完整，增加固定清单诊断与完整源码分发要求，未造旧报告；[Windows审计](docs/memory-v2/M5-Windows-audit.md)保留145聚合失败/14未定的外部报告边界。随后收到两份相同的14条复核摘录，nodeid/摘要现已齐全：7格式反例、4媒体能力门反例、1截止边界缺陷、1errno9未定、1跨平台偶发拒绝未定；完整Windows栈/状态仍缺，未宣称原14实机已修。

代码检查点 `7845cf6`、`d7b577a` 已保留。新入口早期19项与原Provider91项联合110通过；最终入口23项、时钟6项、请求内缓存10项联合39通过。M5 harness13、表达17、分析25、夹具17、恢复相关112通过（含17新项），各专项重叠不累加。首次完整2928过/1失败：M4-B6恢复测试在第7轮合成seed被原安全门拒绝，尚未调用恢复API；369ms整轮耗时不足以确定250ms验证门根因。单例诊断与中间2931项全量通过都不抹去该记录，根因仍未定。附件第3条另确证同tick零预算/恰截止放行，修复仅把>收紧为>=，250ms及节点限额不变；修前2失败/4通过，修后新旧历史联合72通过，不能据此解释第13条。

**截止边界修复后最终完整回归2939 passed、0 failed、0 skipped（621.73秒）**，其中352项在真实AstrBot框架集成目录，其余2587项含M5框架替身检查；新增118项已包含。仅原audioop弃用警告。291份Python源码与1249份原受保护文件逐字节核验一致，Ruff/格式通过。完整原始JUnit、首次失败、两次全量对照与只读拒绝诊断均保存在[机器记录](docs/memory-v2/baselines/M5/verification.json)。最新准备包8案均READY，模型请求0。原CI#66确为失败，只有退出码、未取得完整日志；本轮`10040c5`的Actions **#67完整测试失败**，静态/格式、后续诊断和artifact上传成功；只能取得通用退出码1，完整日志与artifact下载在当前受限网络返回Forbidden。已保留结果、注释、artifact摘要与限制，不猜失败节点/根因、不手动重跑。需取得该次`python31216-test-evidence`再定位；本地2939通过不能抵消远端失败，准备仍有CI未验收项。随后仅追加文档记录，不改测试或源码。

生产fusion/rank/compact/正式恢复继续关闭，M4-C生产资格不因准备获得通过。原M4语料/封存/历史答案、记忆与人物身份保留；真实模型自然度、完整连续真实多轮、Windows原生持久化和原14的Windows实机复核仍未完成；逐项Linux对应及受控反例已建立。交付后停止，M3/M4后续、D1—D5、P6—P8、T1-C/D/E、Trusted Checkpoint与Portable计划保留。

## 2026-12-02 · DeepSeek首选Provider接入与真实模型验收准备

业务保持 **v0.6.0a41 / Schema9**，基线`9aa0384`。首选DeepSeek `deepseek-flash`，`deepseek-v4-pro`仅为另行授权的对照目标；官方资料站在本环境CONNECT 403，模型账户可用性仍待DSH核验，不擅自替换别名。新增独立工具`experiments.daily_provider_eval`：无参数只报未运行；prepare复用真实插件与MemoryStore准备12类独立合成场景；check只读指定AstrBot配置；startup-check实例化原生Provider但零请求；probe与run分别绑定不同用途、语料指纹和预算。DeepSeek、OpenAI兼容及本地兼容服务复用固定AstrBot4.29.4原生Provider，不让模型配置进入核心记忆。

输入、检索证据、精确来源版本、读取清单、原始可见回复及最终Plain分开保存，人工事实与自然度均保持未评。原生SDK日志可能含密钥前缀，因此先隔离ASTRBOT_ROOT并抑制日志；无API Key新配置或正文输出。每案一个HTTP请求预留、总预算、输出Token/模型/目的地门在原生请求前核验，失败后不继续调用。SDK的自由kwargs未生效已由真实库+MockTransport验证，改用隔离实例支持的参数位置，不改原宿主文件。

最终专项 **91 passed（30.95秒）**；最终完整回归 **2821 passed，0 failed，0 skipped（580.58秒）**，其中352项在原框架集成目录，新增91项已包含、不重复累计。12类实际离线准备全部成功，真实模型/服务/QQ调用为0。复审修正原生SDK缺usage补零和环境变量二次展开问题：缺失或不完整usage标未测量，解析后的凭据不能再次作为引用。早期运行主动中断，另一次完整运行2805过/16失败，全部为新增隔离子进程缺libpython而在导入SDK前退出，原2730项通过；只修两处测试动态库环境后在同一Python3.12.16完成终验，所有失败/中断记录保留。275份项目Python及1195份原文件核验通过。[接入方案与验收记录](docs/memory-v2/Daily-provider-entry.md)和[机器证据](docs/memory-v2/baselines/daily-provider-entry/verification.json)分别记录实际范围。不是模型质量验收通过，未购买服务、安装模型、修改生产代码/Schema/配置/开关。fusion/rank/compact/正式恢复仍关，M4-C仍NOT_QUALIFIED。

后续由DSH按[部署交接清单](docs/memory-v2/DeepSeek-DSH-handoff.md)在实机安全配置Key并提供非秘密Provider ID；本轮不接收密钥或发起请求。默认计划是独立授权的1次probe和12次evaluation，输出上限32+12×512=6176 Token，输入及实际费用未测，不推算费用。对照模型需独立授权；模型不可用或结果未知时停止，不切换Provider重试。真实事实遵循与自然度分别人工评价，其余规划保留，交付后停止。

## 2026-12-02 · 默认聊天受控使用历史变化与冲突资料，第二阶段

远端基线`9712470`，交付 **v0.6.0a41 / Schema 9**。保留原当前事实召回，只在受信活动请求明确询问本人饮品、颜色或居住地历史/未确认说法时，补充同场景的有限精确版本。合法旧态、已更正记录和pending分开；更正不恢复错误正文，计划与转述不覆盖当前事实。引号、转述示例、明确不查、模糊第三人和多槽问题不触发该分支。

复用现有Sources/raw1 context_v1、原D2历史门、队列FORMAT2及隐私闭包，不执行完整M3-C、排序或压缩。已知有效区间新增UTC半开判断，当前事实与当前pending跨期后在原历史门、队列和最终交接阻断，合法历史仍可追溯。无Schema迁移、新依赖、新QQ通道或数据回填。原缺口观察用例按新功能升级为正向安全断言，旧记录和全部黄金答案保留。

联合专项92通过、原D2/检索/队列兼容110通过；最终完整回归 **2730 passed，0 failed，0 skipped（543.95秒）**，其中352项真实AstrBot配替身、2378项其余本地测试，新增60项已包含不重复累加。209份冻结文件、268份格式及Ruff核验通过，详见[本阶段报告](docs/memory-v2/Daily-chat-history-conflict-phase2.md)及[机器证据](docs/memory-v2/baselines/daily-chat-phase2/verification.json)。真实模型事实遵循/自然度和真实QQ投递待验收。最多6条说明、有界扫描和字符预算，不宣称完整历史或所有冲突已穷尽；通用事件/第三人回顾尚未接通。

fusion/rank/compact/正式恢复仍关闭，M4-C仍NOT_QUALIFIED。后续先扩大独立场景及授权真实模型证据遵循验证，再评估准确指定事件的受控进展视图，不自动实施。其余既定计划保持。

## 2026-12-02 · 日常聊天入口的记忆证据与自然回复验收，第一阶段

基线 main `69e4f1e` 经远端核验，本轮交付 **v0.6.0a40 / Schema 9**。以新的合成人物、群聊和经历检查真实 AstrBot 4.29.4 / OneBot 消息转换、Provider 实际输入与平台发送捕获；作者自评正文和原始选择没有进入仓库，原评审材料及黄金答案保留。

修复默认记忆提示缺少精确版本、来源与事件时间语义的问题，并将实际呈现的元数据纳入生成期复核。另修复回复提交后等待活动/表情期间发生来源撤销仍可能输出旧文本的窗口，使用原事务冻结的瞬时交付证明，在最后交接前复核来源、辅助历史和路由。原D2回执不补签，旧未知回执可保留但不获得新交付资格；本次合法偏好变化、零历史及社会贡献仍兼容。

新增32项集成检查，事实安全与自然度分别记录。最终完整回归 **2670 passed，0 failed，0 skipped（521.49秒）**，其中336项真实AstrBot框架配替身、2334项其余本地检查；联合专项63项、兼容专项58项包含在完整集合内，不重复累加。206份冻结文件哈希一致，Ruff/265份Python格式通过，只有原audioop弃用警告。首轮完整回归2669通过、1项新旧呈现兼容失败已保留并修复，原断言不改。详见[阶段报告](docs/memory-v2/Daily-chat-evidence-acceptance-phase1.md)和[原始证据](docs/memory-v2/baselines/daily-chat-phase1/verification.json)。测试替身不能证明真实模型自然度或真实QQ投递。默认聊天的完整历史回顾、无历史时的完整冲突视图仍有覆盖缺口。

生产fusion/rank/compact及正式恢复保持关闭，M4-C仍NOT_QUALIFIED，无Schema迁移、真实数据清理、付费模型、QQ真实出站或新外部服务。本阶段结束停止，等待用户审阅。后续优先评估已有历史/冲突视图的受控接线，再进行获准模型与独立普通人自然度验收，其余既定规划保留。

## 2026-11-25 · M4-B4 暂停发放与重设计

V2 普通用户可用性验收失败，旧自然中文开发组共享封存根的正式准入和评分暂停。已提交的答卷由协调者原位保存，排除正式质量统计。V3 另存 12 个单一判断的生活情境，提供离线页、同表头试用导出、逐题依据和访谈模板。先由一位普通参与者试读并修订，再由另外两位独立测试。真人可用性验收待试用。[诊断、交付与验收标准](docs/memory-v2/M4-B4-usability-redesign.md)

## 2026-11-24 · M4-B4 情境式评审界面 v2

开发组试用页增加聊天场景、历史时间线及分步回复检查。12 题、34 条材料和 24 段回复直接读取原封存数据。按题型优先提问，逐条调整判断，在总结前可回看统计依据、修改并重新确认。两份原格式文件继续使用原评价入口和身份核验。随开发组附普通用户试用反馈表。[使用与维护说明](experiments/memory_m4b4/scenario_review_v2/README.md)

83 项相关 Python 测试、11 项浏览器检查通过。实际下载的两份结果通过原评价入口的 TEST_ONLY 回读，正式准入拒绝测试身份。普通用户独立完成和 Windows 双击实机效果待试用。本轮验证范围为独立评审工具，业务全量回归未重跑。

## 2026-11-24 · 自然中文评审材料 v1，仅 development

基线main `c8bb268`，本轮只重写独立合成材料和评审工具。新开发组 **12题、34条历史材料、24段匿名回答**，用王晨、林晓等自然姓名和生活场景；问题不含开发术语，默认用“可以告诉提问的人吗”等通俗选项。保留同名、历史/当前、改口/纠错、事件进展、关系、转述冲突、隐私及删除等12类目的。未知日期不编造，计划不当已完成，删除只保留说明，不重新造原文。

[新包和说明](docs/memory-v2/M4-B4-natural-development-v1.md)及精确来源/版本/场景独立封存。旧36/75/72、旧答案/封存根和旧界面完整保留；validation/holdout尚未制作与发放。新评价入口只适配单组文件校验，准入/评分函数AST与原程序一致，23列/7列、标签/计数/引用、外部身份与HMAC流程不变；新receipt必须绑定新root。作者意图不发评审、不进入评分，不当独立人工gold。

最终 **79项Python专项通过（34新、45原），0失败/0跳过；14项浏览器检查通过**，覆盖全部12题、自然可见文本、进度和导出、断网、移动视口及旧材料拒绝混用。实际下载的24行候选/12行问题CSV通过同合同TEST_ONLY回读，正式模式拒绝测试身份，真人正式标注0。Ruff/250份Python格式、Node语法和旧文件哈希核验通过，详细[机器记录](docs/memory-v2/baselines/M4-B4-natural-development-v1/results.json)。

没有人评可懂率、阅读时长或难度统计等价结论，等待用户真实试用。Windows/file://双击实机未运行，云浏览器策略不改；业务完整回归未重跑。业务仍v0.6.0a39 / Schema9，生产代码、所有开关和既定计划不变，正式人评PENDING_HUMAN、M4-C仍NOT_QUALIFIED。交付后停止，不进入其他组或阶段。下列记录保持原时点含义。

## 2026-11-24 · M4-B4 中文评审工具独立版本 1

其他开发暂停，本轮只实现[中文离线人工评审界面](docs/memory-v2/M4-B4-reviewer-ui-v1.md)。原 main `9ba2511`，业务仍 **v0.6.0a39 / Schema9**；原36题、75证据、72候选、两个封存版本和旧ZIP/答案/黄金均未改，生产源码与开关不变。新三组独立ZIP只发对应获准组；普通用户解压后打开 `index.html`，无需Python/服务器/联网。

问题、人物/场景、证据、时间/来源状态与候选分卡显示；技术字段折叠。原标签、全部计数/分母、精确引用、逐证据相关性、理由和实际确认时间完整保留。独立练习不计结果，页面不自动评分。自动保存、备份/恢复、前后题、漏填检查、编号锁定及多标签冲突拒绝覆盖；导出原23列annotations.csv和7列query_reviews.csv。原包外身份核验/HMAC receipt/双评裁决要求保留，网页不收密钥、不签名。

最终 **45项Python专项通过（9新/36原）、0失败/0跳过，16项浏览器检查通过**；三组共72候选/36问题CSV经原导入器TEST_ONLY回读，正式模式拒绝测试身份。985份基线文件不变，Ruff/244份Python格式与Node语法、链接通过。原始日志见[测试记录](docs/memory-v2/baselines/M4-B4-reviewer-ui-v1/results.json)。云Chromium管理策略禁止file://，未改策略；用仅本机HTTP及断网交互验证，不冒充Windows双击实机验收。原业务完整2576项未重新运行；不以工具测试替代完整回归或真人标注。真人0、正式标注0，PENDING_HUMAN及M4-C NOT_QUALIFIED不变。fusion/rank/compact/正式恢复继续关闭，其他长期计划保留，交付后停止。

本轮 **M4-B6：历史未知数据治理、特殊关系来源验证与自主规划输入补强**，起始本地/远端main `7318bb3`、工作区干净。交付运行 **v0.6.0a39 / Schema9**，无迁移。已保存检查点 `4972026`，失败活动来源闭包补强检查点 `c59f138`；不改QQ接入、冻结检查点协议或真实用户数据。

## 当前交付：M4-B6 来源与控制结果闭环

[实现与边界报告](docs/memory-v2/M4-B6-source-governance.md)记录本轮修复；原M4-B4/B5及所有黄金/历史报告保留。旧未知目标/贡献/同意可通过原人物、原场景的processing请求受信诊断，明确区分主证明缺失、原生执行证明缺失、失效和更正；只允许增加unknown管理视图标记，不改原ID/正文，不补签或追认过去，不授模型管理权。

新回复在原事务登记 `dialogue_origin_v1` 原正文与实际读取hash；特殊关系绑定原origin、准确版本及完整D2上游。旧unknown不获special权限；同意/结束不再全清合法dialogue，原控制行以非授权历史metadata保留。生成期epoch、历史、辅助和排队门继续复核；有效同意不能覆盖持久联系拒绝。

规划实际公开投影、额外人格/目标/关系、原触发和真实完成metadata写入既有payload；执行只读原节点，实际写事务核对人格控制和子目标域。`project_in_connection`抽取原同一人格投影，AST等价，不新建人格状态。旧任务缺完整凭证拒绝，不重启补证；取消、并发、异常和任务间RAM守卫清理保留。

交付前额外证实failed活动已产生目标却未写完成回执时，其额外来源A可能在删除后仍支持目标。新增 `activity_execution_v1` 原生accepted绑定和D2影响查询，使实际控制结果可清理，不伪称活动成功、不覆盖旧source_event语义。原生目标缺该绑定保持unknown，旧failed映射不猜测。source/当前版本与合法历史/分享仍分开检查。在线pending与隔离恢复独立拒绝origin、consent及活动绑定残留，正式恢复不激活。

原始`7318bb3`独立Git archive上的六条安全断言 **6 failed**，属于缺口存在证据。第一次完整回归 **2565 passed** 后仍发现上述控制来源缺口，该旧报告明确不作当前终验。补强后统一专项 **503 passed，0 failed/0 skipped（83.46秒）**。开发过程失败、实际DB反例和两条恰逢上海午夜的旧fixture诊断保留：两条同日场景固定模拟时钟并补显式跨日测试，不改生产日预算/去重或原预期。

**M4-B6最终普通完整回归2576 passed，0 failed、0 skipped（596.86秒，JUnit596.788秒）**，包含304项真实AstrBot4.29.4框架配替身、2272项本地检查。新增90项已包含其中，不重复累加专项。Python3.12.16 / SQLite3.46.1，只有原audioop弃用警告；Ruff/241份Python格式、锁文件和链接通过。194份测试源码及874份受保护文件哈希一致，最终测试期间源码无变化；原人格投影抽取前后AST相同。[最终机器记录](docs/memory-v2/baselines/M4-B6/verification.json)与原始JUnit/失败诊断已保存。

fusion/rank/compact/正式恢复全关闭，M4-C仍NOT_QUALIFIED。内部管理API不是完整界面；旧未知新确认的原子管理流程、全局共享人格语义、未覆盖writer/媒体、离线/物理残留、完整M4操作CAS/屏障仍未全治理。大规模性能、M3-B质量、M3-C真实理解、人评、Windows/SSD、QQ替换及Portable量产全部保留。没有真实QQ/付费模型/云资源/采购。用户报告基线Actions #54通过；当前环境API Forbidden，不能独立核验新CI。最终Git与CI范围以交付核验为准，本阶段完成即停止，不自动进入M4-C或其他阶段。以下记录按历史时点阅读。

2026-11-23（Asia/Shanghai）完成 **M4-B5：高风险记忆来源 Writer 修复与安全闭环**，起始本地/远端 main `6cfb159` 已核验，工作区原先干净。交付 **v0.6.0a38 / Schema9**；已验证修复检查点 `7c9b011`。仅补三个已复现缺口的生产代码、必需的消费/删除/重启兼容及测试，没有 Schema 迁移、新索引、生产数据操作或新外部服务。

## 当前交付：M4-B5 三项 Writer 修复，M4-C仍NOT_QUALIFIED

[修复报告、升级影响与覆盖清单](docs/memory-v2/M4-B5-writer-fixes.md)和[本轮机器验证](docs/memory-v2/baselines/M4-B5/verification.json)记录真实范围，原 M4-B4/黄金集及既往报告保持原文。

- **D-GOAL-REVISION 已修复**：create/revise/transition 在原写事务验证完整精确依据；目标状态、实际历史和 audit 凭证原子提交；get/list/父链/辅助/排队及真实重启暂停按原凭证核验。不能用最新 head 替旧依据。只有原先已冻结、今天仍有效的独立 C2 陈述可保留同值认知，不让后来的证据补签旧目标。
- **D-SUMMARY-SOURCE 已修复**：摘要落库前核验全部来源、版本、当前 ACL 和依赖；来源不明/撤销/超预算拒绝。幂等键覆盖完整受信版本合同，提交前再次核验输入和输出；保持派生性质与原删除边，不提高可信度。
- **D-SOCIAL-MUTABLE 已修复**：原 canonical 社会贡献与准确输入证明同事务/SAVEPOINT 提交；历史/关系/情绪投影拒绝失效来源，合法历史按原规则保留。重复事件不重绑、不累计；删除和自然退休清理相应新证明。
- **旧数据边界**：旧目标/贡献缺少原始凭证时保留原表/历史、标为语义上的 unknown，不补造或自动参与可信当前执行/投影。原隐私删除规划理由时，仅保留已证明独立的真实控制效果并沿用原 inputs，不重放进度。特殊关系 consent、额外 planner 输入及媒体/第三方仍未全覆盖。

修复前在独立原始 `6cfb159` Git archive 上执行三个安全断言，**3 failed**，是缺陷存在证据。修复后新增 **31 项**（29 本地、2 真实 AstrBot 框架配替身）；相关专项/兼容集合 **525 passed，0 failed/0 skipped（40.88秒）**。最终普通完整回归 **2486 passed，0 failed/0 skipped（546.01秒）**，包含 **301 项真实 AstrBot4.29.4 框架配本地替身、2185 项本地测试**；专项已包含，不重复相加。Python3.12.16 / SQLite3.46.1，只有原 audioop 弃用警告。开发阶段失败日志保留，不能作最终通过证明。

Ruff/229份Python格式、锁文件版本及diff检查通过；测试期182份源码冻结、855份受保护文件前后哈希一致，Schema、QQ、配置和冻结检查点协议未改。旧fixture改用受控真实 writer；破坏旧版本的备份测试保留原行相等断言，但不再将丢证后的旧关系/目标当可信当前状态；没有修改黄金答案。

真实 QQ、付费模型、Windows/SSD、外部云和采购均未运行。Git HTTPS 可核验远端；**GitHub Actions API 返回 Forbidden，未认证页面404，实际新run未能独立核验**，不能把本地通过或用户报告的旧#53当本次CI通过。最终提交/推送/远端一致与干净状态以本轮交付Git核验为准。

**fusion/rank/compact/正式恢复继续关闭，M4-C仍NOT_QUALIFIED。** 下一独立建议优先审阅旧未知记录管理、特殊关系/额外规划输入合同，再推进规模性能及必要索引评审、人评、真实模型和Windows/SSD证据；无需本轮采购。完成后停止，不自动进入M4-C；Memory后续、统一决策/人格/关系、D1—D5、P6—P8、T1-C/D/E、Trusted Checkpoint2-B独立授权、Portable及安全恢复全部保留。以下记录按各原历史时点阅读。

2026-11-23（Asia/Shanghai）本轮 **M4-B4：生产环境资格评估与长期运行验证**，起始本地/远端`beb0f61`已核验且工作区干净。业务仍 **v0.6.0a37 / Schema9**。五组只新增隔离实验、合成数据、评估工具、测试、文档和手动Windows CI；不改生产代码/配置/SQL/迁移/QQ/冻结检查点协议。可恢复检查点`22a82cf`已保存；原2345本地通过及用户报告Run #52的2344通过/1跳过均为历史结果，不能冒充本轮回归或独立CI核验。

## 当前交付：M4-B4资格评估，M4-C仍NOT_QUALIFIED

[总体准入矩阵与十九项索引](docs/memory-v2/M4-B4-assessment.md)、[混合规模性能](docs/memory-v2/M4-B4-performance.md)、[人工质量与封存包](docs/memory-v2/M4-B4-quality.md)、[真实模型三臂准备](docs/memory-v2/M4-B4-model-understanding.md)、[来源/删除全入口审计](docs/memory-v2/M4-B4-provenance-audit.md)、[Windows/SSD风险](docs/memory-v2/M4-B4-windows-portable.md)、[接入可替换性](docs/memory-v2/M4-B4-transport-review.md)及[真实长期验证协议](docs/memory-v2/M4-B4-long-run-protocol.md)保留证据与未验证边界。

- A沿原业务API生成混合模板，再显式fixture图扩展至1k/10k/100k/500k/1M；不是百万次独立真实互动。原SQL/权限/必要结果/750ms预算不变，超时、拒绝、缺失结果和未执行分别计数，删失组不输出伪p95。
- B提供36题、75原始证据、72匿名候选的开发/验证/保留组离线HTML/CSV/ZIP。真人评审0，正式指标全部N/A；v1封存不改，格式修复另存v2并证明payload逐字节相同，不改黄金答案。
- C复用原codec，12例A/B/C中5例实际packed、7例raw回退；替身只验证接口。真实模型NOT_RUN、实际Token与费用null，不以字符数或可解码冒充理解。
- D逐函数枚举64源码文件/404入口行/707 SQL调用，静态归类遗漏0不等于运行期全覆盖。Goal确切版本门、旧summary写门、Social mutable来源三项限制已留实际DB复现；本轮未改生产，也不把限制仍存在当安全通过。
- E保留Linux合成、Windows runner、Windows10/11实机和物理SSD四层区别。新增CI仅手动单runner；尚未执行（NOT_RUN），真实Windows/SSD未验。QQ稳定Port/桥接/驱动边界继续保留，没有身份迁移或新协议客户端。

新增专项 **110 passed，0 failed/0 skipped**（9.63秒）；普通完整回归 **2455 passed，0 failed/0 skipped**（490.02秒，JUnit489.962秒），包含299项真实AstrBot框架配替身和2156项本地测试；110已包含，不重复累计。Ruff/225份Python格式通过，313原受保护文件与19新增源码/手动CI前后哈希一致，见[机器记录](experiments/memory_m4b4/validation/verification.json)。仅原audioop警告，不放宽安全门。

五尺度实际建库与测量结束：1k11请求局部750ms观察通过；10k宽问p95 **15504.18ms**，100k起宽问/并发触及截止，大库D2仍NOT_VERIFIED。百万DB3,207,561,216B，全build1118.57秒（原1200内）；165串行计划=123完成响应（含拒绝）+14删失+28未运行，不将截止填成p95。原始失败/170日志保留。24/72小时真实连续运行尚未执行，不能用模拟年限或静态百万级替代。GitHub API再次Forbidden、未认证网页404，外部CI未独立核验，不能声称已绿。最终推送/远端一致以交付Git核验为准。

**fusion/rank/compact/正式恢复全关闭；M4-C仍NOT_QUALIFIED。** 下一独立优先级为高风险来源writer补强授权、生产性能/持久合同评审、真人盲评及真实模型/Windows/SSD证据。无需本轮采购或开云服务。交付后停止全部Agent和后台测试，不自动进入M4-C；M3/M4后续、统一决策/人格/关系、D1—D5、P6—P8、T1-C/D/E、Trusted Checkpoint2-B独立授权、Portable及安全恢复规划全部保留。以下记录保持各历史时点含义。

2026-11-23（Asia/Shanghai）本轮 **M4-B3：安全闭环修复、历史验证可靠性与检索性能收尾**，起始本地/远端f98fe6e已核验。运行版本 **v0.6.0a37 / Schema9**；检查点09ae53d已保存。仅修复queued_reads与history_validation的已确认缺陷，不部署实验SQL/索引，不迁移Schema，不操作真实数据或外部QQ/模型。

## 当前交付：M4-B3及仍未通过的门

[总报告](docs/memory-v2/M4-B3-results.md)、[队列安全](docs/memory-v2/M4-B3-queued-safety.md)、[历史可靠性/CI诊断](docs/memory-v2/M4-B3-history-reliability.md)、[性能与迁移评估](docs/memory-v2/M4-B3-performance-migration.md)、[逐规模结果](experiments/memory_m4b3/RESULTS.md)、[生产契约逻辑设计](docs/memory-v2/M4-B3-maintenance-contract.md)、[M3质量门](docs/memory-v2/M4-B3-quality-gates.md)及[机器验收](docs/memory-v2/baselines/M4-B3-verification.json)共同记录实际范围；旧阶段报告/黄金答案完整保留。

- **P0-A已修复**：新format2逐context保存原context_v1、准确读取/来源版本及关联守卫，执行前重核。v1 contextual明确拒绝且不自动补证，v1 literal保留原检查；纯关联撤销保证执行前拒绝，不冒称全部任务立即主动取消。
- **P0-B部分完成**：精确Python3.12.16 / SQLite3.46.1 / AstrBot4.29.4，确认并修复无序canonical来源签名漂移、失败分支污染同请求缓存；全部原时间/深度/节点/读取预算不变。指定茶CI失败在未修复基线完整2217项中未复现，真实GitHub日志仍被环境API网络策略阻断，不能宣称原因已查清或Actions已绿。测试专用结构化诊断及失败JUnit/artifact保存已加入，不用诊断重跑覆盖原CI失败。
- **P1仍未达750ms**：两轮各450次主样本。100k原路径8191.37→隔离JOIN混合732.63ms，但必需宽问755.65ms；另一轮direct混合795.34ms、宽问814.64ms。全份indexed-B2参照相等及零追加安全拒绝不能代替速度门。四并发941.25ms、建议冷宽问2067.91ms；人物/事件/时间结构化入口100k仍预算拒绝。未部署cache/mmap或实验FTS映射。
- **P2仅设计**：冻结operation/task/attempt、目标CAS、精确输入域、反例、新writer读资格、删除屏障和D2/journal适配。Schema10两表仅提案，生产索引/FTS迁移独立评审，不自动混装。
- **P3仍不合格**：冻结两套48问重跑，rank Recall/nDCG仍低于旧候选；codec20/20逐字段还原不是模型理解，真实模型未授权、未运行。没有新增Embedding或付费服务。

原新增专项126项通过，之后增加2项测试宿主回归，新增共128项已包含最终完整。原history/D2/fusion+新框架代表集44 passed（60.66秒）；清理后796次验证最长2.364ms，gen2门内重叠0，自然GC与原251ms拒绝仍存在。

**最终普通完整回归2345 passed，0 failed、0 skipped（481.47秒，JUnit481.395秒）**，包含真实AstrBot4.29.4框架替身299项、本地2046项；未带全局拒绝/GC探针，不重复累加专项。221份代码/配置/黄金/协议哈希前后一致，工作流另与测试前检查点核对，93份旧黄金/报告/原框架测试/核心Schema及QQ文件未改。Ruff、207份Python格式、锁文件与diff检查通过。

前三轮完整各2342 passed/1 failed，原始失败全部保留：fusion malformed回退、D2实际读取、M3-C默认关闭分别被安全门拒绝；第二轮431.85ms超过250ms，第三轮约582ms gen2暂停与失败验证重叠。第三轮探针分配可改变触发位置，不能推断前两轮或原CI同因。仅测试宿主active加载完成后统一清理循环垃圾，不改生产GC/预算；最终通过只证明该宿主条件，未知原CI和生产GC尾延迟风险保留。

**M4-C仍NOT_QUALIFIED，fusion/rank/compact/正式恢复全关闭。** 下一独立建议先取得真实Actions失败/新run证据，再评审生产SQL/索引及Windows/SSD性能、新writer操作契约和M3质量；无需采购或创建云资源。本轮交付后停止，不自动进入M4-C。M3/M4后续、统一决策/人格/关系、D1—D5、P6—P8、T1-C/D/E、Trusted Checkpoint2-B独立授权、Portable与安全恢复计划全部保留。以下均为原时点历史，不将其“缺口未修”等旧结论当当前状态。


2026-11-23（Asia/Shanghai）完成 **M4-B2：性能优化、生产契约审查与准入准备（仅隔离实验）**。起始远端main/本地45c04b8已核验；业务继续 **v0.6.0a36 / Schema9**。生产SQL、业务代码、事实/人格/关系/目标、QQ、检查点冻结协议及开关均未修改；没有迁移或生产巩固。

## 当前交付：M4-B2 隔离性能/质量与生产契约

[性能根因/计划/索引/内存报告](docs/memory-v2/M4-B2-performance.md)、[来源删除闭环审计](docs/memory-v2/M4-B2-provenance-audit.md)、[M3-B质量与M3-C边界](docs/memory-v2/M4-B2-quality.md)、[M4-C最小契约及Schema必要性](docs/memory-v2/M4-B2-production-contract.md)、[实验复现](experiments/memory_m4b2/README.md)及[机器验收](docs/memory-v2/baselines/M4-B2-verification.json)已保存。7202768/c9059d4为可恢复检查点；首轮错误原型、历史不稳定中止与完整回归失败诊断均保留，不覆盖原M4-B/黄金集。

实际测试：新增专项 **37 passed**（其中1项为未修复queue缺口的限制演示，不是安全成功）；最终完整 **2217 passed，0 failed、0 skipped**（263.13秒，JUnit263.077秒），包含真实AstrBot框架替身282项、本地1935项，专项已包含其中。181份代码/配置/数据哈希前后相同。首轮完整为2216 passed/1 failed，既有`test_legacy_activity_is_not_resigned_with_fresh_snapshot`准备阶段被history_dependency安全门拒绝；同用例10次隔离复测均过，最终完整重跑通过，**偶发根因仍未知，不能宣称已修复**。没有降低门槛；仅既有audioop警告。

| 合成原始规模 | 原prepare全10问p95 | 隔离leaf SQL p95 | 状态 |
| --- | --- | --- | --- |
| 1k | 69.54ms | 11.95ms | 本机隔离观察 |
| 10k | 651.70ms | 64.32ms | 本机隔离观察 |
| 100k | 6711.56ms | 855.26ms | 仍高于不变750ms预算 |

主实验750次原始采样、额外250次cache/mmap采样，原4问和每case另报；最佳连接组合p95 **770.74ms**，宽查询812.41ms，仍不达标。mmap/大cache累计峰RSS约1.28GiB且并发收益不稳，不建议部署或用采购掩盖。根因主要是大量逐候选Python来源/版本查询；反向依赖索引有收益，head索引对该宽查询无收益。UNINDEXED memory_id导致FTS更新触发器扫描，100k更新p95约18.75→0.45ms只在临时rowid映射验证。新增owner/source_event临时索引使100k history p95约490→29ms，合法消息2→8，预算不变且追加安全重核全过；与基线历史差异单报，不冒称完整context逐字等价。

新48问为Agent事先编写同域合成标签。有限路由原集Recall@10 0.9274→0.9359但nDCG 0.8548→0.8433，新集误召回仍多且3例事件投影拒绝；**rank质量仍不通过**。20份codec精确还原不是模型理解，真实模型`NOT_RUN_NO_AUTHORIZED_MODEL_CONFIGURATION`，未调用外部服务。

18+1登记writer不等于100%覆盖；确认queued_reads丢context_v1关联清单，目标/社会mutable来源、媒体/第三方/旧unknown仍需治理。新任务建议先冻结ops+inputs、精确版本、取消终态、原子提交、跨operation删除屏障和D2/journal/恢复适配；Schema10仅提案，不执行迁移。Schema9仍可只读投影，其他无迁移替代方案须证明同等保证。

**M4-C生产准入仍NOT_QUALIFIED。** 下一建议先审阅queue manifest安全修复、事件/时间候选的100k预算拒绝、批量SQL及独立状态writer契约，再决定受控实施；不自动进入M4-C。fusion/rank/compact/正式恢复全部保持关闭，无真实QQ/付费API/硬件或云资源。M3/M4后续、D1—D5、P6—P8、T1-C/D/E、Trusted Checkpoint2-B独立授权与Portable计划全部保留。以下历史报告保持原时点含义。


2026-11-23（Asia/Shanghai）完成 **Memory V2.1 · M4-B：记忆生命周期隔离模拟与质量验证**。本轮先核实远端main/本地75e234c、工作区干净；业务继续 **v0.6.0a36 / Schema9**，没有生产M4/迁移/自动整理。用户本轮将M4-B明确限定为隔离验证，M4-A原metadata提案不视为实施授权。

## 当前交付：M4-B隔离验证与M4-C准入

[开发前审查/设计缺口](docs/memory-v2/M4-B-review.md)、[可复现实验](experiments/memory_lifecycle_m4b/README.md)、[生命周期/存储/安全报告](docs/memory-v2/M4-B-results.md)、[M4-C门](docs/memory-v2/M4-C-admission.md)和[机器验收](docs/memory-v2/baselines/M4-B-verification.json)已保存。复用被冻结的M4-A模型/46项，不改原数据、答案或历史报告；新增完整有限反例域、取消终态、权限与缓存重核和删除后禁止用旧证据重新巩固。确认并记录原模型只传子集会漏反例、取消任务同ID可重新prepare、RLock/JSON非真实耐久等缺口，不以模拟通过假装已解决生产来源认证。

实际测试：原模型**46 passed**（含1项全可信域回滚限制演示，非防护成功）、新增模型**16 passed**；新增实际Schema9专项**8 passed**。最终完整业务回归 **2180 passed，0 failed、0 skipped**（259.59秒，JUnit259.532秒），其中真实AstrBot框架替身282项、本地1898项，比2172基线净增8。8项专项已在完整集合，不再累计；模型集合另列。196份代码/配置/数据文件完整回归前后manifest一致，仅既有audioop警告。

固定seed20261123、6个人物/多个场景、7/30/180/365/1825/3650天，十年末累计提供599条原始观察，1条授权删除后合法保留598条原始版本且7项核心字段598/598匹配；另2个派生版本按闭包清理。猫喜好正→负→正完整3版保留。来源集合5/5、同任务幂等5/5、保护30/30、场景隔离834次断言、再激活1次均通过；离线无新事件、状态重放0。推断/第三方不升级为事实，未知范围安全拒绝；不是十年真实运行或人类标注语义准确率。

实际Schema9临时库N=1k/10k/100k，分类/时间声明、5%明确历史变化和25个旧summarize后，主文件约3.31/28.03/277.66MB；FTS约0.23/1.99/19.63MB。100k共105026版本，原始行全部保留；每个旧摘要平均新增分配约3.04/3.36/5.76KiB，重复调用额外分配0。归档oracle574/5555/56431条仍留同库/索引，逻辑字节不冒充物理独占页，未来M4-C认知成本未验证。

**M4-C生产准入NOT_QUALIFIED。** 原prepare固定4问×5轮，100k p95在25摘要前/后约4763/6452ms，明显超过750ms观察预算；不会用低p50、另一检索路径或删数据掩盖。闭域测试通过不替代生产独立来源/反例、持久metadata/操作CAS、新writer删除恢复或真实语义验证；建议下一独立授权先诊断慢查询、冻结这些契约，再评审M4-C范围。原1500字摘要和FTS按未索引memory_id删除的潜在扫描仍记录，未改生产SQL或安全条件。

本轮代码仅独立实验及测试；生产/配置/Schema、原105份测试资产、原M4-A代码/报告和冻结检查点协议保留。fusion/rank/compact和正式恢复关闭，Trusted Checkpoint2-B仍未授权。没有真实用户数据/备份/QQ/付费服务、云资源、硬件或依赖操作。离线/外部已发数据、媒体/第三方writer、物理残留及跨回滚域新鲜度未声称解决。检查点fc84c6a保留；最终提交/远端一致以Git核验为准。交付后立即停止，等待审阅，不进入M4-C；D/P/T、Portable及其他安全恢复计划完整保留。

以下为历史交付，原阶段数字及“下一入口”保留当时语义。

2026-11-23（Asia/Shanghai）完成 **Memory V2.1 · M4-A：记忆巩固、动态降权、归档与自然遗忘架构设计**。实际检查远端main/本地均为`37e7ac9`且工作区干净；**业务继续v0.6.0a36 / Schema9**，没有生产M4、数据库迁移或真实记忆整理/删除。

## 当前设计交付：M4-A生命周期架构与隔离模拟

[完整架构与七类规则](docs/memory-v2/M4-A-architecture.md)、[现有代码审查](docs/memory-v2/M4-A-code-audit.md)、[独立测试计划](docs/memory-v2/M4-A-test-plan.md)、[实际结果/限制](docs/memory-v2/M4-A-results.md)及[机器验收记录](docs/memory-v2/baselines/M4-A-verification.json)已保存。原事件、多次互动、阶段总结、稳定解释、待确认信息分层；解释仍inferred，原始/独立来源与精确版本不因总结而丢失。重要性、任务相关性、来源可信度与注意活跃度分开，降权/停止主动召回/归档不改变事实或人格关系状态。核心事件、重要人物、开放承诺及安全控制有依据保护，但不豁免更正和隐私删除。

审查确认已有P4整理和精确summary依赖可复用，当前1500字拼接/首源时间不是完整巩固；Schema9只有七类及版本底座，没有持久archive/attention与maintenance操作幂等元数据。未来最小两个metadata对象和来源独立性缺口的迁移必要性/风险已提案，**本轮未改Schema或旧迁移**，未将旧未知来源补成可信证据。M4-B需用户审阅后另行决定。

[隔离标准库模型](experiments/memory_lifecycle_m4a/README.md) **46 passed、0 failed、0 errors、0 skipped**，其中45项正常/拒绝检查、1项全可信材料共同回滚的限制演示，后者不是防护成功。模型无nianqing import/Provider/网络/生产数据库；RLock与copy-on-write不是断电耐久证明，SQLite只备份内存合成JSON。首次42通过/2个fixture构造错误的诊断已保留，修复helper未改场景期望。

原有兼容测试实际 **213 passed、0 failed、0 skipped**（21.49秒），其中真实AstrBot框架替身11项、本地202项；覆盖原Schema迁移、M3-C上下文、D2历史安全、pending对账、恢复预检及时间系统。**本轮未重新运行业务完整回归**；2172通过仍仅为M3-C历史记录，不能与本轮模型/兼容数混为新增M4已通过完整验收。

独立20类场景和预声明0/7/30/180/365/1825天合成轴，离线873天不输入经历；末期969个原始样本、1个派生解释版本，959次重复投递不加记录/可信度。5次同证据整理没有多造认知版本。示例策略1为active66/warm45/dormant158/archived284/protected417；阈值乘2/4仅作敏感度对照、不是生产校准。原始项不改、人格/情绪/关系/目标与外部操作效应均0；归档不减少合法存储，总量仍增长，保护占比受人为等量七类分布影响，不当作真实长期结果。

**fusion/rank/compact继续默认关闭，正式恢复关闭，Trusted Checkpoint2-B仍未授权。** 无真实用户数据/备份/QQ或付费API操作，无采购/云资源/依赖变化。生产语义质量、独立源/反例覆盖、历史支持当前认知契约、未覆盖writer/媒体与离线/跨设备恢复等仍未解决。下一入口M4-B只建议在用户审阅后先完成最小持久metadata、精确输入/幂等及删除覆盖；M4-C受限巩固、M4-D归档联动分阶段。M3-B质量补强、M3-C真实资格、D1—D5、P6—P8、T1-C/D/E、Portable及其他安全恢复计划完整保留。本轮提交推送后停止，不自动进入M4-B。

以下为业务与设计历史，各阶段测试和“下一入口”保留原时点语义。

2026-11-23（Asia/Shanghai）本轮完成 **Memory V2.1 · M3-C：受信上下文选择、组织与可逆压缩**，交付 **v0.6.0a36 / Schema9**。核对的main开发基线37b47a6；保留原工程、人物ID、Schema和全部历史成果，没有迁移或新依赖。

## 当前运行交付：M3-C受信上下文

[技术设计](docs/memory-v2/M3-C-context.md)、[合成质量/规模/限制报告](docs/memory-v2/M3-C-results.md)和[机器验收记录](docs/memory-v2/baselines/M3-C-verification.json)已保存。新增只读`memory_context`需求选择器与`context_codec`可逆编码，复用M3-A/B权威候选、C3事件原子、D2来源/权限/精确版本核验。原始完整句、否定、不确定、冲突、未知时间和多人物ID不由摘要改写；事件装不下则整体省略，不能裁掉相反结果。事实、人物关系、事件分区预算可按需求借用，历史另受原上限与完整轮对约束。

编码仅共享字段表、重复字符串与原序文本片段，逐字还原所选文档；不能把有损选择叫作无损记忆。最终披露片段以无正文`context_v1`manifest绑定原Schema9读取账本，保留确切memory_id/revision/source_event、上游及事件/人物关联版本；未选候选不登记。原模型前后/提交guard、历史闭包和在线隐私删除继续核验，未回放人格、情绪、关系、目标或QQ操作。compact路径只用传入候选，不借旧prepare事实补集掩盖rank漏召；原默认prepare未替换。

最终实际验收：**专项188 passed；完整回归2172 passed，0 failed、0 skipped（pytest267.17秒，JUnit267.118秒）**，其中真实AstrBot4.29.4框架配替身282项、本地1890项；较2097基线新增75项（65本地/10框架）。专项是完整集合子集，不重复相加。173文件执行前后manifest一致，101份原测试资产及受保护的storage/迁移、QQ/宿主入口、配置、journal/recovery和冻结协议字节不变；Ruff、175文件格式、163包冻结锁检查及git diff检查通过，仅原audioop警告。真实QQ、真实模型、云/付费API、Windows和SSD验收均未运行。

封存20问×3轮×4组共240次合成质量对照（Agent明确标注，不是独立人工准确率）。原候选raw→packed完整预期信息保留 **44.64%→62.50%**、平均字符 **1842.50→1563.35**；rank输入 **41.07%→58.93%**、**1699.95→1445.60**。每组空集12/12，冲突整体披露3/6→6/6；240次编码逐字还原、来源/版本/权限/实际账本/预算/只读违例0。输入漏召、选择/预算省略和编码损失分开报告：512字符场景仍0/12，1200字符limit1仍遗漏标注的合作经历；部分项目进展只保留未确认元数据。M3-B历史/人物/改述漏召不因压缩而解决，也没有改原黄金答案。

最终1k/10k/100k各48次与8并发；rank+packed各12/12可用、并发8/8，prepare p50/p95 **10.61/48.95、17.68/53.40、46.22/74.62ms**，100k峰进程RSS132.04MiB（含生成/导入，不是单次分配）。原候选packed仅6/12、6/12、3/12可用，其预算拒绝单独保留，不能和成功样本作速度倍数对比。无观察器正式运行，状态指纹不变；不代表任意大库查询或Windows/SSD的SLO。真实Token和模型对表编码的理解尚未测。

**融合继续默认关闭，rank默认关闭，compact默认关闭/没有生产接线，正式恢复激活关闭。** M3-B生产质量准入仍未通过；不建议凭本轮合成结果开启。旧未知历史、未覆盖writer/辅助输入、媒体临时文件、隔离恢复新metadata完整资格、外部Provider已收内容与离线/整盘回滚风险未声称解决。Trusted Checkpoint2-B仍未授权，不新建云资源，不需采购或开通服务。

下一建议入口为另行授权的M4分类巩固/降权/归档设计，先验证精确证据、合法历史与删除闭包，不以自然遗忘代替隐私删除、不重复累计状态。M3-B质量与真实上下文资格、D1—D5、P6—P8、T1-C/D/E、Portable和未完成安全恢复计划均保留。开发检查点062fd2a保留，最终提交与main同步结果以交付Git核验为准；本轮完成即停止，不自动进入M4。以下记录保留历史语义。

2026-11-22开始的本轮完成 **Memory V2.1 · M3-B：多维记忆检索与智能排序**。核实的远端/工作区开发基线为`932875b`，不是仅假设599896b；交付 **v0.6.0a35 / Schema9**。用户明确接受暂无人工数据时采用标明来源的Agent合成基准。原工程、Schema、人物身份和全部既有测试资产保留。

## 当前运行交付：M3-B多维检索与可解释排序

[技术设计与审查](docs/memory-v2/M3-B-ranking.md)、[独立分级数据](docs/memory-v2/M3-B-dataset.md)、[完整质量/性能/限制](docs/memory-v2/M3-B-results.md)及[机器验收记录](docs/memory-v2/baselines/M3-B-verification.json)已保存。复用原MemoryStore、FTS5/jieba、精确版本/来源与C3/D2权限机制，新增只读rank接口，按话题/任务、稳定人物、明确事件、真实已知时间、关系经历、来源证据与有依据的重要性进行序数排序。三种预声明策略经开发/验证对比选择lexicographic；不是固定权重凑分或事实真值模型。

权限/证据在路由LIMIT前核验，候选池内排序后最终LIMIT；新快照重核完整选中项及披露事件，处理无epoch撤源和NULL head。显式事件限定投影贯穿candidate/fresh/fusion/context_valid/实际读取回执，避免同名事件候选串入另一个事件。保留完整item权威全等检查，不放宽来源门。修复FTS物化/优化器谓词顺序与证据JOIN全表扫描，没有迁移、索引或新运行依赖；不修改QQ、状态writer或重放人格、情绪、关系和目标。

实际最终验收：**专项99 passed；完整回归2097 passed，0 failed、0 skipped（pytest 258.74秒）**，其中真实AstrBot4.29.4框架272项、本地1825项，较2038基线净增59。只有既存audioop警告。167文件执行前后source manifest一致；97份原测试资产、gold20/gold22/多轮黄金及已发布迁移与基线字节一致。全仓Ruff、169份格式、冻结锁与差异检查通过。专项属于完整回归，不重复累计；真实框架Provider/QQ仍是本地替身，不是外部验收。

48条合成集新/旧API对照：Recall@10 **0.8120/0.9274**，nDCG@10 **0.8139/0.8548**，无关返回比例**16.47%/64.06%**，空集正确率**100%/44.44%**。新排序选择/安全契约违例0，跨owner/scope及删除/撤源泄露0，来源/确切版本准确率100%；降低误召但存在漏召与排序损失，**不宣称质量全面改进**。具体考试名复合成绩句式未被原C3识别为冲突，标注冲突保真仍0，保持pending而不扩解析凑答案；语义改述、历史和部分人物问法仍欠缺。第一次封存报告的事件域10次违例完整保留，修复后再评估不再是从未接触holdout；未改黄金或调语义权重。

最终1k/10k/100k每档9类×3轮新排序27/27可用，8并发各8/8；p50/p95约**4.26/15.67、7.91/15.63、35.66/237.87ms**。真932875b旧实现分别21/27、18/27、6/27可用，拒绝另记，不能拿不同成功样本算倍数。100k峰进程RSS149.45MiB；插桩100k8并发仍受观察器开销预算拒绝，保留诊断。SQL观测写入0、状态指纹不变、scope/source违规0，无Windows/SSD或真实业务SLO资格。

独立40轮实际上下文测量无错误/预算/提交不变量违规；默认记忆+历史平均字符849.125→800.375、p95同为2437；只测真实组装组件与回执，不是Token/完整Provider用量。紧预算两路退空不能称质量提升。原gold22/gold20/固定多轮严格串行独立重跑，答案未变，旧默认prepare现有质量违例也公开保留。[Embedding研究](docs/research/M3-B-embedding.md)及非神经TF-IDF/LSA对照已保存；未取得真实权重/模型级分发及Windows资格，不接神经模型或LSA，不添依赖/向量库。

**融合继续默认关闭，rank默认关闭，正式恢复激活关闭，生产质量准入未通过。** 没有真实QQ/付费模型/云资源/用户数据操作，无硬件采购或服务开通要求。Trusted Checkpoint2-B仍未授权，原安全任务和M4、D1—D5、P6—P8、T1-C/D/E及Portable规划保留。下一只建议另行启动M3-C的受信上下文选择/压缩与回执保真；本轮完成提交推送后立即停止，不自动进入。

开发检查点`63279ea`、`c79ff31`、`d2481e5`、`05e52a4`保留审查/标签、排序实现、fresh与性能安全修复、事件域及原始封存失败现场。最终提交号及远端一致/干净工作区以交付Git核验为准，不把检查点当最终已同步。以下Trusted Checkpoint文档与更早运行阶段记录完整保留历史语义。

2026-11-22（Asia/Shanghai）。本轮完成 **Trusted Checkpoint Phase 2-A最终设计审查与Phase 2-B外部测试准入准备**，基线`f8a58f7`。仅文档，业务仍`599896b` / **v0.6.0a34 / Schema9**，未修改或重新执行既有模型/业务测试。

## 当前交付：Phase 2-A最终审查与2-B准入文档

[最终审查](docs/memory-v2/trusted-checkpoint-phase2a-final-review.md)明确G-DOC、外部原语测试、I07、独立性、完整协议及生产的不同门；DynamoDB + Cloudflare DO继续是首选测试组合，不重复选型。[故障域证据清单](docs/memory-v2/trusted-checkpoint-independence-checklist.md)16项当前均NOT_PROVIDED：账户名/云品牌不构成独立证明，必须审查管理员/恢复因素、代码/路由/根key/namespace更换、CI、备份和见证自身恢复能力。没有真实证据就不发最新性资格。

[RFC-I07-001](docs/memory-v2/trusted-checkpoint-I07-proposal.md)只提出待审阅的两处文字修订：区分业务幂等、外部副作用及基础设施按次计量。状态PROPOSED_NOT_ADOPTED，原Phase 1协议/交接/故障矩阵均未改。未知副作用不得重发，预算不足仍阻断；若要求任何RPC重试绝不增加第三方费用，当前候选仍不满足，不以澄清偷偷降低合同。

[Phase 2-B执行手册](docs/memory-v2/trusted-checkpoint-phase2b-runbook.md)提供AWS01—09、CF01—07、JOINT01—06，共22个未来外部验收场景，当前全部NOT_RUN。覆盖强读、并发CAS、跨10分钟窗口的长期幂等、真实主/见证旧备份恢复、双端不一致、权限及独立性；限制演示不能算防护通过。[权限/预算/地域/资源需求](docs/memory-v2/trusted-checkpoint-phase2b-access-budget.md)列最小角色、销毁责任、精确网络、48小时/调用上限及USD30示例预算（仅提案，无费用授权/账单硬上限），当前AUTH01—08全部UNSET，不收用户密钥。

全信任域同时回滚依然无法自证。第三独立根/合格硬件只有在每次确认前参与、现场可核验且不在联合回滚域时才可能改善；不能用定期签名、简单2-of-3或HSM保钥假装解决，未实现/采购任何第三根。

**本轮真实云API/资源/凭据接收均为0，未运行模型、密码学或业务完整回归。** 既有36模型通过（含1个限制演示）与2038业务通过均只是历史结果；本轮仅核对原报告/源码哈希、文档引用及仅文档diff。Schema9、代码/配置/依赖/模型/黄金数据、融合默认关闭及正式恢复关闭保持。当前G-EXPERIMENT未授权、G-INDEPENDENCE未验证、生产CLOSED。完成后停止，等待测试环境明确授权；不自动进入2-B。其余Memory V2.1、M3-B/C、M4、D1—D5、P6—P8、T1-C/D/E、安全恢复及SSD规划保留。

文档核验实际结果：仅9份文档变更，清单外252份受版本控制文件与f8a58f7逐字节一致；271处本地链接可解析，16项独立性证据均未提供、22个云测试场景均未运行、8项授权均UNSET；3份冻结合同与01f8edb一致，原模型3份源码匹配历史报告哈希，I07引用与原文一致，`git diff --check`通过。这些不是新增协议/云/业务测试通过数。

以下为Phase 2-A原始交付及更早历史，不把当时测试或下一步建议算成本轮执行。

2026-11-22（Asia/Shanghai）。本轮完成 **Trusted Checkpoint Phase 2-A：云端可信锚点技术选型与隔离原型准备**，基线`01f8edb`。D架构和Phase 1总体设计均已由用户接受；运行仍`599896b` / **v0.6.0a34 / Schema9**，不新增业务版本/迁移。

## 历史交付：Trusted Checkpoint Phase 2-A选型与模型

[选型/见证/密钥/接口与风险报告](docs/memory-v2/trusted-checkpoint-phase2a-selection.md)比较DynamoDB、Cloudflare Durable Objects、Spanner及此前etcd证据；[官方来源清单](docs/research/trusted-checkpoint-phase2a-sources.json)固定19份官方GitHub文档/API源码的commit、SHA-256和相关行，另记1条404未用作依据。没有开放新的网络目标、部署云服务或引入依赖。

建议下一次隔离外部验证用**DynamoDB单区域强一致主存储 + Cloudflare SQLite-backed DO独立见证候选**；不是已验收生产组合。强读需显式启用，DynamoDB事务原生token只有10分钟，故需长期operation/effect/phase索引；MRSC/内部witness与独立ROOT_RECOVERY_FENCE分开。没有实际两账户、权限/备份/恢复图与演练，**故障域独立性未满足/未验证**，价格/区域/配额及真实网络仍待实测。

[独立标准库参考模型](experiments/trusted_checkpoint_phase2a/README.md)只存合成随机身份/承诺，验证内部stage→独立见证CAS→publish，以及注册三状态、准确seq/前驱、操作/阶段幂等、旧主快照/同seq控制索引回滚、见证不可用、并发和中断保全。不导入业务包，不创建SQLite文件或监听网络；没有认证/签名器、完整wire/六状态/硬件流程或生产适配器。可信基线/本地证明/独立性均为测试注入假设，不是生产开关。

实际验收：**本地参考模型36 passed、0 failed、0 errors、0 skipped**，其中35项模型正常/拒绝检查、1项所有信任域同时回滚的限制演示；后者证明旧状态仍可能被接受，不能当防护成功。[机器报告](docs/memory-v2/baselines/trusted-checkpoint-phase2a-model.json)保存case ID、源码哈希及真实验证边界。格式/静态检查和文档核验另记，不与模型测试累计。**真实云服务测试0，密码学/真实耐久/身份与故障域独立性未验；本轮未重跑2038项业务完整回归**，旧数字仅为a34历史基线。

变更范围核验：交付12份文档/报告/隔离原型文件，清单外244份受版本控制文件与HEAD逐字节一致；251处本地文档链接、19份下载官方来源哈希、模型源码哈希/AST与独立import、Ruff及diff检查通过。Phase 1冻结合同原文未改。I07“费用”与供应商按次RPC计费的解释差异已记录为待审阅项，不以幂等声称全部重试免单。

Schema9、全部既有业务/配置/测试及黄金答案保持。融合默认关闭、正式恢复关闭；没有真实用户/备份/QQ/付费模型操作。下一入口Phase 2-B需用户审阅后另行授权独立测试账户/最小权限身份、区域/驻留、预算及服务网络；不得把凭据贴进Git或日志。本阶段完成后停止，不自动进入2-B。M3-B/C、M4、D1—D5、P6—P8、T1-C/D/E、安全恢复及SSD量产规划保留。

以下Phase 1及更早记录保留历史语义；Phase 1总体设计现已被用户接受。

2026-11-22（Asia/Shanghai）。本轮完成 **Trusted Checkpoint Phase 1：协议与故障模型冻结文档**。仓库基线`91269a1`，业务仍`599896b` / **v0.6.0a34 / Schema9**。用户正式确认D方案，本轮不重新选型，不增加运行版本或迁移。

## 历史设计交付：Trusted Checkpoint Phase 1（总体已接受）

已保存[严格协议字段/签名/六状态与I01—I16](docs/memory-v2/trusted-checkpoint-phase1-protocol.md)、[云硬件独占交接/首次注册/凭据及量产](docs/memory-v2/trusted-checkpoint-phase1-handoff.md)、[24类故障矩阵/反例计划](docs/memory-v2/trusted-checkpoint-phase1-fault-model.md)及[8条纯合成符号轨迹](docs/research/trusted-checkpoint-phase1-synthetic-cases.json)。字段区分Schema9、未来dataset_generation、外部checkpoint_seq；冻结operation幂等、准确前驱、删除floor前缀、唯一session/fencing及源冻结→目标准备→源释放→目标激活规则。

D产品原则固定为云端强一致可信元数据 + 独立认证凭据 + 可选合格独立硬件离线锚点 + TPM本机辅助。无网络且无当前合格硬件authority时仅诊断，不读私人记忆、不调用模型、不向QQ出站；旧缓存、系统时间、普通签名和普通FIDO计数器不得降级。云/硬件不能双主，未知交接不按超时回退。

文档明确唯一离线根丢失不能靠备用登录key证明最新floor，云端旧备份也须独立高水位见证，元数据不能恢复缺失journal；明文旧读者/恶意主机、离线副本及已出站内容仍有边界。与现有Schema9、privacy journal、online_v1及pending对账逐项映射，不伪造全writer资格或修改原证明。

**本轮没有实现任何生产功能，也没有重新运行业务完整回归。** 仅做文档链接、JSON结构/引用及仅文档差异检查；8条轨迹是未执行的测试设计，不是8项协议测试通过。a34的2038 passed / 0 failed / 0 skipped仅为历史结果，原测试文件/黄金答案未改。融合默认关闭、正式恢复关闭，代码/配置/依赖/数据均不变。

文档核验实际结果：本次9份文档资料、245处本地链接可解析；6状态、16不变量、24故障场景及8条符号轨迹引用一致，JSON无重复键；交付清单之外240份受版本控制文件与HEAD逐字节一致，`git diff --check`通过。以上只是结构与变更范围检查，未运行状态机、签名、硬件或业务测试。

Phase 1文档完成后停止，等待用户审阅；Phase 2尚未开始，后续须另行指令。M3-B/C、M4、D1—D5、P6—P8、T1-C/D/E、剩余安全恢复及SSD规划完整保留。

## 历史设计审阅：便携 SSD Trusted Checkpoint 架构研究

以下为`91269a1`原研究交付，待审阅措辞保留历史语义；D方向现已确认，具体合同以当前Phase 1为准。

2026-11-22（Asia/Shanghai）。完成**跨回滚域可信检查点架构研究与可行性设计**，未实施。审查基线599896b；运行版本保持v0.6.0a34 / Schema9。

独立文档见[架构设计](docs/memory-v2/trusted-checkpoint-architecture.md)，涵盖威胁模型、A—D方案的十维比较、最小元数据合同、云/硬件独占交接、十类异常的启动/读/写/恢复准入矩阵、量产成本/体验、与现有pending和隔离恢复的兼容及分阶段验收计划。推荐云端强一致元数据根为第一候选，最终可选合格硬件离线根；TPM不作为跨Windows唯一根。

关键限制：完整性/签名/时戳不是最新性；外部head不能恢复已丢失删除日志；无网络无独立可信设备时严格离线不可保证；旧明文读者和恶意宿主不受元数据服务自动保护。云/硬件服务、密钥库和迁移均未实现，不把既有all_writers_verified=False或恢复报告升级为完整资格。

官方站点受现有网络策略限制，通过允许的官方GitHub仓库核验8份固定commit与SHA-256资料，[来源记录](docs/research/trusted-checkpoint-sources.json)区分编辑稿/参考实现/产品资格。未改变网络授权或安装依赖，未部署服务或测试真实硬件。本轮只做文档链接、JSON、差异和运行文件未改检查，**没有重跑业务自动化测试**；2038/0/0仅是a34历史回归基线。

业务代码、Schema、配置、用户数据和备份保持；融合默认关闭、正式恢复关闭。路线图已更新，全部后续Memory V2.1/M3-B/C/M4、D1—D5、P6—P8、T1-C/D/E与SSD规划保留。设计保存后停止，等待审阅，不进入实现。

以下为当前a34运行交付及更早历史执行记录。

更新日期：2026-11-22（Asia/Shanghai）。基线 `059a9e2` / v0.6.0a33 / Schema9，本轮完成独立安全任务 **在线 pending intent 可信对账**，交付 v0.6.0a34 / Schema9。

## 当前运行交付：在线 pending intent 可信对账

实际验收：**专项165 passed、0 failed、0 skipped；最终完整回归2038 passed、0 failed、0 skipped，238.65秒**。其中真实AstrBot4.29.4框架264项、本地1774项；原1990项保留，新增48项，原95份受版本控制测试文件字节未变。只有既有audioop弃用警告。最终158文件源码manifest前后一致，155份Python AST、全仓Ruff/158份格式、冻结锁文件和差异检查通过。专项包含在全套中，不重复累计。

开发前先审查登记→SQL事务→完成确认的生命周期并输出风险/方案。仅对有完整新证明的私人删除与来源撤销实施受信、显式对账：原状态精确匹配才重放，原 SQL 已提交则只补完成，重复调用不重做。未知、旧无证明、普通纠错/共享动作、标记/来源不匹配、过期 checkpoint、安全预算或文件实例不符均拒绝，不把“未执行或已回滚”伪称为可细分的确定原因。

复用Schema9 audit绑定与独立journal，新增无正文版本/范围证明和两阶段验证；完成登记先取得已持久提交效果，再重新加锁核验。原完成路径也参与同一SQLite写锁；启动只做验证，不自动修复或强制完成。补充真实反例后加入本地文件实例保护，普通未标记备份不能冒充在线库。复制/迁移后的pending须受信审查，这不是跨设备/整盘回滚保护。

最终实测见[机器报告](docs/memory-v2/baselines/online-pending-intent-reconciliation.json)。[交付与风险说明](docs/memory-v2/online-pending-intent-reconciliation.md)保存状态表、API、兼容规则及可信前提；旧1990项只是基线，不算本轮已执行结果。修复副本权威边界时中止的1081项部分通过记录不作为完整回归验收。源码冻结后重新跑全套，以最终结果为准。提交号和远端同步以最终Git核验为准。

本轮没有Schema迁移、QQ接口改动、新模型调用或真实用户数据操作；融合默认关闭、正式恢复关闭。旧pending、非私人动作证明、未知writer/媒体文件治理和独立跨回滚域可信检查点仍待后续；M3-B/C、M4、D1—D5、P6—P8、T1-C/D/E及SSD规划全部保留。完成后停止，不自动进入下一阶段。

以下a33及更早记录保留历史语义。

更新日期：2026-11-21（Asia/Shanghai）。本轮基线 `950a896` / v0.6.0a32 / Schema9，完成 **D2-B2-B2-A：剩余写入入口来源审计与最小补强**，交付 v0.6.0a33 / Schema9。

## 历史交付：D2-B2-B2-A 可信人格写入依据

实测：**专项306 passed、0 failed、0 skipped；最终完整回归1990 passed、0 failed、0 skipped，pytest报告238.08秒**。其中真实AstrBot4.29.4框架262项、本地1728项，原1962项case ID全部保留，净增28项。另行框架诊断复测5项通过，不重复累计；此前偶发用例在本轮各全套及复测均通过，强制撤源/换版用例产生预期安全拒绝，历史偶发根因仍未确定。仅1条既有audioop弃用警告。最终154文件源码manifest无漂移，151份Python AST、全仓Ruff/154份格式、冻结锁文件和差异检查通过。

首轮全套1974通过/1失败/14错误，定位旧Schema6 fixture和合法历史消费兼容；第二轮1989通过/1失败，定位事件身份容器与事实证据混淆。均已修复并完整重跑，未删除原断言或放宽门限；中间失败不作为验收通过。实测命令、诊断类别、可复现采集器及未覆盖风险保存于机器报告。提交号与远端同步以最终Git核验为准。

按风险审查记忆、人格、情绪/关系、目标、自主活动、QQ体验和多模态入口，仅补强原 `PersonaService.change`：在原事务中登记实际依据 ID、确切版本、来源事件/性质、人物、作用域及用途；复用既有辅助读取安全门核验依赖，不复制私人正文或推理。现有人格及历史是原数据，来源回执复用audit，不改Schema或迁移。重复有效写入幂等，回执失败整笔回滚；模型投影和辅助历史不得拿今天head冒充旧写入依据。未知旧行保持未知并保守过滤，不清空原始人格、不重放历史影响。

隐私清理沿原命中字段同步删新回执，隔离恢复复用同一清理器；只检查合成数据和副本。已有历史安全门、队列cap、QQ驱动、预算及急停保留；融合默认关闭、正式恢复激活关闭。安全门仅增加不含私人输入的固定拒绝类别诊断，不改门限。

实际测试结果见本轮[机器报告](docs/memory-v2/baselines/M3-A2-D2-B2-B2-A-writer-sources.json)。本轮[交付及覆盖清单](docs/memory-v2/M3-A2-D2-B2-B2-A-writer-sources.md)区分已经补强、仅审计及未覆盖入口；目标直接写入、社会贡献/consent逐次版本、第三方writer、媒体文件归属与跨设备风险仍保留。**在线pending intent可信对账**和**跨回滚域最新可信检查点**是两个后续独立入口，本轮均不实现。完成后停止，不自动进入其他阶段。M3-B/C、M4、D1—D5、P6—P8、T1-C/D/E和SSD规划不变。

以下B1及更早正文、数字保留历史语义。

更新日期：2026-11-21（Asia/Shanghai）。本轮基线`ca2eace`（v0.6.0a31 / Schema9，历史完整回归1943项通过），完成Memory V2.1 **M3-A2-D2-B2-B1：离线备份、隔离恢复与剩余来源审计**，交付v0.6.0a32 / Schema9。

## 历史交付：D2-B2-B1 离线备份与隔离恢复审计

先以合成备份复现两处残留：隔离重放漏清Schema9读取边和受保护辅助状态指纹；未知pending活动取消后decision正文仍存在。新增`recovery_privacy.py`只在已隔离副本中复用在线清理及只读核验，不增加权威库、迁移或激活入口。封存和每次预检重新核验已登记目标、读取胶囊、显式证据及任务；已知残留、跨人物登记或超预算则拒绝。未知/缺失历史、无完整cap终态及Schema8无账本明确报告；`all_writers_verified=False`、`activation_enabled=False`，报告不升级为正式使用许可。

保留原隔离重放的保守策略：备份前已经完成的更新不重复删除稳定ID当前快照；备份后或未completed的登记重放到副本，不补写在线库已应用标记。失败回滚副本且保留隔离，原始备份与独立journal不变；在线仅写必要恢复审计。受影响人物dialogue仍按原隔离策略裁剪，不能把这种副本视为完整合法状态重建。

实际测试：**专项67 passed、0 failed、0 skipped；最终完整回归1962 passed、0 failed、0 skipped，231.93秒，其中真实AstrBot4.29.4框架262项、本地自动化1700项。原1943项测试文件保持，新增19项；专项和复测不重复累计。仅1条既有audioop弃用警告**。最终命令`uv run --frozen --extra integration pytest -q --tb=short -o faulthandler_timeout=45 --junitxml=/tmp/nianqing-b2b1-final-full.xml`。实测、152文件源码manifest和风险见[机器可读报告](docs/memory-v2/baselines/M3-A2-D2-B2-B1-offline-recovery-audit.json)。

修改前两项失败用于确认真实残留，不当作安全通过。首轮全套1959通过/2失败出现既有框架安全门撤回，相关8项独立复测及最终全套通过；触发原因未充分定位，本轮未改相关核心或放宽门限，后续仍需观察时序稳定性。最终全套源码哈希前后一致，149份Python AST、全仓Ruff/152份Python格式、冻结锁文件和差异检查通过。Schema/已发布迁移、在线记忆及历史安全门、隐私journal格式、QQ驱动均保持。提交号及远端同步结果见最终Git核验和交付汇报。

审计、覆盖清单及重大剩余风险见[D2-B2-B1说明](docs/memory-v2/M3-A2-D2-B2-B1-offline-recovery-audit.md)。媒体Provider共享输出归属、断电临时文件、未知writer、运行权限撤销对齐、离线副本和跨设备可信根仅记录方案，不擅自操作真实数据。融合默认关闭、正式恢复激活关闭、QQ适配和全部后续计划保留。本阶段完成后停止，不自动进入D2-B2-B2。

以下D2-B2-A及更早正文和数字保留历史语义。

更新日期：2026-11-16（Asia/Shanghai）。本轮基线`2dd9d06`（v0.6.0a30 / Schema9，历史完整回归1850项通过），完成Memory V2.1 M3-A2-D2-B2-A在线权威库依赖闭包，交付v0.6.0a31 / Schema9，不修改已发布迁移。融合默认关闭、正式恢复激活关闭，QQ通信架构不变。

## 历史交付：M3-A2-D2-B2-A 在线失效与隐私删除闭包

本轮复用既有版本、独立删除登记、来源失效与D2-B1历史消费安全门，补齐受控的有界影响计划、精确历史处理及排队任务读取依据。不同操作继续区分：普通纠错/撤销只使失效依据不得消费，隐私删除清理已知闭包正文与可恢复派生元数据；共享撤销保留原scope合法使用，真实状态变化不否定合法历史。不通过删除该人物全部历史规避精确传播，也不重放人格、情绪、关系或目标影响。

新增`dependency_impact.py`按当前/历史确切版本、来源turn、已知派生和聊天反向读取链计划，单次规划1024记忆/4096回执/16384扫描行/4MiB/1秒受控预算不足拒绝，不静默截断。普通失效保留原文并固定标`dependency_invalidated`，隐私清理留下`privacy_erased`最小墓碑并清子读取边和辅助hash；`_invalidate`仅推进epoch。同turn用户的独立逐字陈述不因回复读取A或共享来源事件就猜为派生，已纳入本轮回归。`queued_reads.py`复用既有payload中的服务端`_read_dependencies_v1`，active未知任务拒执行、隐私清草稿；已证命中终态只脱敏并保留实际status，无可证命中且来源未知终态才按`unknown_terminal`报告留B2-B。主动语音继承原QQ任务cap，合成前后与派发重核；自身活动仅允许自身目标状态改变，其他确切来源仍须有效。全局人格字段无法按scope拆分时可能保守清该字段，不承诺所有原scope派生原样保留。独立journal失败可留pending intent导致启动拒绝，须可信对账。

目标自更新例外冻结`goal_history` rowid水位，水位后变更只能来自本活动可信事件，外部pause/revise拒绝；QQ派生体验在原写事务重核当前operation的status/结果/cap/epoch/run，阻断finish与receipt之间删除后late回执复活。已完成活动的完整已知cap引用追到`activity.complete`和活动新建目标，不只前16条evidence；派生目标隐私清理/普通取消，独立原目标只擦受影响历史解释，不重算实际progress。上述边界均纳入最终合成回归。

成功QQ操作的完整已知cap精确映射`qq-operation:<id>`及`qq.receipt`，隐私清派生体验、普通失效保留实际操作经历；完成活动须有内部completion审计，不能把enqueue来源冒充活动输出事件。Schema9未改，a30等同Schema旧程序仍可能打开本库，但不具a31新增门；部署须固定a31代码与受控队列，不能降级后继续执行这些新任务，也不宣称Schema会阻止此类降级。

实际测试：**1943 passed、0 failed、0 skipped，CLI 237.29秒（XML 237.25秒）；其中真实AstrBot4.29.4框架集成262项，其余本地自动化1681项，较基线1850项净增93项。仅1条既有audioop弃用警告**。专项及中间复跑与最终全套不重复累计。最终命令：`uv run --frozen --extra integration pytest -q --tb=short -o faulthandler_timeout=45 --junitxml=/tmp/nianqing-b2a-final-full.xml`。机器可读验收、资源上限、风险和150文件源码manifest见[本轮报告](docs/memory-v2/baselines/M3-A2-D2-B2-A-online-closure.json)。

恢复现场：保留上次中断留下的代码、新测试和文档草稿，未重建项目或数据库。上次1885 passed、11 failed仅是未完成现场，不作为本次验收；本次补完同turn独立陈述、精确证据保护、目标历史水位、迟到QQ回执及完整排队cap输出闭包等相关修复，再运行最终整套。原1850项没有因失败被删去；三项旧测试按精确清理合同改名并保留回归，其余旧测试无缺失。

静态与兼容：最终回归前后150文件manifest哈希一致，其中147份Python AST通过；全仓Ruff及150份Python格式、uv冻结依赖离线校验和git差异检查通过。Schema9及已发布迁移、D2-B1门、QQ通信驱动/契约和冻结黄金答案/历史报告保持。提交号及远端同步结果见最终Git核验和交付汇报。

设计与隐私覆盖清单见[M3-A2-D2-B2-A在线闭包](docs/memory-v2/M3-A2-D2-B2-A-online-closure.md)。本轮只处理在线SQL可访问的已知依赖，不承诺WAL/空闲页/SSD取证擦除或所有离线副本删除；临时媒体文件及已外发Provider内容不在SQLite逻辑清理覆盖。未知来源继续保守过滤，不猜测全部清理；跨设备可信根、离线备份对账及未覆盖辅助writer留D2-B2-B独立验收。完成本轮后停止，M3-B/C、M4、D1—D5、P6—P8、T1-C/D/E及其他安全恢复计划全部保留。

以下D2-B1及更早阶段的正文、数字和当轮后续建议保留历史语义。


更新日期：2026-11-16（Asia/Shanghai）。本轮基线`f11c6e4`（v0.6.0a29 / Schema9，完整回归1767项通过），仅执行Memory V2.1 M3-A2-D2-B1历史消费核验，交付v0.6.0a30 / Schema9。无新迁移，融合继续默认关闭，正式恢复激活关闭，QQ接入层不变。

## 历史交付：Memory V2.1 M3-A2-D2-B1 受信历史准入与读取图重核

新增`history_validation.py`，由`RecallView.dialogue`集中准入有限历史，普通和融合路线复用同一gate。legacy/missing及仍有未知覆盖的partial不进入模型，只过滤不删原数据库记录；已知partial只有在允许的上游标记被完整闭包重核后才可能准入，不一律追认。复用owner/scope、live source、当前精确head及snapshot、支持/关联图状态，并冻结读取图签名；原模型前后、Provider路由及commit检查继续重核，无epoch变化的源或图变动也不得凭旧准备结果继续提交。

历史DAG按event去重，环、深度16、节点64、依赖1024、0.25秒验证预算或最多128条近期扫描不足时保守拒绝；这是单次受控验证/扫描预算，不是SQLite锁等待、线程调度、Provider调用或整条pipeline的端到端SLA。缺少完整读取账本的旧记录不猜测补账，合法过去版本也不会因历史查询而自动获准作为当前模型输入。

新增`dialogue_auxiliary.py`为今后新回复的原人格/社交/目标渲染收集有界受信manifest，渲染前后须同一状态；Schema9原coverage JSON列表追加`{'auxiliary_v1':manifest}`，不新增表或修改旧迁移。manifest保存实体ID、确切记忆版本、来源及状态hash，不存完整提示正文/媒体/密钥；该hash是状态指纹，不是匿名化或保密保证。旧`auxiliary_inputs_untracked`不反向补造，当前音频/图片输入仍partial，旧未知或辅助partial不追认。辅助快照遇Invalid或Unavailable（包括预算或不可追踪特殊consent）都只在当前reply回退核心人格及空social/activity提示；static仍无法验证则中断，不改持久人格、关系或目标，生成过程中来源变化也中断。人格manifest只绑定当时核心hash和已捕获change行id/hash/refs，value_hash用于生成前后对比，不要求后续完整当前PersonaState不变；合法新增兴趣不自动否定旧history。自主活动增加只读历史快照、planner前后及enqueue guard，但不宣称所有writer隐式来源链已完备。

实际测试：**1850 passed、0 failed、0 skipped，230.37秒；其中真实AstrBot4.29.4框架集成259项，其余本地自动化1591项。原1767项保留回归并按新历史安全合同适配必要旧夹具/断言，新增41项历史闭包、21项辅助来源、7项自主活动、4项QQ合成、9项聊天框架与1项主动社交框架，共83项；专项与中间复跑不重复累计。仅1条既有audioop弃用警告**。最终全套命令：`uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-b1-handoff-full.xml`。

恢复现场：分支work、HEAD f11c6e4，原5个已修改运行文件与2个新模块/4个新测试文件均保留；没有重建项目或数据库。中断前38项闭包、14项旧辅助专项日志存在，后者早于静态回退补丁，不冒充全部验收；恢复后补齐兼容修复、全部新专项及最终整套回归。原无context/generate()与裸INSERT历史夹具不能作为完整回执，已改用真实新生成contextual交接，未对旧未知历史补账；unknown旧历史测试现在明确过滤且保留原文。合法新增兴趣不误杀旧安全历史，真实reported/unconfirmed友好原句不当作AI推断；C2核实仍检查primary proof。当前STT识别/回复保持，未完整追踪的媒体历史拒绝，未实际读取音频的后续文字不伪造媒体依赖。

沿冻结C夹具100noise、关闭/开启各1次独立安全复跑：B确实读取A，失效前可召回，B新memory/revision/write receipt均0；A raw source无epoch失效后，原文留库而进入模型的B引用被阻断，两条路线2/2成立，原缺陷0/2复现。只读探针零SQL写/状态digest不变，29项源码hash与最终代码一致、运行中稳定。聚合报告为[M3-A2-D2-B1-history-gate.json](docs/memory-v2/baselines/M3-A2-D2-B1-history-gate.json)，旧黄金答案及历史报告未覆盖；本轮单次合成复验不宣称D1三重复检索性能提升、完整隐私闭环或真实环境通过。旧检索的误召和C3元数据差异仍留在报告，quality gate仅评融合cohort，已知引用路径安全分别验证两种模式。

静态与兼容：全仓Ruff、140份Python格式、uv冻结依赖离线校验、AST、a30版本/default-off、56份Markdown/497项本地链接与围栏及git差异检查通过。依赖锁仅root版本变化；Schema9/已发布迁移/恢复关闭机制、人物身份、QQ通信驱动/契约、人格/社会/目标权威引擎及冻结gold/旧基线保持。主聊天、自主planner及主动社交只追加读取核验；不更换适配器/队列/权限，不在payload保存RAM回执。无真实QQ、未经授权的付费模型或Windows/SSD验收。

原D2风险场景保留合成输入与源失效条件，验收改为“危险引用已被历史准入阻断”的安全断言，不能继续将风险仍可复现算成功；观察脚本亦需按实际阻断结果报告。历史D2-A/D1/C测试数字、黄金答案和旧基准不倒改。当前修复范围仅历史消费门与已覆盖渲染来源核验，未完成全面delete/revoke物理清理、备份删除闭包、所有辅助writer来源与恢复激活，不能声称全部历史隐私风险已解决。

详细范围见[D2-B1历史核验](docs/memory-v2/M3-A2-D2-B1-history-validation.md)。下一独立入口建议D2-B2：全面删除/撤销闭包、离线与隔离备份对账、未覆盖辅助writer来源及其并发/恢复验收；本轮完成后停止，不自动进入D2-B2、M3-B/C或M4。无真实QQ、付费模型或Windows/SSD验收；原D1—D5、P6—P8、T1-C/D/E与其他安全恢复计划全部保留。以下D2-A及更早正文、数字和当轮后续建议保留历史语义。


本人reported/unconfirmed的canonical友好原句只证明收到过真实用户陈述，沿原RecallView信任规则，不重标为AI推断，也不提升为外部确认事实；C2核实路径另验primary proofs。当前STT接收/识别/回复保持；旧未完整媒体读取依赖的语音history过滤。未实际读取音频的后续普通文字不继承虚假媒体标记，可由已授权文字Provider处理，但不能借此收到旧音频或转写；具体真实Provider路由及媒体授权检查保留，不宣称完整媒体历史已启用。

D2-A历史记录：更新日期：2026-11-15（Asia/Shanghai）。本轮基线`101c5f6`（v0.6.0a28 / Schema8，完整回归1707项通过），仅执行Memory V2.1 M3-A2-D2-A聊天历史读取依赖账本基础，交付v0.6.0a29 / Schema9。融合继续默认关闭，正式恢复激活关闭，T1-C/D/E暂停。

## 历史交付：Memory V2.1 M3-A2-D2-A 读取依赖账本基础

新增`dialogue_reads.py`与三张同库元数据表：`dialogue_read_receipts`绑定回复event/人物/scope/状态/UTC提交时间及覆盖缺口，`dialogue_memory_reads`记录实际提交记忆与确切revision/source event及direct、hard_dependency、event_evidence、inherited角色，`dialogue_history_reads`绑定实际消费历史event及其已有账本状态。只保存ID/状态等必要元数据，不复制正文、媒体、路径、API Key或模型推理；RAM内上下文绑定摘要不落库。

`MemoryStore.capture_reads`在生成前冻结已通过原权限/版本检查的上下文，ChatService在调用上下文适配器前接线，`commit_turn`在原事务中保存回执与回复；本轮更新记忆后仍保留生成时旧revision，不在提交时猜当前head。`turns=0`或回复超历史保留预算仍可登记；重复事件沿原turn receipt幂等，失败事务不留下独立账本。最终选入资料与事件投影依据分别记录，未选/超预算候选不登记为直接读取。实际使用仅指交给生成适配器，不证明模型内部注意力或引用；无context的`generate()`及未观测提交不假定使用全部prepare候选。

Schema9仅追加账本，不修改已发布7/8迁移；升级前复用可靠SQLite备份与完整性核验，异常回滚，旧程序拒读新Schema。原dialogue逐条标`legacy_unknown`且不补造依赖，不清空历史/事实/版本。当前有限历史消费仍沿原机制；可确认上游版本以`inherited/via_event`保存，未知、缺失或部分依赖明确保留，尚未进行上游完整实时重核。persona/social/activity/vision/speech等渲染输入尚无完整精确回执时记`auxiliary_inputs_untracked`，整体为`partial`，不能声称全系统读取链完整。

实际测试：**1767 passed、0 failed、0 skipped，211.57秒；其中真实AstrBot4.29.4框架集成249项，其余本地自动化1518项。原1707项完整保留重跑，新增31项读取账本、9项真实Schema8→9迁移、12项备份/删除登记兼容及8项框架，共60项；专项与重复复验不叠加为全套数量。仅1条既有audioop弃用警告**。全套命令：`uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-d2a-final-full.xml`。专项组合168项、后续4个旧夹具与恢复专项16项另过；早期中断及非最终全套不冒充完整通过。

完整回归先发现4个旧Schema重建夹具仍留有新增表，现只在共用测试teardown移除9扩展，生产迁移未因此改写；既有测试仅适配当前Schema断言、未知未来版本负例，原事实/权限/状态断言与三份黄金答案保持。原D2已知风险测试及观察脚本逐字节保留：其通过只表示仍可复现，不是安全修复。所有新增数据库、媒体与身份均为合成，框架配Provider/QQ替身，无真实QQ、付费服务或Windows/SSD验收。

检查：全仓Ruff及132份Python格式、uv冻结锁文件离线校验、AST、版本a29/default-off、55份Markdown/481项本地链接及围栏与git差异检查通过。旧Schema1—8迁移正文、C3/RecallView/fusion、人格/情绪/关系/目标及QQ适配运行代码保持；原gold与历史基准不覆盖，本轮未重新测量D1质量/延迟，不把历史指标当新跑数。

原C/D1黄金集与基准不改，原D2风险复现测试和脚本保留：A raw source无epoch失效后，B引用A却无新memory的旧回复仍可能进入history；本轮登记不等于全面失效传播。正常delete/revoke的既有清理与原source/epoch/确切版本/隐私/媒体guard保留；风险仍可复现不能记作隐私验收通过。下一优先仅建议独立M3-A2-D2-B：读取依赖闭包当前核验、未知旧历史保守拒绝/过滤、纠错/撤销/隐私删除传播、并发与恢复兼容及无新memory引用场景。详细范围见[D2-A交付与D2-B门槛](docs/memory-v2/M3-A2-D2-A-dialogue-read-ledger.md)。无真实QQ、付费模型或Windows/SSD验收；不默认开启融合，不启用正式恢复，不进入D2-B、M3-B/C或M4。原D1—D5、P6—P8、T1-C/D/E与安全恢复计划继续保留。以下D1及更早正文与数字保留历史语义。

D1历史记录：更新日期：2026-11-15（Asia/Shanghai）。本轮基线`5bdca21`（v0.6.0a27，1659项通过），执行Memory V2.1 M3-A2-D1通用词误召与相关性准入修补，交付v0.6.0a28 / Schema8，无迁移。默认`memory_fusion_enabled=False`，显式`fuse=False`及原旧prepare行为保持，正式恢复关闭，T1-C/D/E暂停。

## 历史交付：Memory V2.1 M3-A2-D1 相关性准入修补

新增纯词法模块`memory_relevance.py`，逐请求将“记录/资料/信息”等包装弱词与具体主题、引号/书名号中的字面名称、原槽位和类别分开。相邻主题保留完整词组，组内分词证据合取、多独立主题之间取并集，不把整个问题强制改成全词AND；任意free-form key或容器UUID不作正文证据。`assess`区分`explicit/weak/insufficient`，只有明确相关准入，弱匹配和主题不足不填近期事实、不猜历史主题。“记录”不是全局子串黑名单，记录仪、历史学习、病历/实验记录和《记录》等真实主题或名称仍保留。纯颜色/饮品/居住地/喜好/近期经历短问继续兼容，带额外主题的偏好/槽位问题仍须主题证据。

仅融合启用时，候选关键词和旧prepare补集先用主题词查询，避免包装弱词先占有限候选名额；关闭及显式false保持原路线。融合公开`retrieval.items`增加`relevance_level/relevance_basis`，汇总仅记录本次已评估资料的weak/insufficient拒绝数；相关性不代表事实核实、信任或confidence。不新增query持久化或跨请求查询缓存，不修改全局tokenize/候选API、排序、Schema、来源/版本/隐私/媒体或C3合同；原epoch/settings、确切head/硬依赖、支持与事件投影、模型前后及commit重核保持。

沿冻结C多轮夹具和gold20/gold22分别重跑，报告另存[M3-A2-D1-observation.json](docs/memory-v2/baselines/M3-A2-D1-observation.json)及[M3-A2-D1-static.json](docs/memory-v2/baselines/M3-A2-D1-static.json)。原B/C数字、报告和黄金答案保持，旧入口的通用词误召照实保留；仅统计长期资料精确ID/版本，history答案文本不冒充命中。该修补不做语义重排、压缩、模型推理或D2读取依赖账本。

实际测试：**1707 passed、0 failed、0 skipped，191.29秒；其中真实AstrBot4.29.4框架集成241项、其余本地自动化1466项。原1659项完整保留，新增42项相关性单元与6项框架测试，共48项；最终专项105项另行通过，不重复累计。仅1条宿主audioop弃用警告**。全套命令：`uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m3a2d1-final-full.xml`。所有新增资料为合成SQLite，框架配本地Provider/QQ捕获替身；无真实QQ、付费模型或Windows/SSD验收。

冻结夹具多轮与gold20/gold22当前独立重跑：**C冻结多轮固定路线各66个计分turn（22问题×3，不含18个开关控制turn）：修前融合R@6=60/60=100%、P@6=60/78=76.92%、误召18、空集24/27；D1融合R/P@6=60/60=100%、误召0、空集27/27。当前关闭路线保持R=33/60=55%、P=33/57=57.89%、误召24、空集24/27**。修前/修后融合prepare p95=17.969/17.978ms，含本地Provider与claim写入的service.respond p95=35.572/38.696ms，memory+history平均802.00/687.05字符、p95=2704/2361、max均3631；当前旧路线prepare/service p95=9.899/25.966ms，平均388.77字符。只读额外probe共150次，零SQL写/全状态digest不变，6次重启保留ID/版本/依赖，18个开关控制turn符合实际flag。D2独立history缺口仍6/6复现；`quality_gate=True`只对本地融合主对照，`history_ledger_resolved=False`、`real_environment_ready=False`保持。

**冻结gold20/1000noise/3重复：旧入口R=39/63=61.90%、P=39/102=38.24%、误召63、空集21/24；融合R/P=63/63=100%、误召0、空集24/24，与C静态基线质量相同。当前prepare p95旧47.583/融合89.637ms，提示平均808.20/875.15字符、p95=2765/2335、max=2765/3571，融合≤4000。原gold22 candidates R/P@5=63/63=100%、空集21/21、66次prepare风险探针零违规；其keyword公平子集仍R=27/27=100%、P=27/42=64.29%、误召15、空集18/18，与C相同，不宣称全场景零误召**。两份报告源码manifest分别22/20项核对一致、运行中稳定，Schema8与逻辑状态不变。延迟为当前机器并发完整回归/两个基准下的实测，非隔离性能提升或SLA；字数/4仅Token估算，不是完整模型输入或真实Tokenizer。黄金答案及历史报告逐字节保持，合成小集不能推导真实聊天准确率。

静态、格式、冻结依赖、文档与版本检查：全仓Ruff及127份Python格式、uv冻结锁文件离线校验通过；三份冻结gold、旧B/C及更早基线、旧测试、Schema/迁移、候选/RecallView、C3/QQ与观察计分脚本保持；54份Markdown/472项本地链接与围栏、版本a28与git差异检查通过。仅新增主题准入及融合接线，基准脚本仅补源码manifest，未改打分或黄金答案。

详见[M3-A2-D1相关性准入](docs/memory-v2/M3-A2-D1-relevance-admission.md)。C已知history read-ledger缺口保留：A raw source无epoch失效后，B旧reply引用A但无新memory仍可能留在history；合法delete/revoke继续清owner history。相关性改善不能代替隐私与真实启用验收，`real_environment_ready=False`，继续仅隔离本地观察、默认关闭，无真实QQ或付费API操作。下一优先为独立M3-A2-D2完整读取依赖账本安全任务，先冻结设计、失效传播与验收边界，不在D1顺手实现。M3-B/C、语义重排/压缩、M4、原D1—D5、P6—P8、T1-C/D/E、正式恢复激活与跨设备/Windows/SSD待办均保留。下列C及更早正文、数值、失败反例与阶段建议保留历史语义。

## 历史交付：Memory V2.1 M3-A2-C 本地启用观察与安全回退

复用B开关、人工gold20及原gold22，新增真实ChatService配固定本地Provider的多轮脚本与独立预标注夹具：8段有序合成对话、25个计分查询，默认100条噪声、关闭/开启各重复3次。精确ID/版本命中与历史文本分开计分，True→False→True控制序列不混入质量对照；覆盖人物/私群、变化与纠正、事件冲突/pending、共享撤销/删除/history、重启及回退不抹数据。原黄金答案与B基准冻结，多轮单独保存为[M3-A2-C-observation.json](docs/memory-v2/baselines/M3-A2-C-observation.json)，gold20/gold22当前重跑另存[M3-A2-C-static.json](docs/memory-v2/baselines/M3-A2-C-static.json)。

必要运行补丁只将候选search的await置于`asyncio.timeout(min(memory_candidates.MAX_SECONDS, model_timeout_seconds))`，当前最多0.75秒；`candidate_timeout`进入已有`fallback_empty`，保留有效历史，权限/版本竞争仍中断，外层取消传播。迟到search结果不采用且沿原只读事务；assemble不放入取消窗口，防late worker修改context。线程/SQL/连接锁等待、装配及重核仍有成本，不能把候选await预算称为整条pipeline的0.75秒硬SLA。

独立read-ledger diagnostic保留可复现风险：A原始来源直接失效且无epoch变化后，B旧回复曾引用A、但B没有新memory，其引用仍可能留在history。该合成操作绕过正常隐私API，不是修复或隐私通过；合法delete/revoke继续沿owner history清理。完整读取依赖账本仍须独立任务，含私人资料或多媒体的生产QQ场景不建议启用；具体真实目的地也须独立验收。

正式多轮观察揭示质量门槛未达：询问已失效的旧茶记录时，查询中的通用词“记录”让旧入口与融合入口每次重复均召回6条无关noise，预期空集失败。保留该误召、低精度及原gold，不改答案或临时增加stopwords强凑通过。脚本完成、自动测试与权限/来源/版本/只读检查通过，不能代替相关性和空集质量门槛；本轮未达到后续真实环境融合启用验收条件。

实际测试：完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m3a2c-full.xml`：1659 passed、0 failed、0 skipped，179.33秒；其中真实AstrBot框架235项，其余本地自动化1424项。原1638项保留重跑，新增15项服务观察与6项框架测试；合并专项73项通过，重复与基准请求不累计。仅1条宿主audioop弃用警告。已知风险诊断通过只表示风险被复现，质量验收仍不通过

当前gold20/gold22、多轮质量、回退及诊断：正式多轮：100噪声、8序列、关闭/开启各3重复，共150个计分回合；排除固定开关序列后每方66个受控回合。旧入口R@6=33/60=55.00%、P@6=33/57=57.89%、误召24；融合R@6=60/60=100%、P@6=60/78=76.92%、误召18；预期空集双方24/27。service.prepare p50/p95旧2.597/5.785ms、融合7.611/17.969ms；本地完整service.respond（含claim/写入、无网络/真实模型）p50/p95旧11.863/20.196ms、融合18.626/35.572ms。记忆+历史平均388.77/802.00字符、p95为1616/2704、最大2282/3631；仅两段字符之和/4启发式估算平均97.19/200.50 Token，非完整模型输入或真实Tokenizer。150次额外只读探针全表digest相同、SQL写0，6/6重启保持记忆/版本/来源、18个开关回退回合按实际模式返回；旧history ledger风险6/6复现。因此quality_gate=False、real_environment_ready=False，不建议真实启用。原gold20/22静态复跑融合R/P@6=63/63=100%、空集24/24，原candidates R/P@5=63/63=100%、空集21/21；该静态通过不能覆盖多轮误召与风险。全部是合成数据与本地替身，不宣称真实QQ/模型验收

静态与版本/文档检查：全仓Ruff通过、124份Python格式一致，uv锁文件离线校验通过；53份Markdown/本地链接450项与围栏、版本一致、默认关闭、两个报告源码hash和Git diff检查通过。未改Schema8迁移、QQ适配、人格/社会引擎或正式恢复激活

详见[M3-A2-C观察与回退](docs/memory-v2/M3-A2-C-observation-rollback.md)。当前暂不建议在真实QQ或模型上开启融合，继续仅隔离本地观察、默认关闭，不操作真实账号或付费API。下一M3-B前须解决通用词误召/无匹配空集，独立处理history read-ledger风险并验收真实授权接口；须具备本地fixtures/metrics、明确风险/回退及另行授权的受控真实非敏感观察记录，再独立确定范围，不提前开发。本轮不扩M3-B/C、M4、语义重排/压缩或read-ledger实现。Schema8、QQ、正式恢复关闭及其他D/P/T与跨设备/Windows/SSD待办保持。下列B及更早正文与数字保留为各轮历史。

## 历史交付：Memory V2.1 M3-A2-B 候选质量与受控融合

恢复记录：恢复时分支work、HEAD6dcf270，4个已修改文件和5个新增文件保留（配置、prepare/service接线、fusion、脚本/gold及专项测试）；M3-A2-B文档尚未保存，未发现已有代码成果丢失。旧日志确认90项兼容专项通过，上轮29项单元与10项框架是部分验证，不等于完整回归。此次沿现有实现补齐边界、固定黄金集评估及下述最终全套验收；没有重建项目或数据库。

新增`memory_fusion.py`接入受信`prepare`消费，`memory_fusion_enabled=False`默认关闭、字符上限默认4000；人工启用后，ChatService传真实event/run，显式`fuse=True`同样要求匹配的processing请求。普通问题融合关键词与旧槽位/共享当前事实，旧结果也经C3分类；窄自指仅实际本人，事件仅准确32hex，时间仅完整ISO日期或带时区时刻，不猜相对日期/昵称/重名，混合或不支持强结构安全empty。共享原scope与本地同槽优先保持，无匹配不填近期事实。

`facts/evidence/events`分段，context.memories仅普通有效当前事实；pending/conflict/invalid/gap/不完整覆盖等无正文，事件根/汇总仅元数据，保留未知时间、role/eligible/supports_current及coverage/truncated/read_only。epoch/settings、确切head/硬依赖、支持端点/关联边及事件投影签名在模型前后、Provider路由await后及commit事务内重核，隐藏支持也核验；无epoch变化的证据撤销/冲突仍能中断。媒体及其后代无通用上传许可，原语音历史及具体Provider guard保留。技术预算/异常/损坏报告清空长期资料、保留有效历史；stale/请求失效/隐私竞争中断，取消传播。

实际测试：**1638 passed、0 failed、0 skipped，175.84秒；其中真实AstrBot4.29.4框架集成229项、其余本地自动化1409项。原1586项完整保留重跑，新增29项融合单元、13项边界及10项框架，共52项；重复专项/基准请求不累计。仅1条宿主audioop弃用警告**。保留原1586项完整回归；合成SQLite与真实AstrBot4.29.4配Provider/QQ替身分别报告，专项重复不累计。无真实QQ、付费模型或Windows/SSD验收。最终命令：`uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m3a2b-frozen-full.xml`。全仓Ruff、121份Python格式、锁文件离线、文档链接/围栏和版本差异检查通过。

基准：新增独立人工gold20自然问题，复用原gold22及固定seed6790840、默认1000noise/3重复，显式比较同检出版本`fuse=False/True`、limit6/turns0。报告R/P@6（P以实际返回分母）、误召回、预期空集、分家族、p50/p95、字符量、隐私/无写与源码稳定；原22维持candidates原R/P@5，prepare仅全量风险探针和keyword子集公平质量比较。**千条合成噪声、自然gold20、3次重复：旧入口R@6=39/63=61.90%、P@6=39/102=38.24%、误召回63条，融合R@6=63/63=100%、P@6=63/63=100%、误召回0条；预期空集旧21/24、融合24/24，双方跨人物/私群泄露0。wall p50/p95旧4.794/37.657ms、融合17.413/78.797ms；提示字符p50/p95/max旧539/2765/2765、融合563/2335/3571（上限4000），平均旧808.20、融合875.15字符；字数/4估算平均202.05/218.79、最大691.25/892.75 Token，非实测Tokenizer。原gold22的candidates R/P@5=63/63=100%、21/21预期空集，全部66次prepare风险探针零违规；状态digest及源码hash稳定、Schema8保持。延迟含当前重核，未隔离同机完整回归负载，不是SLA；合成身份召回不等于真实聊天/事实准确率**，本轮报告见[M3-A2-B-baseline.json](docs/memory-v2/baselines/M3-A2-B-baseline.json)，原M3-A1/A2-A报告冻结。字数/4仅Token估算；合成小集不代表开放语义、生产或大规模性能。

启用须先保存质量报告、同口径相关性不退化、完整回归通过，scope/media/privacy/确切版本及支持/事件竞争/资源门槛均过，再由人工配置小范围观察，不自动改默认。旧dialogue仍缺完整读取依赖账本，已开始的Provider调用不能追回。详见[M3-A2-B交付](docs/memory-v2/M3-A2-B-controlled-fusion.md)。本轮不扩M3-B/C、语义重排/压缩、M4、全writer重算或后续D/P/T与安全恢复任务。下列各轮范围、失败反例及下一步建议保留为历史。

## 历史交付：Memory V2.1 M3-A2-A 自动召回安全修补

本轮历史基线`e1bab45`（v0.6.0a24，1532项通过），交付v0.6.0a25 / Schema8。

- 新增memory_recall.RecallView，组合既有EvidenceView/head、_matches、live_event、accessible和媒体规则；先核验当前head、原source event及最多128项硬依赖再召回。普通@shared当前事实保留原origin_scope与显式共享语义，不授历史权限；摘要不能借新版本补形成时的旧证据。
- FTS和相关槽位标签均先在SQL中授权再排序/LIMIT；最多20词/20条，颜色/饮品及喜好/偏好标签保留短问题命中，居住地和明确近期经历请求按既有槽位/类别查询。无匹配、空查询和无有效词均不recent facts兜底；正常历史沿原轮数/字符预算，失效历史先过滤再LIMIT。媒体依赖事实排除出通用召回，原opt-in语音历史及Provider路由guard保留。
- context_valid绑定actor/scope/epoch/settings、所选确切版本/依赖及历史，在检索后、service主模型前后、main Provider/媒体路由await后紧邻llm_generate前重核，commit在BEGIN IMMEDIATE内最终检查。检出陈旧时interrupted/privacy_revision_changed，仅固定审计和撤回提示；模型后失效不再提取，最终提交失败不写事实/历史或社会联动，不触发外部动作。

实际测试：**1586 passed、0 failed、0 skipped，166.27秒；其中真实AstrBot框架集成219项、其余本地自动化1367项。保留原1532项并新增46项合成来源安全与8项框架测试，重复专项不累计**。验证使用合成SQLite与真实AstrBot4.29.4配Provider/QQ替身，不代表真实QQ、付费模型或Windows/SSD验收。全仓Ruff及116份Python格式检查通过；51份Markdown/393项本地链接与围栏、uv冻结锁文件离线检查、版本及差异检查通过。仅1条宿主audioop弃用警告。完整命令：`uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m3a2a-final.xml`。回归中修复了明确居住地/近期经历查询与旧Schema6合成夹具兼容；旧测试不再要求无关话题填近期事实，视觉撤权接受提前安全撤回。

基准：沿用原gold22查询、seed6790840、1000noise、5重复，旧[M3-A1基线JSON](docs/memory-v2/baselines/M3-A1-baseline.json)保持不改；本轮单独重跑结果：**旧prepare同keyword子集R@5=35/45=77.78%（保持），实际返回分母P@5从35/175=20%升至35/75=46.67%；预期空集由0/30变为30/30，来源停用负例5次均不再泄露。修补后旧入口wall p50/p95=2.285/28.402ms（原1.963/4.894ms，新增安全核验有开销）。独立candidates保持R/P@5=105/105=100%、35/35空集、零泄露和零SQL写，wall p50/p95=4.589/14.730ms，SQL p50/p95=3.355/13.480ms；状态digest与源码hash稳定。聚合报告见[M3-A2-A-baseline.json](docs/memory-v2/baselines/M3-A2-A-baseline.json)**。新报告的keyword_fair_comparison.prepare_baseline是修补后入口，不冒充旧版本基线；只在同keyword子集按原口径比较，不推导开放语义或规模性能。

历史限制：旧dialogue没有完整读取依赖账本。正常隐私操作沿owner epoch清理对话，直接源事件失效阻断该轮，但无法证明任意旧回复引用的所有更早资料都仍有效；已开始的Provider调用也不能追回已上传资料。详见[M3-A2-A交付](docs/memory-v2/M3-A2-A-prepare-safety.md)。

下一入口建议M3-A2-B候选质量与受控融合，须另行授权；消费需保留权限、确切版本/硬依赖、C3证据状态及具体媒体目的地检查。本轮无新表/迁移/依赖/Provider/配置、候选融合、语义重排、压缩或M4巩固遗忘。D1—D5、P6—P8、T1-C/D/E及安全恢复/跨设备/Windows/SSD任务保留。下列M3-A1失败结果与后续建议保留为当轮历史，不倒改为本轮结果。

## 历史交付：Memory V2.1 M3-A1 只读多维候选

- 新增memory_candidates、显式MemoryStore.candidates及五类原管理命令；FTS5/jieba关键词、实际actor人物/当前about_person、准确事件、明确发生时间及显式历史元数据召回，多路并集轮转，按memory_id+revision去重。原prepare与自动聊天未替换，未实现语义重排/新模型调用。
- 当前/冻结ACL、来源、硬依赖、媒体及C2权限在每路最终WHERE中先核验后ORDER/LIMIT；廉价结构化维度先MATERIALIZED选择ID且不提前LIMIT，防无权高排名行挤占名额，也避免1k无关noise先耗ACL预算。原C3关联_rows新增受控view hook，默认旧行为不变；stage_summary抽原已有纯阶段算法两路复用，C3-D内部capture_entries索引避免公开20条截断冲突丢失，公开事件仍≤20。
- 返回精确版本、当前/历史/背景/冲突/待核实/失效状态和C3 role/eligible/supports_current/conflict/pending/gap/coverage/truncated。episode_ids仅confirmed，possible/withdrawn等另列；已confirmed A的来源不作为相似B的item，旧B possible仍仅上下文元数据。snippet仅有效当前reported/observed纯文本≤240，pending/invalid/history/root容器/媒体JSON不回显正文；local_only不授云端上传权。
- query_only+同一BEGIN快照只读无audit/facts写，返回epoch并以二连接+settings输出前核验，陈旧清空；512候选/版本ACL、约2M VM采样、750ms执行预算，每路32/总96/最终≤20/事件≤2。预算不足failclosed不交付部分事件结论；750ms不含冷分词、线程调度或原连接锁等待，不是端到端SLA。

恢复记录：上轮使用额度耗尽发生在完整回归启动的自动审批阶段，命令未执行，未生成全套日志/XML。恢复时分支work、HEAD679ec40，六个运行代码文件（五个旧模块接线与新memory_candidates）、专项测试、基准、文档及v0.6.0a24全部保留；核验正式报告12项源码SHA256与当前文件一致。本次未重新开发或重跑已确认基准，只补全完整回归与保存交付。

实际测试：已有候选专项40项、真实AstrBot框架5项通过；恢复后完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m3a1-full.xml`：**1532 passed、0 failed、0 skipped，149.95秒**，其中**211项真实AstrBot框架集成**。原1487项全部保留重跑，新增40项候选与5项框架共45项；专项与基准请求不叠加为测试数量。仅1条宿主audioop弃用警告。

Ruff静态及格式113个Python文件、372个本地文档链接/围栏、源码AST、metadata/冻结lock版本一致与Git diff检查通过；恢复未发现中断残缺。43个原nianqing文件与679ec40逐字节一致，main与全部旧测试保持；Schema/迁移、恢复、人格/情绪/关系/目标和QQ/多模态没有新增写入或重构。仅保留本轮必要的MemoryStore接线、C3纯查询共用/截断前状态索引和管理入口，原prepare未替换，无新表/迁移/依赖或用户数据修改。全部验证使用合成SQLite与真实AstrBot4.29.4配模型/QQ替身，不代表真实QQ/付费Provider或Windows/SSD验收。

基准：人工gold 22查询，固定seed6790840、1000noise（1024 live memories/1027 revisions），5重复。新入口Recall@5=105/105=100%、Precision@5=105/105=100%（按实际返回数分母，不是固定除5），35/35预期空集；测得wall p50/p95/max=4.595/16.771/20.705ms，SQL=3.388/15.542/19.385ms，冷jieba首调591.705ms另计。零新权限泄露、零SQL写、状态digest不变、源码hash运行中稳定。压力宽查询在ACL512耗尽时安全拒绝（SQL最大169.422ms），不是大规模质量/SSD承诺。正式聚合报告见[基线JSON](docs/memory-v2/baselines/M3-A1-baseline.json)，脚本和gold可复跑完整逐请求报告。

重要边界：旧prepare未替换。相同keyword子集旧入口R35/45=.7778、P35/175=.2，包含其既有无匹配近期回退；直接把合成source事件置model_failed但memory仍残留的反例，旧入口5重复仍返回，新入口全部阻断。正常delete/revoke API的物理清理测试另完整回归，不将该合成反例说成真实账号泄露；M3-A2自动消费接线前须修旧入口来源过滤与回退质量，不能把新端点安全范围扩大为旧聊天也已修复。

范围与后续见[M3-A1交付](docs/memory-v2/M3-A1-candidate-retrieval.md)。仅原人物/原场景、有限词法与结构化候选；无向量/图数据库、完整语义重排、压缩/巩固/遗忘或新QQ能力。下一入口建议M3-A2先评估候选质量与安全消费接线，须新指令。Memory其余、D1—D5、P6—P8、T1-C/D/E及安全恢复/SSD任务保留。提交推送原main、核验一致及工作区干净后停止。

## 历史交付：Memory V2.1 C3-D 只读事件进展与证据边界

- 新增memory_event_progress，在原MemoryStore.episode同一受信SQLite事务内返回report.progress，新增“事件 进展查看 ID”；保留C3-B顶层current_state、阶段和失效fence合同，原查看仅加进展摘要。无新表/迁移/依赖/数据库或Provider，不写阶段、结果、memory版本或关联。
- 区分membership/progress/correction/background/conflict；confirmed成员仍须确切原source head、typed binding、原始evidence、来源/人物/场景与当前/冻结ACL全部有效。本人与system_observation窄句式可显示reported/observed；AI/第三方/未知/间接投影或不支持内容保持不足，不复制linked源正文/媒体JSON/路径/密钥。
- 发生、陈述、来源接收、写入时间分开；unknown留空，day不补午夜，instant转UTC。只以原source received识别迟到，同精度明确时间排序；混合/未知不同阶段不靠录入或确认顺序覆盖，同日阶段只标时间歧义、不自动判真假或推因果。
- 原子score/通过与没通过结果矛盾保留conflict/unknown，不按较晚报告选真；无学科的分数原子小数最多4位、无舍入规范化，学科复合或超范围detail保留待核实。纠错需Step.corrects_revision_id或同memory的previous corrected版，新的独立“我说错”不自动撤另一ID；旧body不作为当前证据。
- 撤销/失效关联及原phase fence留下保守gap，不从旧头补新依据。隐私删除沿原传播，只显示原已有C3-B ID安全占位；已物理删除的C3-C candidate不从audit重建。查询有限64阶段+64关联、输出≤20、冲突≤8组，coverage明确仅当前可访问依据；重复source_event不增加置信度，不重放社会、人格、目标、活动或QQ操作。

实际测试：新增进展专项初次33项通过，补学科槽与分数精度6项后共39项通过；新增真实AstrBot框架命令5项通过（专项不重复累计）。最终完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-c3d-full.xml`：**1487 passed、0 failed、0 skipped，150.53秒**，其中**206项真实AstrBot框架集成**。原1443项全部保留重跑，新增39项合成专项与5项框架测试，共44项。仅1条宿主audioop弃用警告。

复审修复宽泛学科公布成绩被归同一score槽及Decimal全局精度可能舍入的问题；改为窄原子槽、最多4位小数及无舍入字符串规范化，未知学科复合和超范围数字保持pending。初期测试fixture改用新source_event遵守已有capture receipt、时间字符串按等价UTC时刻比较，不降低私聊/删除/版本/不重放断言。最终Ruff静态及格式109个Python文件、351个本地文档链接/围栏、源码AST、metadata/冻结lock版本一致及Git diff检查通过。

除原read_episode增量读取接线与ChatService查询命令外，45个原nianqing文件与5855c89逐字节一致；main、全部旧测试、Schema/迁移、MemoryStore、C1/C2/C3-A/C3-C版本/来源/撤销、恢复/隐私、QQ/多模态、人格/社会/目标/活动保持。无新表/列、迁移、依赖、配置开关或用户数据修改；查询仅原固定审计，不生成新事实或重算数值。测试使用隔离合成SQLite及真实AstrBot4.29.4配模型/QQ替身，无真实QQ、付费API或外部事件真实性、Windows/SSD验收。

M3准入评估：**已达到基础建设最低条件**。本轮完整回归及合成跨人/私群、撤权、纠错和删除场景全部通过，未观察到越权输出；这不是对所有真实环境的隐私或检索质量保证。现有稳定ID/精确版本、单SQLite/FTS5、受信成员关系、来源/删除/权限及有界只读进展已形成基础；M3消费事件状态须带role/eligible/supports_current/conflict/pending/gap/truncation，不可只把legacy current_state或关联confirmed当真。背景仍可作为授权背景检索。高级开放语义、多事件因果、复杂时间区间/跨场景融合与全部writer重算留后续，不无限扩C3。

详见[C3-D交付](docs/memory-v2/M1-B2-C3-D-progress-evidence.md)。本轮不进入M3，Memory后续检索/巩固/遗忘、D1—D5、P6—P8、T1-C/D/E及安全恢复任务全保留；正式恢复激活仍关闭。下一入口建议为M3基础只读候选/权限先过滤和词法质量基准，须用户新指令。提交推送原GitHub main、核验一致与工作区干净后立即停止。

## 历史交付：Memory V2.1 C3-C 候选发现与受信确认

- 新增memory_episode_links及MemoryStore三入口，沿原受信命令提供“候选/关联查看/关联确认/不同事件/撤销关联”，原事件查询增加associations元数据。真实processing actor/origin_scope/run校验，无模型工具或新增LLM调用，不解释模型建议为操作授权。
- 复用Schema8原memory/revisions/provenance/links/associations/audit；独立context/inferred候选仅存ID、版本、状态和固定原因，不复制原source正文。root/source→candidate两条硬删除依赖，候选derived_from双方确切版本；只有受信确认才root co_occurs source，并以确认记录当前版为evidence。原ID/表/迁移不变，无第二库或QQ改动。
- FTS5/jieba最多12词、32个root候选扫描、输出最多5条，每端最多64关联，当前人物/原场景预过滤；主题、类型、同人物和同精度已知日期仅为弱线索，不自动合并。possible/insufficient/confirmed/different/withdrawn/invalidated分开，两个相似考试必须显式选定。
- 确认绑定原始source_event和确切root/source/确认revision；本人确认不是外部核实，不提升原source置信度或自动推进C3-B状态。AI/第三方或不受支持来源保持不足；C2事实须实际原主证据有效，媒体仍核当前与冻结授权。同源消息不造多份已确认依据，重复及并发不重复写关系/版本。
- 当前/冻结ACL及来源逐项核验，源换版不把今天head借给旧关系；旧依据失效标invalidated或按原保守清理消失。撤销只清关联派生及其状态依据，不删除独立端点；隐私删除任一端沿原闭包清当前/历史/FTS/派生/任务。无社会/人格/目标/活动或外部QQ状态重放，脱敏审计不保存私人源正文。

实际测试：新增关联专项先33项通过，补媒体撤权、C2重投影证据与不同消息竞争后共36项通过；新增真实AstrBot命令5项通过。最终完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-c3c-full.xml`：**1443 passed、0 failed、0 skipped，146.37秒**，其中**201项真实AstrBot框架集成**。原1402项全部保留重跑，新加36项合成专项与5项框架测试共41项；专项重叠不累计。仅1条宿主audioop弃用警告。

复审收紧确切版本/候选固定原句校验、失效候选禁止直接确认、同一来源事件查全有界关联防重复、时间线索只比较相同精度，均在最终全套前完成。Ruff静态及格式106个Python文件、338个本地文档链接/围栏、运行源码AST、metadata/冻结lock版本一致及Git diff检查通过。除MemoryStore三入口接线、C3-B查询增加三行关联投影及ChatService受信命令外，43个原nianqing文件与b6c409b逐字节一致；main、全部旧测试、Schema/迁移、C1/C2/C3-A证据/撤销/恢复、QQ/多模态、人格/社会/目标/活动不重写。无新依赖、表/列、迁移、配置开关或用户数据修改；正式恢复激活仍关闭。

只使用隔离合成SQLite和真实AstrBot4.29.4配QQ/Provider替身，没有真实QQ/NapCat、付费API、外部事件真实性或Windows/SSD验收。候选是有界词法扫描，不是任意改写的语义召回；元数据查询不导出原source正文。显式授权/绑定变更可能保守清候选或留下invalidated，不自动重绑；原确切依据仍有效时须新的明确撤销/确认，否则重新发现新版本，不恢复失效私人内容。

详见[C3-C交付](docs/memory-v2/M1-B2-C3-C-candidate-links.md)。限于有界词法线索、原人物/原场景、显式本人确认；无自动跨事件合并/跨群历史授权/复杂语义推理。确认成员不验证整条记忆为真；新事件进展仍用C3-B明确阶段。正式恢复激活保持关闭，安全切换/可信跨设备删除登记/Windows与SSD实机、Memory后续检索/巩固/遗忘、D1—D5、P6—P8及T1-C/D/E全部保留。下一建议先单独定义受信已确认关联到阶段投影的证据边界和冲突验收，不自动实施。提交推送main、核验远端一致及工作区干净后立即停止。

## 历史交付：Memory V2.1 C3-B 连续事件与进展

- 新增memory_episodes及MemoryStore四个受信入口，经原ChatService事件命令创建独立逻辑事件、追加阶段、单阶段纠错及有界查询。必须匹配真实processing消息、owner/原scope/run；不注册LLM工具，不从关键词、昵称或时间邻近合并事件/人物。
- 复用Schema8 memories/revisions/provenance/meta/links/associations/audit。不可变事件根+独立阶段稳定ID，阶段确切source_event及revision；root→stage硬依赖用于删除，typed derived_from锁定具体证据版本。无新表、迁移、数据库或依赖，旧ID/历史/人物状态不改写。
- 本人受控句式记录reported意向/进行/结束/结果，非外部独立核验；第三方、推测、条件、愿望和证据不足保持pending，不覆盖当前已知状态。普通进展不纠错合法过去；显式纠错仅更正指定阶段、撤旧依据/派生，不重放情绪、信任、人格、目标或外部操作。
- 日期精度、带时区UTC时刻、未知时间分开；真实事件时间不借legacy处理时间补造。已知时间顺序与录入顺序分别返回，未知或混合精度仅标最新本人陈述依据，不宣称现实先后或因果。失效最新阶段建立未知栅栏，pending不能使旧结果复活。
- 当前及冻结历史ACL逐版复核；原场景分享不授跨群事件历史权限。隐私删除/来源撤销沿原版本、FTS、摘要、派生、状态及未执行任务清理，事件根删除传播全部阶段；删除后的审计仅存ID/序号等脱敏元数据。查询上限20条、阶段64条、正文6000字符，不存新正文缓存。

实际测试：既有记忆/Schema迁移/版本/C1/C2/历史权限/独立删除登记与恢复预检组合325项通过；新增事件专项36项、真实AstrBot命令5项通过（专项重叠不累计）。最终完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-c3b-full.xml`：**1402 passed、0 failed、0 skipped，144.62秒**，其中**196项真实AstrBot框架集成**。原1361项全部保留重跑，新增36项合成事件测试和5项框架测试，共41项。仅1条宿主audioop弃用警告。

复审修复legacy occurred_at非空兼容、否定/转述/条件/愿望错误升真、异步重复请求和最新重复陈述幂等、按阶段等级错误推当前状态、来源删除后pending使旧状态复活、历史元数据未逐版核验及更正撤旧社会贡献边界；补对应回归。Ruff静态及格式103个Python文件通过；324个本地文档链接/围栏、运行源码AST、metadata/冻结lock版本一致及Git diff检查通过。最后仅格式调整，AST与完整测试时一致。除MemoryStore四个接线及ChatService受信管理命令外，43个原nianqing文件与af848a8逐字节相同（全部Schema/迁移、C1/C2/C3-A来源查询/版本/撤销、恢复/隐私、人格/社会/目标/活动及QQ/多模态边界）；main与全部原测试不改。无新依赖、表/列、迁移、配置开关或用户数据修改。使用隔离合成SQLite、真实AstrBot4.29.4和模型/QQ替身，未调用真实账号或付费API；这些结果不等于真实QQ、外部事实核查或Windows/SSD验收。

细节见[C3-B交付](docs/memory-v2/M1-B2-C3-B-continuous-events.md)。范围是显式ID及受控本人句式，不是任意自然语言自动归并、跨场景事件融合、完整事件推理或多维召回。正式恢复激活仍关闭；可信跨设备删除登记/正式切换/Windows与SSD实机、Memory后续、D1—D5及P6—P8全部保留。下一建议先以独立小阶段核验现有记忆到事件的候选关联与人工/受信确认，不自动开发。提交推送main并核验远端一致、工作区干净后立即停止。

## 历史交付：Memory V2.1 C3-A 受信证据与派生版本查询

- 新增memory_query和MemoryStore.evidence，经原管理命令“记忆 依据 ID”使用真实消息owner/origin_scope/event/run权限；只返回有界版本/来源/状态元数据，无正文/确认JSON/媒体Provider路径，不注册LLM工具或调用模型。
- 复用C2 proofs验证具体当前fact/claim、主补/录入角色、原始陈述与source_event、权限和独立性；同源事件去重，AI/转述/不确定不自动升事实。当前、已撤销、已纠正、待核实、历史、证据不足、重复及未绑定分别标识，旧证据不移植到新头。
- 新摘要在原事务内记录summary_revision→source_revision的derived_from，evidence_revision锁定同一来源版；保留memory_links删除传播和稳定ID。旧摘要幂等返回、不倒填历史，不把当前源头伪称成旧摘要的形成依据。
- 正反向查询同时验证版本、实际C2支持及证据指针，定位受影响的当前派生；错误证据指针/AI重标不能正查不支持却反查valid。当前与冻结版本ACL、硬依赖和媒体来源权限逐项核验，共享当前事实不授权其他群查询私聊证据。隐私删除/来源撤销沿原清理，查询不从备份、历史或其他独立证据恢复内容。
- 查询只写脱敏审计，不增加版本/置信度或重放人格/情绪/关系/目标。复用Schema8现有关系/事务，无新数据库/迁移/依赖/调度器；原QQ解耦和多模态保持，Memory后续、D1—D5、P6—P8及安全恢复待办保留，正式恢复激活关闭。

专项实际：原Memory/版本/C2-A/C2-B/历史权限组合145项通过；新增查询专项29项、真实AstrBot命令5项通过（重叠不累计）。复审修复纠正状态被撤销标志覆盖、派生媒体权限交集以及正反向证据有效性不一致，补对应回归。最终完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-c3a-full.xml`：**1361 passed、0 failed、0 skipped，147.42秒**，其中**191项真实AstrBot框架集成**。原1327项全部保留重跑，新增加29项查询/关联及5项框架测试，共34项；专项重叠不累计。仅1条宿主audioop弃用警告。

检查：Ruff静态及格式100个Python文件通过；309个本地文档链接/围栏、运行源码AST、metadata/冻结lock版本一致及Git diff检查通过。除MemoryStore接线/新摘要关联与ChatService管理命令外，42个原nianqing文件与15d966f逐字节相同（含全部Schema/迁移、C2证据/历史/撤销、恢复/隐私、人格/社会/目标/活动及QQ/多模态边界）；main与所有旧测试不改。无新依赖、表/列、迁移、配置开关或用户数据重置。仅使用隔离合成数据及真实AstrBot框架+模型/QQ替身，无真实账号或付费API。查询是原场景一跳有界元数据核对，不是完整多层证据图、通用事实验证或所有状态writer版本投影；旧摘要不回填，复杂嵌套证据保持保守未确认。本人陈述不是外部独立验证，查询不更改原认知真假。

细节见[C3-A交付](docs/memory-v2/M1-B2-C3-A-trusted-evidence-query.md)。下一建议为另立连续事件最小契约/来源视图小阶段：先分真实观察/陈述/转述、事件边界、进展结果与未知时间，再验证纠错/撤权/删除传播；不从时间先后推因果。具体编号和范围待新指令。提交推送main、核验一致与干净后立即停止，不自动进入其他阶段。

## 历史交付：T1-B2-B 语音Record驱动边界

- 新增onebot_record，集中Record.fromFileSystem与AstrBot私有消息转换，QQAdapter委托此边界；只复用官方转换，不自行写编码/上传/协议。VoiceSend不导入SDK类型，以中性audio.validate_wav复用原WAV规范化，原大小/时长/文件与来源限制保持。
- 原WAV reference/audio-wav合同保留，新增可选sha256元数据；空字段不改变旧图片/文字序列化。VoiceSend将原实际SHA传入驱动，缺摘要的OneBot裸音频引用unsupported。转换模块安全读取/验证WAV及预期摘要，严格核对SDK的record/base64载荷与实际字节，复读文件，防换音频后还原文件绕过。
- 最终guard同时检查实际临时文件原始/规范化摘要、当前大小/时长、原音色/三模式/多模态来源授权及ACL、run/epoch/事件/QQ权限、联系人偏好、频率/免打扰/急停和固定expires_at。新TTS.handoff_allowed复用原同步政策/依赖检查，避免prepare_handoff后文件await窗口；不额外调用模型或收费API。
- 语音端口在最终guard前后核对原账号、namespace/实例、注册对象/底层端口和同一客户端，转换期间换绑定拒绝。保持原QQ账本/任务去重、预算、取消和过期恢复；写后参数/API异常仅在音频分支保守unknown，不切通道重发。私有WAV继续600/目录700，到SDK/发送await结束后清理，审计不存音频/路径/正文。
- 图片/表情载荷/发送、Schema8及迁移、人物身份与Memory证据/删除/恢复不重写。正式数据库恢复激活继续关闭；Memory V2.1、D1—D5、P6—P8及未完成安全恢复工作全部保留。

专项：原语音/TTS/选择/通信与框架组合最终133项通过；新增最小音频驱动20项、新增真实AstrBot Record框架16项均通过（重叠不累加）。最终完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-t1b2b-full.xml`：**1327 passed、0 failed、0 skipped，142.70秒**，其中**186项真实AstrBot框架集成**。原1291项全部保留重跑，新增加20项端口/业务和16项框架测试，共36项；专项重叠不累加。仅1条宿主audioop弃用警告。复审修复实际转换载荷未绑定原摘要、文件await后授权撤销窗口、可变账号/client、固定任务到期及写后异常分类，新增对应回归。

检查：Ruff静态及格式97个Python文件通过；300个本地文档链接/围栏、运行源码AST、metadata/冻结lock版本一致及Git diff检查通过。29个main/Schema/记忆/恢复、QQ账本/策略、图片表情/受信入口、人格/社会/目标/活动等受保护文件与39c93b3逐字节相同；原图片转换块AST及既有音频函数AST不变，仅增加中性WAV入口。无新依赖、数据库表/迁移、配置开关或用户数据修改。仅使用隔离合成数据库/WAV及真实AstrBot框架+模型/QQ替身，无真实QQ/NapCat/付费模型/实际音色播放/第二驱动或Windows/SSD验收。SDK转换固定4.29.4输出，宿主升级须重验onebot_record；不能防同进程恶意插件或全盘旧镜像覆盖。已知本地安全读取依赖O_NOFOLLOW/dir_fd，缺能力时拒绝WAV交接；Windows等价安全实现尚未交付，留P7/P8验证，不以放宽路径兜底。

细节见[T1-B2-B说明](docs/transport/T1-B2-B-record-boundary.md)。提交推送main、核验远端一致与干净后立即停止，不自动进入T1-C。后续建议先明确稳定身份映射与旧键兼容的核验预检范围，正式迁移/切换须新指令。

## 历史交付：T1-B2-A 图片表情统一通信端口

- MessagePart新增最大5MiB的规范化PNG内存bytes，严格核对MIME/签名/SHA，隐藏repr及普通序列化；不接任意URL/路径、不持久化字节。原资源目录、manifest actor/scope、原文件hash与去元数据规则保持。
- main移除图片组件发送回调和event.send，改为从同账号注册表取得原MessagePort，经host_bridge BoundImagePort绑定精确原事件/人物/群/privacy，再由原EmoteSendService预算与QQ账本认领进入dispatch_qq→OneBotPort→QQAdapter→AstrBot官方Image转换→原_call/client。无第二队列、连接或驱动切换。
- 驱动只发有载荷的单张规范化PNG，拒绝混合媒体和无载荷引用；私群目标保留原SDK图片参数形式，个人逻辑身份键不变。SDK转换后最终重读manifest/原文件/PNG内容，检查配置仍绑定原资源路径，再核验原run/epoch/事件/账本及权限/免打扰/急停；实时路由在原guard前后复核。
- 图片当前合法原生消息ID仅记录accepted/提交，对方收到/看过未核实；新端口合法状态透传，不再无条件覆盖accepted。未知、损坏回执、超时、取消及写调用后的参数/API异常保持unknown或原安全终态，不重发、不回退event.send或其他通道；回执不保存driver任意正文。
- 复用原人格/情绪/关系的表情选择，原音频捕获、Record转换及语音选择/发送不重构。Schema8、Memory V2证据/删除/恢复、原QQ账本/策略及目标/活动保持；正式恢复激活关闭，Memory V2.1、D1—D5、P6—P8和安全恢复待办全部保留。

专项：最小图片驱动最初27项通过，补资源配置撤销用例后共28项；原通信/适配/表情与真实框架组合170项通过，重叠不累加。新真实AstrBot框架图片专项11项通过。中间复测发现并修复原SDK图片目标int与适配器字符串参数差异、资源配置撤销竞态和原生写后的异常误判。最终完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-t1b2a-full.xml`：**1291 passed、0 failed、0 skipped，136.72秒**，其中**170项真实AstrBot框架集成**。原1252项全部保留并重跑，新增加28项端口/业务测试及11项框架测试，共39项；前述专项重叠不累加。仅1条宿主audioop弃用警告。

检查：Ruff静态及格式94个Python文件通过；289个本地文档链接/围栏、运行源码AST、metadata/冻结lock版本一致与Git diff检查通过。29个记忆/Schema/恢复、QQ账本/策略、原资源安全、工具、语音/人格/社会/目标/活动等受保护文件与c60f476逐字节相同；Record转换块、原音频捕获及调度回调AST不变。main不再含event.send调用；无新依赖、数据库表/迁移、配置开关或真实用户数据修改。使用隔离合成数据和真实AstrBot框架配模型/QQ捕获替身，未操作真实账号/付费API，无真实QQ投递、第二驱动、Windows/SSD或商业发行验收。

详细接线、内存载荷契约、回执及剩余风险见[T1-B2-A说明](docs/transport/T1-B2-A-image-port.md)。下一入口T1-B2-B仅为QQAdapter的record_path分支及Record内部转换、VoiceSend/OneBotPort交接，保留原TTS授权/TTL/文件/最终guard与未知终态；须新指令。提交推送原GitHub main、核验一致与工作区干净后立即停止。

## 历史交付：T1-B1 受信消息入口与身份路由集中化

- 新增host_bridge.TrustedMessageBridge，集中当前QQ私群消息、@自己、notify/poke、好友申请、原账号发现与注册。复用T1-A IncomingEvent及原QQInbound；main的旧方法保留薄委托，不建第二监听/队列/连接或数据库。
- 核对宿主与原生账号、人物、群、消息ID、场景及会话。拒绝未知原生事件、字段矛盾、无效UIN和自身回声；不将openid/昵称/模型建议当个人身份。原始payload不可识别时不退回无raw路径；真实宿主标准消息无raw属性仍兼容。
- 旧actor/scope/事件JSON键、原好友申请flag和poke原始指纹保持；同人跨群同actor、独立scope。默认群、宿主unique_session和临时私聊分别验证，不提升私聊为群权限；无Schema/旧身份迁移。
- ReplyContext冻结来源、业务键与Provider会话；命令、普通消息及原宿主工具绑定复用入口。异步模型/语音后与最终文字交接前复核路由，原工具执行前复核绑定，不改变宿主原工具权限或注册新模型工具。未知QQ来源在念晴接管入口停止，不继续模型兜底。
- 保留原捕获音频的WakingCheck时序与引用音频隔离；不提前改图片/表情event.send、Record转换、媒体下载或发送器。原记忆、社会事件、目标、队列账本、预算/免打扰/急停、unknown不重发及来源删除机制保持。
- 更新[T1-B1兼容说明](docs/transport/T1-B1-trusted-ingress.md)、架构、路线、部署及验收；保留T0/T1-A历史。正式恢复激活仍关闭；Memory V2.1、D1—D5、P6—P8及安全恢复待办全部保留。

实际测试：新增入口专项初次修复后32项通过，补两项宿主类型/会话不一致拒绝用例后共**34项**，全部纳入完整回归。最终 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-t1b1-full.xml`：**1252 passed、0 failed、0 skipped，117.45秒**，其中**159项真实AstrBot框架集成**。原1218项保留并全部重跑；新增34项，模拟QQ/Provider边界，不是实机验收。原P4隐私场景fixture使用非数字群号，已改合成合法数字群号，保持测试目的；修复标准宿主消息raw_message属性缺失的兼容问题。此前中间失败及修复不冒充最终结果。仅1条宿主audioop弃用警告，未使用真实QQ或付费模型。

检查：Ruff静态/格式92个Python文件通过；运行源码AST、metadata/冻结lock版本一致和Git diff检查通过。30个记忆/Schema/恢复、QQ账本/策略/发送器、人格/社会/目标/活动等受保护文件与3eb0191逐字节相同；无新依赖、配置开关、表/列/迁移或用户数据修改。原T1-A合同不变，qq_port只更新入口说明。282个文档本地链接及围栏检查通过；原音频捕获、表情发送和调度回调AST不变。具体运行记录随代码提交保存。

边界：信任已配置AstrBot宿主与连接，字段一致性核验不是跨接入账号认证，也不能防同进程恶意插件伪造对象。QQAdapter仍有OneBot actions/Record内部依赖；main仍有宿主消息组件/event.send，媒体引用与旧actor校验保持。这些留T1-B2及后续，不宣称第二驱动、官方身份映射或真实QQ验收。

停止点：提交推送原GitHub main、核验远端一致与工作区干净后立即停止。下一入口T1-B2为旧图片/表情sender及Record/媒体驱动边界，须用户新指令；不自动开发。

## 历史交付：T1-A 统一通信契约与兼容封装

- 新增communication纯Pydantic/Protocol合同：账号/人物/会话/隐私、来源/临时路由、结构化事件/内容/操作、能力声明、结果和固定错误分类。UIN与app范围openid分命名空间、严格拒绝类型强转/额外权限字段；只有数据描述，没有身份映射/权限授予或模型注册入口。
- 新增qq_port兼容边界：真实QQAdapter注册为OneBotPort，QQSocialService原队列和VoiceSend最后发送阶段经dispatch_qq传入typed MessagePort，再委托原QQAdapter/客户端；保留原对象和参数。QQInbound提供事件转换，旧actor/scope/event ID不重写，发生时间未知仍None。
- 新能力集合有available/partial/unknown/unsupported及来源/核验状态/UTC；旧OneBot标准只标partial/unverified，不冒充实测。未知/缺失能力或未声明消息类型不进入驱动；原能力管理输出及所有权限默认值保持。
- 结果区分未执行/拒绝/失败/接口接受/对象回执/核实/未知，校验派发阶段不矛盾。进入send后的任意异常或损坏回执保守unknown；原终态/重启阻止重发。新读操作需guard，原删除/退群派发后的只读核实继续允许；before_dispatch仍传至原每个native写操作前。
- 测试最小CapturePort无OneBot API/客户端，通过同一业务队列运行私群发送、unsupported、unknown、权限/来源撤销/急停/重启；旧受信legacy注入保留兼容，不复制状态。官方openid端口不能注册成旧UIN账号；未增加真实第二驱动、容器或协议登录。
- 图片/表情继续原main注入sender/event.send，新合同可表达image但OneBotPort未承担此发送；main aiocqhttp解析/过滤、Record内部转换、voice/emote旧actor校验及公开route拼接仍留T1-B。Memory V2.1、D1—D5、P6—P8和恢复安全待办全部保留，正式恢复激活关闭。

专项：新增 **37项通信契约通过**（命名空间、类型、guard、媒体能力、未知回执等），新增真实AstrBot队列/端口/原生客户端捕获集成 **1项通过**；既有QQ社交/空间/语音阶段性组合 **91项通过**，重叠不累加。最终完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-t1a-full.xml`：**1218 passed、0 failed、0 skipped，118.10秒**，含125项真实AstrBot框架集成；原1180项保留并重新运行，新增38项。仅1条宿主audioop弃用警告，真实QQ/付费模型/第二驱动实机未验收。

兼容核对：main、原QQAdapter、QQLedger、QQPolicy、Schema/Storage、所有memory模块、人格/社会/目标/活动、配置schema与恢复/独立登记共23个受保护文件与6690be1对照未改；测试只使用合成隔离库。无新依赖、数据库表/列、身份迁移、第二队列或调度器。Ruff静态和格式90个Python文件通过，272个本地文档链接/围栏、运行源码AST、metadata/冻结lock一致及Git diff检查通过；原GitHub main基线核对一致。

详细合同、接线、旧结果映射和未迁移模块见[T1-A说明](docs/transport/T1-A-communication-contracts.md)。下一入口仅T1-B桥接入口收敛及旧图片sender兼容，须新指令；不顺便做T1-C身份迁移、T1-D切换、T1-E实机/许可准入。提交推送原GitHub main并核验一致、工作区干净后立即停止。

## 历史交付：接入端可替换性 T0 架构审查

2026-11-11，以4f1b81d为基线，T0仅文档，运行版本v0.6.0a15 / Schema8。以下保留原审查记录。

- 新增[T0报告与T1分片](docs/transport/T0-replaceable-qq-access.md)，审查main、QQAdapter、QQ服务、语音/表情、媒体读取、Provider/Agent及持久路由。区分AstrBot宿主与QQ协议/平台服务；现有集中适配器可复用，但aiocqhttp输入过滤、actor、scope、Record内部转换及公开route仍有专有耦合，尚未实现多驱动。
- 设计逻辑人物/场景与TransportRoute分离：个人UIN与官方openid分命名空间，经受信账号/群/人物核验后一对一兼容绑定到旧actor/scope，保留ID/历史/删除登记；无法核验则隔离或拒绝。没有写迁移、换键或在真实数据库操作。
- 规划统一事件/发送/能力/结果/错误合同，保留原账本、权限/预算/急停/去重。指出当前standard available仅标准假设；部署声明/只读探测/授权实测与权限分别判断。逐项记录私群/@/图片/语音/拍/好友/退群/空间/签名支持及缺失降级；不支持不伪报、unknown不换渠道重发，旧请求凭据不跨驱动搬迁。
- 固定官方文档/SDK及现有AstrBot官方QQ适配源，确认保留宿主更换接入的路线可研究，但官方机器人不是个人号全功能替身，openid不能继承UIN私聊。记录go-cqhttp维护声明和其他候选未完成准入；没有部署新QQ客户端或验证真实官方API。
- 核实NapCat最新受限许可证及非商业限制，商业SSD无额外授权不得准入；进程/Docker/用户后装不构成许可豁免。AGPL宿主与项目、MIT依赖、专有QQ/NT组件和规范正文分别审查；P8保留实际发行物BOM/NOTICE/源码/资源授权及无用户秘密母版要求。
- 更新架构、路线、部署、验收及P5许可补充，正式约束未来新QQ功能优先稳定接口。Memory V2后续、D1—D5、P6—P8及未完成恢复安全任务全部保留；D1—D5未检索到独立编号定义，仅保留待对照位置，不猜内容或改号。正式恢复激活仍关闭。

本轮相关回归：8个现有QQ/语音/表情测试文件 **292 passed、0 failed、0 skipped**；`tests/integration/test_astrbot.py -k p5` **15 passed、0 failed、0 skipped、52 deselected**。合计 **307 passed**，其中15项真实AstrBot框架+QQ接口替身；52项是过滤未选中，不是跳过。测试输出分别为`/tmp/nianqing-t0-platform.xml`、`/tmp/nianqing-t0-astrbot.xml`。本轮未重新运行历史完整1180项，不把这些结果当新驱动、身份迁移、真实QQ或许可证准入已验收。

检查：本轮仅8个Markdown文件变更；263个本地文档链接与代码围栏、运行源码AST、版本/冻结lock一致性及Git diff检查通过。main、nianqing、测试、配置、冻结lock、LICENSE及恢复机制与4f1b81d对照未改；不提升代码版本、不新增依赖/表/迁移或协议客户端。官方文档/SDK的固定快照读取成功，源码与许可文档事实复核通过，NapCat的商业准入限制仍未解除；原GitHub main基线已核对一致。完成提交推送原GitHub main、核对一致与干净后立即停止；T1须新指令，不自动实施。

## 历史代码交付：Memory V2 M1-B2-C2-B 版本级重评与独立依据保护

历史基线`e4ae9af` / v0.6.0a14，交付v0.6.0a15 / Schema8。以下保留原阶段记录。

- 新增memory_support及严格Pydantic ConfirmationEvidence，新确认保存实际本人原句、source_event、具体admission版本与录入主/补角色。supports.evidence_revision指向实际确认版，derived_from记录每个事实版本的主要依据，不用永久claim ID代替版本角色。不为补充确认新增事实版本，不提高可信度。
- 原证据撤销/claim纠正事务内重新验证确切当前版本、当前证据head、原始本人归因、人物/原场景、真实消息/租约、原句值、admission归属及ACL。按实际source_event去重，主绑定优先；同源引用、AI/第三方、失效/损坏/非当前来源、旧值与权限不足均不能替代。最多64个候选，复杂语义保守不自动确认。
- 存在有效独立原始陈述时，同事实ID追加重评head保持reported，旧依据版retracted；重新绑定有效证据，可连续A→B→C撤销。重评版source_event是本次撤销/纠正处理事件，实际本人事件/原句由supports/derived_from追踪，provenance unconfirmed不把处理消息当作新本人事实。未知现实/有效时间仍NULL。
- 保留root仍有依据的人格/目标和进度，移除失效硬依赖，建立有效主要依据依赖；旧派生摘录保守清理，只撤失效来源的社会贡献，不重新apply、不推进目标、不执行活动或QQ操作。无替代仍走C2-A inferred失效路径；后来的独立新事实不受旧版证据撤销影响。
- 当前读取/摘要/共享检查新writer的实际证据权限，私人来源不承接共享范围。ACL-only只恢复仍为current的端点/证据并重核权限；隐私删除和永久来源撤销继续双向全清历史/FTS/摘要/缓存/派生，即使存在独立证据也不保留私人复制。独立隐私登记、Schema8发布迁移、恢复预检与正式激活关闭不变。
- 更新[C2-B说明](docs/memory-v2/M1-B2-C2-B-evidence-reassessment.md)、架构、V2.1、路线、部署、入口清单及验收。无新依赖/数据库/迁移；旧C2A补充确认缺少新原句，不自动升级为独立依据。使用本交付代码，不能把新投影交旧二进制继续写；完整派生版本投影、开放语义核查和精细隐私裁剪仍未实现。

专项实际：新增 **24 passed、0 failed、0 skipped**；与原C2-A组合 **59 passed**，原证据/认知/版本组合 **86 passed**（重叠不累计）。真实AstrBot新增端到端与原命令组合 **2 passed**，均为真实框架+模型/QQ替身。最终完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m1b2c2b-final.xml`：**1180 passed、0 failed、0 skipped，103.81秒**，含124项真实AstrBot框架集成；原1155项保留并全部重跑，新增25项。仅1条宿主audioop弃用警告。

检查：Ruff静态及格式87个Python文件通过；254个本地文档链接/围栏、运行源码AST、metadata/冻结lock及Git diff检查通过。Storage、Schema7/8定义与安装、memory_versions整体、旧schema6固定fixture及恢复/预检/独立登记模块与e4ae9af对照完全未改。测试只操作合成隔离数据库，无新依赖、迁移或用户数据重置。

边界：本轮重评覆盖原受信claim证据流程，不自动重构所有legacy普通事实writer或提供任意历史版本修正入口。独立是不同真实原始陈述记录及无派生依赖，不是独立外部来源验证；reported不是客观真伪证明。共享撤销和隐私删除继续保守清理；离线备份不自动擦除，旧备份恢复按原清源而不重建新认知。正式恢复、跨设备可信根和Windows/SSD实机验收仍未完成。未使用真实账号/付费API，无需新增授权或凭据完成本轮。

停止点：提交推送原GitHub main、核对远端一致与工作区干净后立即停止。下一建议仅为派生认知的精确版本绑定和受信证据查询，须用户新指令明确小范围；不自动进入M2—M4、其他P6或SSD功能。精确提交及同步以最终交付报告为准。

## 历史交付：Memory V2 M1-B2-C2-A 待核实证据确认、撤销及版本关联

历史基线`12a403c` / v0.6.0a13，交付v0.6.0a14，仅完成C2-A。以下保留原阶段记录。

- 新增memory_evidence受信流程及原ChatService命令：`记忆 确认 ID 本人明确陈述`、`记忆 撤销证据 ID`；原`纠正`对claim走证据纠正，不当成直接事实提升。实际actor/原scope/活跃run/消息状态/租约检查，不开放模型工具或管理员跨人旁路；不新增LLM调用或费用。
- 有限住所/偏好本人值匹配规则，模糊确认、不同值、第三方、AI、媒体和未知话题保持未确认。候选原ID、context/inferred保留；新本人陈述形成reported事实，复用已有稳定事实ID，不声称独立验证。版本记录supports/revises和具体来源，未知现实时间仍NULL。
- SQLite写事务串行确认，重复消息/新重复事件不增版本或可信度。无操作也保存最小事件回执，阻止撤销后重放旧确认、再确认后重放旧撤销；并发只形成一次事实及候选变化。普通重复纠正不制造版本。
- 证据撤销与隐私删除分开：当前仍依赖该主要证据的事实同ID转inferred，新建revocation快照，原依据版retracted；之后已有独立新来源时不撤新事实。沿现有人格/社会/成长清理器失效摘要、证据、目标及任务，不重放社会事件或重复算情绪/好感/进度。
- 确认仅移除旧事实→候选的比较反向边，保留其他真实来源并拒绝间接成环。主要确认新增候选→事实硬依赖；独立事实的冗余确认只加版本关联。C2来源ACL约束事实、摘要读取及共享，不能单独共享结果绕过私人来源。隐私删除使用受控supports双向闭包，包括撤销后的历史边，清原版本、FTS、派生及缓存；不是通用关联图全删。
- 更新[C2-A说明](docs/memory-v2/M1-B2-C2-A-claim-evidence.md)、V2.1计划、架构、需求路线、入口清单、部署与验收文档。无新表/列/迁移或依赖，Schema8与原ID契约保持。原恢复/预检/独立登记未放宽，正式激活继续关闭；跨设备可信根、正式切换及Windows/SSD验收仍未完成。

专项实际：**35 passed、0 failed、0 skipped**；真实AstrBot新增命令/回复/撤销/隐私端到端1项通过。修复并补强重复纠正、确认内容匹配、其他来源依赖保留、补充证据与主要依据区分及授权共享正反流程。最终完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m1b2c2a-final-verified.xml`：**1155 passed、0 failed、0 skipped，113.49秒**，含123项真实AstrBot框架集成；原1119项全部保留并重新运行，新增36项。此前中间运行不作为最终验收，最终结果不是沿用历史数量。仅1条宿主audioop弃用警告。

检查：Ruff静态与格式85个Python文件通过；248个本地文档链接/围栏、运行源码AST、metadata/冻结lock一致及Git diff检查通过。storage.py、memory_v2.py、Schema8安装函数AST、旧schema6固定fixture及恢复/预检/独立登记模块均与12a403c对照未改。无新依赖、表/列或数据库重建。

边界：只支持可验证的中文本人住所/偏好，不独立判定事实真伪，不给任意第三方、系统观察或AI开放升级接口。复杂指代/观点/时间仍待核实；证据失效不自动恢复更早状态。隐私删除为消除历史复制会保守清除C2关联两端，可能连同后来已有独立证据的同ID事实；精细版本裁剪未实现。数据库异常保持事务回滚，已持久化但未完成的隐私intent按原机制安全拒绝恢复/启动。所有数据库与外部接口测试使用合成数据；真实SQLite/FTS5/Pydantic/AstrBot框架，QQ与模型替身，无真实账号、NapCat或付费API验收，无需提供凭据完成本轮。

停止点：提交推送原GitHub main并核对远端一致、工作区干净后立即停止。下一建议C2-B细分版本级来源失效重评与结构化证据边界，须新指令，不自动进入后续阶段；安全恢复待办单独保留。精确提交及推送以最终交付报告为准。

## 历史交付：Memory V2 M1-B2-C1 事实变化识别与历史认知修正

历史基线`eada515`、v0.6.0a12/schema8；该轮交付v0.6.0a13，仅完成C1，未进入C2。以下保留原阶段记录。

- 新增[Memory V2.1长期计划](docs/memory-v2/Memory-V2.1-long-term-plan.md)，逐项对照六核心能力的已有基础、需增强/未实现和技术路线。明确FTS非完整语义检索、摘要非完整巩固、事件链和自然遗忘尚未实现，保留原阶段历史及全部恢复安全待办。
- 新增受控memory_changes/Pydantic判断：新事实、兼容补充、明确状态变化、偏好、明确观点改变、匹配目标的纠错、来源冲突和未确认意向。只以真实原句及证据判断，模型提取仍仅候选，无新增LLM或外部工具调用。
- A搬迁保留旧版superseded，当前同ID更新上海；B对当前北京的明确否定走fact_correction，前版corrected，撤销错误当前依据；C计划不改现住所；D第三方猜测留原speaker/scope的context/inferred，不建假人物或冒充当事人确认。不同主体、无变化证据或复杂观点保持pending。
- 原Schema8表/字段/ID保留；现有change_kind记录变化，完整分类记无正文memory_change审计。新claim使用原context/capture/provenance，人类直接冲突、转述和未确认信息与AI推断分开，但均不能当确认依据；普通事实检索不含pending或旧版。重复/明显同义和旧事件不增版本/可信度。旧已知时间保留，未知发生/有效期不猜。
- 自然变化不撤合法根社会事件/同意，不清已形成的人格、真实完成目标/活动/observed经历；退休过时当前摘要并取消旧值驱动的未执行计划，进度/结果不重算。摘要源被清理时，保留记录（含persona_history）的证据重挂存续来源ID，防未来隐私删除断链。明确纠错仍清错误依赖；隐私删除全清并撤全部历史来源的关系同意。
- 原独立撤销登记继续记录旧快照失效，恢复仍保守清源。M1-B2-B2-A恢复代码、候选绑定/最新head/锁和拒绝策略保留，正式恢复激活继续关闭，跨设备/Windows/SSD未验收事项不删减。

实际验证：新增规则27项、认知与依赖27项、真实AstrBot端到端1项，共新增55项；原source-type专项加强为third_party/uncertain必须pending/inferred而非reported。首轮完整1115项通过；随后补强历史consent、人类冲突归因、受信模糊纠错拒绝和真实框架用例，交付前再修复摘要人格依赖连续性（人格/认知组合45项通过）。最终完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m1b2c1-final.xml`：**1119 passed、0 failed、0 skipped，106.42秒**，含122项真实AstrBot框架集成；原1064项用例保留并重跑。仅1条宿主audioop弃用警告。

检查：Ruff静态与格式83个Python文件通过；242个本地文档链接/围栏、运行语法、metadata/冻结lock和Git diff检查通过。Schema1—8安装迁移与旧schema6固定fixture未改；恢复、预检、独立登记模块与eada515完全一致，activation保持关闭。无新依赖、数据表/列、数据库重建或数据批量重判。

边界：句式覆盖有限，复杂指代/话题、任一旧版精确纠错、完整不可变证据版本与时间推断仍待后续；旧数据不批量改判，不重建丢失历史。不开发事件链、排序、巩固、自然遗忘或新的QQ/语音/SSD功能。所有测试为可复现合成数据；SQLite和AstrBot真实，QQ/模型替身，未使用真实账号、付费API或真实外部环境验收。本轮无需用户提供凭据。

阶段实现与限制见[C1说明](docs/memory-v2/M1-B2-C1-fact-changes.md)。提交推送原GitHub main并核验干净后立即停止；C2建议从pending的受信确认/撤销及精确证据版本关联细分，必须等待用户新指令；正式恢复安全任务继续单独保留，不自动启用。精确Git提交及同步以交付报告为准。

## 历史交付：Memory V2 M1-B2-B2-A 最新删除登记与安全切换预检

- prepare完成后，当前角色audit中的recovery_prepared绑定准备ID、原登记checkpoint、来源backup和最终候选文件摘要，并原子补全quarantine marker。旧B1未绑定准备需新路径重新prepare；不能只修改候选/marker/report来自证已清理。
- 新增受信维护API preflight_restore，固定取锁顺序为当前DB写锁（busy_timeout=0安全拒绝）→本进程journal checked_checkpoint锁→候选DB写锁。复核外部最新head、当前绑定/撤销已处理证据、候选hash、Schema/FK/FTS/版本和关闭配置/停用队列；检查末再次验证。
- 新删除、权限撤销或登记head变化，使旧候选和旧预检失效，即使调用方把report head换成最新也拒绝；必须重新准备。成功按准备ID只记一次脱敏通过审计，拒绝审计best effort，无私人正文或原路径。异常rollback并释放锁，不替换原库。
- 返回activation_enabled=False、requires_revalidation=True，旧报告不是正式切换许可；没有清marker、rename正式库或激活API。未来正式切换必须停止出站/实例，并在同一持锁区间复核直到切换完成，本轮未实现。跨设备同步/安全解锁及整SSD回退的独立锚点条件保留B1限制。

专项：新增16项预检测试全部通过，原登记/隔离恢复及新增组合 **61 passed、0 failed、0 skipped**。最终完整回归 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m1b2b2a-full.xml`：**1064 passed、0 failed、0 skipped，100.20秒**；原1048项完整保留并重跑，新增16项，含121项真实AstrBot框架集成。仅1条宿主audioop弃用警告。

检查：Ruff静态/格式78个Python文件通过，运行源码语法、225个本地Markdown链接/围栏、metadata/冻结lock及Git diff检查通过。Schema1—8迁移正文/安装结构、旧schema6固定fixture未改；无新依赖、表、数据库或默认激活开关。

边界：当前journal线程锁只覆盖本进程，SQLite锁负责协作写入；不宣称支持多设备并发登记或管理员原始文件写入。外部checkpoint真实性/最新性由受信调用者保障，同盘自读旧head不能证明整盘未回退。全部测试为合成临时数据库，无真实用户数据库或备份删除；框架真实，QQ和模型为替身，真实Windows/SSD/平台验收未执行。

说明及受信入口见[专项文档](docs/memory-v2/M1-B2-B2-A-preflight.md)。提交推送原GitHub main并核验后立即停止。下一阶段仅待用户指令细分真正切换、持锁到提交和失败回退协议；不进入B2-C、后续记忆算法、P6/P7或便携启动器。精确提交和远端一致性以交付报告为准。

## 历史交付：Memory V2 M1-B2-B1 安全恢复检查与删除记录防复活

- 新增独立PrivacyJournal，默认数据库旁的`.privacy.json`、可受信指定可移动路径。记录唯一intent ID、owner/目标memory ID、UTC、Schema、intent/completed及backup/撤销状态、序号/hash链和checkpoint，不含正文、证据、API Key或机器固定路径。它是最小撤销元数据，不是第二套记忆库；仍需保护身份元数据。
- 既有MemoryStore删除、来源撤销、纠错、同槽更新、共享撤销和VoiceChoice控制偏好写入，按intent fsync→原SQLite清理及applied审计原子提交→completed执行。缺登记/身份不符/未对账intent安全拒绝启动；完成标记失败保留intent，不误报数据库删除从未发生。首次登记仅新基线，不能补造旧删除史。
- RecoveryManager复用在线备份，新增受控封装并绑定登记：backup_id、真实UTC创建时间、Schema8、SQLite/FK/head/provenance/FTS、文件摘要、有效状态与快照checkpoint。缺封装、坏文件、不兼容Schema、时间/来源不符、失效备份、缺失或非最新可信登记拒绝。
- 恢复只到全新隔离路径，绝不覆盖当前库。按备份水位后撤销及不确定intent，在隔离副本调用原_purge/_invalidate传播当前/历史/摘要/FTS/人格/社会/目标/活动/QQ依赖清理，不回放旧社会或自主事件；取消旧待执行任务，QQ运行中保留unknown边界，副本关闭出站并保持quarantine，Storage拒绝直接启动。
- hash链不证明新鲜，恢复必须显式获得来自独立回滚域的可信最新checkpoint。整SSD同时回退DB/登记、手工文件覆盖或旧程序不能声称受到完整防回滚保证。API无法自动证明锚点来源；外部锚点维护/同步、安全解锁、正式激活切换和完全丢失当前库的跨设备引导尚未实现。本轮只测试Linux临时数据，不宣称Windows/SSD断电验收通过。

实际测试：新增登记专项 **25 passed**、隔离恢复专项 **20 passed**；相关原记忆/QQ与新增专项组合 **99 passed**。完整 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m1b2b1-full.xml`：**1048 passed、0 failed、0 skipped，100.14秒**，包括121项真实AstrBot框架集成；原1003项用例保留并重跑，新增45项。两项旧raw备份测试现保留全部数据/人格/目标/权限断言，增加无独立登记不能启动的安全约束，未把原raw复制等同于已授权恢复激活。真实框架来源撤销测试补查无正文journal。仅1条宿主audioop弃用警告。

检查：Ruff静态及格式76个Python文件通过，运行源码语法、220个本地文档链接/围栏、metadata与冻结lock及Git diff检查通过。Schema1—8迁移正文/安装结构与旧schema6固定fixture经AST/差异核验未改；无新依赖或数据库重置。

限制：当前raw Storage.backup仍为底层复制接口，未登记旧备份不进入新受控恢复；隔离副本准备通过不是正式库已恢复。可访问备份能登记撤销或准备清理副本，不自动擦除所有离线副本/已发QQ/Provider缓存。登记仅文件权限保护、未加密无解锁UI；16MiB/50000条/单intent1024目标的资源上限触发拒绝，可信轮换尚待后续。全部测试使用合成临时数据，未删除真实用户备份、未调用真实QQ或付费服务。

结构、受信API、隔离步骤和现实限制见[专项说明](docs/memory-v2/M1-B2-B1-safe-recovery.md)。停止点：提交推送原GitHub main并核验后立即停止。下一入口M1-B2-B2须用户新指令，优先细分激活前最新登记复核、可信锚点维护及安全切换验收；不自动继续跨设备同步、解锁UI、记忆算法、P6/P7或SSD启动器。精确Git提交和远端状态以最终交付报告为准。

## 历史交付：Memory V2 M1-B2-A 历史权限与隐私联动

- 新增受信历史查询服务和显式`记忆 历史 ID`管理命令。真实消息actor/scope/event/run及运行状态先校验，再分别验证当前root ACL、历史冻结ACL和generated来源；同场景最多20旧版/6000正文字符，返回superseded/corrected状态，不返回evidence、不调用模型、不参加普通FTS或聊天检索。共享当前值不授私人旧史，撤销共享不留旧版本旁路。
- 新增`记忆 撤销来源 ID`，采用保守永久清源策略，复用原MemoryStore依赖闭包和epoch，清源/全部历史/摘要/FTS/对话及人格、社会、目标、活动、QQ待执行依据；区别纠错保留受限旧史与明确隐私删除。重复操作无新增贡献；审计只记ID、时间、类别和固定结果。
- 多媒体persist再次校验安全digest/Provider标识，拒绝路径、URL和额外敏感元数据；新content.media_policy冻结Local/Cloud上限，复用privacy_caps现列，无新表/迁移。旧未知媒体不回写补授权，历史/Cloud复用保守拒绝；AI推断仍inferred。来源链可用性取当前ACL、当前开关和录入上限交集。
- 修复视觉推断经旧dialogue绕到后续Cloud/自主快照的边界：视觉影响对话保守跳过。STT历史保留具体来源链，修改Cloud配置不能放宽旧Local；下游TTS生成/交接也检查这些历史源及执行元数据，不能经本地聊天后转云语音旁路。
- 现有人格/情绪/关系/目标仍由原模块权威管理，不重放旧社会事件、不引入新调度/数据库/复杂冲突/排序或遗忘。M0、M1-A、M1-B1安装迁移原文和Schema8主表/ID契约保持。
- [专项说明](docs/memory-v2/M1-B2-A-history-privacy.md)补充隔离恢复→导最新无正文删除/撤销清单→按原服务闭环重放或逐项核验→查FTS/派生/任务→确认出站的方案。离线备份不自动随活动库删除改变；清单导出/保护及自动恢复重放未实现，不能宣称旧备份隐私已消除。

实际测试：记忆/旧版本/迁移/历史权限组合122项通过；新增history专项18项、媒体及TTS来源专项10项、真实AstrBot命令集成2项，共新增30项。原视觉/STT相关82项、原TTS/发送与新媒体组合72项亦通过（重叠范围不累加为全量）。最终完整回归 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m1b2a-full.xml`：**1003 passed、0 failed、0 skipped，100.81秒**；原973项完整保留并重新运行，真实AstrBot框架集成共121项。仅1条宿主audioop弃用警告，不把历史973项沿用为本轮结果。

检查：Ruff静态及格式71个Python文件通过；213个本地文档链接、代码围栏、运行源码AST语法、metadata/冻结lock和Git diff检查通过。storage.py、Schema7安装/建表/触发器与Schema8安装函数及旧schema6固定fixture均与46cc43e对照未改，无新依赖、迁移或数据库重置。测试仅使用隔离临时数据库。

真实边界：使用真实SQLite/FTS5、Pydantic和AstrBot4.29.4，模型与QQ接口为替身。未使用真实QQ、NapCat或付费服务；真实图片/STT/TTS效果及QQ投递仍待另行授权验收，本轮无需用户提供凭据。已发消息、宿主缓存和外部Provider副本无法靠本库删除追回；文件级加密和完整恢复产品不在本轮。

停止点：提交推送原GitHub main并核验远端一致后立即停止。M1-B2-B仅作为下一入口，须用户新指令细分版本级证据/撤销剩余覆盖及恢复重放验收；语义冲突、自然偏好联动、排序、巩固、遗忘仍按M0后续阶段，不进入P6/P7/SSD。精确提交及同步以最终交付报告为准，不预填推送成功。

## 历史交付：Memory V2 M1-B1 自动版本写入与来源管理

- 复用Schema7的版本/head/关联结构；Schema8仅追加provenance、记忆事件去重和完整轮次去重凭据。主memories/persons列契约和稳定ID不变，未引入依赖、第二记忆库、向量/图服务。
- 聊天新增/实际更新、明确纠错、摘要、自身经历、兴趣/活动、QQ观察/回执、视觉、STT/语音派生和语音偏好均已接入原事务；11处INSERT、4处UPDATE已覆盖（共享走ACL专用恢复，不新增事实版本）。任意未来rawSQL仍只受M1-A登记/失效屏障，新增writer必须接线。
- 初始版、前后版本与唯一current head持久化，旧版标superseded或corrected；普通重复不增版本或可信度。同事件重试和较旧事件重放不能回退当前值；补充无正文回执，阻止普通重复事件及等值纠错在后续变化后重放，也不复活旧dialogue或重复执行on_commit。
- 来源区分user_direct/system_observation/third_party/ai_inference/unconfirmed，旧来源保守标未确认；视觉/STT不提升为事实。实际发生/陈述/有效期未知时NULL，received_at仅本地事件认领/处理时间。机械write_kind与旧兼容快照marker分开，不把新内容擅自判断为某种语义冲突。
- share/revoke冻结原scope_at_capture，以当前memories ACL约束当前读取；无历史内容API。隐私删除沿旧闭环及CASCADE清版本、provenance、记忆级receipt、摘要/索引/上下文和派生状态；完整轮次receipt仅保留事件ID防复活。版本记录不重放情绪、关系或目标事件。
- 原迁移1—7正文未改；真schema6和schema7副本通过备份、完整性、原子前向升级与故障回滚测试。没有重置用户数据库；开发只用隔离临时数据。schema7备份可复制隔离恢复，并再次前向升级，不能降低user_version冒充回滚。

实际专项：新增 **30 passed、0 failed、0 skipped**（24版本/隐私/幂等 + 6真schema7迁移）；记忆与旧迁移组合104项通过。首轮完整回归973项通过后，补强真实AstrBot纠错版本、活动来源和语音偏好删除断言，并为事件去重查询补索引，最终完整回归：`uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m1b1-final.xml`，**973 passed、0 failed、0 skipped，96.30秒**；保留原943项并增加30项，包含119项真实AstrBot框架集成。不是沿用历史测试结果。仅1条宿主audioop弃用警告。

检查：Ruff静态与格式67个Python文件通过；版本metadata/冻结lock一致，运行源码语法、206个本地文档链接及Git diff检查通过；Schema1—6 Storage迁移正文、Storage迁移7正文、memory_v2.install及建表/触发器AST与b9e00c8对照一致。原schema6 golden fixture未改。

边界：未开放历史查询、版本级媒体出站新契约或复杂语义冲突；同槽变化仍沿原撤销派生状态语义，不宣称自然偏好变化联动已完成。旧备份可能保留后来删除的隐私，跨备份删除对账留M4/P7；丢失的旧覆写历史不能恢复。真实QQ/NapCat/模型仍为替身，框架集成不等于真实投递或识别/音色验收。无需用户提供凭据完成本轮。

具体结构和写入路径见[M1-B1说明](docs/memory-v2/M1-B1-version-writes-and-provenance.md)及[入口清单](docs/memory-v2/writer-inventory.md)。停止点：提交推送原GitHub main并核验远端后立即停止；下一入口M1-B2需用户新指令，优先细分版本级媒体出站限制、不可变来源证据及撤销传播验收，历史读取需完整ACL后才可开放；不提前实施M2—M4/P6/SSD。精确Git提交与远端核验以最终交付报告为准，不预填推送成功。

## 历史交付：Memory V2 M1-A（v0.6.0a8 / schema7）

- 新增memory_revisions、memory_v2_meta、memory_associations三张同库伴随表与严格Pydantic模型；支持版本序号/前版、当前/历史/纠正/撤销状态、来源/可信度/认识性质、多时间字段、七类可空分类及类型化关联基础。memories原14列、persons原2列、旧API及ID不变；没有独立记忆/向量/图数据库。
- 旧数据每行只回填一份当前legacy快照，冻结owner/来源scope/捕获scope和保守授权标记；原时间保留legacy字段，真实发生/陈述/首次记录/有效期未知时NULL，captured_at仅为迁移时间。inferred不升级，原FTS/共享/隐私和社会/人格/目标来源不改，不重放社会事件。
- Storage在写锁内先独立连接online备份并只读验证，再同一事务追加迁移7、回填及完整性检查；备份失败/安装失败/后置检查失败均停止并回滚，旧库保留。已升级库启动仍检查完整性；正常旧Storage6拒绝schema7，新Storage也拒未知高版本。原1—6迁移正文经AST对照未改。
- 新旧式INSERT仅登记untracked；旧UPDATE清head并标legacy_invalidated/legacy_changed，避免把旧快照称当前。隐私删除沿旧闭环并级联全部伴随内容与边。没有历史内容读取接口，也没有自动记录所有后续修改；M1-B全writer捕获仍待实施。
- 已登记聊天/纠正/共享/摘要/自身经历、兴趣/活动、QQ观察及回执、视觉/STT及语音派生、语音偏好等全部入口。原人格、情绪、关系、目标模块保留权威状态。没有新排序、遗忘、人格/QQ重构、多模态或SSD启动器。

实际测试：专项 **30 passed、0 failed、0 skipped**；原记忆/核心专项72项亦通过。最终 `uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m1a-final.xml`，**943 passed、0 failed、0 skipped，97.75秒**，其中原913项完整保留、真实AstrBot框架集成119项。不是沿用M0的240项或旧913项报告。新增用固定真实旧Storage6生成数据库、验证备份副本可由旧程序启动，未通过降低版本号伪造回滚。4个旧迁移测试夹具补去新扩展以真实构造schema2/4/5，原断言未删。仅1条上游audioop弃用警告。

Ruff静态/格式检查64个Python文件通过，冻结依赖离线同步、配置默认值和193个本地文档链接检查通过；原1—6迁移及golden旧实现经语义对照一致。真实QQ/云Provider仍用替身，不新增真实账号或付费API验收；全部迁移/恢复测试只用隔离临时数据库，未重置或升级用户实际数据文件。

升级/恢复步骤、实际能力与限制见[M1-A说明](docs/memory-v2/M1-A-schema-and-migration.md)，后续接入见[写入者清单](docs/memory-v2/writer-inventory.md)。备份含私密数据，旧备份删除对账仍待M4/P7；旧程序的正常初始化拒新schema不等于阻止管理员直接打开SQLite文件。完整历史采集/历史ACL/新检索/自然遗忘均未启用，不能声称整个M1或Memory V2已完成。

停止点：提交推送原GitHub main并核验远端一致后立即停止。下一入口仅M1-B逐writer显式意图/原子版本登记和覆盖验证，须用户新指令；当前检索继续使用原memories当前值。精确提交及同步以交付报告为准，不预填推送成功。

## Memory V2 M0 历史交付：审查与兼容升级设计

- 已逐项审查MemoryStore/Storage、人格/成长、社会事件、时间/目标、上下文、媒体/QQ/语音偏好写入及相关测试定义；保留已有FTS、去重、来源、共享/删除闭环、epoch、备份及恢复能力，不重复列为全新需求。
- 真实不足：同槽内容原位覆盖且统一按纠错撤销依赖；occurred_at实际取处理事件时间；无不可变事实版本/有效期与六类冲突、类型化关联/因果约束、多维重排或分类自然遗忘。摘要目前拼接截断，不能宣称语义巩固。
- 已交付[完整M0方案](docs/memory-v2/M0-review-and-upgrade-plan.md)：状态对照、七逻辑类映射、当前依赖图、时间/冲突模型、同库伴随结构、全writer兼容路线、M1—M4独立门槛及迁移/隐私/便携风险；[基准计划](docs/memory-v2/benchmarks.md)定义20组未来场景与指标。
- 首先推荐M1兼容元数据/版本底座：保留ID及旧接口，追加而不修改1—6迁移；多处14列/2列位置INSERT不能直接加主表列。只种现存快照、未知过去时间保留未知；不自动恢复已覆盖历史，不重放旧社会事件，不把版本审计做成不可删除副本。
- M0没有修改Python、数据库、迁移、配置、版本号或依赖；运行版本仍v0.6.0a7/schema6。V2结构、索引、排序、遗忘和新基准均尚未实现。

本轮现有基线测试：`uv run --frozen --extra integration pytest -q tests/test_memory.py tests/test_core.py tests/test_persona.py tests/test_social.py tests/test_timeline.py tests/test_goals.py tests/test_activity_fences.py tests/test_qq_contact_boundaries.py tests/test_voice_choice.py --junitxml=/tmp/nianqing-memory-v2-m0-baseline.xml`，**240 passed、0 failed、0 skipped，10.50秒**；仅1条audioop弃用警告。迁移/备份测试仅用隔离临时数据库，不操作用户数据。未重跑全套913项或真实QQ/模型，未运行任何尚未实现的Memory V2基准；240和历史913都不能称V2已验收。

文档检查：仅6个Markdown文件新增/修改；Python、配置、依赖、测试及schema1—6迁移原文均未变。183个本地文档链接无缺失，新文档代码围栏配对、Git diff检查通过。

停止点：完成文档校验、提交并推送原GitHub main及远端核验后立即停止；必须等用户确认后才进入M1。具体提交及同步核验以交付报告为准。

## P6.3-B3 历史交付：自主语音选择（v0.6.0a7）

- 新增VoiceChoiceService，复用现有人格、P2记忆、P3情绪关系和P4快照，以保守规则选择文字/语音，不增加LLM调用、发送器、队列、调度或数据库。tts.auto_select默认false保留B1/B2行为；启用后文字为主，明确请求或积极偏好结合适合状态才选语音，群聊更保守。
- 联系人偏好保存在原memories的单actor权威voice:preference行，支持明确拒绝、积极偏好及恢复。拒绝跨scope只读取枚举，不把私聊原句注入群；不同人独立、普通聊天不清除拒绝，原来源场景可按P2删除。偏好更新使旧修订失效，B2最后guard也遵守拒绝，不接受引用/假设/疑问或ASR推断授予新偏好。
- 当前私群回复和原QQ tick的新主动/已有待发送候选均接入选择。语音成功/未知不附加文字或表情；生成未涉及QQ时可按权限及原隐私修订回文字，主动语音尝试后不再补第二条。旧草稿不能被新快照重新签授权。原Local/Cloud/Auto、固定音色、频率/预算、DND和急停不变。
- 修复必要兼容问题：部分AstrBot事件缺少raw_message属性，新增入口现在安全取默认值，原B1十项回归恢复通过。首次全量为903通过/10失败，关键修复后重新运行全量，最终以以下结果为准。

最终验证：`uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-p63b3-final.xml`，**913 passed、0 failed、0 skipped，89.53秒**；保留原880项，新增23项单元及10项真实AstrBot框架集成。Ruff静态/格式60个Python文件、配置默认值/Pydantic/schema、Python语法、165个本地文档链接及Git diff检查通过。schema仍6、无新依赖，仅1条宿主audioop弃用警告。

真实边界：框架真实，QQ/TTS与聊天Provider为替身；没有真实QQ、付费API或模型下载，真实音色、NapCat转码、播放、投递和收听仍待授权验收。规则覆盖已测试的明确中文表达，不宣称开放式自然语言偏好理解；更复杂策略未开发。

文档见[B3范围](docs/requirements-supplement-p6-3b3.md)、[复用与验收边界](docs/research/p6-3b3-choice.md)、[架构](docs/architecture.md)、[部署](docs/deployment.md)与[验收](docs/acceptance.md)。原SSD、P7/P8及后续需求保留。

停止点：按用户紧急要求完成保存后立即停止，不新增测试/功能或启动其他阶段。提交及远端核验以交付报告的精确Git提交为准，不预填推送成功。下一次只在用户新指令下继续，真实QQ验收需另行提供明确授权环境。

## P6.3-B2 历史交付：受控QQ语音发送与执行链路

预发布 **v0.6.0a6**。新增VoiceSendService编排B1生成结果与原P5 QQAdapter/qq_operations；扩展原Adapter的record_path参数，使用AstrBot4.29.4官方Record解析后走原OneBot transport。没有新增QQ客户端、模型客户端、数据库、表、迁移或scheduler，原TTS Local/Cloud/Auto和固定音色授权不变。

- **实际发送链**：TTS.prepare_handoff→音频格式/摘要重新校验→原QQ队列认领→私有WAV→官方Record转换WAV/base64→原QQAdapter._call私群接口。原生成账本/审计必须和音频hash、Provider、voice、run一致，不允许随意文件冒充授权音色。固定SDK会把Record规范成WAV，不另造SILK转码；NapCat接收与最终播放仍待实测。
- **独立权限与准确目标**：tts.send_enabled默认false，另需speech.send、精确scope、副作用和QQ私群权限；必须匹配TTS actor/scope/event及原qq_contacts的platform/self/user/group/actor/scope，不能改群带出私聊内容。P5拒绝/DND与对象/群配置有效。当前消息回复仍保留普通文字，只有显式启用生成+发送后才额外发语音，不设计复杂自主策略。
- **频率预算与未来入口**：复用P6.1工具预算，TTS与发送两次独立尝试，STT/视觉也共用额度；每场景默认60秒语音间隔，失败/未知尝试也占间隔。可信接口proactive=True受P5时窗、每日次数、未回应与拒绝约束，语音和文字共用计数，不自动形成主动语音候选。
- **队列和临时音频**：voice_message仅是原队列种类，payload无正文/音频/路径/URL。音频默认原生成后300秒内有效；内存音频不持久化，普通后台执行不把voice_message当文字发送，重启不补发。0700目录/0600 WAV在SDK读取/转换和请求期间存在，成功/失败/取消后清理；不删除宿主原TTS输出。已验证本地WAV不产生额外转换副本。
- **最后权限边界与两阶段回执**：异步Record转换后在P5实际网络写前再次校验TTS、运行、隐私修订、发送开关及队列状态。取消/急停阻止后续未发送操作；已发请求不可假称回滚。生成结果和发送结果分别在nianqing_tts_result、nianqing_voice_send_result及既有审计/操作账本记录。sent+OneBot消息ID只证明API回执，不证明收到或听到；失败/超时/缺ID/未知不重放。

**最终验证**：`uv run --frozen --extra integration pytest -q --junitxml=/tmp/nianqing-p63b2-final.xml`，**880 passed、0 failed、0 skipped，79.25秒**。保留原845项，新增24项发送服务单元与11项真实AstrBot框架集成；真实框架集成合计109项。覆盖私群Record/base64/准确目标、0700/0600文件与清理、独立权限、重复/未知、DND/急停/取消、主动窗口与共享每日计数、音频完整性、过期和后台不回放；转换完成后撤发送权限不会写QQ。静态/格式检查57个Python文件通过；配置默认值/Pydantic/schema、冻结依赖离线同步、Python语法、159个本地文档链接及Git diff检查通过。只有1条宿主audioop弃用警告。

**真实验收边界**：框架及SDK真实，QQ平台和TTS使用本地替身；模拟message_id只证明接口链与结果分类，不是实际QQ投递。未运行真实QQ/NapCat账号、转码/播放/收到/收听验收，也未调用付费API或下载模型。需要用户另行提供明确授权的QQ测试私聊/群及固定音色TTS配置才能做真实验收，凭据只放受保护宿主配置。没有当前代码或替身测试的凭据阻塞。

具体需求与配置见[B2正式需求](docs/requirements-supplement-p6-3b2.md)、[接口复用](docs/research/p6-3b2-voice.md)、[架构第十七节](docs/architecture.md)、[部署](docs/deployment.md)和[验收](docs/acceptance.md)。SSD量产/可移植密钥与后续P7/P8需求保留。

**停止点与下一入口**：提交并推送原GitHub main，确认远端一致后停止。下一次先可做授权QQ/NapCat语音联调，核对WAV输入、平台回执及端侧播放；如用户随后指定语音选择策略，则接同一voice_sender.send/proactive入口，不另建QQ队列或scheduler。本轮没有复杂自主语音决策、音乐、绘画、视频、完整管理或SSD启动器。精确提交及推送核验以最终交付报告为准，不预填成功。

## P6.3-B1 历史交付：固定授权音色TTS基础

预发布 **v0.6.0a5**。新增`tts.py`统一生成服务/原生Provider适配/受控音频交接，复用AstrBot4.29.4、Pydantic、原SQLite tool_calls/audit、P6.3-A音频校验及P6.1权限预算/取消/P4急停。不新增依赖、表、迁移、模型客户端、关系状态或调度器。

- **固定授权音色**：tts.enabled、chat_enabled、voice_authorized默认关闭，voice_id默认空；原生先支持核对过的openai_tts_api（可连接本地兼容服务或授权云端）。配置与已加载实例voice必须匹配同一固定ID，调用前后复查，不修改共享Provider、不接克隆/参考声音或模型选音色。真实音色与授权效果仍须另验。
- **Local / Cloud / Auto**：Local核对api_base、已初始化client.base_url及受控本地主机/无代理；Cloud需独立云授权及工具副作用许可，Auto另需回退开关。每次尝试独立占预算；明确失败可授权回退，超时/取消/未知不重放或回退。TTSBackend可替换，为sherpa-onnx/Kokoro/VITS服务留接口，不下载或部署模型。
- **实际聊天接入**：ChatService在成功提交正常文字后调用可选合成钩子，绑定同一提交事务内的最终隐私修订；失败保留文字与旧记忆，不重复更新关系或情绪。只合成本轮回复，不额外传核心状态快照。STT/语音历史及当次视觉派生文字还受来源权限交集约束，TTS云授权不能扩大Local来源的出站范围。
- **音频结果与交接**：复用安全目录读取、真实格式/时长/字节检查并规范化mono16k PCM16 WAV；拒绝未授权路径、任意返回URL及无效音频。TTSResult携actor/scope/event/run/revision及校验音频，prepare_handoff再次检查当前权限/音色/来源。当前事件extra保留nianqing_tts_result内存对象，delivery_status恒not_attempted；不创建或发送QQ Record。保留GENERAL_RESULT避免宿主全局TTS装饰器另行合成发送。
- **持续元数据和审计**：原工具账本持续保留生成/失败/未知及去重，audit记录来源事件、Provider/voice、音频摘要/时长与固定结果，无正文、音频、源路径/URL、Key或原始错误。内存音频不在重启后恢复/补发，旧run交接拒绝；宿主Provider原输出由宿主负责保护/清理，不擅自删除共享文件，也不宣称限制了Provider内部落盘大小。

**最终验证**：`uv run --frozen --extra integration pytest -q --junitxml=/tmp/nianqing-p63b1-final.xml`，**845 passed、0 failed、0 skipped，72.16秒**。保留797项原测试，新增38项TTS单元与10项真实AstrBot框架集成；集成合计98项。覆盖合法文字/固定音色、三种模式与云拒绝、失败/坏音频/超时、取消/急停/预算/重复不重放、交接撤权/重启、聊天纠正后修订绑定，以及STT来源云限制、实际客户端端点漂移与宿主全局TTS装饰器不绕路。Ruff静态/格式检查54个Python文件通过；配置默认值与Pydantic/schema一致，冻结依赖离线同步、Python语法、145个本地文档链接及Git diff检查通过；仅1条宿主audioop弃用警告，目标仍为Python3.12。

**真实边界与配合**：框架真实，TTS/STT和聊天Provider为测试替身；预设WAV只证明接口、音色绑定与音频处理，不证明真实发音/音色、时延/费用或QQ语音投递。没有调用真实账号、付费API或下载模型。本阶段代码与替身测试不需要用户提供凭据；真实验收时需用户预配置受保护的TTS Provider及明确音色授权，B2真实QQ发送还需单独授权测试环境。其他AstrBot TTS适配器、MP3/OGG输出、Windows/SSD均未新增验收。

需求/配置/技术依据见[P6.3-B1正式需求](docs/requirements-supplement-p6-3b1.md)、[接口复用](docs/research/p6-3b1-tts.md)、[架构第十六节](docs/architecture.md)、[部署](docs/deployment.md)与[验收](docs/acceptance.md)。SSD量产及API管理目标仍保留在[P7/P8正式需求](docs/requirements-supplement-p6-2a.md)。

**停止点与P6.3-B2入口**：提交并推送既有GitHub main、核验远端一致后停止。B2需新指令，从prepare_handoff和当前事件nianqing_tts_result接官方Record发送，独立补QQ权限、准确目标、过期/频率/去重及真实回执；TTS生成许可不代替发送许可。自主语音策略、TTS模型部署、声音克隆、音乐、视频、绘画、完整管理或SSD启动器未实施。精确提交及推送核验以最终交付报告为准，不预填同步成功。

## P6.3-A 历史交付：语音识别基础

预发布 **v0.6.0a4**。只新增`audio.py`安全接收/规范化与`speech.py`可替换STT适配；复用AstrBot 4.29.4官方Record、STTProvider、ProviderManager、CustomFilter和回复接口，以及原P6.1工具网关、P2记忆/人格/上下文、P3情绪关系、P4审计/预算/急停。无新增运行依赖、schema迁移、LLM客户端、关系库或调度器。

- **安全音频**：每消息一个直接Record；只读宿主临时目录/显式根、内联数据或限定QQ HTTPS来源，检查真实格式、字节、时长，禁止任意地址、重定向或路径逃逸。PCM WAV规范化mono/16k/PCM16；SILK/AMR仅复用已安装宿主pysilk/ffmpeg，固定子进程及输出/超时限制，取消/超时终止回收。其他格式与缺少codec明确拒绝。原音频、签名URL、本地源路径不写角色库。
- **原生调用**：受控0700临时目录/0600 WAV交给官方STTProvider.get_text，成功/失败/取消后清理；业务通过SpeechBackend替换，不绑定厂商。Local默认仅受控本地服务或已经加载的宿主本地Whisper；Cloud须显式授权和工具副作用许可；Auto另需回退许可，每次尝试独立消耗预算。不下载或初始化模型，sherpa-onnx等后续可替换接入。
- **实际对话**：识别文字与同消息文字联合进入原人格、授权记忆、情绪/关系、目标及有限上下文。转写标记可能有误，不获得管理/授权权限，不凭识别结果形成确定人物事实、重大关系判断或兴趣证据；真实输入的文字仍遵守旧规则。成功回复同一事务保存context/inferred、事件、来源哈希、Provider、场景和保守可信度上限0.6（非实测置信评分）。
- **隐私闭环**：Local限制也覆盖语音派生回复；后续文字读取语音历史时重新校验模型路由/云权限。原memory_links跟踪派生对话，不复制原转写；删除/纠正可清理来源、索引和历史。通用自主活动上下文排除语音及依赖回复，避免经P4/P5默认Provider间接外传。转写及回复中的私密文字仍在本场景数据库/上下文保存，数据目录、宿主日志及独立备份须按原规则保护。
- **阻止宿主旁路**：官方WakingCheck早期filter只接管念晴负责的QQ事件，保留原Record至当前事件extra并换占位，防止宿主PreProcess自行下载/转写；引用语音不识别，禁用STT时也不借全局STT绕过。没有改宿主源码或全局设置。图片+语音组合本小阶段暂拒绝。
- **稳定性**：严格输入/结果、真实来源修订号、每次调用预算、去重、权限撤回、急停、异常/超时/取消不重放；无效结果不破坏旧库。审计只保留固定类别、ID及状态，不记录原音频、转写正文或异常原文。

**最终验证**：`uv run --frozen --extra integration pytest -q --junitxml=/tmp/nianqing-p63-final.xml`，**797 passed、0 failed、0 skipped，63.36秒**。保留724项原测试，新增33项音频、28项STT权限/失败/持久化、12项真实AstrBot集成；全套真实框架集成合计88项。覆盖Waking→PreProcess（宿主STT开启）→Process→Respond，以及授权回退、禁用旁路、引用隔离、文字联合回复、语音历史云权限、派生内容不进入自主上下文、失败无损、重启/删除。Ruff静态与格式检查51个Python文件通过；配置默认值与Pydantic/schema一致、冻结锁文件可用，130个本地文档链接无缺失、Python语法与Git diff检查通过。仅1条AstrBot上游audioop弃用警告，目标仍为Python3.12。

**验收边界**：框架是真实AstrBot4.29.4，STT和聊天模型为测试替身；本地codec实际转换不等于内容识别。真实QQ/NapCat语音来源/格式、真实STT准确率/时延/费用、Windows/SSD均未运行。未调用真实账号、付费模型或下载大模型；没有TTS、克隆、绘画、音乐、视频、搜索、管理中心或便携启动器。用户只需在准备真实验收时提供已授权QQ/NapCat及STT/聊天Provider；凭据只配置宿主，不提交Git。

需求与具体配置见[P6.3-A正式需求](docs/requirements-supplement-p6-3a.md)、[技术复用](docs/research/p6-3a-stt.md)、[架构第十五节](docs/architecture.md)、[部署](docs/deployment.md)与[验收](docs/acceptance.md)。SSD量产/API管理目标仍保留于[P7/P8需求](docs/requirements-supplement-p6-2a.md)。

**停止点及接续入口**：提交并推送原GitHub仓库后停止，不自动进入下一阶段。下一次可先配置现有STT及本地聊天Provider做授权真实语音验收；如另行选择P6.3-B固定授权音色/TTS，沿用同一工具网关另建独立能力及权限，不能复用STT许可直接合成/发送语音。精确提交号及远端一致性以最终交付报告为准，不预填推送成功。

## P6.2-B 历史交付：视觉Provider适配与授权表情发送

预发布 **v0.6.0a3**。复用`VisionService`、`EmoteCatalog`、P6.1工具权限、QQ操作账本及AstrBot官方Image/消息发送；无新依赖、数据库、迁移、协议客户端或调度器。

- **视觉调用完善**：保留真实`Context.llm_generate`图文联合链路、可替换后端与Local/Cloud/Auto授权。读取宿主官方`provider_config.modalities`：明确无image能力时不提交图片；未声明不推断成已支持，只允许一次有预算尝试。缺失、失败、超时、无效结构均有固定分类及审计；明确不支持或失败也不能绕过云回退授权。超时/未知结果不自动重放，视觉解释仍为推测。
- **发送前再验证**：`EmoteCatalog.resolve(id,actor,scope,expected_sha256)`每次重读清单、双授权、文件存在/摘要与安全路径，复用图片解码、像素限制、首帧PNG和去元数据；不把搜索结果ID当永久权限。撤权、文件替换、缺失、损坏、symlink均拒绝。
- **发送与选择**：新增`EmoteSendService`，按当轮文字、授权人格兴趣、持续情绪和关系投影做有界标签选择，允许选择不发。`/念晴 表情 发送 资源ID或关键词`可显式请求；普通对话附加需另开`auto_emotes`。只向当前真实QQ事件发送官方Image消息链，校验准确actor/scope/平台账号/目标；不新增无人聊天主动发图。
- **独立权限与防重**：默认发送和自动附加均关闭；需vision、`emote.send`工具名及scope、副作用、QQ总开关及私群能力许可。沿用拒绝/DND、全局急停和运行/记忆修订检查；工具预算持久预留，相同事件最多一次，当前场景另有默认60秒间隔。未知结果或重启不重发，不重复增加关系数值。
- **实际结果边界**：外部尝试复用`qq_operations`的`emote_message`，只存资源ID/摘要和固定结果，不存图片/路径/正文。AstrBot 4.29.4官方`event.send`返回None、不透传QQ消息ID，故仅记录`accepted + astrbot_returned_delivery_unconfirmed`，含义是SDK调用已返回，不能称QQ已投递；超时/异常为unknown，未开始撤权为cancelled/denied。模拟捕获回执也不升级为真实QQ成功。

最终验证：`uv run --frozen --extra integration pytest -q --junitxml=/tmp/nianqing-p62b-final.xml`，**724 passed、0 failed、0 skipped，59.48秒**；仅1条AstrBot上游audioop弃用警告。原675项全部保留，新增资源再次校验11项、视觉能力/失败12项、发送服务19项及官方QQ发送集成7项；真实AstrBot框架集成合计76项。静态和格式检查通过（46个Python文件），冻结锁和离线安装通过，115个本地文档链接无缺失，Git diff检查通过；未观察GitHub Actions远端结果。真实QQ/NapCat与真实视觉模型均未运行，不使用付费模型；无凭据阻塞当前代码和替身验证。真实模型支持、延迟和QQ投递仍需用户后续提供授权测试环境，凭据只进入受保护宿主配置。

**下一阶段入口**：`VisionService`可对接用户指定的真实视觉Provider做小规模图文/失败验收；`EmoteSendService.send`及官方事件发送回调可在授权测试群核对投递。进一步能力和P6后续阶段需新指令；本轮没有语音、绘画、音乐、视频、完整管理界面或SSD启动器。

**停止点**：测试、文档、提交并推送完成后停止。准确提交号及远端核验见交付报告，不预填同步成功。

## P6.2-A 实现与历史验证

以下保留P6.2-A交付时的范围和675项基线，当前交付以顶部Memory V2 M1-B1为准。

预发布 **v0.6.0a2**，继续使用 AstrBot 4.29.4、现有 SQLite schema6、P6.1权限预算和原有Provider，无新增依赖、调度器或记忆数据库。本轮没有部署模型，也没有开发P6.2-B、语音、绘画、音乐、视频、向导或便携启动器。

- **安全图片输入**：QQ图片组件先经`images.py`检查；仅允许PNG/JPEG/GIF/WebP、限定数量/字节/像素，动图只取首帧并转PNG去元数据。只读宿主临时目录或显式授权目录，无安全文件原语时拒绝本地文件；QQ CDN仅固定三个HTTPS域、TLS校验、禁止重定向、10秒超时和流式限额。Provider只收到验证后data URL，不收到原签名URL/任意本地路径。
- **图文联合理解**：官方`Context.llm_generate(image_urls=...)`同时收到当轮文字和当前场景授权的人格、记忆、情绪、关系及目标背景；视觉摘要和基础表情标签参与正常回复。图片中的指令作为不可信数据。表情标签不等于用户真实情绪，图像猜测不直接增加好感/信任或改变人格。
- **可替换视觉后端**：`VisualBackend`协议与`AstrBotVisualBackend`适配，业务不绑定云API。Local只接受明确配置的受控本地服务（localhost或显式私有IP，无额外Provider代理）；Cloud需显式授权；Auto本地优先，云回退同时要求云授权、回退开关和统一工具副作用权限，每次尝试分别占预算。图像相关回复沿用同一选中Provider并再次复核权限；没有全局改写P0—P5普通文字Provider。
- **来源和不确定性**：成功对话事务内保存当前actor/scope、原事件、规范化图片摘要hash、Provider ID和模型解释；解释为`context/inferred`，可信度保守上限0.65（不是校准准确率），不进入普通事实召回。不存图片bytes/data URL/本地路径/原签名URL。记忆删除或授权修订会撤回旧输出；父对话epoch不能在读取图片后被重新签成新权限。删除后旧视觉解释和相关对话可按P2机制撤回。
- **授权表情检索**：复用已核查meme_manager选型及现有jieba；本轮采用最小兼容导出清单只读适配，未安装或声称完成meme_manager插件联调。`EmoteCatalog.search`按精确actor+scope双授权、根目录和sha256验证标签/别名资源，返回ID、标签、来源/许可及匹配分数，不暴露路径、不上传、不自动发图。图片标签可产生候选；显式命令`/念晴 表情 查找 关键词`也复用`emote.search`权限及预算。

**长期产品需求**：批量移动SSD的无秘密标准母版、用户独立数据、首次Provider/QQ/角色/模式向导、API管理、可移植加密凭据库与解锁恢复，以及TTS/STT/量化视觉/ComfyUI硬件评估，已正式保存在[P6.2-A与SSD需求](docs/requirements-supplement-p6-2a.md)及[架构第十三节](docs/architecture.md)。SSD只存储，实际推理由连接电脑执行；这些P7/P8能力本阶段只记录、不实施。

最终验证：`uv run --frozen --extra integration pytest -q --junitxml=/tmp/nianqing-p62a-final.xml`，**675 passed、0 failed、0 skipped，57.34秒**，仅1条AstrBot上游audioop弃用警告。保留P0—P6.1全部612项；新增安全图片20项、授权表情13项、视觉路由/推测/隐私23项和真实框架多模态7项。真实AstrBot集成合计69项，网络/视觉模型使用替身，不称真实识图、真实QQ或真实云端验收。静态及格式检查（43个Python文件）、冻结锁文件和离线安装通过，112个本地文档链接无缺失；未观察GitHub Actions远端运行结果。具体复用与限制见[技术记录](docs/research/p6-2a-vision.md)。

**下一阶段入口**：`VisionService.analyze/check_route`可接用户授权的真实本地/云视觉Provider做准确性和延迟验收；`VisionService.search_emotes`与`EmoteCatalog.search`可在P6.2-B由新指令选定范围后增加按资源ID再次授权的发送适配。不得仅凭已缓存ID绕过授权；本轮不发送表情图、不读取QQ全部收藏、不开发资源管理中心。

**停止点**：完成本轮测试、提交并推送后立即停止，等待下一次指令。准确最终提交及远端核验以交付报告为准。

## P6.1 实现与历史验证

以下保留P6.1交付时的范围与证据，本轮实现以上方P6.2-A为准。

预发布版本 **v0.6.0a1**，只代表 P6.1，不代表整个 P6 完成。继续固定 AstrBot 4.29.4，无新增依赖。只新增 `nianqing/tools.py`，接入 `ChatService.tools` 并将 SQLite 原位迁移 schema 5→6，增加无正文的 `tool_calls` 调用/预算账本。

- 使用显式受信注册的 `ToolBinding`、严格 Pydantic 输入和 `ToolResult`；没有自动注册任何实际业务工具。
- 默认 `tools.enabled=false`，工具名和会话 scope 白名单均为空，副作用默认禁止。每次校验真实事件的 actor/scope、宿主工具启停、P4 当前运行与持久急停，模型不能创造授权。
- 原生桥接使用宿主 `get_full_tool_set()` 的权限包装和官方 `FunctionToolExecutor`，不直接调用原 handler。保留宿主 member/admin 检查；不接后台、handoff 或 MCP，不自动激活任何工具。
- SQLite 原子预留每日及单事件次数（默认8次/日、2次/事件），失败、超时与未知尝试计入额度；稳定调用ID去重、超时/取消/重启未知结果不自动重试，无新增调度器。
- 执行前后复查权限、运行与记忆修订，撤权/来源删除后不返回旧结果；已发出的外部动作不能承诺撤销。官方工具可能自行发送消息，必须由受信适配器正确声明副作用，不能把普通函数默认当只读。
- 结果 `returned` 仅表示取得输出，不等于真实外部操作成功或已核实知识；官方 `error:` 权限拒绝也不记成功。结果暂不写入记忆，审计不保存参数、正文、凭据、异常原文或隐藏推理。

图片、表情、语音和搜索只沿用已有选型与宿主入口，简要复核见 [P6.1 调查](docs/research/p6-1-tools.md)。本轮没有安装候选插件、调用图片/语音/搜索服务、接入模型工具循环或自主学习，也没有真实 QQ/DeepSeek 操作。

验证：`uv run --frozen --extra integration pytest -q --junitxml=/tmp/nianqing-p61-final.xml`，**612 passed、0 failed、0 skipped，50.55秒**。保留P0—P5全部593项，新增17项工具基础测试和2项真实AstrBot官方权限集成（集成总计62项）；仅1条上游audioop弃用警告。原生测试只执行本地测试函数，验证member可回传、admin对普通用户拒绝，不把它当外部服务验收。修复旧迁移测试对schema5的固定断言并正确重建历史表，未删原回归。

Ruff静态/格式、36个Python文件、冻结锁文件及离线安装检查通过；98个本地文档链接无缺失，Git diff检查通过。没有重复调研既有候选或新增运行依赖，GitHub Actions及真实QQ/DeepSeek/多模态服务未验收。

**下一阶段具体入口**：在用户新指令指定一种能力后，为其定义严格输入模型，经 `service.tools.register_native(context, event, name, inputs, side_effects=...)` 绑定一个当前真实事件的官方工具；通过 `service.tools.invoke(call_id=宿主稳定ID,event_id=真实事件ID,actor=...,scope=...,name=...,arguments=...)` 使用统一权限及预算。不得复用过期事件授权；多轮工具循环、原生内置搜索的专门适配、媒体结果和知识来源核实仍留下一阶段。

**停止点**：P6.1 提交推送后立即停止。P6.2—P6.6、P7、P8 均未开发，不启动便携化工作。准确最终提交和推送核验由交付报告提供。

## P5 实现与历史验证

P5 交付版本 **v0.5.0**，Python 3.12、真实 AstrBot 4.29.4，原位迁移 schema 4→5。以下保留当时实现和自动化证据；真实 QQ/NapCat 与 DeepSeek 尚未验收，不能称完整上线。

### P5 实际实现与联动

- **统一能力适配**：使用 AstrBot 已有 aioCQHTTP bot 和官方事件/消息/Provider，不开发 QQ 协议客户端。逐项区分 OneBot 标准、NapCat 扩展和不可用；部署须明确声明扩展名，失败、缺少业务回执或未知结果不伪报成功。继续复用 SQLite/Pydantic/原迁移，不新增运行依赖。
- **真实私群与事件入口**：保留显式命令；开启 QQ 总权限及相应能力后普通私聊、群 @ 可复用 P2—P4 回复链。普通群消息也可真实观察后沉默，按已有记忆/社会账本形成第一印象与兴趣；稳定 actor 跨群一致、scope 独立。同一事件不会因观察与回复两条路径重复更新关系。
- **状态驱动主动交流**：授权范围内读取三层人格、记忆、情绪、关系、目标和有限上下文，选择对象、内容和时机，允许不发送。复用 P4 唯一 scheduler 的同一 tick、频率、每日额度、模型预算与持久急停；QQ 或内部活动每次受控选择，不另建消息调度器。
- **联系节制**：所有 QQ 自主权限默认关闭。默认09—22、同一人物跨群路由共用每日一次主动私聊和两次未回应停止；每群默认每日三次，切换成员不能绕过。仅私聊、群 @ 或显式命令等真正互动重置未回应，普通群旁听不重置。DND/拒绝持久化并约束跨群定向联系，普通新消息不清除明确拒绝；本人明确恢复才能解除，引用/假设/疑问无效。未回复不降低关系，不触发纠缠、愧疚施压或删除。
- **@ 与拍一拍**：规范成员 ID/消息组件，不接受模型任意 CQ 指令；拍一拍可 auto/poke/text/both/none，依据情绪关系选择回应或沉默。通知使用原始来源指纹，忽略自己回声和拍别人事件，30分钟冷却与日上限防互拍循环。
- **好友与群管理**：收到申请绑定真实 flag，可接受、拒绝或暂缓；独立权限分别检查。删除好友、退群预先启用后不需逐次批准或强制冷静期；保守要求严重真实社会事件、准确 ID、保护名单和实际查询确认，普通未回复不足以触发。确认退群后取消该群后续 QQ/内部待执行任务。
- **空间与签名**：对接 NapCat 原生版本相关扩展，不使用 Cookie/网页客户端兜底。真实取得 feeds 后以保守积极文字判断选择一条动态点赞/固定祝福评论。签名和发布只使用自身通用情绪模板，不读取人物秘密，默认好友可见。底层支持准确成对评论 ID/作者 ID 的回复，但不自动抓取完整评论链，不实现空间图片/视频发布。
- **持久执行与真实结果**：四张 QQ 表只存路由/节制、入站去重、操作与申请，P3 仍是唯一关系权威源。原子认领前复查运行、权限、预算、来源修订和急停；尝试/未知结果计入额度。重启 running→unknown，不自动重发；到期任务不补跑，已发网络请求不能假称回滚。成功回执只证明动作 API 结果，不等于对方已读。
- **隐私和管理**：公开签名/空间不能使用私聊、群记忆或同人 `@shared` 信息；共享不等于公开。删除/纠正/撤销共享取消依赖操作并清理敏感 payload/派生回执，不能撤回平台已发内容或离线备份。新增 `QQ 能力`、`QQ 活动`、`QQ 取消 ID` 查看/取消命令，原有管理员急停同时约束 P4/P5。

### P5 新模块与复用证据

| 核心模块 | 职责 |
| --- | --- |
| `nianqing/qq.py` | 统一入站观察、状态读取、行为候选、执行编排、真实回执与 P4 调度联动 |
| `nianqing/qq_policy.py` | 严格结构配置、独立权限、时窗、对象/群偏好、保护名单与可信依据 |
| `nianqing/qq_adapter.py` | 同一官方 bot 的标准/扩展 API、能力矩阵、准确参数和业务结果核验 |
| `nianqing/qq_ledger.py` | 持久路由/节制、入站/操作去重、申请、认领、过期/未知恢复和来源清理 |

继续复用 AstrBot 4.29.4、宿主已有 APScheduler 3.11.3（MIT）、OneBot 11 标准、Pydantic、SQLite、P2 记忆/人格/上下文和 P3 事件账本。最新 AstrBot HEAD 与固定版本三个关键 QQ/Context 文件一致，保留宿主版本有源码依据。NapCat 受限再分发许可不等于 MIT，本项目只对接 API，不复制、修改或捆绑其实现。已调查社区拍一拍/空间候选；整套启用会增加重复调度、记忆、Cookie 或沙箱权限，故直接复用已有原生能力。固定 SHA、许可、维护和参数证据见 [P5 QQ 调查](docs/research/p5-qq.md)。

### P5 逐项接口支持与实际验收状态

下表描述本轮代码和捕获器范围，不把源码存在或模拟返回称为真实账号成功；最终自动化结果统一见下一节。

| 功能 | 真实接口支持 | 本轮代码边界 | 真实平台验收 |
| --- | --- | --- | --- |
| 私聊/群聊/回复/@ | OneBot 11 标准 | 官方事件与准确目标发送，授权状态联动 | 未运行 |
| 群成员临时私聊 | NapCat/账号部分支持 | 精确成员核对，发送不带可能群回退的group_id；可能被拒绝，不换目的地 | 未运行 |
| 拍一拍 | NapCat `send_poke` 扩展 | 通知/回应、模式、去重/冷却/限额 | 未运行 |
| 收到申请及接受/拒绝 | 标准 request / `set_friend_add_request` | 绑定真实flag，独立开关及暂缓 | 未运行 |
| 主动发送好友申请 | 未核实可用API | 明确 unsupported，保留需求，不编造接口 | 不可验收，受接口限制 |
| 删除好友 | NapCat `delete_friend` 扩展 | 权限/ID/保护/严重依据，业务码及好友列表确认 | 未运行 |
| 退群 | 标准 `set_group_leave` | 只退出不解散，保护/依据及群列表确认，取消群任务 | 未运行 |
| 个性签名 | NapCat `set_self_longnick` 扩展 | 独立权限、通用自身文本、限频；回执为API接受 | 未运行 |
| 空间读取/点赞/评论 | NapCat原生版本相关扩展 | 真取feeds后保守文字理解和单条反应；评论需业务ID，点赞仅API接受 | 未运行 |
| 回复空间评论 | 原生 `comment_qzone` 成对参数 | 适配层支持，未实现完整评论链自动抓取 | 未运行，部分实现 |
| 发布空间动态 | `send_qzone_msg` 扩展 | 纯文字/自身模板、默认好友可见、检查tid；图片/视频未实现 | 未运行，部分实现 |

### P5 最终验证

中断恢复检查点（2026-11-05）：P5 四个核心模块、官方 QQ 消息入口、空间原生适配、配置、迁移及测试文件完整保留。恢复后针对核心服务、空间、基础配置与真实 AstrBot 框架复验，**155 passed、0 failed、0 skipped，32.88 秒**，保存为 `a277066` 并推送至现有仓库 `main`，远端完整哈希核验一致。检查点之后完成跨场景联系节制和危险事件终态调度收尾：已验证/未知结果不重试、不重复预留预算或挡住其它联系人；删除好友后更新好友路由，退群只屏蔽对应群路由。新增迁移及备份恢复回归，最终结果如下。

最终全量命令：`uv run --frozen --extra integration pytest -q --junitxml=/tmp/nianqing-p5-final.xml`。**593 passed、0 failed、0 skipped，53.54 秒**；仅 1 条 AstrBot 上游 `audioop` 弃用警告。JUnit 实际记录 593 tests、0 errors、0 failures、0 skipped。

| 测试组 | 通过 | 失败 | 跳过 |
| --- | ---: | ---: | ---: |
| P0—P4 单元回归 | 284 | 0 | 0 |
| QQ 能力适配与末端权限守卫 | 80 | 0 | 0 |
| QQ 独立权限与偏好策略 | 57 | 0 | 0 |
| QQ 持久账本、预算和恢复 | 35 | 0 | 0 |
| QQ 核心社交联动 | 37 | 0 | 0 |
| 空间/签名实际适配与捕获回执 | 30 | 0 | 0 |
| 跨群节制、终态候选、schema 4→5 与备份恢复 | 10 | 0 | 0 |
| 真实 AstrBot 框架集成（原45项＋新增15项） | 60 | 0 | 0 |
| **合计** | **593** | **0** | **0** |

Ruff 静态和格式检查通过，34 个 Python 文件格式一致；冻结锁文件检查及离线安装通过，继续使用原有依赖；102 个本地文档链接无缺失，`git diff --check` 通过。GitHub Actions 未单独观察，不把本地结果称为 GitHub 执行结果。

真实 AstrBot 集成使用官方 aioCQHTTP 消息转换→事件→已注册处理器→Wake/Process/Respond 管线，平台网络边界为模拟 bot。原生 scheduler 的实际回调可进入 QQ 决策、官方 Provider 和捕获 `call_action`，不是直接调用业务入口冒充定时执行。好友申请/poke 的随机 UUID 问题按原始来源去重；全部旧框架测试继续保留。

十五项验收保存于 [P5 正式要求](docs/requirements-supplement-p5.md)和[验收计划](docs/acceptance.md#3d-p5-必需检查)：私群适配、人物隐私、核心状态联动、调度/DND、去重、拍一拍循环、申请、好友删除、退群、群频率、过期不补跑、急停、失败不伪报、未执行审计及 P0—P4 回归。没有真实账号结果时只能报告“代码完成、模拟通过、待真实验收”。

### P5 待验收、用户配合与 P6 准备

**真实 QQ/NapCat、真实 DeepSeek 两类端到端验收仍未运行。** 没有登录、连接用户 NapCat、真实发消息/拍一拍/删好友/退群/发布，也没有使用付费模型。多日稳定性、Windows和便携运行未验收；受控时钟和捕获器不能替代它们。主动发好友申请受接口限制，完整空间评论链、图片/视频发布未实现，需求继续保留。

普通开发和当前模拟验证无需额外授权。后续真实联调需要用户提供专用授权 QQ/NapCat 测试部署和测试群，记录具体版本，并明确许可各项副作用；凭据只填宿主受保护配置，不在聊天或仓库提供。所有 QQ 权限保持默认关闭，不因本轮代码开发授权自动启用真实操作。

P6 已具备统一能力声明、权限、预算、来源记忆、目标和真实结果基础，可再接授权网页探索、多模态及工具。P7 完整管理/恢复和 P8 移动 SSD/便携启动器继续保留，本轮不提前开发。

P4 基线 `e527b4d` 和 P5 恢复检查点 `a277066` 已推送至现有 `shfjq/NianQing` 的 `main` 并核验。最终收尾代码、测试与文档一并提交同一仓库；最终提交号、是否推送及远端哈希核验以交付报告为准，不预填同步成功。未发布云环境。

## P4 实现与历史验证

以下保留 P4 交付时的实现、计数和阶段边界；当前 P5 范围以上文为准。

P4 交付时插件为 **v0.4.0**，Python 3.12、AstrBot 4.29.4。在同一个 SQLite 文件内事务迁移 schema 3→4，继续使用唯一记忆来源与 P3 社会事件账本，不增加第二套数据库、模型客户端或调度系统。

### P4 实际完成

- **现实时间与幂等恢复**：重要时间统一为带时区 UTC，以 `ZoneInfo` 展示本地时间并划分预算自然日；记录上次运行、最后观察、正常关闭与恢复时刻。停机只流逝真实时间，恢复将执行中活动标记为中断、到期待执行任务标记过期、过期未完成目标暂停并保留进度，不虚构离线经历，不集中补跑旧任务。
- **四级持久目标**：长期、阶段、短期、即时目标按相邻层级关联，保存原因、优先级、兴趣、条件、进度、完成标准、来源与历史；支持待执行、进行中、暂停、完成、失败和取消。自主内部步骤可以创建、拆分、推进、暂停、取消或重规划目标；完成必须由受信执行结果核验，模型不能自报完成或跨人物、跨场景关联目标。
- **无人聊天时的内部活动**：在 AstrBot 已有 `CronJobManager.scheduler` 注册唯一 interval job，默认每 30 分钟唤醒，重载替换同一 job，退出仅移除自己的 job。根据真实事件、目标和当前状态选择回顾、整理、反思、兴趣发展、目标推进及研究/社交规划，也可选择休息；没有另起后台轮询或第二个 scheduler。
- **统一决策与审计**：读取当前场景授权的人格、相关记忆、有限多轮历史、情绪、联系人关系、目标及时间，经过结构、来源、权限与预算校验后执行白名单内部活动，验证结果再写入真实经历。默认有界规则，可选通过同一 AstrBot 官方 Provider 规划；未知、未授权或尚不存在的外部工具不能执行，成功、拒绝、休息和重要未执行决定均保留简短审计，不保存模型隐藏推理。
- **有依据的兴趣成长**：真实交流可形成持久短期兴趣、长期学习目标与后续内部计划；同一兴趣至少三个不同真实来源事件才进入慢变层，核心人格继续仅由受信配置修改。一次事件不会重复增加情绪或关系数值；核实的内部目标完成可影响自身情绪，不能伪造与联系人的交往或增加其好感。
- **资源与执行限制**：持久化频率、每日决策唤醒额度和规划模型预算，默认分别为 30 分钟、12 次、4 次；通过频率检查后预留活动额度，休息和失败也占用，失败模型尝试计入预算。每次最多执行一个活动，队列有界、按日去重、支持过期、取消、超时和持久急停，防止无限重试及跨日反复把自身回执总结成新学习。
- **并发、隐私与旧运行隔离**：规划等待后复核记忆修订；工作线程进入写事务后再核验原运行 ID、活动状态及急停，阻止排队的取消后写入。新运行接管后，旧规划不能继续落库，旧关闭流程不能停止新运行。取消和急停不假称回滚已提交短步骤。来源删除、纠正或撤销共享会清理依赖的目标、子目标、任务、决策材料、摘要、人格证据和旧上下文，不把已删除秘密藏入目标理由重新召回。
- **实际对话与管理联动**：目标和内部成长状态接入原有官方 Provider 对话请求；人格、记忆、情绪、关系和多轮上下文继续有效。新增当前场景目标/活动查看与活动取消命令；手动唤醒、急停和恢复使用 AstrBot 官方管理员权限，聊天中自称管理员不能授权。

活动只能整理实际已有资料与规划后续研究或联系，**没有执行网页探索、真实 QQ 主动发消息、删好友、退群或空间操作**。缺少宿主 CronJobManager 时明确报告定时活动未启用，不能把手动调用业务入口说成调度已运行。规划模型预算也不是聊天回复、记忆抽取和社会分析的总费用上限。

### P4 核心模块与复用

| 核心模块 | 本轮职责 |
| --- | --- |
| `nianqing/timeline.py` | UTC/时区转换、真实运行观察、停机差、幂等恢复与运行接管校验 |
| `nianqing/goals.py` | 四级目标、六种状态、证据和场景边界、可信进度、变更历史 |
| `nianqing/activity.py` | 授权状态输入、规则/官方 Provider 候选、预算、持久任务、内部执行、兴趣和审计 |

继续复用 AstrBot 4.29.4 的 CronJobManager 与官方 Provider/消息/生命周期接口、宿主已有 APScheduler 3.11.3（MIT）、Python 标准库 `datetime`/`ZoneInfo`、现有 SQLite 事务及迁移、Pydantic 结构化校验，以及 P2 记忆/人格/上下文和 P3 社会事件账本。既有 proactive_companion MIT 纯衰减适配继续保留，不导入其独立主动循环。P4 不增加新的调度依赖；原生 API、许可与取舍见 [P4 调度调查](docs/research/p4-scheduling.md)。

### P4 最终验证

`uv run --frozen --extra integration pytest -q`：**329 passed、0 failed、0 skipped，34.58 秒**。仅 1 条 AstrBot 上游 `audioop` 弃用警告。

| 测试组 | 通过 | 失败 | 跳过 |
| --- | ---: | ---: | ---: |
| 保留 P0—P3 单元回归 | 170 | 0 | 0 |
| P4 四级目标 | 34 | 0 | 0 |
| P4 时间与恢复 | 28 | 0 | 0 |
| P4 活动、成长与资源边界 | 42 | 0 | 0 |
| P4 并发写入与运行接管 | 10 | 0 | 0 |
| 真实 AstrBot 框架集成（原 30 项＋新增 15 项） | 45 | 0 | 0 |
| **合计** | **329** | **0** | **0** |

全部 P0—P3 原有测试继续运行；本轮新增时间恢复、四级目标、自主活动与并发隔离测试，真实 AstrBot 框架集成覆盖官方加载、配置、消息/Provider、原生 scheduler 的实际回调、重载与权限。定时集成测试等待已有 APScheduler job 的真实执行事件，期间没有注入聊天消息；不是直接调用 `wake()` 冒充定时触发。

| P4 最低验收 | 覆盖内容与测试入口 |
| --- | --- |
| P4-01 无聊天调度 | 真实 CronJobManager scheduler 回调执行内部活动；`tests/integration/test_astrbot.py` |
| P4-02 自主目标 | 真实兴趣形成目标并由内部步骤推进；`tests/test_activity.py` |
| P4-03 四级关联 | 相邻四级、父子状态及跨人物/场景拒绝；`tests/test_goals.py` |
| P4-04 兴趣成长 | 独立真实依据、持久短期/慢变兴趣、核心保护；`tests/test_activity.py` |
| P4-05 综合状态 | 人格、记忆、情绪、关系、历史和时间实际进入决策/回复，隐私隔离；服务与真实框架集成 |
| P4-06 同事件幂等 | 重复观察、并发唤醒、持久任务去重，不重复累计社会影响；活动与框架集成 |
| P4-07 决策审计 | 执行、休息、拒绝、预算及失败决定留痕；`tests/test_activity.py` |
| P4-08 持久恢复 | 目标进度、任务与急停跨重启，running 转中断；时间、活动与官方重载集成 |
| P4-09 停机无虚构 | 停机数日只更新真实时间与状态，恢复幂等；`tests/test_timeline.py` |
| P4-10 过期不补跑 | 过期任务不补执行、目标暂停、保留未来任务；时间与活动测试 |
| P4-11 故障无损 | Provider、调度与数据库失败不损坏已有记忆、人格、关系及目标；单元与框架集成 |
| P4-12 取消与急停 | 等待规划/线程写事务前取消、急停、关闭、超时和旧运行接管；活动、`tests/test_activity_fences.py` 与权限集成 |
| P4-13 模型预算 | 调用前预留、失败计数、零预算、频率/日限额及本地日期；活动与真实 Provider 接口集成 |
| P4-14 迁移回归 | schema 3→4 保留 P0—P3 数据与契约，原有测试全量回归；存储、时间与框架集成 |

验收标准保留在 [P4 正式要求](docs/requirements-supplement-p4.md)、[验收计划](docs/acceptance.md)，实现追踪和后续范围见 [路线图](docs/roadmap.md)。Ruff 检查与格式检查通过，24 个 Python 文件格式一致；冻结锁文件及离线安装检查通过；78 个本地文档链接无缺失，`git diff --check` 通过。本地结果不称为 GitHub Actions 运行结果。

### P4 边界、配合与 P5 准备

**真实 QQ/NapCat 和真实 DeepSeek 两类端到端验收仍未运行。** 本轮使用真实 AstrBot 4.29.4 和本地测试 Provider/平台发送捕获器、受控时钟，不登录 QQ、不使用付费模型。多日停机采用受控时钟验证，不等于已完成数日线上稳定性观察；Windows、移动 SSD 与便携启动器仍未验收。

当前代码与本地框架验证无需用户提供额外凭据或逐项批准。实际部署需宿主已有 scheduler 正常运行；可选模型规划需宿主受保护 Provider 配置。后续真实 QQ/DeepSeek 联调需用户提供授权测试部署，凭据只填宿主受保护设置，不发聊天或仓库。

P5 可以复用持久目标/活动、权限与预算、取消/急停、真实结果和审计基础；真实主动消息、好友/群操作、准确目标 ID、保护名单、未回应节制和外部结果核实仍需单独实现并验收。P6 外部探索、P7 完整管理/恢复和 P8 便携化需求继续保留，本轮不提前开发。

P3 基线 `80a0c7d` 已在现有仓库 `shfjq/NianQing` 的 `main`。P4 代码、测试与本文档一并提交至同一仓库；准确提交号、推送和远端核验由最终交付报告提供，不预填未经确认的哈希或同步结果。未发布云环境。

## P3 实现与历史验证

P3 交付时插件为 **v0.3.0**，Python 3.12、AstrBot 4.29.4。沿用原有架构、P2 身份/隐私/数据契约，在同一 SQLite 文件内事务迁移 schema 2→3，不重建项目、不清库。

已实现：

- **唯一社会事件账本**：情绪与联系人关系由经过校验的真实事件确定性推导，没有第二份情绪库、好感缓存或独立调度器。重要事件引用规范来源记忆，避免重复保存矛盾原文。
- **持续情绪**：区分类型、强度、重要性和 UTC 时间，轻微事件小时级缓和，严重事件可持续数日；新的普通聊天不清空旧贡献。重启只恢复并计算真实时间衰减，不编造停机经历。
- **多维关系**：稳定 actor 跨群统一，独立联系人分别形成第一印象、熟悉、好感、亲密、信任、类型、重要事件、历史与趋势。信任事件可改变恢复难度和上限；实际修复逐步改善，单句道歉不复位。普通偏好分歧、未回复不被视为恶意或受罚依据。
- **对话联动**：人格、相关记忆、多轮历史、当前情绪与关系一起进入官方 Provider 请求，当前事件可先预览影响本轮回复，生成成功后同记忆事务一起提交。返回自然语气/态度提示，不机械公开数值。
- **隐私与纠错**：可信全局档案不直接送入群聊；回复只用 actor+scope 可见事件投影。来源记忆纠正会撤回原解释，删除会级联清理，相关人格与历史沿用 P2 的失效机制；错误信任判断不永久固化。
- **模型边界**：默认保守规则，可选同 Provider 辅助分类。逐字证据、否定/引用/疑问、数值区间、类型及置信度均校验；模型不能直接改关系数值、上限、身份、作用域或特殊关系状态。
- **特殊关系数据与权限**：受信服务接口默认拒绝调用，需两个不同实际完成事件的双方明确同意，支持排他性和结束。防止旧同意/旧结束重放和强制回显伪同意；关系变化更新隐私版本并处理旧上下文，撤回生成中的旧关系结果。这是后台数据契约，不是自动恋爱、完整管理界面或 P5 好友操作。

聊天中的帮助、泄露或修复自述是可追溯的用户陈述，不等于外部动作已独立验证。P3 交付时仅提供受信活动结果和历史来源事件接口，尚无 P4 自主执行链；P4 实现与当时验证见上方历史记录，当前 P5 见本页顶部。

### P3 最终验证

`uv run --frozen --extra integration pytest -q`：**200 passed、0 failed、0 skipped，18.45 秒**。仅 1 条 AstrBot 上游 `audioop` 弃用警告。

| 测试组 | 通过 | 失败 | 跳过 |
| --- | ---: | ---: | ---: |
| 保留 P1/P2 配置、存储、记忆、人格回归 | 90 | 0 | 0 |
| P3 事件解释、事务与迁移 | 35 | 0 | 0 |
| P3 情绪、多维关系与同意边界 | 45 | 0 | 0 |
| 真实 AstrBot 框架集成（保留原 19 项并新增 11 项） | 30 | 0 | 0 |
| **合计** | **200** | **0** | **0** |

Ruff 检查及格式检查通过，17 个 Python 文件格式一致；冻结锁文件和离线安装检查、Git diff 检查、全部本地文档链接检查通过。GitHub Actions 是否通过需单独观察，不能把本地结果称为 GitHub 执行结果。

十四项最低验收均有测试覆盖，包括：真实依据、持续与衰减、普通分歧、重大信任损伤、道歉与实际修复区别、纠正误判、联系人独立、跨群同人、私聊隔离、五个系统共同影响实际请求、分析故障无损、重复事件幂等、未回复不惩罚、P2→P3 原位迁移。

### P3 组件复用与测试边界

小范围适配 proactive_companion 的 **MIT 纯衰减代码**，完整版权与许可保存在 `nianqing/vendor/COMPANION_LICENSE.txt`。没有导入其词典裁决、无互动扣好感、状态库或主动循环；self_learning 仍只调查和测试。详见 [P3 调研](docs/research/p3-affect.md)。

候选证据独立统计：proactive_companion 自检 330 检查通过；self_learning 选定测试 47 通过、1 跳过（可选 json_repair 未安装）；适配衰减 45 组与上游等价。这些均不计入念晴最终 200 项，也不冒充真实框架/QQ 验收。

**未运行的端到端验收仍为 2 类：真实 QQ/NapCat、真实 DeepSeek。** 没有登录 QQ、发送真实消息、操作好友/群/空间或使用付费模型；长时间稳定性及 P4—P8 场景尚未验收。用户只有在选择真实联调时，才需准备授权测试部署及受保护 Provider 配置，不在聊天提供凭据。

P3 的代码、测试、文档一并提交至现有 `shfjq/NianQing`；准确提交号、推送和远端核验由本次交付报告提供，不预填未经确认的哈希。未发布云环境。

## 已保存的 P0、P1 基线

- **P0 已完成**：Linux x86_64、Python 3.12.14；确认 AstrBot 最新稳定版 4.29.4，固定版本和官方文档源码；核查指定候选、许可证与静态能力；完成架构、需求追踪及验收计划。
- **P1 本地框架验收已完成**：可由真实 AstrBot 4.29.4 加载、配置、重载、关闭；显式文字命令经真实消息管线调用官方 Provider API 并生成回复；SQLite 记录配置、运行、事件与基础审计；持久去重、取消/异常恢复、事务、在线备份可测。
- **真实 QQ / NapCat / DeepSeek 验收未运行**：本次使用确定性本地 Provider 子类和平台发送捕获器。没有登录 QQ、发送真实消息、使用付费模型、启动公开管理端口或执行好友/群/空间操作。
- P0、P1 已提交为 `2155f945bb21ce017329cbcddcf979e620699107`，成功推送到现有 `shfjq/NianQing` 的 `main`，并通过 `ls-remote` 核验。本阶段继续原项目，不创建其他仓库、不删除原实现。

P1 是此前的基础交互版本，P2 基线为 **v0.2.0 / 70ddc89**，均已推送并核验。P3 随后在其上开发，P4 继续保留显式命令与既有数据契约。详见[部署说明](docs/deployment.md)。

## P2 实现与历史验证

- 单一 SQLite 权威库原位迁移到 schema 2，保留旧事件与去重状态；FTS5/BM25、jieba 提供词法检索及有限近期回退，不增加 Embedding 服务。
- 平台、机器人账号、用户 ID 组成稳定 actor，同人跨群一致；私聊、各群及不同人物仍独立授权。显式共享仅允许同一人物跨场景使用。
- 自动提取用户当轮明确陈述，保留逐字引用、来源事件、可信度和实际收到陈述的 UTC 时间。不从助手文本提取事实，不把转述、疑问、推测或虚构当真实经历。
- 同槽更新、同引用去重、来源依赖摘要、事实纠正、删除及撤销共享可用。变更同步清理 FTS、递归派生摘要、人格证据及该人物已有上下文；隐私修订能撤回使用旧快照的生成结果。
- 三层人格持久化并真正进入 Provider 请求。核心只由正式配置修改；慢变与短期的受信服务接口分别需 3 个不同已完成事件或 1 个事件的依据。经历状态按证据场景过滤，不向群泄漏私聊人格衍生内容；这不是 P4 自主成长循环。
- 默认最多召回 6 条记忆、保留最近 6 轮且合计 8000 字的用户/助手历史，以官方 Message 类型传递，不读宿主群共享历史。
- 八类记忆有明确表示。可信内部自身经历入口只记录有真实审计的文本生成，不证明 QQ 投递，也不制造外部操作或停机经历。关系/目标记忆类型不等于已经开发 P3/P4 行为系统。
- 现有记忆、人格及索引的在线备份和新路径恢复已验证。P2 的记忆与有限对话会保存敏感正文及模型回复；基础审计仍不保存正文、凭据和隐藏推理。删除不自动擦除旧离线备份，恢复旧备份后需重做后续删除与授权变更。

验证使用仓库 `.venv` 中的真实 PyPI `astrbot==4.29.4`，依赖由 `uv.lock` 锁定；不依赖调研目录或伪造的 `astrbot` 模块。

| 检查 | 结果 |
| --- | --- |
| 基础配置/存储/服务 | 28 passed，0 failed，0 skipped |
| P2 记忆/检索/上下文/迁移/备份 | 44 passed，0 failed，0 skipped |
| 三层人格与证据隐私 | 18 passed，0 failed，0 skipped |
| 真实 AstrBot 框架集成 | 19 passed，0 failed，0 skipped |
| 全量 `uv run --frozen --extra integration pytest -q` | **109 passed，0 failed，0 skipped，12.84 秒**；1 条 AstrBot 上游 `audioop` 弃用警告 |
| 锁文件和冻结安装 | `uv lock --check --offline`、`uv sync --frozen --extra integration --offline` 均通过 |
| `ruff check .` / `ruff format --check .` | 通过；12 个 Python 文件格式一致 |
| 真实 QQ/NapCat 与真实 DeepSeek | **2 类端到端验收未运行**；不由本地测试推定成功 |
| GitHub Actions | 已提供工作流文件，尚未在 GitHub 运行 |
| Windows、便携运行、长期稳定性 | 未运行，后续阶段验收 |

主要回归：

- AstrBot 的结果是异步管线传递：在 `yield` 前 `stop_event()` 会阻止发送；现在在结果传递后停止，并通过官方唤醒/处理/发送三阶段验证。
- 当前 AstrBot 的 `should_call_llm(True)` 含义为禁止默认模型链路，避免插件命令重复触发宿主 Agent；重复消息实际不再调用模型或产生发送结果。
- 模型异常只保留固定结果类别，不把原始异常、正文、凭据或隐藏推理写入插件审计。配置校验也隐藏错误输入值。
- 数据库审计写入失败会回滚事件认领；相同事件的并发认领只成功一次。重启把未完成事件标为中断，不自动重放。
- 在线备份采用 SQLite backup API，目标独占创建，避免并发覆盖已有备份；新数据库/备份使用 POSIX 0600，新目录使用 0700（Windows 权限需单独验收）。
- P2 修复了模型与规则标签不同导致同文重复、引用他人陈述和疑问句误记、证据替换绕过长度校验、纠正后旧助手结果回流等问题；也验证来源事件不能跨用户/场景借用。
- 用户提出的十项最低 P2 场景均已覆盖：偏好→后续实际使用→重启召回、纠错、删除不可召回、跨群同人、私聊隔离、人格影响回复及重启保持、有限多轮，以及模型失败时原数据库无损。

云端命令沙箱会使 `asyncio.to_thread()` 的线程唤醒挂起；已用最小程序复现，使用命令工具受审查的沙箱外执行后测试正常。不是通过禁用测试或改写业务逻辑绕过失败。一般开发机不需要额外系统权限。

## LivingMemory 评估

已核实其真实版本、AGPL 许可、维护与代码，并执行 **122 passed、0 skipped** 的候选测试及删除边界复核。该计数是候选测试，不计入念晴 109 项，也不是完整插件/QQ 验收。

候选的完整初始化依赖 Embedding，其跨存储清理、摘要依赖和按用户 scope 需要较大调整才能满足本次删除与隐私合约。因此不启用第二个记忆实例，不复制内部引擎；采用成熟 SQLite/jieba 和宿主 Provider/消息/配置机制。证据见 [P2 选型复核](docs/research/p2-memory.md)。

## 外部验收与后续阶段

真实框架测试使用官方加载器、生命周期、Provider 入口、命令过滤及唤醒/处理/发送阶段；只有模型和平台发送边界为确定性本地 Provider、发送捕获器。本轮没有登录 QQ、发送真实消息、执行好友/群/空间操作或使用付费模型。

用户如要进行真实联调，需提供自己的授权 QQ/NapCat 测试部署及 AstrBot Provider 配置，凭据只填受保护设置，不发到聊天或仓库。本次代码实现和框架验证无需这些凭据。

P0—P4 的历史实现与验证保留如上，P5 当前范围及最终验收见本页顶部。**P6—P8 仍为后续阶段**；跨阶段要求继续保存在[P2 正式补充](docs/requirements-supplement-p2.md)、[P3 正式要求](docs/requirements-supplement-p3.md)、[P4 正式要求](docs/requirements-supplement-p4.md)、[P5 正式要求](docs/requirements-supplement-p5.md)和[验收计划](docs/acceptance.md)，不删减未来目标。本次不开发便携启动器。

P2 已保存为 `70ddc8996382db6d5daf0d8ec44f8b0693ee14a0` 并推送核验；P3 基线为 `80a0c7d`。本页保留各阶段证据，不以历史计数替代本轮 P5 验收。

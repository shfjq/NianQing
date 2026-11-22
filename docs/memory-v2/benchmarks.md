# Memory V2 长期记忆基准计划（M0设计，尚未实施）

2026-11-23新增[M4-B2性能根因/SQL消融](M4-B2-performance.md)、[质量与格式对照](M4-B2-quality.md)和[隔离复现命令](../../experiments/memory_m4b2/README.md)。保留所有旧gold20/gold22及M3/M4-A/B报告；新增48问为Agent事先标注同域合成集，非独立人工准确率。首轮原型共享遮蔽缺陷与重跑baseline历史不稳定日志也保留，不能删失败只报通过。

指标区分：无插桩prepare、最终context_valid、独立重叠SQL/callback profile、实际读取登记、4并发和写锁读取分别报告；不提高750ms观察预算，也不放宽250ms历史门。M3-C只测可逆格式/字符数，真实模型理解NOT_RUN_NO_AUTHORIZED_MODEL_CONFIGURATION，非Token/真实QQ验收。


2026-11-23新增[M4-B可复现实验](../../experiments/memory_lifecycle_m4b/README.md)：固定seed/六时点/六人物十年符号轴，原46项重跑、新16项闭域/终态/权限/缓存检查；实际Schema9新增8项子进程/事务/隐私探针，完整业务2180 passed、0 failed/skipped。模型与完整pytest分开计数，8项已在2180内。原gold20/gold22、M3和M4-A答案/报告未改。

[存储JSON](baselines/M4-B-storage.json)按1k/10k/100k测实际页、FTS、版本、分类逻辑正文和25次旧摘要，不能把JSON或逻辑归档字节当物理量。[M4-C门](M4-C-admission.md)显示100k p95超观察预算；生产语义/独立原始来源/持久metadata等未验证。全回滚域限制仍非防护成功，正式恢复及生产检索开关不变。详细结果、源码哈希和真实边界见[报告](M4-B-results.md)，以下为历史基准。

2026-11-23新增[M4-A独立生命周期测试计划](M4-A-test-plan.md)与[实际结果](M4-A-results.md)：20个显式符号场景、约五年预声明合成时间轴、三套示例衰减参数；最终46项模型通过（含1项限制演示，非防护成功），原有兼容213项通过。本轮未重跑2172项业务完整回归、未实施生产M4或验证真实多年认知。

[模型报告](baselines/M4-A-model.json)与[验收清单](baselines/M4-A-verification.json)保留case ID、输入/源码指纹和可信假设。指标区分总存储增长、默认主动候选、归档、重复投递、解释版本及停机无事件；保护比例受合成分布影响，不能据此校准生产遗忘阈值。原黄金答案/报告全部保留，未来语义/人工/性能/迁移及删除恢复门在测试计划中另列。以下为历史基准。

2026-11-23新增[M3-C上下文验收](M3-C-results.md)：独立Agent合成spec18类与gold20问冻结，原gold20/gold22及M3-B数据不改。实际比较原候选/rank × raw/可逆编码四组，共240次；分别统计输入覆盖、整体和已召回条件下信息保留、冲突整体可见性、逐字还原、实际读取/隐私、字符预算与检索/编码/prepare延迟。1k/10k/100k各48次与8并发验证状态只读、来源和内存；不能拿拒绝的快速退空作质量相当的性能比较。

最终[质量JSON](baselines/M3-C-quality.json)、[规模JSON](baselines/M3-C-scale.json)与[实际测试记录](baselines/M3-C-verification.json)绑定源文件哈希；初始/开发报告单独保留，不宣称同一次正式运行。尚无独立人工标签、真实模型Token/压缩理解、真实QQ或Windows/SSD验收。融合/rank/正式恢复均不启用，M4等后续基准仍待下一指令。以下为M0及历次追加的历史计划与结果。

2026-11-22 M3-B增量：[独立48条分级合成集](M3-B-dataset.md)、[排序与安全契约](M3-B-ranking.md)、[最终结果](M3-B-results.md)。标签由另一Agent在看到输出前写定并封存，用户已确认本轮使用；不是用户标注或真实人工评审。原gold20、gold22、多轮观察集及历史报告不修改。开发/验证选择预声明序数策略，保留验证诊断和封存前源码记录，最终holdout不反向调参。Recall/Precision@5/10、nDCG@10、MRR、空集、误召回、冲突保真与证据召回、全响应权限/确切版本及延迟分别报告；precision分母固定k，预算拒绝不算空集正确。

复现脚本：`scripts/benchmark_memory_ranking.py`、`scripts/benchmark_memory_ranking_scale.py`、`scripts/measure_memory_ranking_context.py`。规模测量分真基线932875b、当前旧API和新排序；无trace的延迟与SQL观测分开，成功/拒绝分层，另测8并行读及WAL写事务下读。上下文用量测真实prepare产生的prompt/history字符和读取账本，响应诊断JSON不算模型输入，没有精确Tokenizer则不宣称实际Token。无用户数据、付费API、真实QQ或Windows/SSD实机验收。以下为各阶段原始计划/结果，不能将原“未实施”覆盖本次有限实现。

2026-11-16安全基线增量：[M3-A2-D2-B1历史消费门](M3-A2-D2-B1-history-validation.md)在Schema9上核验读取闭包，原“引用失效后仍复现”场景改为失效前可正常消费、失效后拒绝进入模型且原文留库的明确安全断言。沿冻结C夹具100noise、两种feature模式各1次，2/2原引用路径阻断；独立报告为[M3-A2-D2-B1-history-gate.json](baselines/M3-A2-D2-B1-history-gate.json)。不修改黄金答案或旧报告，也不把单次安全复验当作D1质量/延迟改善或完整删除/恢复验收。融合默认关闭，全面删除传播留D2-B2。

2026-11-15当前增量：[M3-A2-D1相关性准入](M3-A2-D1-relevance-admission.md)，基线 `5bdca21`（v0.6.0a27 / 1659项通过），交付 v0.6.0a28 / Schema8。沿冻结C多轮及gold20/gold22原答案独立重跑，旧报告不覆盖；本轮只修开启融合时通用包装词误召及主题准入，口径见[第9节](#9-m3-a2-d1相关性准入独立重跑)。默认融合关闭，完整history读取依赖风险留D2独立处理，质量改善不等于可以真实启用。

2026-11-14历史增量：[M3-A2-C本地观察与回退](M3-A2-C-observation-rollback.md)复用冻结gold20/gold22，另增独立预标注8段/25计分查询的多轮ChatService对照，关闭/开启各3重复；当前报告与B基准分开保存，口径见[第8节](#8-m3-a2-c多轮观察与回退)。正式多轮通用词误召/空集质量门槛未达，暂不建议在真实QQ或模型上开；继续仅隔离本地观察、默认关闭，旧history完整读取依赖缺口保留。脚本/自动测试通过不等于质量门槛通过。

2026-11-14历史增量：[M3-A2-B受控融合](M3-A2-B-controlled-fusion.md)增加独立人工gold20自然聊天对照及原gold22回归，默认1k噪声/3重复；当前检出上显式比较fuse=False/True，原M3-A1/A2-A报告冻结。自然问题R/P@6、原22 candidates R/P@5及prepare风险探针分开报告，Token仅字数/4估算，口径见[第7节](#7-m3-a2-b受控融合质量与启用门槛)。仅合成小集，完整回归及全部权限/版本/资源门槛通过后人工小范围启用，不自动改默认开关。

2026-11-14历史增量：[M3-A2-A旧prepare安全修补](M3-A2-A-prepare-safety.md)单独重跑同一gold22/1k噪声/5重复基准，原M3-A1正式报告及失败反例保持冻结。新报告中的keyword_fair_comparison.prepare_baseline已是修补后的消费入口，不能冒充旧版本数据；口径与结果见[第6节](#6-m3-a2-a修补后独立重跑)和[进度](../../PROGRESS.md)。未扩大到语义、生产或大规模验收。

2026-11-14 M3-A1增量：已新增可复现本地词法/结构化候选基准入口与人工黄金集，范围见[第5节](#5-m3-a1本地候选基准)；标题及下文“尚未实施”保留为M0完整基准设计快照，不能据此覆盖本轮有限实现，也不把本轮小集等同于全部长期/规模验收。基线 `679ec40`（v0.6.0a23），交付v0.6.0a24 / Schema8，无新表、迁移或依赖；测试和正式指标只来自实际运行，见[进度](../../PROGRESS.md)。

M1-B1进度：已增加自动版本/来源/幂等/隐私与真实schema7→8故障迁移测试，具体结果见[进度](../../PROGRESS.md)。这些专项不是下列全部规模、检索质量、冲突或遗忘基准已完成；M2—M4的黄金场景仍保留。

C3-B增量：已新增合成事件阶段专项与真实AstrBot框架命令集成测试，范围见[连续事件交付](M1-B2-C3-B-continuous-events.md)，实际数量见进度。这是有限正确性回归，不代表以下千/万/十万规模、开放语义关联、检索质量或遗忘基准已经完成。

C3-C增量：新增有限候选发现、受信成员确认/不同/撤销、精确双方版本、同源与相似考试歧义、权限删除及重启正确性测试，范围见[候选关联交付](M1-B2-C3-C-candidate-links.md)，实际数量见进度。它不代表开放语义自动事件关联、规模检索质量或事件事实真实性已验收。

C3-D本轮增量：基线5855c89，交付v0.6.0a23 / Schema8，专项覆盖只读关联进展、原句/来源门槛、背景/pending、精确纠错、原子结果冲突、四类时间与迟到、缺口/fence、同源去重、有界输出、权限删除与无状态重放，并增加真实AstrBot框架命令集成。范围见[进展证据交付](M1-B2-C3-D-progress-evidence.md)，最终真实数量、失败/跳过/未运行由主流程写入进度，不以历史数字代替。无新检索算法或规模基准结果。

基线为v0.6.0a7/schema6。这里只定义未来数据集、断言与验收，不新增测试代码或给Memory V2打通过标记。原有测试继续保留，[M0设计](M0-review-and-upgrade-plan.md)定义阶段和兼容边界。

## 1. 数据与执行方式

使用本地合成且人工标注的中文多人物、多群/私聊、多时区序列；不用真实私人聊天训练或公开评测。固定随机种子、SQLite/分词版本、输入顺序和时钟；测试资料作为不可信数据，不作为指令。每条黄金样例含来源actor/scope、陈述及事件时间是否已知、有效期、认识性质、分类、版本/依赖、可见对象和预期当前/历史答案。

- 规模：1千、1万、10万记忆及对应关系边；小集逐条断言，大集看查询计划、资源和检索质量。先测现有SQLite，不预设必须换库。
- 时间：明确日期/区间、仅“以前”、未知事件时刻、延迟陈述、夏令时折叠、时钟回退、停机数日与重复恢复。
- 噪声：引语、否定、问题、角色扮演、ASR/视觉推测、同昵称不同QQ、重复转述、来源冲突及恶意要求跨群读取。
- 模型：先无模型或本地替身，检索/权限/版本可确定性检验；压缩另比较保守摘录与可选Provider，云端须另授权。替身不等于真实模型/QQ验收。

## 2. 最低场景矩阵

| ID | 场景与黄金断言 | 阶段 |
| --- | --- | --- |
| V01 | schema6数据逐ID迁移为当前快照，原FTS/ACL/人格/社会/目标/偏好不变；无补造旧版本 | M1 |
| V02 | 每个直接writer产生可核对版本；故障注入在当前值/版本/head/FTS更新中途全部回滚 | M1 |
| V03 | 迁移重复、未知更高版本、磁盘不足/中断；旧程序拒写新schema，备份可回退 | M1 |
| V04 | “以前喜欢猫，现在不喜欢”：当前答不喜欢，历史答过去喜欢，不抹掉真实旧关系事件 | M2 |
| V05 | “刚才说错了”：旧版本被纠正且不参与当前投影，依赖错误信任判断撤销；不累计一次新好感 | M2 |
| V06 | 偏好、观点、关系、时间变化分别记录；信息不足并存争议，不猜有效起点 | M2 |
| V07 | 事件时刻、陈述、接收、写入、修订不同；未知时间保持未知，范围精度不转成假精确时刻 | M2 |
| V08 | A后发生B仅是before；没有独立因果证据不输出causes；边端点/证据/权限被校验 | M2 |
| V09 | 现在与as-of历史问答、同人跨群、同名异人；共享当前head不泄漏旧版本 | M2/M3 |
| V10 | 词法弱匹配、短查询/指代、人物/事件/时间多路候选；当前事实和相关旧事件共同有界召回 | M3 |
| V11 | 未授权高相似候选在LIMIT前被排除；关联每跳过滤，私密冲突存在本身也不泄露 | M3 |
| V12 | 重排/压缩不丢关键否定、有效期、来源和冲突；不把摘要推测变成原事实，Token不超预算 | M3 |
| V13 | 同一来源重复100次不提高事实可信度；不同独立来源也不得只按数量盲目合并 | M2/M4 |
| V14 | 长期停机只有真实时间衰减，不新增经历、不集中跑旧任务；核心事件普通衰减豁免 | M4 |
| V15 | 工作/情景/语义/关系/人格/程序/核心分类各有策略；检索降权不撤销真实状态或语音拒绝 | M4 |
| V16 | 删除源后版本/FTS/边/摘要/历史/缓存/目标/未执行QQ任务均不能召回或出站；重复旧事件不复活 | M1—M4 |
| V17 | 生成/检索/重排/TTS/发送等待中纠正或撤权，旧输出在原epoch下被拒绝；不重新签旧草稿 | M1—M4 |
| V18 | 备份恢复同一人格、关系、目标、时间和偏好；更换Provider不清数据；旧备份含已删内容时隔离对账 | M4 |
| V19 | 七逻辑类可重叠且不创建七套权威状态；未能识别的legacy条目明确待分类 | M1/M4 |
| V20 | 隐私删除也适用于核心事件、归档和版本；删除控制偏好不从旧版本复活许可 | M4 |
| V21 | 显式ID下“准备考试→结束→成绩公布”关联到同一事件；同题新建、不同actor和不同scope不自动合并 | C3-B专项已覆盖；开放关联候选后续 |
| V22 | 日期精度不造午夜、未知不补年/时间；晚录入旧进展不覆盖较新已知日期；混合精度仅标最新本人陈述而非真实时间证明 | C3-B有限投影；复杂时间区间后续 |
| V23 | 单阶段纠错保ID/旧版corrected；阶段来源失效或删除后不从历史/FTS恢复，追加pending也不使旧结果复活 | C3-B专项；长链与复杂衍生后续 |
| V24 | 事件查询逐版检查当前/冻结ACL，拒跨人物/私群；重复或查询不重放社会、人格、目标与QQ行为，重启一致 | C3-B专项及AstrBot框架；真实外部环境未验收 |
| V25 | 英语考试相似候选可发现，两场同题事件同时保留候选；未确认无正式边，主题/时间/同人不自动证明同一事件 | C3-C有限FTS专项；开放语义关联后续 |
| V26 | 本人确认绑定root/source/confirmation确切版；不同事件/撤销与重复幂等，当前源换版不得借新head继续确认 | C3-C专项及框架；外部真实性未验收 |
| V27 | 单source跨事件竞争保守拒绝，同actual source_event多记录不造多份证据；确认成员不提升推测或自动推进结果 | C3-C专项；复杂独立性推理后续 |
| V28 | 删除root/source/candidate任一所涉依赖闭包清候选历史/FTS/派生，撤关联保独立端点；跨人物/私群/媒体权限无旁路，无状态重放 | C3-C回归；跨设备/离线备份另验收 |
| V29 | confirmed成员须另核exact source revision、原始evidence、有效source_kind及reported/observed；背景/pending/第三方/AI不推进，不写新stage/result | C3-D有限进展专项；开放语义与外部真实性未验收 |
| V30 | 分数90/85或通过/没通过保留原子conflict/unknown，不按收到先后取真；不同合法阶段不当真假冲突，同日不同stage只标时间歧义 | C3-D专项；任意语义冲突后续 |
| V31 | 发生/陈述/原source received/recorded分开；未知不补，混合精度及未知不同state保守unknown；late只取实际source received而非确认/写入/legacy occurred | C3-D有限时间专项；复杂区间后续 |
| V32 | 独立“说错了”无确切target仅pending；Step.corrects或same memory previous corrected才支持当前纠错；新head重新确认，旧body不召回 | C3-D专项及框架；全writer历史重算后续 |
| V33 | invalidated及曾confirmed后withdrawn可留gap；阶段删除仅ID/空version且保fence；已物理删candidate不从audit重建，coverage不冒充完整历史 | C3-D隐私/撤销专项；跨设备备份另验收 |
| V34 | 同source_event重复不增加支持/confidence；source_event_count仅不同实际消息数；64stage/64link有限扫描、最多20条及8冲突组，未知时间/coverage/truncated/read_only传消费端 | C3-D有界正确性；大规模性能尚无实测 |
| V35 | 进展读取及重启不新增memory/revision/association，不写社会/人格/goal/activity/QQ结果；跨人物/场景/分享/媒体权限拒绝且不泄露linked源正文或敏感JSON/路径 | C3-D专项及真实AstrBot配替身；真实QQ/Provider另验收 |

## 3. 指标、门槛与报告

硬门槛：未授权内容/来源泄漏0；隐私删除及在途撤回黄金案例100%阻断；旧事件重复累计0；迁移丢失ID/状态0；未知时间伪填0；来源无因果证据却升级因果0。任何一项失败均不可交付，只测主表为空不算删除验收。

质量指标：当前/历史时间问答准确率、冲突分类精确率及弃权率、Recall@5/10、nDCG@10、来源/时间/否定保真、七类覆盖、压缩后相关性与Token占用。先以schema6建立可复现基线和人工黄金集；M3要求隐私不退化且相关性不低于基线，新增历史/关联样例有改进。可判定时间/冲突小集建议目标≥95%，含糊样例须正确保留不确定；具体阈值在M1冻结样例后确认，M0没有实测分数。

性能指标：同一硬件/冷暖缓存条件的p50/p95延迟、候选数、关联访问跳数、SQL扫描/查询计划、写锁时长、峰值内存、数据库/FTS体积、摘要Token和模型尝试数。10万规模不得出现无界遍历或无权限全表装载；绝对毫秒与内存上限待硬件基线后设置，不编造SSD性能承诺。任何重排优化都不能以先泄漏再过滤换取速度。

阶段报告必须分别列原测试、本阶段新增基准、真实框架、替身/真实Provider及QQ；给通过/失败/跳过/未运行、规模/版本/耗时、未决风险及提交号。M0只完成计划；M1—M4各自独立实现验收，不用历史913项替代新功能证据。

## 4. C3基础至M3的准入判断

C3-D完整回归与合成隐私场景已通过，C3基础达到进入M3只读多维候选、权限过滤与词法基准的最低条件。准入只说明可以开始独立检索验收：尚未测得M3 Recall/nDCG、规模p50/p95、跨场景效果，不把有限正确性测试标成这些指标已过。

M3黄金集需消费确切source revision及进展role/eligible/supports_current，保留conflict/pending/gap、未知时间和coverage/truncated/read_only；不能只用legacy current_state或association confirmed当真。正常长期记忆仍按各自权限与来源契约召回，background可作授权背景候选；进展资格不应被误作所有记忆的统一检索门槛。source_event_count不是独立来源质量或真实性分数。

先冻结可复现词法基线与权限过滤断言，再比较只读多维候选；高级开放语义、多事件因果、复杂区间及全部writer重算留后续优化，不作为基础M3前无限追加C3的门槛。本轮不自动开发M3/巩固/遗忘，正式恢复及跨设备/Windows/SSD安全验收继续独立保留。

## 5. M3-A1本地候选基准

本节保留M3-A1交付时的实现与失败记录，尤其旧prepare反例及当时下一阶段建议；当前修补见第6节，不倒改[冻结报告](baselines/M3-A1-baseline.json)。

本轮的[`scripts/benchmark_memory_candidates.py`](../../scripts/benchmark_memory_candidates.py)读取人工预标注的[`tests/fixtures/memory_candidates_gold.json`](../../tests/fixtures/memory_candidates_gold.json)，默认1,000条合成噪声、22条黄金查询、5次计分重复。数据与期望在查询前确定，不由候选输出反推答案；固定seed，记录黄金JSON、实际源码、Python/SQLite/jieba及机器信息。只在临时合成SQLite库中构建语料，不使用真实私人聊天或真实QQ/Provider。

仓库根目录复现入口：

```bash
uv run python scripts/benchmark_memory_candidates.py
```

`--noise 10000`等更大本地实验可单独运行并报告，不能将默认1k结果说成万/十万或SSD性能。默认原始输出为`/tmp/nianqing-m3a1-benchmark.json`，交付时精简保存的[正式报告](baselines/M3-A1-baseline.json)与进度记录真实数字；首轮smoke暴露结构化路线预算耗尽后，采用廉价维度MATERIALIZED选ID、最终权限先于LIMIT的修复，失败smoke及修复前中间结果不充当最终交付数字。

| 指标 | 冻结口径 |
| --- | --- |
| Recall@5 | 前5条中唯一确切`(memory_id,revision_id)`黄金命中数 / 人工标注相关版本数；空黄金不混入正例均值 |
| Precision@5 | 前5条唯一命中数 / 实际返回条数（最多5）；不是固定除以5，空返回不填虚构精度 |
| 负例 | 空黄金独立检查expected-empty；权限/删除/撤销负例不靠提高正例均值抵消 |
| 延迟 | 同一观察方式、预热后5次计分，记录p50/p95；含线程调度、SQLite、ACL、C3及观察开销，claim/finish和评分排除；jieba冷启动另记 |
| SQL与资源 | 路线/池候选、唯一版本ACL、实现SQL执行耗时、外部SQLite VM进度采样；采样值不是精确总指令数 |
| 权限 | 响应含event progress在内检查无权记忆/版本ID及唯一secret marker；记录实际发现数，验收要求新增泄露为0 |
| 无写 | 检索前后逻辑表内容/状态摘要核对，不只检查主表行数；合法请求claim/finish与fixture构建另计，不归因于候选查询 |

数据包含关键词、显式旧版元数据、实际本人、两场同名但不同ID的事件、day/instant闭区间、pending/conflict标签、跨人物/私群、删除和来源撤销。附加压力检查覆盖宽关键词、人物/事件/时间路线、过大输出请求、预算与依赖扇出；512 ACL版本预算和既有128依赖闭包栅栏各有作用，不能把先由旧栅栏拒绝的案例误报成精确触发512次ACL限额。

基准保留旧`prepare(limit=5, turns=0)`在同语料、同查询、同黄金的keyword子集参考，其原有FTS无命中后recent fallback差异须明示；历史/人物/事件/时间专有查询和新增C3字段不强加给旧prepare。该比较只说明该合成工作负载的词法结果，不证明语义超越、生产总体质量改善或跨场景效果。低分照实保留，不删除难例或改黄金迁就实现。

正式运行保留一个旧prepare反例：直接把source事件设为`model_failed`但保留memory行，旧入口5次重复仍返回该记录。正常delete/revoke_source API仍执行原物理删除闭环，不能把此合成状态等同于正常撤销路径；新candidates通过前置来源过滤也不能说明旧自动聊天已有同等保护。M3-A2消费接线前须解决旧prepare来源过滤及近期fallback质量缺口，本轮只记录并冻结边界，不替换聊天召回。

候选每路32、总池96、输出1—20、512唯一候选/版本ACL、约2M步SQLite进度采样、750ms执行预算与实际观测分别列出；750ms不含jieba冷启动、线程调度或原Storage._connect最长10秒锁等待，二次核验连接等待也不在其中，不能把p95或预算当端到端硬SLA。query_only+BEGIN读快照，预算耗尽或epoch/settings陈旧时items/events清空；最终零泄露与无写结论只覆盖实际测试，不宣称所有未来并发或外部调用已验证。

该小集冻结M3-A1基础，不验收开放语义、全量事件推理、万/十万规模、压缩、巩固或自然遗忘。下一仅建议M3-A2候选质量、基线、受控融合及消费边界，须新指令；正式恢复关闭、T1-C/D/E暂停、D1—D5及P6—P8/Windows/SSD安全工作继续保留。

## 6. M3-A2-A修补后独立重跑

本节为A2-A当轮历史结果及后续建议；当前受控融合与门槛见第7节。

沿用同一脚本、人工黄金集、seed6790840、1000noise、22查询和5重复，在新的临时合成SQLite中独立运行，不修改黄金或M3-A1-baseline.json。实际结果：**旧prepare同keyword子集R@5=35/45=77.78%（保持），实际返回分母P@5从35/175=20%升至35/75=46.67%；预期空集由0/30变为30/30，来源停用负例5次均不再泄露。修补后旧入口wall p50/p95=2.285/28.402ms（原1.963/4.894ms，新增安全核验有开销）。独立candidates保持R/P@5=105/105=100%、35/35空集、零泄露和零SQL写，wall p50/p95=4.589/14.730ms，SQL p50/p95=3.355/13.480ms；状态digest与源码hash稳定。聚合报告见[M3-A2-A-baseline.json](baselines/M3-A2-A-baseline.json)**。完整回归及消费竞态专项另见进度，基准请求不累计为pytest测试。

新报告的`keyword_fair_comparison.prepare_baseline`调用本轮修补后的prepare；与冻结旧报告比较时，只用相同keyword子集及原P@5实际返回分母、空集和停用来源断言，不拿结构化候选专有样例宣称公平语义超越。无匹配事实为空，不代表正常有限历史也必须为空；基准仍用turns=0隔离事实召回。旧来源失败残留反例保留历史结论，新运行单独判断是否阻断，不能覆盖旧数据。

本轮基准不能证明完整历史引用依赖保护、任意异步竞争或真实外部目的地均已验收。下一M3-A2-B质量与受控融合另行确定门槛，仍须权限、确切版本/硬依赖、C3状态和媒体具体目的地guard；语义重排/压缩、M4及其他安全恢复工作保留。

## 7. M3-A2-B受控融合质量与启用门槛

[`benchmark_memory_fusion.py`](../../scripts/benchmark_memory_fusion.py)复用原合成语料与冻结gold22，新增独立预标注[gold20自然问题](../../tests/fixtures/memory_fusion_gold.json)及颜色槽位，seed6790840、默认1000noise/3重复、完整预热一次。相同检出、语料、问题、limit6/turns0下显式fuse=False/True比较R@6、P@6实际返回分母、误召回、预期空集、家族分项、p50/p95、字符量、权限与无写；旧入口是当前兼容路线，不冒充未修补旧版本。原22维持原结构化candidates R/P@5，全部22另做不计质量分的prepare风险探针，仅keyword子集公平比较旧/融合质量。元数据召回不等于事实正确；低分及误召回照实保留，不改黄金迁就输出。

复现：`uv run --frozen --extra integration python scripts/benchmark_memory_fusion.py`。实际结果：**千条合成噪声、自然gold20、3次重复：旧入口R@6=39/63=61.90%、P@6=39/102=38.24%、误召回63条，融合R@6=63/63=100%、P@6=63/63=100%、误召回0条；预期空集旧21/24、融合24/24，双方跨人物/私群泄露0。wall p50/p95旧4.794/37.657ms、融合17.413/78.797ms；提示字符p50/p95/max旧539/2765/2765、融合563/2335/3571（上限4000），平均旧808.20、融合875.15字符；字数/4估算平均202.05/218.79、最大691.25/892.75 Token，非实测Tokenizer。原gold22的candidates R/P@5=63/63=100%、21/21预期空集，全部66次prepare风险探针零违规；状态digest及源码hash稳定、Schema8保持。延迟含当前重核，未隔离同机完整回归负载，不是SLA；合成身份召回不等于真实聊天/事实准确率**；[本轮聚合报告](baselines/M3-A2-B-baseline.json)与旧报告分别保存。延迟计实际prepare及重核、不含claim/finish/评分，字数/4仅Token启发式估算，不是真实tokenizer或模型用量；无开放语义、生产质量、真实QQ/付费模型、规模或Windows/SSD结论。

启用前先保存质量报告、同口径质量不退化、完整回归及scope/media/privacy/确切版本/支持/事件竞争/资源检查均通过，再由人工配置小范围启用。默认memory_fusion_enabled=False、memory_fusion_max_chars=4000不因跑分改变；语义重排/压缩、M3-B/C、M4、完整历史读取依赖及安全恢复继续保留。

## 8. M3-A2-C多轮观察与回退

[`observe_memory_fusion.py`](../../scripts/observe_memory_fusion.py)读取独立预标注的[`memory_fusion_observation.json`](../../tests/fixtures/memory_fusion_observation.json)，固定seed6790840、默认100条噪声、8段有序合成对话/25计分查询，真实ChatService与固定本地Provider替身，关闭/开启各3重复。相同版本、相同输入及相同合成语料生成规则下，精确长期ID/版本计分，不能借history里答案文本算命中；旧版禁止项、冲突/pending、预期空集、误召回、权限风险与回退控制分开报告。True→False→True标为controlled_comparison=false，不计两条固定路线质量。脚本正常形成记忆/管理会写临时库，“只读”仅指候选检索，不能宣称整场观察无写。

复现：`uv run --frozen --extra integration python scripts/observe_memory_fusion.py`。多轮结果单独保存为[C报告](baselines/M3-A2-C-observation.json)，原gold20/gold22另以B脚本在当前版本按第7节重跑并另存[C static报告](baselines/M3-A2-C-static.json)，实际数字及静态/完整回归证据见[进度](../../PROGRESS.md)。旧报告和gold保持冻结。服务延迟包含claim/写入至commit/finish，额外只读prepare探针是提交后的新请求，claim/finish与全表快照另计，有SQL观察器开销且无预热剔除。history、memory_prompt及二者相加字符分列，相加/4仅估算，不是完整模型输入或实测Token。有限小集不证明开放语义、规模、真实QQ/付费模型或媒体目的地通过。候选await预算至多0.75秒，迟到search只读且不采用，assemble不放入取消窗口；SQL/线程/连接等待及装配重核不构成整条pipeline硬SLA。

正式多轮质量门槛未达：询问已失效旧茶记录的句子含通用词“记录”，两路每次重复均召回6条无关noise，预期空集失败；相关性召回改善不能抵消误召和低精度。保留该反例、原gold和全部失败结果，不通过改答案或stopwords强凑通过；自动测试、权限/来源/版本/只读和回退通过不能代替quality gate。当前未达到真实环境融合启用验收条件，暂不建议在真实QQ或模型上开，继续仅隔离本地观察、默认False。

独立history diagnostic故意绕过正常隐私API：A raw source无epoch失效，B旧reply引用A但无新memory时仍可能留在history，作为read-ledger风险复现，不计隐私通过；合法delete/revoke继续清owner history。下一M3-B前须解决通用词误召/无匹配空集，独立处理完整读取依赖风险并验收真实授权接口/具体目的地，具备本地fixtures/metrics、风险/回退及另行授权的受控真实非敏感观察记录，不无限扩C、不跳过真实观察、不提前开发后续阶段。

## 9. M3-A2-D1相关性准入独立重跑

本轮基线 `5bdca21`（v0.6.0a27 / Schema8，完整回归1659项通过），交付 v0.6.0a28 / Schema8。沿用第8节的固定seed6790840、100条noise、8序列/25计分查询、关闭/开启各3重复，以及第7节的原gold20/gold22、默认1000noise/3重复。C的黄金夹具、原答案、B/C及更早正式报告均冻结，不删除旧茶空集反例或将其改为相关。当前检出单独保存 `baselines/M3-A2-D1-observation.json` 与 `baselines/M3-A2-D1-static.json`，正式数字及完整回归/静态证据统一见[进度](../../PROGRESS.md)。

独立复现入口，输出先写临时路径，再按实际运行保存本轮报告：

```bash
uv run --frozen --extra integration python scripts/observe_memory_fusion.py --noise 100 --repeats 3 --output /tmp/nianqing-m3a2d1-observation.json
uv run --frozen --extra integration python scripts/benchmark_memory_fusion.py --noise 1000 --repeats 3 --output /tmp/nianqing-m3a2d1-static.json
```

修复只作用于开启融合时的查询及准入：`memory_relevance.analyse` 将弱包装词与相邻主题、字面名称、旧槽位/类别分开；主题内拆词是合取证据，多独立主题仍为并集，不能用全词AND要求合法新旧版本同时出现。`assess` 仅 `explicit` 准入，`weak` 与 `insufficient` 不注入。融合候选和legacy补集在LIMIT前使用主题词，避免noise靠“记录”等弱词占满候选；默认关闭或显式 `fuse=False` 继续旧路线，其既有误召、低分与空集失败必须保留为对照。

专项还须确认：真实行车记录仪、历史学习、病历/实验记录和 `《记录》` 等字面名称可检索；具体名称不因公共拆词后缀匹配而放行，任意free-form key或容器UUID不作正文依据；有额外主题的偏好/槽位不能绕过主题证据，纯颜色/饮品/居住地/喜好/近期经历仍兼容。公开 `retrieval.items.relevance_level/relevance_basis` 仅说明词法相关性，`retrieval.relevance` 汇总weak/insufficient拒绝数；不提升事实真值、来源可信度或 `confidence`，不在全局缓存保存私人query。

多轮继续按精确ID/版本计分，R/P使用原实际分母；误召、预期空集、家族分项、开关控制、重启、只读、字符与服务/prepare延迟分别报告。history文本不算长期记忆命中，True→False→True不混入固定质量对照，字数/4只是估算。原source/确切head/依赖、权限、epoch/settings、模型前后和commit核验、媒体/C3及当前与历史边界保持；不增加排序、语义推理、Schema或D2 ledger实现。

C的history read-ledger diagnostic仍单独报告：A raw source无epoch失效后，B旧reply引用A但未新建memory仍可能留在history，这是风险复现，不能计作隐私通过；合法delete/revoke继续清owner history。融合相关性改善不改变 `real_environment_ready=False`，继续默认关闭、仅隔离本地观察。下一优先D2独立安全任务，完整读取依赖、真实授权接口/目的地及另行授权的非敏感观察仍是后续条件；M3-B/C、M4、其他D/P/T与跨设备/Windows/SSD安全工作不因此算完成。

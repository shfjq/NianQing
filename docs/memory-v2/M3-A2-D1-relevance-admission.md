# Memory V2.1 · M3-A2-D1：通用词误召与相关性准入

2026-11-15（Asia/Shanghai），基线`5bdca21`（v0.6.0a27 / Schema 8，完整回归1659项通过），本轮交付v0.6.0a28 / Schema 8。本轮只修补默认关闭的融合路线中通用词误召，复用[M3-A2-B受控融合](M3-A2-B-controlled-fusion.md)与[M3-A2-C观察/回退](M3-A2-C-observation-rollback.md)的原接口、预算和安全检查；无新表、迁移、依赖、Provider、配置或事实库。`memory_fusion_enabled=False`、4000字符及独立历史预算保持。

相关性改善不能代替隐私与真实环境启用验收。C已知的完整history读取依赖账本缺口仍在，`real_environment_ready=False`；继续仅隔离合成库和本地替身观察，不在真实QQ、私人资料或付费模型上开启融合。下一优先为独立M3-A2-D2读取依赖安全任务，本轮未实现该账本。

## 1. 问题与修补范围

C冻结多轮夹具中，“以前那条我喜欢喝茶的记录还有效吗？”的相关长期资料应为空。原旧prepare与融合查询把分词作为宽OR，“记录”又出现在噪声的动词正文里，导致每次返回6条无关noise。这是无关当前资料误召，不能描述成已失效旧revision复活。C原失败报告、低精度数字、黄金答案和B报告保持冻结，当前运行另存新报告。

本轮新增纯词法模块[`memory_relevance.py`](../../nianqing/memory_relevance.py)，只负责查询分析与准入，不重排、扩展语义、推理事实或提高信任。普通融合候选和旧prepare补集使用同一请求的主题分析，保留原候选/输出上限及权限、字符预算；默认关闭及显式`fuse=False`仍走原prompt和原prepare，C旧入口的误召应继续照实报告。

## 2. 请求分析与三类准入

`analyse`逐请求区分包装弱词、具体主题、字面名称、旧槽位和类别；本模块不新增query持久化或全局缓存。通用词的弱化依其在查询中的作用，不是针对正文的全局子串黑名单。

| 输入角色 | 准入方式与边界 |
| --- | --- |
| 包装词，如记录、资料、信息、有效、失效 | 单独重合只算弱相关，不能授权注入无关正文 |
| 相邻具体主题，如英语考试、茉莉花茶 | 保留完整词组；同组拆词证据须合取，包括组内单字，避免“花茶”或“考试”后缀单独放行其他主题；不承诺任意单字独立查询 |
| 多个独立主题 | 主题之间OR，保留旧版/新版替代查询，不强制整个问题全词AND |
| 《记录》或引号中的名称 | 按字面名称保守匹配，优先于槽位/类别，因此《颜色》《饮品》不是偏好查询；周围一般文字不放宽名称证据，受限本人姓名陈述沿明确原句核验 |
| 纯颜色、饮品、居住地、喜好/偏好、近期经历短问 | 保留既有槽位或类别兼容，不要求补造主题 |
| 带额外主题的槽位或偏好查询 | 非字面名称查询的槽位/类别匹配后仍须额外主题证据，不能仅凭preference前缀放行其他偏好 |

`assess`只返回词法相关性：`explicit`表示有明确主题、字面名称或合法纯短槽位/类别依据；`weak`表示只有包装词重合或仅部分主题词证据；`insufficient`表示没有足够主题、槽位或类别依据。普通融合只准入`explicit`，其余保持空长期资料，不用近期事实、历史文本或模型猜测补齐。

正文取自普通内容；context/episode-step容器只读取既有`statement/claim/topic`语义字段。任意free-form key不是缺失主题的正文证据，容器UUID、回执字段及数字片段也不作相关性依据。`kind/key`仅承担既有受限槽位/类别语义，不因标签含查询词而放行。

“记录仪”“历史学习”“病历/实验记录”等具体主题和书名《记录》须保留。这些词不能被“记录”或“历史”的全局删除破坏；单独弱包装查询也不能因为正文恰有同字而召回全部噪声。该规则只覆盖有限词法证据，不保证任意改写或开放域实体识别。

## 3. 融合接线与公开元数据

仅融合启用时，`MemoryStore.prepare`用`analyse(prompt).search_terms`构造旧prepare补集查询；`memory_fusion.keywords`用相同主题词构造候选查询。弱包装词不先占SQL排序/LIMIT与有限候选池，避免最后虽拒绝噪声、真正主题却已被挤出。原独立candidates API、全局tokenize及旧关闭路线保持。

融合装配对普通候选和旧补集统一执行准入。准确事件、完整ISO时间与窄本人等既有结构化路由继续按其原合同，仍须权限、版本和C3检查；`relevance_basis=structured`只表示该路由提供相关性依据，不表示内容真实。冲突、pending、invalid和gap等仍沿原无正文/非事实资格展示。

公开`context.retrieval.items`增加`relevance_level`与`relevance_basis`；已准入项为`explicit`，basis区分topic、literal_name、short_slot_or_category或structured。`retrieval.relevance`汇总本请求已评估资料的`weak_rejected/insufficient_rejected`数量，不回显被拒绝正文、查询或私人词，也不是全库未检出数量或事实confidence。候选路线原有`relevance_sources`与事实认识状态分别保留。

## 4. 安全与回退边界

相关性准入在既有权限与来源检查之上运行，不增加读取权。actor/scope、当前与冻结ACL、原source状态、确切head/硬依赖、支持端点和关联、事件投影签名、epoch/settings以及模型前后/Provider await后/commit事务内重核继续保留。当前共享不授历史权限，媒体及其后代仍无通用上传许可，原具体目的地与语音历史guard不变。

技术失败继续清空长期资料并保留有效有限历史，权限/版本竞争继续中断，外层取消传播。C候选search await仍限`min(memory_candidates.MAX_SECONDS, model_timeout_seconds)`，当前最多0.75秒；迟到只读search结果不采用，assemble保持在取消窗口外。线程、SQL、连接锁等待、装配和重核不因此成为整条pipeline硬SLA。

回退只在AstrBot原配置将`memory_fusion_enabled`设回`false`并应用，核验下一轮原prepare及有效事实、版本、FTS和删除登记仍在。True→False→True不抹库、不降Schema、不恢复备份或重放人格/社会/目标与QQ行为；也不能撤回已开始的外部调用。

## 5. 冻结重跑与实际证据

复用C原8段有序对话/25计分查询、固定seed6790840、100noise、关闭/开启各3重复及独立history diagnostic；不删除难例或修改期望。长期资料以确切ID/revision计分，history中答案文本不算命中；True→False→True控制序列继续排除于两条固定路线质量对照。旧入口数字、融合误召、预期空集、延迟、字符、权限、只读和重启分别报告。

```bash
uv run --frozen --extra integration python scripts/observe_memory_fusion.py --noise 100 --repeats 3 --output /tmp/nianqing-m3a2d1-observation.json
uv run --frozen --extra integration python scripts/benchmark_memory_fusion.py --noise 1000 --repeats 3 --output /tmp/nianqing-m3a2d1-static.json
uv run --frozen --extra integration pytest -q --tb=short --junitxml=/tmp/nianqing-m3a2d1-full.xml
```

本轮新报告保存为[M3-A2-D1-observation.json](baselines/M3-A2-D1-observation.json)与[M3-A2-D1-static.json](baselines/M3-A2-D1-static.json)，原B/C及更早报告不覆盖。gold20/gold22使用原答案和原口径：自然问题R/P@6与原22的candidates R/P@5、prepare风险探针和keyword公平子集分别报告。报告源码manifest新增纯相关性模块并核对运行前后源码稳定；不把排错或中间跑数写成正式结果。

冻结C多轮主对照每条路线66个计分turn（22问题×3）；18个开关控制turn另计，长期资料以ID/revision计分：

| 指标 | C修前融合 | D1融合 | D1关闭路线 |
| --- | --- | --- | --- |
| R@6 | 60/60，100% | 60/60，100% | 33/60，55% |
| P@6（实际返回分母） | 60/78，76.92% | 60/60，100% | 33/57，57.89% |
| 误召回 | 18 | 0 | 24 |
| 预期空集通过 | 24/27 | 27/27 | 24/27 |
| prepare p95 | 17.969ms | 17.978ms | 9.899ms |
| service.respond p95（含本地Provider/claim写） | 35.572ms | 38.696ms | 25.966ms |
| memory+history平均/p95字符 | 802.00/2704 | 687.05/2361 | 388.77/1616 |

同机同时运行完整回归和两份基准，计时包含线程、SQLite、权限及重核成本，非隔离性能改进或SLA。融合上下文最大3631字符不变。额外150次只读probe零SQL写/全状态不变，6次重启保留ID/版本/依赖，18个开关turn保持回退；已知D2 diagnostic仍6/6复现，因此本地`quality_gate=True`不等于真实环境验收。

静态gold20/1000noise/3重复的融合R/P@6=63/63=100%、误召0、空集24/24；旧入口R=61.90%、P=38.24%、误召63、空集21/24，质量与C静态基线一致。当前prepare p95旧47.583/融合89.637ms；提示平均808.20/875.15字符，融合p95=2335、max=3571≤4000。原gold22 candidates R/P@5=100%、空集21/21、66次prepare风险探针零违规；但其keyword公平子集融合仍有15条误召（R=27/27=100%、P=27/42=64.29%、空集18/18），与C相同，不能据主对照宣称全场景零误召或开放语义已解决。

专项覆盖通用词空集、具体主题与合法复合词/名称、后缀误召、多个独立主题、旧短槽位与附加主题、UUID/任意key、pending/conflict、来源/确切版本/撤权、人物/私群隔离、只读与回退；框架使用真实AstrBot4.29.4配Provider/QQ替身。原1659项完整回归保留，重复专项与基准请求不累计。完整通过/失败/跳过、框架/其余本地数量、耗时及正式指标统一记录在[进度](../../PROGRESS.md)，静态与文档检查亦以实际执行为准。

最终全套1707通过、0失败、0跳过，191.29秒；241项真实框架集成、1466项其余本地自动化。新增42项相关性单元与6项框架，最终专项105项另过；仅1条既有audioop弃用警告。全仓Ruff/127份Python格式、离线锁文件、版本及文档核验通过，三份gold与历史基线不变。

字数/4仍只作Token启发式估算，不是真实Tokenizer或完整模型输入。有限合成小集不证明开放语义、模型答复准确率、生产规模、真实QQ/付费API、Windows/SSD或多媒体目的地通过。

## 6. 未决风险与下一优先

C独立diagnostic刻意绕过正常隐私API：A raw source直接失效且不推进epoch，B旧reply曾引用A但B未形成新memory，其引用仍可能留在history。正常delete/revoke继续沿owner history清理；该风险复现不能算隐私通过。D1只判断本轮候选相关性，不补齐旧对话实际读取的全部依赖，也不能追回已上传给Provider的资料。

下一优先M3-A2-D2应作为独立安全任务设计并验收完整读取依赖账本、确切读取版本及失效传播，明确旧数据、并发窗口和无新增memory的引用回复。D1相关性结果无论多好，`real_environment_ready=False`仍保留，融合默认关闭；真实授权接口、具体目的地与另行授权的受控非敏感观察须独立通过。

本轮未实现新排序、开放语义推理、语义压缩、D2账本或Schema改动。M3-B/C、M4、全writer重算、正式恢复激活、原独立D1—D5、P6—P8、T1-C/D/E及跨设备/Windows/SSD安全待办继续保留；Memory小阶段M3-A2-D1不替代或重编号原D1—D5。

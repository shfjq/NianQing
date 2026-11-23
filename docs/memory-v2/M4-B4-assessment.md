# M4-B4：生产环境资格与长期运行综合评估

2026-11-23。基线`beb0f61bfa0255d69e31f9e9d9d2f59e5a352f8e`，业务继续 **v0.6.0a37 / Schema9**。本轮只修改隔离实验、合成生成器、评估/测试工具、文档及独立手动Windows CI；生产代码/配置/既有迁移和冻结Trusted Checkpoint协议不改，fusion/rank/compact/正式恢复保持关闭。

**当前结论：M4-C仍NOT_QUALIFIED。** 评估体系、隔离实验、生产实现、数据库迁移、功能启用是五个不同层次。某一层通过不授予后一层权限。本报告不把Agent合成标签、程序可解码、Linux文件测试或Windows runner当作独立人工、真实模型、真实SSD或真实多年运行。

五尺度正式性能采样已结束，完整回归和Git/CI核验分别记录。分组报告中的“未提交/未全仓回归”描述各工作组交付时点，最终整体状态以本报告和PROGRESS为准。

## 已核实基线与证据规则

- 起始本地分支`work`的HEAD与远端main均核对为beb0f61，开始时工作区干净。原本地2345通过属于M4-B3历史结果，不能当作M4-B4重跑；最终远端同步另按交付提交核验。
- 用户报告原GitHub Actions Run #52为2344通过、0失败、1跳过；本轮GitHub API请求被环境策略拒绝，**该外部结果目前仅标USER_REPORTED，未独立核验**。不以此推断新Linux/Windows CI已运行或通过。
- [源冻结记录](../../experiments/memory_m4b4/baselines/source-baseline.json)逐一比较不可变Git对象与当前313份受保护原代码、配置、测试/黄金、实验/报告和检查点文件；不是仅凭Schema号证明兼容。
- 原gold20/gold22、M3/M4-B2/B3答案与报告均保留。新材料明确是合成数据；未经外部核验的声明不能被软件变成真人/设备证明。
- `qualification.py`只验证声明结构与证据文件hash，明确不鉴定真实世界事实。即使所有声明都称通过，也只返回REVIEW_REQUIRED，不授权生产启用或迁移。hash不是跨回滚域新鲜度或物理删除证明。

## 五组交付与实际范围

| 工作组 | 新交付 | 已有结果/边界 |
| --- | --- | --- |
| A 混合业务结构/容量 | [性能报告](M4-B4-performance.md)、[生成器/原始结果](../../experiments/memory_m4b4/performance/README.md) | 原MemoryStore API生成模板并显式fixture图扩展；固定人物/场景、准确版本与关联，不是百万次真人互动或完整QQ/模型消息栈 |
| B 独立质量 | [规范与质量报告](M4-B4-quality.md)、[人工入口](../../experiments/memory_m4b4/quality/README.md) | 36题/12领域、75条原始证据、72匿名候选，开发/验证/保留分组；真实评审0，正式指标N/A |
| C 模型理解 | [三臂报告](M4-B4-model-understanding.md)、[接口与原始离线结果](../../experiments/memory_m4b4/model_eval/README.md) | 同文档A/B/C，5例packed、7例真实回退raw；45专项通过，真实模型NOT_RUN、Token和费用null |
| D 来源/删除 | [审计](M4-B4-provenance-audit.md)、[404行清单](M4-B4-writer-matrix.csv) | 64源码文件/707SQL位置；6安全专项、3独立限制复现，不将静态枚举或风险仍存在当安全通过 |
| E Windows/Portable/接入 | [Windows与SSD](M4-B4-windows-portable.md)、[QQ边界](M4-B4-transport-review.md)、[Linux实验](../../experiments/memory_m4b4/portable/README.md) | Linux14案例/16专项；Windows runner未运行，真实Windows/SSD未验；原QQ代码不改 |

A的原生模板提供真实版本/摘要/事件/权限图，但七类记忆没有全部覆盖；百万级语义模板重复率99.9%，属于固定owner增长的明确压力分布，不是自然业务分布、百万份独立现实证据或百万次业务writer提交。M4-C还需更有代表性的类别/事件分布和长期消息trace，不能以本轮结构压力数据替代。

## 准入矩阵

| 领域 | 当前状态 | 通过条件 | 剩余问题 |
| --- | --- | --- | --- |
| 性能 | NOT_QUALIFIED | 固定必要结果/权限完整，全部必需case稳定满足750ms；失败/删失/未执行计数守恒，资源与分布明确 | 混合10k宽问p95约15.5秒；100k+宽问及并发触及截止；大库D2拒绝原因未全验证，不用leaf基准替代 |
| 记忆质量 | PENDING_HUMAN | 独立真实双评、保留集、证据追溯、分歧裁决及可复查指标 | 真人0；旧浅层36题观察有3个人物subject误召，R10高不代表质量合格 |
| 模型理解 | NOT_RUN | 用户明确授权模型/目的地/预算，真实usage/tokenizer，原生输出与人工复核 | codec还原不证明理解，7题A/B相同不是压缩有效对照；真实Token/费用未知 |
| 隐私安全 | PARTIAL | 所有受控入口有真实来源/精确版本/目的地/删除和失败恢复合同；未知入口拒绝使用 | Goal直写、旧summary门、社会mutable贡献、第三方/媒体/离线副本等未全覆盖 |
| 数据恢复 | PARTIAL / 不具备生产恢复资格 | 可验证的独立最新删除状态、完整writer对账及真实故障验证 | 本地journal与数据库可共同回滚；隔离重放不等于正式激活，真实断电未验 |
| Windows | NOT_RUN / 实机NOT_VERIFIED | 实际runner证据后，再在目标Windows10/11电脑核验锁/目录持久化/权限/路径/恢复 | 手动CI只是准备；目录fsync/link兼容风险是源码发现，不能假称已实机复现 |
| Portable | NOT_VERIFIED | 无私人数据的授权测试盘、主机/接口/文件系统、安全移除后断开与真实故障/迁移证据 | Linux kill、页限额、只读URI不等于拔盘/空间耗尽；整盘旧镜像/外部留存不能本地自动清除 |
| 架构兼容 | 既有边界保留 / PARTIAL | 稳定Port/桥接/能力与结果合同，替换时独立核验身份、路由、许可与真实驱动 | T1-C/D/E仍待独立实施；本轮不把openid当UIN、不迁移身份、不开发第二QQ协议客户端 |

架构基础可复用不要求本轮擅自实现另一个真实QQ驱动。接入端不支持时必须明确降级/拒绝，unknown不能换通道重发；未来driver替换不能绕过同一记忆、权限和操作账本。

[八领域机器声明](../../experiments/memory_m4b4/qualification-input.json)与[实际核验结果](../../experiments/memory_m4b4/qualification-result.json)已执行证据文件完整性检查，返回NOT_QUALIFIED、`production_enable_authorized=false`。该工具不认证真人/硬件/真实模型或外部新鲜度；字段声明不能代替独立证据，也不会自动授予生产资格。

## 五尺度性能结论

正式运行只用原生产SQL，4核配额/32GiB的Linux隔离环境，Python3.12.16 / SQLite3.46.1。全部尺度实际完成建库与完整性/指纹验证；百万条全build1118.57秒，低于原1200秒建库截止。750ms查询观察预算不变。

| 原始记忆 | 实测DB bytes | 宽问p95 ms | 串行完成响应/计划 | 删失/未运行 |
| --- | --- | --- | --- | --- |
| 1,000 | 3,538,944 | 271.91 | 33/33 | 0/0 |
| 10,000 | 32,153,600 | 15,504.18 | 33/33 | 0/0 |
| 100,000 | 320,122,880 | N/A，首操作触及30s截止 | 27/33 | 2/4 |
| 500,000 | 1,605,877,760 | N/A，首操作触及30s截止 | 15/33 | 6/12 |
| 1,000,000 | 3,207,561,216 | N/A，首操作触及30s截止 | 15/33 | 6/12 |

165次计划=123次完成响应+14次删失+28次未运行；完成响应包含真实预算拒绝，不能全算业务可用。100k起两组四并发均未完成；500k和1M六类正向读取均触及首操作截止。整操作截止包含附加最终验证，不等于已测得prepare本身≥30秒；不能以30秒替代p95。三次完整样本的nearest-rank p95/p99等于样本最大值，不代表已准确估计生产长尾。

1M的FTS UPDATE回滚试验p95=288.71ms；独立SQLite backup上的实际新增业务commit p95=514.69ms，复制约5492ms另列。两者不是纠错/删除全业务吞吐或完整QQ消息trace。D2单条历史在100k/500k/1M各四节点均被原门拒绝，仍NOT_VERIFIED，不猜测全部拒绝原因。

逐case p50/p95/p99、CPU/RSS、冷热建议、锁、索引和全部失败保留见[性能报告](M4-B4-performance.md)及[正式raw](../../experiments/memory_m4b4/performance/results/formal-20261123-v2/results.json)。170个原始合成日志也保存，包括先前夹具/监督器错误；未覆盖较慢或未完成结果。没有部署旧优化、cache/mmap、新索引或迁移，也不以采购替代性能修复。

## 重要真实缺口与修复顺序建议

1. **先封住已证来源入口**：Goal直接writer缺准确版本门；旧summary接受不完整provenance但读端再过滤；Social贡献依赖mutable ID。限制复现的前提、实际DB内容和下游保护均在D报告，不能描述成默认QQ可被远程利用；本轮未改生产。
2. **再评审性能与持久契约**：大规模混合图和普通leaf不是同一负载。生产索引/批量核验、FTS稳定docid、M4 ops+inputs/目标CAS/删除屏障仍需独立最小迁移及隐私/journal/恢复评审；Schema10未获执行授权。
3. **并行真实外部证据**：先开发包人工试标，再按冻结流程做验证与保留组；模型先明确本地或云端Provider与预算；Windows手动run需现有仓库权限/网络和账户额度确认。
4. **最后真实长期与设备资格**：依[长期协议](M4-B4-long-run-protocol.md)安排24/72小时、Windows10/11及无私人数据SSD测试。静态百万级或模拟十年都不能替代真实持续运行。

后续建议仍以独立任务分工：A负责性能回归/迁移实验，B协调真人盲评，C执行明确授权后的真实三臂对照，D审查writer补强与删除闭包，E负责实际Windows/SSD证据。生产修复需用户独立授权，不因本报告自动开始。

## 用户参与与采购

先提供[开发组评审ZIP](../../experiments/memory_m4b4/quality/release/reviewer-development.zip)给两位互不交换标签的真实评审，离线查看`index.html`，在包外填写`annotations.csv`和`query_reviews.csv`。完整三组预计每人2–3小时只是未计时估计；真实身份、受控提交和分歧裁决须按包内规范由维护者核验，不能用Agent代填。

真实模型需要用户指定Provider/确切模型/目的地、合成语料指纹和调用/输出预算；密钥留在授权配置环境，不交到聊天。Windows workflow只允许手动选择一个runner、15分钟超时；未确认仓库免费额度或费用前不自动批量派发，不虚构美元报价。

**本轮无需购买硬件或开通云服务。** 物理资格需要用户已有或另行批准的专用无私人数据测试盘及Windows电脑；确需采购时再说明用途、替代方案和可核实预算。Trusted Checkpoint Phase2-B未授权，D方案和冻结协议保持，移动SSD母版/安全凭据/P7/P8目标完整保留。

## 十九项交付索引

| 用户要求 | 可复查交付与边界 |
| --- | --- |
| 1 总体评估 | 本报告、八领域准入矩阵及机器证据完整性工具；结论NOT_QUALIFIED |
| 2 业务负载模型 | A生成器、原生API模板、明确标为fixture的图扩展、固定人物/场景和实际表计数；不是实际用户负载 |
| 3 多规模性能 | A原始逐请求记录、超时/未执行、资源/索引/锁/冷缓存说明；750ms不变 |
| 4 人工标注规范 | B独立双评、第三人裁决、八类标签、正确性/权限/时间分轴；真人尚未参与 |
| 5 盲测数据包 | B三组独立ZIP、离线HTML/CSV、原始证据和外部受控评审登记；不把封存的Agent标签当真人黄金 |
| 6 质量报告 | B旧接口观察与错误示例；正式人工指标仍N/A |
| 7 真实模型框架 | C Provider/Tokenizer协议、精确语料/目的地/预算授权检查；没有外部模型客户端调用 |
| 8 理解评估方案 | C同文档A/B/C、否定/冲突/时间/身份/来源对照；真实模型NOT_RUN |
| 9 writer清单 | D的404行CSV、64文件哈希和707个SQL位置交叉枚举；静态清单不是开放世界认证 |
| 10 来源与删除审计 | D安全测试、三项明确限制复现和覆盖边界；不擅修生产 |
| 11 Windows报告 | E源码/官方资料分析、待手动运行的独立CI；真实Windows未验证 |
| 12 SSD风险 | E WAL/锁/断电/空间/旧镜像分析与Linux合成检查；物理盘NOT_VERIFIED |
| 13 QQ替换建议 | E稳定契约/受信宿主桥/驱动边界审查；没有修改接入代码、身份或路由 |
| 14 M4-C矩阵 | 本报告八领域门；评估、生产实现、迁移与启用分别授权 |
| 15 后续优先级与分工 | 本报告四步顺序；A性能、B人工、C模型、D来源、E设备 |
| 16 进度与路线 | PROGRESS、README、roadmap、architecture、M4-C准入页保留历史并新增当前评估 |
| 17 自动化验证 | 新专项与完整业务回归分别记录，测试替身/限制演示与真实验收分开 |
| 18 Git保存 | 本轮可恢复检查点22a82cf及最终提交；最终SHA由Git核验，不把本地提交当推送 |
| 19 远端与CI | 提交一致、工作区及实际网络核验另列；API被拒绝时保留阻断，不宣称CI已绿 |

## 长期运行证据边界

[24/72小时协议](M4-B4-long-run-protocol.md)已给出固定负载、检查点、取消/重启、删除和资源增长的记录规范。本轮百万级静态数据实验不是24/72小时真实持续运行；该项仍为**NOT_RUN**，不得将模拟时钟推进当真实活动。任何后续长时任务都应显式启动、记录真实起止并结束，不在本轮交付后留后台进程。

## 最终自动化与交付核验

- 新增专项 **110 passed，0 failed、0 skipped**，9.63秒（JUnit9.635秒）：A7/B20/C45/D6/E16/总门16。见[专项JUnit](../../experiments/memory_m4b4/validation/specialized.xml)。D的3项限制演示另列，不加进安全成功数。
- 普通完整回归 **2455 passed，0 failed、0 skipped**，490.02秒（JUnit489.962秒），包含原2345项和新增110项，不重复累加。其中真实AstrBot4.29.4框架配替身299项、其余本地2156项；不是实QQ、真实模型或Windows验收。见[完整JUnit](../../experiments/memory_m4b4/validation/full.xml)、[原始stdout](../../experiments/memory_m4b4/validation/full.stdout.txt)及[机器记录](../../experiments/memory_m4b4/validation/verification.json)。仅原有audioop弃用警告；没有删除用例、修改原答案、放宽安全门或新增测试宿主豁免。
- Ruff检查通过，225份Python格式通过。313份受保护原代码/配置/测试/黄金/历史实验与检查点文件、19份新增实验源码/手动CI在回归前后哈希一致；见[原源前](../../experiments/memory_m4b4/validation/source-before-full.json)/[后](../../experiments/memory_m4b4/validation/source-after-full.json)和[新源后](../../experiments/memory_m4b4/validation/experiment-source-after-full.json)。旧业务代码、Schema9、依赖和四项关闭边界不改。
- 仅本地评估工具/数据/测试、文档和手动Windows CI变更。原170个合成日志按明确文件范围纳入Git，没有更改全局ignore或发布真实数据库。checkpoint `22a82cf`、`40f6fc1`保留，最终提交/推送和远端一致性以交付后的实际Git核验为准。
- [外部状态记录](../../experiments/memory_m4b4/validation/external-status.json)及[GitHub API诊断](../../experiments/memory_m4b4/validation/github-api.stderr.txt)保留Forbidden；未认证Actions网页返回404，不能据此认定工作流或run不存在。**外部CI未独立核验**，不把用户报告Run #52或本地通过冒充新CI通过。新增Windows workflow未由本任务派发，不产生其运行费用。

生产准入仍NOT_QUALIFIED。无新增依赖、模型下载、真实用户/备份操作、QQ出站、付费Provider、云服务或采购。所有性能worker已退出，其余分组Agent已完成；本轮交付后停止，不启动24/72小时后台任务或M4-C。

## 停止边界

本轮交付后停止所有Agent，不进入M4-C，不迁移、不改生产、不启用新开关，也不在后台继续长时任务。M3后续、M4、统一决策中枢、人格成长、关系网络、D1—D5、P6—P8、T1-C/D/E、Trusted Checkpoint和SSD Portable规划全部保留。

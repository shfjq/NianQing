# M4-B4：生产环境资格与长期运行综合评估

2026-11-23。基线`beb0f61bfa0255d69e31f9e9d9d2f59e5a352f8e`，业务继续 **v0.6.0a37 / Schema9**。本轮只修改隔离实验、合成生成器、评估/测试工具、文档及独立手动Windows CI；生产代码/配置/既有迁移和冻结Trusted Checkpoint协议不改，fusion/rank/compact/正式恢复保持关闭。

**当前结论：M4-C仍NOT_QUALIFIED。** 评估体系、隔离实验、生产实现、数据库迁移、功能启用是五个不同层次。某一层通过不授予后一层权限。本报告不把Agent合成标签、程序可解码、Linux文件测试或Windows runner当作独立人工、真实模型、真实SSD或真实多年运行。

本报告编写时大规模正式采样仍在进行；最终性能数字、完整回归、Git及CI核验另行追加。分组报告中的“未提交/未全仓回归”描述各工作组交付时点，最终整体状态以本报告和PROGRESS为准。

## 已核实基线与证据规则

- 当前本地和远端main均核对为beb0f61，开始时工作区干净。原本地2345通过属于M4-B3历史结果，不能当作M4-B4重跑。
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

## 准入矩阵

| 领域 | 当前状态 | 通过条件 | 剩余问题 |
| --- | --- | --- | --- |
| 性能 | NOT_QUALIFIED，正式大规模结果另列 | 固定必要结果/权限完整，全部必需case稳定满足750ms；失败/删失/未执行计数守恒，资源与分布明确 | 混合10k宽问已实测约15秒，不能用leaf基准替代；更大规模、冷/并发与长尾待完整报告 |
| 记忆质量 | PENDING_HUMAN | 独立真实双评、保留集、证据追溯、分歧裁决及可复查指标 | 真人0；旧浅层36题观察有3个人物subject误召，R10高不代表质量合格 |
| 模型理解 | NOT_RUN | 用户明确授权模型/目的地/预算，真实usage/tokenizer，原生输出与人工复核 | codec还原不证明理解，7题A/B相同不是压缩有效对照；真实Token/费用未知 |
| 隐私安全 | PARTIAL | 所有受控入口有真实来源/精确版本/目的地/删除和失败恢复合同；未知入口拒绝使用 | Goal直写、旧summary门、社会mutable贡献、第三方/媒体/离线副本等未全覆盖 |
| 数据恢复 | PARTIAL / 不具备生产恢复资格 | 可验证的独立最新删除状态、完整writer对账及真实故障验证 | 本地journal与数据库可共同回滚；隔离重放不等于正式激活，真实断电未验 |
| Windows | NOT_RUN / 实机NOT_VERIFIED | 实际runner证据后，再在目标Windows10/11电脑核验锁/目录持久化/权限/路径/恢复 | 手动CI只是准备；目录fsync/link兼容风险是源码发现，不能假称已实机复现 |
| Portable | NOT_VERIFIED | 无私人数据的授权测试盘、主机/接口/文件系统、正常拔出与真实故障/迁移证据 | Linux kill、页限额、只读URI不等于拔盘/空间耗尽；整盘旧镜像/外部留存不能本地自动清除 |
| 架构兼容 | 既有边界保留 / PARTIAL | 稳定Port/桥接/能力与结果合同，替换时独立核验身份、路由、许可与真实驱动 | T1-C/D/E仍待独立实施；本轮不把openid当UIN、不迁移身份、不开发第二QQ协议客户端 |

架构基础可复用不要求本轮擅自实现另一个真实QQ驱动。接入端不支持时必须明确降级/拒绝，unknown不能换通道重发；未来driver替换不能绕过同一记忆、权限和操作账本。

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

## 停止边界

本轮交付后停止所有Agent，不进入M4-C，不迁移、不改生产、不启用新开关，也不在后台继续长时任务。M3后续、M4、统一决策中枢、人格成长、关系网络、D1—D5、P6—P8、T1-C/D/E、Trusted Checkpoint和SSD Portable规划全部保留。

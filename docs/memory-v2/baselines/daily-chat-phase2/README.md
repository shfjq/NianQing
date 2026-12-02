# 默认聊天历史与冲突资料：验证证据

全部资料来自合成 SQLite、正式 AstrBot 框架和本地 Provider/QQ 替身。作者原答卷、评审身份、私人聊天、封存答案及真实 QQ 结果未放入目录。

| 文件 | 口径 |
| --- | --- |
| framework-before.xml | 固定旧提交9712470的独立副本，早期15项：8失败/7通过，失败源于实际Provider缺少所需补充 |
| framework-first.xml | 新实现首轮15项：5失败/10通过；保留自然问法、完整限定尾句缺口及一项错误的未知时间测试诊断 |
| framework-second.xml | 修订后16项通过；后续最终源码的结果以targeted-final与full为准 |
| unit-before-live.xml/txt | 开发期27项：13失败/14通过；运行时已有时间helper，不能作完全旧源码对照 |
| unit-before-frozen.xml/txt | 固定旧提交的35项：24失败/11通过。包含新增API缺失，不代表24个独立漏洞；两项已知过期/未来事实仍被注入才是实际旧行为缺陷 |
| unit-first.xml/txt | 首轮35项：3失败/32通过；两项fixture未被C1判定为变化，一项误以为最小脱敏删除墓碑也应消失，修订为实际契约断言 |
| unit-agent-final.xml/txt | Agent完成时的37项专项通过，后续5项转述需求负例及2项纯时钟边界在联合专项及全量中验收 |
| compatibility.xml/txt | 原D2读取账本、默认安全检索和M4-B3队列上下文110项通过 |
| obsolete-gap-assertion.xml/txt | 原专门描述缺口的单项观察在修复后不再成立。随后明确升级为合法历史及精确读取的安全断言，原黄金不改 |
| targeted-final.xml/txt | 新增60项和原日常链路32项联合，92项通过，不与完整结果累加 |
| provider-traces.json | 从本阶段新框架专项JUnit属性提取的实际输入和平台替身输出，不是真实模型理解成绩 |
| tested-code.json | 最终完整回归前冻结的业务与测试文件摘要，文档不参与该源码快照 |
| full.xml/txt | 最终冻结源码2730通过、0失败/0跳过，含352项框架配替身、2378项其余本地检查；环境及摘要见verification.json |

`verification.json` 与 `run-index.json`按各次实际运行记录，不能汇总重复专项制造更高通过数量。测试构造中使用的未知时间、版本变更、原始数据库故障及可控时钟均不构成真实生活事件或生产数据修复。

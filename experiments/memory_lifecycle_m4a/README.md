# M4-A 隔离记忆生命周期参考模型

本目录是架构设计用的标准库符号模型，**不属于念晴运行路径**。不导入`nianqing`、不发现或读取用户数据库、不连接网络/Provider、没有调度器或真实状态writer。Schema9、v0.6.0a36、生产开关均未改变。

```sh
python experiments/memory_lifecycle_m4a/run_checks.py --report /tmp/nianqing-m4a-model.json
```

runner只运行本目录的unittest及声明的约五年合成时间轴；pytest的原`tests/`集合不包含它。报告保存实际case ID、源文件SHA256、三套示例衰减参数、各时点增长/归档及明确限制。首次原型验证发现的fixture关键字重复错误与修复后的结果分开保留，不改场景期望来凑通过。

可信身份、人物/作用域、来源种类、origin原始来源族、episode/related和保护标记都是fixture注入假设，没有实现认证或语义抽取。不同原始样本可形成带依据的inferred解释，不代表真实事实；三根/七天门只为演示。模型拒绝总结当新互动，保留冲突，查询不写状态。

模型使用内存copy-on-write/RLock模拟事务、并发和故障；SQLite测试只备份一个**内存合成JSON载体**，不是Schema9真实恢复或断电耐久证明。恢复对象始终quarantined，没有启用功能。latest_revocations参数是外部可信fixture假设，不是产品中可由模型/普通用户传入的解锁开关。

`test_all_rollback_domains_rollback_remains_explicit_limitation`会展示同时回滚全部可信材料后，旧数据仍可能在隔离模型中存在。不能把此项计为防护成功，也不能据此启用正式恢复。另有缺少最新可信材料明确拒绝的测试。

时间轴从虚构UTC锚点观察一周、一月、半年、一年及五年，停机期间不输入互动。它耗时很短，不是多年真实运行；label更换测试不调用任何真实模型。归档降低主动召回，不减少保留的合法原始记录，未证明硬存储上限或自然语言认知质量。

设计/代码审查/七类策略/后续任务见[M4-A架构](../../docs/memory-v2/M4-A-architecture.md)，结果与未覆盖风险见[模拟报告](../../docs/memory-v2/M4-A-results.md)。本轮结束等待审阅，不自动进入M4-B，也不下载模型、添加服务或修改业务。

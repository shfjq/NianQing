# CI67 原始失败、受控诊断与最小夹具修复证据

[调查报告](../../M5-CI67-investigation.md)给出结论与限制，[verification.json](verification.json)记录实际验收，不把分组重复相加。

| 材料 | 范围 |
| --- | --- |
| [original/python31216-test-evidence.zip](original/python31216-test-evidence.zip) | 用户提供的原ZIP，CRC及SHA-256与GitHub摘要一致，未重写 |
| [original/full.xml](original/full.xml) | CI67原2937通过/1失败/1跳过，失败在合成准备，不是实际恢复 |
| [original/history-recheck.xml](original/history-recheck.xml) | 另外9个历史专项，不包含原失败节点 |
| [original/history-diagnostics.json](original/history-diagnostics.json) | 该9项的216接受/14预期拒绝，不能给原失败定因 |
| [evidence-verification.json](evidence-verification.json) | 原文件校验、准确统计及证据边界 |
| [ci68-control.json](ci68-control.json)、[source-comparison.json](source-comparison.json) | 同Python源码的CI68通过，只是间歇性对照，不是修复证明 |
| [source-node.xml](source-node.xml)、[日志](source-node.txt)、[增长记录](source-growth.json) | 一次自然诊断原节点通过，17轮素材产生677条memory-read边 |
| [source-runtime.json](source-runtime.json) | 同一次自然诊断没有拒绝；不能抹去CI失败 |
| [budget-node.xml](budget-node.xml)、[日志](budget-node.txt)、[反例](budget-counterexample.json)、[拒绝记录](budget-runtime.json) | 原预算不变，受控260ms暂停使准备阶段安全拒绝；不是原CI时序重建 |
| [budget-counterexample.py.txt](budget-counterexample.py.txt)、[growth-observer.py.txt](growth-observer.py.txt) | 临时隔离观察脚本原文，不进入生产或自动测试收集 |
| `source-*.observer-v0` | 首版观察器误查列名的失败，单独保存，不当作业务缺陷 |
| [fixture-before.xml](fixture-before.xml)、[日志](fixture-before.txt) | 新独立素材合同对旧helper明确失败，不靠随机时间制造反例 |
| [fix-special.xml](fix-special.xml)、[日志](fix-special.txt) | 修后65项通过，含7新增及原恢复节点的全部原断言 |
| [fix-special-diagnostics.json](fix-special-diagnostics.json) | 修后目标节点首次运行的只读观察，范围明确 |
| [tested-code.json](tested-code.json) | 最终回归前冻结的292份项目Python文件 |
| [production-unchanged.json](production-unchanged.json) | 78份生产源码、配置与依赖输入逐字节保持，不修改Schema9 |

首次默认沙箱探针在线程初始化处中断，不计已执行测试；同命令在授权测试环境完成了修前验证。所有正式测试只用临时合成数据库与隔离备份。M5八场景未调用，真实模型事实/自然度和真实QQ投递均未验收。

原始JUnit失败栈中的空白、错误正文和路径按原样保留，不能为了`diff --check`删改原始失败记录。代码与文档正文单独执行格式/空白检查；原ZIP与三个成员使用SHA-256确保逐字节一致。

最终完整回归：[full-final.xml](full-final.xml) / [日志](full-final.txt)，**2946 passed、0 failed、0 skipped（608.50秒）**，新增7项已包含，352项位于真实AstrBot框架集成目录。[首次现场观察](full-final-diagnostics.json)目标节点无拒绝，不能倒推原CI原因。[M5/Provider未改](m5-provider-and-corpus-unchanged.json)保留八场景及授权边界。292份源码与78份生产输入核验一致，Ruff/格式通过。

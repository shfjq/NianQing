# 日常聊天入口验收证据

所有输入和回复都来自合成数据或确定性 Provider。原作者答卷、标准答案、真实 QQ 和真实模型输出没有放入本目录。

| 文件 | 实际含义 |
| --- | --- |
| outbound-before.txt/xml | 修改前，4 项提交后来源失效断言失败，4 项正常兼容断言通过 |
| emote-before.txt/xml | 修改前，可选表情等待期间撤权后仍交出旧文本，1 项失败 |
| own-update-before.txt/xml | 修改前，本轮合法偏好更新兼容场景，1 项通过 |
| time-before.txt/xml | 原 `69e4f1e` 独立 Git archive 中同样的 4 项时间/版本元数据回归，全部失败 |
| time-after.txt/xml | 时间与来源呈现局部修复后的 4 项专项通过，尚未代表全阶段完整回归 |
| targeted-first.txt/xml | 首次合并专项 28 通过、1 失败，测试直接派发 OneBot 事件未经过官方唤醒阶段，随后改用正式 PipelineScheduler |
| compatibility-first.txt/xml | 167 通过、1 失败，发现未捕获上下文的旧直接 writer 应保留 unknown/partial 语义，随后限制新交付证明只签发已捕获的新回复 |
| targeted-final.txt/xml | 63 项通过，包含 32 项新增集成与 31 项原读取账本兼容检查，专项不与完整结果重复累加 |
| fusion-compatibility.txt/xml | 共享事实呈现后，58 项原融合、回退、重启及时间来源兼容检查通过 |
| full-interrupted.txt | 开发期未完成的全套运行输出，期间源码尚在增强，已停止，不作全套验收依据 |
| full-before-fusion.txt/xml | 第一次冻结代码的完整运行，2669 通过、1 失败；失败为新旧路径的资料字典在重启回退时不一致，保留原断言修复共享呈现 |
| tested-code.json | 第一次完整运行的代码及测试文件 SHA-256，代码检查点 `3a384bb` |
| tested-code-final.json | 兼容修复后的最终源码与测试 SHA-256，代码检查点 `1e9346c` |
| provider-traces.json | 13 条成功场景实际 Provider 输入与最终接口捕获文本，由专项 JUnit 属性逐项提取；自然度均未评价 |
| full.txt/xml | 最终冻结代码的完整回归：2670 passed、0 failed、0 skipped；其中框架集成 336 项，其余本地 2334 项 |
| verification.json | 最终运行、206 份冻结文件核对、环境、覆盖限制及证据摘要 |
| run-index.json | 每次保存的 JUnit 独立汇总，包含失败运行，不合并重复数量 |

完整最终结果、集合数量守恒、测试环境和文件摘要由 `verification.json` 记录。`full.xml` 和 `full.txt` 对应最终冻结源码的一次完整运行。断言失败和中止记录不删除，不能通过合并重复专项数量提高通过数。

本轮直接运行的解释器为 Python 3.12.16，安装环境为 `/workspace/.nianqing-m4b3-31216`，使用固定 AstrBot 4.29.4。项目的标准复现命令见上一级阶段报告，代码依赖和锁文件保持一致。源文件哈希核验覆盖业务入口、包元数据、业务 Python 和全部测试 Python，文档增补不改变测试过的源码。

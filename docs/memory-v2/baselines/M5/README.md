# M5 准备与本地验证记录

业务基线 `446bdc54 / v0.6.0a41 / Schema 9`。本目录只有新合成资料、测试结果和必要校验元数据；原 M4 外部报告/CSV 未复制进仓库。M5 真实模型请求 0，真实模型事实与自然度均未评分。

| 记录 | 范围 |
| --- | --- |
| [verification.json](verification.json) | 最终范围、调用预算、输入粗估、条件报价与未验证项 |
| [m4-evidence-audit.json](m4-evidence-audit.json) | 外部两文件哈希及12行/usage/文本一致性，不是完整wire或独立人评 |
| [tested-code.json](tested-code.json) | 加入只读诊断后冻结的291份项目Python源码；首次289份另存tested-code-first.json |
| [protected-baseline.json](protected-baseline.json) | 1249份原文件逐字节保持，例外仅明确改动的源码/入口文档 |
| [provider-targeted.xml](provider-targeted.xml) / [日志](provider-targeted.txt) | M5入口与原M4 Provider兼容联合110项；其中91项为原入口测试 |
| [entry-final.xml](entry-final.xml) | 加入只读拒绝观察器后的中间入口21项；后续最终入口23项另见clock-entry-final，不重复累计 |
| [harness-targeted.xml](harness-targeted.xml) / [日志](harness-targeted.txt) | 最终13项多轮与证据准入；问题/候选后缀不能充当旧证据 |
| [prompts-targeted.xml](prompts-targeted.xml) | 17项表达后缀与人工评分边界，不是模型自然度评分 |
| [analysis-targeted.xml](analysis-targeted.xml) | 25项估算、报价来源、缺失证据与codec往返 |
| [recovery-compatibility.xml](recovery-compatibility.xml) | 112项恢复/隐私兼容，含17项新增目录预检与公开错误测试 |
| [windows-audit/summary.json](windows-audit/summary.json) | 夹具完整性、Linux原子集与Windows未知项；不冒充Windows验收 |
| [prepared-bundle/manifest.json](prepared-bundle/manifest.json) | 8个正式离线准备样本与SHA-256；不是已提交模型的答卷 |
| [full-first.xml](full-first.xml) / [日志](full-first.txt) | 首次完整2928过/1失败，具体在旧测试的第7次fixture聊天，原记录保留 |
| [refusal-targeted-diagnostic.json](refusal-targeted-diagnostic.json) / [JUnit](refusal-targeted-diagnostic.xml) | 单独带既有结构观察器后通过，768次验证接受、无拒绝；不能证明首次问题已修复 |

prepared-bundle 下每个 case 的 turns 保留每轮实际参数、读取回执及fixture标记。raw_reply/final_reply 在末轮均为空，前置固定回复明确属于合成fixture。实际窗口首案4、其余6，首案旧/新确切版本均存在。

planning-analysis 是未验证字符启发式，不使用或下载 DeepSeek tokenizer；价格为显式沿用用户报告的未核验报价，actual_cost为空。candidate-planning-analysis 仅为同一原输入的离线表达变换，offline-style-comparison没有调用模型。codec保留整个对象，不证明模型理解编码或生产compact可启用。

重复专项与完整回归不能相加。未完成、失败或中断记录不会改名为通过；最终完整运行范围见 verification 与 PROGRESS。Windows真实成功持久化、原14的完整Windows栈/状态及实机复核、真正连续多轮、真实配对AB和真实QQ均另待验收。

后续完整运行通过 `-p tests.m5_runtime_diagnostics --m5-runtime-diagnostics=/tmp/runtime.json` 仅观察该已失败用例的拒绝构造与GC耗时，成功验证不被重算或缓存；原结果、250ms/节点/读数/深度门与GC机制均不变。该观察器未默认启用，不被生产导入，输出无人物ID、正文、哈希值或异常消息。重测即使通过，也不能倒推首次根因或抹去失败记录。

后续校验记录：

| 记录 | 范围 |
| --- | --- |
| [full-before-clock-fix.xml](full-before-clock-fix.xml) / [日志](full-before-clock-fix.txt) | 加入轻量诊断后的中间全量2931过；不解释首次偶发拒绝 |
| [runtime-before-clock-fix.json](runtime-before-clock-fix.json) | 该中间运行中目标测试无拒绝；不证明首次问题已修复 |
| [clock-before.xml](clock-before.xml) / [日志](clock-before.txt) | 同tick零预算/恰截止反例6项，修前2失败4通过 |
| [clock-after.xml](clock-after.xml) / [日志](clock-after.txt) | 收紧截止比较后6新项及旧历史兼容共72通过 |
| [clock-entry-final.xml](clock-entry-final.xml) | 最终入口23+时钟6+请求内缓存10，共39通过 |
| [prepared-before-clock-fix/manifest.json](prepared-before-clock-fix/manifest.json) | 先前完整准备包保留，不覆盖旧记录 |

所有历史中间运行均保留原范围，最终全量另列。两个准备包均无真实模型请求。

最终截止边界修复后完整回归：**2939 passed、0 failed、0 skipped**（621.73秒），其中352项在真实AstrBot集成目录，其余2587项本地检查中亦含调用真实框架的M5替身测试；新增118项已包含，不能与专项重复累计。只有原audioop弃用警告。291份项目Python及1249份原文件校验一致，Ruff和格式通过。

| 记录 | 范围 |
| --- | --- |
| [full-final.xml](full-final.xml) / [日志](full-final.txt) | 最终完整2939通过，不抹去首次失败 |
| [runtime-final.json](runtime-final.json) | 最终目标用例无拒绝的只读观察，不替首次未定原因补签 |
| [environment.json](environment.json) | Python3.12.16、AstrBot4.29.4、SQLite3.46.1及实际命令 |

最新完整准备ZIP为`nianqing-m5-preparation-final-20261203.zip`，SHA-256为`2256c27696ddd022822a433d30f423d55e6488625939b88e8fd0d9439a4ca2c8`；仓库中的prepared-bundle逐字节对应ZIP。旧ZIP/旧prepared包均保留。新提交的Actions须在推送后读取真实状态，不由本地通过推定；原#66失败日志的限制仍保留。

## 推送后的实际CI：未通过

`10040c5`的[Actions #67](https://github.com/shfjq/NianQing/actions/runs/47056612555)完整测试失败，不能报告全绿；lint/format、诊断步骤和artifact上传成功。仅有通用退出码1，失败节点和远端测试计数未知。本环境直接日志和标准artifact下载均被受限网络以Forbidden拒绝，无绕过、无手动重跑。需要DSH取得该次原artifact继续定位，不以旧14条Windows清单代替新CI日志。

- [结果](ci67-result.json)、[步骤](ci67-jobs.json)、[检查](ci67-check.json)、[注释](ci67-annotations.json)、[artifact摘要](ci67-artifacts.json)、[下载限制](ci67-download-limitation.json)。
- 这次追加仅保全CI失败，未修改任何Python、测试答案或安全门。新文档push若自动触发另一检查，亦不抹去#67。

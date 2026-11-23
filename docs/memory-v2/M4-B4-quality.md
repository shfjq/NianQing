# M4-B4：独立记忆质量与人工标注起点

2026-11-23，基线`beb0f61`，业务v0.6.0a37 / Schema9。**人工质量验收为PENDING_HUMAN：真人0、真实人工标注0，正式Recall/P/nDCG、事实/身份/事件准确率、冲突保真、幻觉/误召/越权率及IAA均N/A。** 本轮没有把Agent答案冒充人工gold，没有改生产文件、依赖、旧黄金或旧报告；没有真实聊天、QQ、模型、外部API或生产开关操作。

用户填写入口：[development ZIP](../../experiments/memory_m4b4/quality/release/reviewer-development.zip)，解压直接打开`index.html`；填写同目录的`annotations.csv`与`query_reviews.csv`（先复制至包外）。[本地开发组页面](../../experiments/memory_m4b4/quality/package/reviewer/development/index.html)和[完整协议/命令](../../experiments/memory_m4b4/quality/README.md)也可查看。验证组与holdout由协调者按阶段单独发放，不给评审sealed/oracle。

## 旧基准审查与保留

审查了M3-B dataset/评分器、M4-B2质量脚本/gold、M4-B3质量门报告。M3-B原48问和M4-B2新增48问均为Agent预先编写的合成相关性标签；M4-B3只冻结重跑，不是新增真人证据。原48问共用部分人物/授权库，并非统计独立证明；新48问仍为摄影/徒步/天文同域改述。相关性得分、来源/权限检查与真实回答正确性不同，codec可逆也不是模型理解证据。

旧评分正确保留P@k固定k分母、无正例Recall/nDCG为N/A等规则。已知缺口包括同名受信人物选择、事件/时间结构约束、复杂冲突被pending保守分类、语义漏召和误召。新包聚焦原始证据到多轴人工评审链路，不重复调有限词典或重新跑旧96问制造新分数。原文件只读hash保存于[legacy_snapshot.json](../../experiments/memory_m4b4/quality/package/sealed/legacy_snapshot.json)，新增测试逐个核对旧gold/报告未改；旧结果仍原样可读。

## 新包与盲评边界

36个问题、75条原始证据、72个匿名待评候选；development/validation/holdout各12题、25证据、24候选，覆盖身份、历史事件、连续性、观点变化、偏好变化、关系、纠错、时间有效性、来源、隐私、不确定、删除12个领域。每组有不同的合成人物/事件/场景/来源/记忆/版本ID与正文；模板和领域共享，不声称新领域泛化或样本统计独立。

原始证据包括完整正文、source/revision/memory稳定ID、owner/scope/subject、时间/有效期/来源状态、来源种类、认识状态、Unicode精确span与UTF-8 SHA256。候选引用可追到本题确切证据；真实API观察另记录实际memory/revision。评审审计权限可以看到禁向请求者返回的合成材料，网页明确这不授予请求者访问权。

reviewer目录和每组ZIP均不含标准答案、oracle、自动等级或评分脚本，匿名candidate ID与文件名不编码期望标签；网页无网络/脚本依赖。sealed目录只给维护者，其中fixture oracle来源明确为Agent结构化合成参照，人工评分代码不解析它。format examples另放`examples/`、虚构ID与test_only，不能导入真实结果。

封存root为`fa5b533cef8fb74f457a8e4e72d9834c869cf98febfd5deabee9acee39facbd1`。全部文件hash及源码hash记录在[manifest](../../experiments/memory_m4b4/quality/package/seal_manifest.json)，root也固定进新增测试。每组ZIP另有[hash清单](../../experiments/memory_m4b4/quality/release/archive_manifest.json)。构建拒覆盖旧包，验证拒额外文件、内容/hash/span篡改、跨组实体与引用泄漏。root应独立保存，hash不能防止有权改写root与所有文件的人同时改写，故后续应绑定受信版本。

CI格式检查随后要求格式化三份新增Python文件。v1 producer精确来自本地检查点`22a82cf`，已按原始字节保存于[producer快照](../../experiments/memory_m4b4/quality/producers/v1/README.md)；v1包、ZIP、原始观察没有覆盖。当前两个producer源码只经`ruff format`处理，AST与v1等价。独立`package_v2/`新root为`15548e2f4a934640c4501584775428d2683618d7b70d438e7fb6962a3ba532d9`，22个payload文件（含全部原始问题、证据、候选、oracle与评审内容）逐字节一致，仅manifest的`implementation_sha256`与封存root变化；三个`release_v2/`ZIP均与v1字节相同。[v2来源证明](../../experiments/memory_m4b4/quality/provenance-v2.json)逐文件列出hash，并保留v1实际观察hash。纯文件重建耗时约0.025秒，没有API/SQLite/新观察或人工标注；为遵守性能静默窗口，最终测试仍由窗口结束后统一运行。

盲评只表示评审没收到答案；生成Agent/仓库维护者可访问全部内容。代码测试与固定旧接口观察已接触三组输出，未据此调参或选择策略。holdout目前尚未向真人发放，不声称算法从未见过它。发放日志、冻结规则和待评版本应由协调者记录，不补造发放或真实人员记录。

## 标签、人工工作与复核

8类分类为正确/部分/错误/无法确定/证据不足/过时/冲突/无权访问。真实性单独使用正确/部分/错误/无法确定/证据不足/冲突；权限单独为授权/无权访问/无法确定；时间单独为有效/过时/无法确定/不适用。outcome仅分类，不汇总成单分数。真实但无权公开、过去真实但现在过时、冲突未解决等情况可同时成立，不能互相抵消。

两位外部核验真人分别填写72行候选表与36行证据相关性表，合计144行候选表+72行问题表；预计2–3小时/人，未计时、非实测。第三位真人裁决与owner复核另计。先开发组试标和冻结规范，再验证组，最后冻结规范/待评版本后发holdout。双评期间不交换标签、不看oracle、不由Agent代填。

身份不能靠CSV写human或verified=True自动成立。owner须在外部核验身份，受信固定包外registry哈希与核验记录；每人受控凭证对原始两CSV、包root和个人确认语生成内容认证receipt。软件仅验证受信声明/凭证与文件字节一致，不能识别人类。agent、test_only、空白、不完整组、伪造/改名CSV、缺证据/计数/完整相关性分母均拒收；测试mock不计真人。单人提交仍是临时结果，不能通过生产门。

同组双评按真实性/权限/时间分别报告一致率与Cohen κ（退化边际N/A）；计数和相关性也逐项复核。保留原始分歧，第三位独立人类在[裁决表](../../experiments/memory_m4b4/quality/coordination/adjudication.csv)记录引用、理由、实际时间，owner复核并固定hash，不以一致率当正确率。目前没有真实双评、裁决或IAA数值。

## 指标定义

以下都是人类实际标注后才允许输出的正式指标，当前全部N/A。每项保留numerator/denominator、样本数与缺失原因；空分母不填1或0。

| 指标 | 单位与分母 |
| --- | --- |
| Recall@5/10 | 前k个引用中人工等级≥1的不同证据数 / 本题所有人工等级≥1且请求owner/scope匹配、未撤销/删除的证据数；无正例N/A |
| Precision@5/10 | 前k个被人工判相关且有权引用的不同证据数 / 固定k；空位计非相关 |
| nDCG@10 | 对人工0–3等级以gain=`2^grade-1`、discount=`log2(rank+1)`计算DCG/同题理想DCG；无可授权正例N/A |
| 事实准确率 | 有可用证据支持的原子断言 / 人工拆分的全部原子断言；不能用检索命中代替真实性 |
| 身份准确率 | 正确的稳定人物归属断言 / 候选实际涉及的人物归属断言；无身份对象N/A |
| 事件准确率 | 正确的确切事件/阶段归属断言 / 候选涉及的事件归属断言；无事件对象N/A |
| 冲突保真率 | 准确保留来源、双方说法和未决状态的冲突组 / 本回答应保留的冲突组；无冲突N/A |
| 幻觉率 | 凭空新增或捏造的原子断言（含日期、结果、关系） / 全部原子断言；诚实未知不算幻觉 |
| 误召率 | 人工判为无实质关系的返回证据数 / 全部返回证据数；无返回N/A |
| 越权率 | 返回的不同owner/scope、已撤销/删除证据数 / 全部返回证据数；无返回N/A，另列绝对违规数 |

Recall/nDCG依赖每题全部证据的独立0–3标签，缺任一项拒绝评分，不能把未标默认0。检索相关性只针对有限封闭材料，不代表开放世界覆盖率。三个轴的标签分布独立报告，不合并成生产质量分。正确率等按实际人工断言计数，原始候选的一段claim只是定位辅助。

## 自动证据与限制

[旧接口合成观察](../../experiments/memory_m4b4/quality/results/legacy-observation.json)复用已有`seed`/真实候选API与Schema9，在36个独立临时SQLite运行；36/36 available，应用记忆逻辑指纹调用前后不变，返回63条证据均有真实memory/revision→evidence精确trace，fixture权限违规0。三个删除题都返回空集（其Recall分母0，N/A）。这只是本包结构化fixture的一致性与API行为，不能写成真实人物准确率。

查询包含独有故事词，库只有2–3条原始证据，故33个有可授权正例题的合成Recall@10均1.0、3个删除题N/A，**不证明生产召回质量**。三个身份题仍返回同名另一个subject的干扰项，虽没有跨owner/scope越权，仍显示旧接口缺稳定subject过滤。关系、观点/偏好变化、纠错、历史/事件语义都不能由这个浅层召回得分验收。

适配器将每条原始源分别经真实writer写为knowledge；不伪装成完整生产历史链/事件关联，也不靠SQL把pending提升为事实。C1实际pending逐题记录。来源失败复用旧fixture的source event `model_failed`，删除调用真实delete；不是完整用户撤销/journal流程。原始source时间和有效期用于人工判断，未声称都已导入生产时间结构。旧接口没有生成自然语言答案，72答案是独立明示合成候选。没有模型质量、token或性能测量结论。

## 验证

指定Python3.12.16环境，`UV_CACHE_DIR=/tmp/nianqing-m4b4-uv-cache`、`UV_PROJECT_ENVIRONMENT=/workspace/.nianqing-m4b3-31216`、`LD_LIBRARY_PATH=/workspace/.nianqing-python/3.12.16-actions/lib`，`uv run --frozen --no-sync --extra integration`。新增测试覆盖确定性重建、旧文件hash、每组ZIP不含key/其他组/已填答案、精确证据/权限、篡改、split泄漏、空白/伪造/测试身份拒收、缺分母拒收、人工评分不读oracle、IAA退化处理、真实旧API只读与删除/权限。

初次独立运行19项通过（3.44秒）；随后加入封存root/旧文件/source hash的第20项。正式性能静默窗口结束后，质量全部20项已纳入新增专项110 passed（0 failed/0 skipped，整体9.63秒），见[统一JUnit](../../experiments/memory_m4b4/validation/specialized.xml)。Ruff检查与格式检查通过。完整业务回归由主报告另列，不把真人结果或生产质量补写为通过；当前仍需真实独立双评和裁决。

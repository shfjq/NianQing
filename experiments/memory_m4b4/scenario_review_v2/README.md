# 念晴情境式评审 · 开发组 v2

把开发组压缩包发给评审者。解压后双击 `index.html`。包内有中文使用说明和试用反馈表。[开发组下载](release/念晴情境评审-开发组-v2.zip)

页面把评审者放在回复发出前的检查环节。聊天场景、提问者、历史留言和念晴的备选回复相邻呈现。每步只问一件事。人物、时间、隐私和冲突题会先提问对应维度，其余评价项随后完成。总结页可以回到每个判断修改，并重新确认。

表单使用原自然中文开发组封存根 `1fba8f8d70857c3bfd6a9419cbd9ef0611fbb9fa8b0ed1740710360b61b1cd79`。12 题、34 条材料和 24 段回复直接读取原文件。展示时按原句断开回复，构建检查每段拼回后与原回复及对应封存断言逐字相等。分段文件只有原话和对应标识，没有评价标签。开发组试用使用同一份材料和身份核验流程。

| 导出的统计 | 来源 |
| --- | --- |
| 可分别判断的陈述及其中完整支持数 | 逐段人工选择。评审者可标为问候、建议等非陈述 |
| 无依据新增 | 对相应片段单独作出人工确认。与材料矛盾或证据不足的选择本身不会计入 |
| 人物、事件与冲突 | 每项分别确认有无。确认有或拿不准时，亲自填写数量，拿不准时补充理由 |
| 引用总数 | 原回复的引用列表 |
| 无关引用 | 被该回复引用、且评审者亲自在本题标为「没有帮助」的材料 |
| 无权引用 | 逐条确认该引用在当前聊天中不能转告。无法判断的理由进入提交说明 |

旧整数列只能表示确认的数量。无法判断的选择和解释保留在浏览器进度及下载备份中。相关理由随正式结果导出，避免把不确定当作允许转告。可以在总结页检查、修改每项原始输入。修改已确认题目的任何判断都会撤销原确认，重新确认时记录实际时间。

正式文件沿用 `annotations.csv` 和 `query_reviews.csv` 的列名、标签和身份准入。协调者继续使用 [原自然中文开发组的评价入口](../natural_review_v1/README.md)。工具没有签署入口。浏览器测试用的填写数据只验证格式和行为，正式准入仍拒绝测试身份。

从仓库根目录构建和检查：

```sh
python -m experiments.memory_m4b4.scenario_review_v2.build
pytest -q tests/test_m4b4_scenario_review.py tests/test_m4b4_natural_review.py tests/test_m4b4_reviewer_ui.py tests/test_m4b4_quality.py tests/test_m4b4_qualification.py
node experiments/memory_m4b4/scenario_review_v2/browser_test.cjs /tmp/nianqing-scenario-review-check /usr/bin/chromium
python -m experiments.memory_m4b4.natural_review_v1.verify_exports /tmp/nianqing-scenario-review-check
```

发行文件摘要见 [manifest.json](release/manifest.json)。浏览器检查使用 Linux Chromium、本机页面和断网填写。普通用户能否独立完成、觉得哪些步骤重复、Windows 双击打开效果均等待试用。请随包发放 [试用反馈表](试用反馈表.md)。

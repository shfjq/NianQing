# 念晴 M4-B4 可用性试用 v3

本版为普通用户认知访谈准备。每题呈现一个生活情境、一句备选回复和一个主要判断。当前状态是待试用，正式发放暂停。先发给一位符合条件的参与者，完成观察、修订及复查后再安排另外两位。[试用 ZIP](trial/念晴评审可用性试用-v3.zip)

参与者解压后打开 `index.html`。观察员使用空白记录，等答完再核对理解范围。[认知访谈记录模板](认知访谈记录模板.md)

暂停原因、原 12 题诊断、实测发放条件及正式评分边界见设计报告。[重新设计报告](../../../docs/memory-v2/M4-B4-usability-redesign.md)

试用包包含 12 个新题和 22 条虚构留言，按照本版题册摘要核验。两份试用 CSV 保留原格式，逐题记录保留实际选择、时间及引用。旧系统中没有对应的评价列保持空白，试用采用独立题目标识。导出没有签名或身份凭证。请仅将其作为改进题面与流程的试用材料。题册、作者意图和网页独立保存，作者意图不放进试用包。

从仓库根目录可运行以下命令进行开发验证。

```sh
python -m experiments.memory_m4b4.focused_review_v3.build
pytest -q tests/test_m4b4_focused_review.py tests/test_m4b4_natural_review.py
node experiments/memory_m4b4/focused_review_v3/browser_test.cjs /tmp/nianqing-focused-review-check
```

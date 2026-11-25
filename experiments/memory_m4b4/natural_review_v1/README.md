# 自然中文评审材料 v1 · 只发开发组

**已归档。** V1 和 V2 共用封存根且提交无法区分界面。V2 可用性验收失败后，两版正式准入和评分均暂停。原题、空白模板、包及答卷保留用于追溯。此目录仅供历史重现和 TEST_ONLY 回归。[暂停与重设计记录](../../../docs/memory-v2/M4-B4-usability-redesign.md)

本轮仅12题、34条材料、24段匿名回答；validation、holdout尚未制作，不发放后续组。人物、地点和生活故事是Agent编写的虚构材料，不是现实人物，也不是独立人工gold。真实普通人的易懂性和评分一致性仍等待本次试用，不以自动化检查替代。

## 材料与呈现

使用大学同学、跑友、陶艺课、半马、工作方式、饮料、朋友相处、旅行、复查、书店等情境。相同姓名以明确生活关系区分，不能按昵称认人；多个相似事件有不同标识。问题和背景不先给出工作、结果或搬家是否完成的答案。历史改口、事实纠正、第三方转述、猜测、私聊和不同群的材料各自保留。已删除原文不在新包中，不能靠猜恢复。

页面默认只展示问题、背景、留言人物/地点/时间、原话和自然中文判断。原始ID、版本、来源和字段完整放在折叠资料；导出时仍映射回原23列/7列及原标签。进度、计数、引用、声明和自动保存功能沿用旧界面的安全机制，但新版进度与旧版隔离。

## 协调者与评价程序

- 新封存根：`1fba8f8d70857c3bfd6a9419cbd9ef0611fbb9fa8b0ed1740710360b61b1cd79`。应从受信提交独立保存，不只信旁边可被一起替换的文件。
- `package/reviewer/development/`：新题、材料、候选、空白CSV和说明；`release/`内单页与ZIP是实际发放物。
- `package/sealed/author_intent_not_human_gold.json`与`materials.py`：作者设计意图，**不能发给评审者、不能当真人标签、不能用于自动给人评分**。仓库维护者可见，不声称对生成者或维护者盲。
- `package/seal_manifest.json`：封存数据和作者意图的哈希以及生成代码哈希；`release/release_manifest.json`另绑定网页和ZIP。网页只带清单哈希，不含作者意图正文。
- `admission.py`：仅适配新开发组的严格文件校验，原字段、数字约束和 TEST_ONLY 指标沿用原程序。暂停后增加仅限 TEST_ONLY 的入口检查。旧程序固定要求三组，因此不能直接用于本版，也不能为凑数捏造后续两组。
- 人工提交必须绑定**本版封存根**，不可混用旧题的receipt、进度或ID。原包外身份核验、独立registry哈希、本人受控签署、双评、第三人裁决与owner复核均保留。网页不接收密钥或生成签名。

协调者在仓库根目录使用原开发环境；普通评审者不执行这些命令：

```sh
uv run --frozen --extra integration python -m experiments.memory_m4b4.natural_review_v1.build
uv run --frozen --extra integration pytest -q tests/test_m4b4_natural_review.py tests/test_m4b4_reviewer_ui.py tests/test_m4b4_quality.py tests/test_m4b4_qualification.py
node experiments/memory_m4b4/natural_review_v1/browser_test.cjs /tmp/natural-development /usr/bin/chromium
uv run --frozen --extra integration python -m experiments.memory_m4b4.natural_review_v1.verify_exports /tmp/natural-development
```

上述自动填写是 TEST_ONLY。保留包中 `producer_sha256` 指向发放时的代码，`admission.py` 和 `build.py` 的归档字节可从提交 `7e8b457` 核验。暂停后的准入防护不改写旧封存根，也不修改原 CSV 文件。

Windows普通浏览器离线打开是交付目标；本轮云浏览器有禁止file://的管理策略，未改策略。自动化使用本机页面和断网交互；没有Windows/Edge/Firefox实机双击验收。念晴业务仍v0.6.0a39 / Schema9，生产代码及所有开关不变。

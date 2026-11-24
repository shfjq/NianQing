# M4-B4 中文离线评审界面 · 独立版本 1

普通评审者请看[使用说明](使用说明.md)。协调者先发放[第一组 ZIP](release/中文评审-development.zip)；解压后双击 `index.html`，无需安装软件。已解压的[第一组页面](release/development/index.html)也可以直接打开。只发当前获准组，**不把整个目录给评审者**；验证组、留出组按原冻结流程后续发放。

本目录只属于隔离的评审工具，不进入念晴运行路径。业务仍 v0.6.0a39 / Schema9；不修改原 36 题、75 条证据、72 个候选、封存包、黄金答案、生产代码或开关。不展示标准答案、不调用模型、不自动评分、不生成真人凭据。正式人工验收仍 PENDING_HUMAN。

## 文件

- `template.html` / `app.js`：中文表单、分步说明、练习、原始字段折叠、逐题导航、漏填校验、自动保存与备份、原格式 CSV 导出。
- `build.py`：维护者构建器。先用原校验器验证 package_v2，取同组原始字节，生成独立单页与 ZIP。HTML 内嵌材料和 SHA-256 校验，不使用 fetch、外部字体/CDN、服务、模型或网络存储。
- `release/<split>/index.html`：实际交付页，包含对应组全部必要脚本与数据。不能只把源码 template.html 发给评审。
- `release/中文评审-<split>.zip`：对应组单独发放；含页面、说明及五份原始材料，不含其他组的题目或答案文件。
- `release/release_manifest.json`：新交付文件哈希。应由协调者从受信提交独立核验；原评审封存根仍是 `15548e2f…532d9`，不得以新 UI 哈希替换原 receipt 绑定根。
- `browser_test.cjs`：Playwright 自动填写 TEST_ONLY 案例，绝不作为真人标注。使用仅本机 HTTP 服务；当前云管理浏览器禁止 file://，未更改其策略。
- `verify_exports.py`：只校验上述测试下载物与原导入器兼容；故意虚构的 TEST_ONLY 凭据默认被正式准入器拒绝，不是给真人签署的程序。

## 维护者复现（普通评审者不需要执行）

在仓库根目录，使用原有 Python 开发环境：

```sh
uv run --frozen --extra integration python -m experiments.memory_m4b4.reviewer_ui_v1.build
uv run --frozen --extra integration pytest -q tests/test_m4b4_reviewer_ui.py tests/test_m4b4_quality.py tests/test_m4b4_qualification.py
```

独立浏览器检查需要开发机已有 Node、Playwright 和 Chromium（未加入生产依赖）：

```sh
node experiments/memory_m4b4/reviewer_ui_v1/browser_test.cjs /tmp/nianqing-review-ui-check /usr/bin/chromium
uv run --frozen --extra integration python -m experiments.memory_m4b4.reviewer_ui_v1.verify_exports /tmp/nianqing-review-ui-check
uv run --frozen --extra integration python -m experiments.memory_m4b4.reviewer_ui_v1.verify_exports /tmp/nianqing-review-ui-check/validation
uv run --frozen --extra integration python -m experiments.memory_m4b4.reviewer_ui_v1.verify_exports /tmp/nianqing-review-ui-check/holdout
```

原 CSV 列、标签、计数约束、精确 ID、原始证据引用和实际确认时间全部保留。相关性逐条由真人选择，不能默认 0；返回数只是冻结候选的已知分母，不是评价。自动保存只保存草稿，不是提交签名；浏览器禁存/冲突会提示下载备份，导入拒绝跨组、跨封存版本和不同评审编号。需分别下载两份 CSV 后，继续原外部身份核验和受控签署流程。

Windows 普通新版浏览器是交付目标，单页无服务器依赖。当前只做 Linux Chromium 本地页面、断网后交互、禁用存储和移动视口验证；**没有实际 Windows/Edge 双击打开的实机结果**。云浏览器 file:// 策略阻断记录及真实测试范围见[交付报告](../../../docs/memory-v2/M4-B4-reviewer-ui-v1.md)。不能将“设计可离线”说成 Windows 实机已验收。

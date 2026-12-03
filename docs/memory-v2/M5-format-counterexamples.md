# M5-D：旧人工评审格式失败的确定性反例

2026-12-03（Asia/Shanghai）。范围是用户补充的 14 条 Windows 失败中的 **5、6、8、9、10、11、12**。本轮只审查和分类，不重新发放人工评审，也不修改旧构建器、题目、答案、封存材料或断言。

## 结论与证据强度

这 7 条可以从“未知断言不符”细化为**跨平台输出字节未完全固定**：5、12 对应 ZIP 中央目录的生成系统字段，6、8、9、10、11 对应 HTML 文本写入的换行转换。它们不能据此算作记忆事实、权限或模型质量失败；也不能因找到反例就算作 Windows 已修复。

在 Linux / CPython 3.12.16 中，4 个原构建器原样重建的 manifest **全部与仓库已提交版本一致**。再分别在临时输出目录中施加两种单因素及组合变更，共执行 16 次构建：

- `zip_system_0`：构造 `ZipInfo` 后仅设置 `create_system=0`，对应 Python 在 Windows 上的默认值。
- `crlf_text_writes`：只把临时目录中未指定换行策略的 `Path.write_text` 转为 CRLF；保留当前 UTF-8 运行环境，不模拟 Windows 默认编码。
- `combined`：组合以上两个变更。

结果完整重建了用户提供的 **6 对 SHA-256**；剩余第 12 条没有 Windows 完整文件或哈希，但报告给出的**首个字节差异位置与数值完全重现**。4 个旧工具目录下本次纳入保护核验的 **86 个文件字节保持不变**。机器证据和可重放的临时实验 Python 源码见 [format-counterexamples.json](baselines/M5/windows-audit/format-counterexamples.json)。报告不包含题目正文、答案、用户评审结果或凭据。

这些是 Linux 上的受控平台行为实验，**不是 Windows、OPPO、Android 或实际评审者试用**。实际 Windows 产物仍未取得。

## 逐项定位

下表编号对应用户补充的脱敏失败清单。所有列出的原测试在本轮 Linux 完整回归 XML 中通过，7 条均为 `passed`；本报告复用了该已完成回归，不另行重跑完整业务测试。

| 编号及测试 | 源码位置 | 已确认的反例 | 仍需补充 |
| --- | --- | --- | --- |
| 5：`test_m4b4_focused_review.py::test_trial_is_deterministic_and_keeps_answer_intent_out_of_zip` | `focused_review_v3/build.py:61` 用 bytes 写入页面；`:63–67` ZIP 未设置 `create_system` | 页面及说明字节不变，仅 ZIP 两个系统字段从 3 改为 0，ZIP 哈希即从 `dc8b5c…3048` 变为报告中的 `ee49a0…a02` | Windows 原 ZIP、完整环境记录及修复后的 Windows 回归 |
| 6：`test_m4b4_natural_review.py::test_deterministic_rebuild_and_committed_release_current` | `natural_review_v1/build.py:120` 使用默认 `write_text(page)`；`:128–134` ZIP 系统字段也未固定 | HTML 的 LF→CRLF 足以重建报告两侧哈希。该测试先比较 committed：左侧 `0e553e…674c` 是已有 LF 文件，右侧 `182042…89a4` 是重建的 CRLF 文件 | 报告省略的完整 manifest 差异；Windows 编码设置；真实 Windows 重建 |
| 8：`test_m4b4_reviewer_ui.py::test_standalone_pages_preserve_exact_original_fields_and_bytes[development]` | `reviewer_ui_v1/build.py:60` 默认文本写入；测试 `:41` 读文本、`:74` 对正规化后的文本编码求哈希 | 原始 CRLF 文件哈希 `314e4a…f69d`，读文本时换行正规化后的 LF 哈希 `b69815…df37`，与报告完全一致 | Windows 原 HTML 和运行环境 |
| 9：同测试 `[validation]` | 同上 | CRLF `a16b05…b00` 对 LF `0b9e53…bdbd`，与报告完全一致 | 同上 |
| 10：同测试 `[holdout]` | 同上 | CRLF `8e21e4…5d05` 对 LF `b923ef…fb4f`，与报告完全一致 | 同上 |
| 11：`test_m4b4_reviewer_ui.py::test_rebuild_is_reproducible_and_committed_release_current` | `reviewer_ui_v1/build.py:60,79–80` 对磁盘原字节生成 manifest | development HTML 的同一对 CRLF/LF 哈希，完整重建报告所显示的 manifest 差异；ZIP 还有独立的系统字段差异 | 被省略的完整字典差异；真实 Windows 重建 |
| 12：`test_m4b4_scenario_review.py::test_format_blindness_and_reproducibility` | `scenario_review_v2/build.py:57–63` bytes 成员不变，ZIP 未设置 `create_system` | 第一个中央目录起点是 29733，系统字段在 `29733+5=29738`；仅该字段策略改变即可重现报告 `00 != 03` 的首差 | Windows 完整 ZIP 尚缺，不能声明其余所有字节也匹配 |

源码位置相对于 `experiments/memory_m4b4/`；测试位置相对于 `tests/`。完整 nodeid、哈希、成员元数据和本轮 Linux 测试耗时均记录在机器证据中。

## 为什么这些输出依赖平台

### ZIP 生成系统字段

本轮 CPython 3.12.16 的 `zipfile.ZipInfo.__init__` 在 `sys.platform == 'win32'` 时默认 `create_system=0`，其他平台为 3；写中央目录时直接保存该字段。它并非题目内容或压缩流的差异。

四个构建器都固定了成员日期和成员顺序，但没有固定 `create_system`。旧自然中文和初版中文工具显式固定了 `external_attr`；V2/V3 工具由 zipfile 补缺省属性。受控实验中，固定同一输入后，系统字段单因素变更产生的 ZIP 内所有成员正文、顺序、日期、属性、CRC、压缩长度均相同。

第 5 项进一步作了最小字节定位：原 ZIP 仅在中央目录 offsets **10713、10769** 把 `03` 改为 `00`，就得到用户报告的完整 Windows 侧哈希。第 12 项对应三个成员的系统字段 offsets 为 **29738、29794、29855**，第一个与报告首差完全相符。

### HTML 原字节与文本读取正规化

`Path.write_text` 未指定 `newline` 时使用平台文本换行规则。两个旧构建器的 HTML 写出可变成 CRLF；manifest 则对 `read_bytes()` 求哈希。随后 `read_text()` 在读入时把 CRLF 正规化为 LF，因此 `sha256(read_bytes())` 和 `sha256(read_text().encode())` 可以不同。

三个初版中文页面各有 224 处换行，自然中文 development 页面有 225 处。实验中只替换换行，所有 HTML 首差均在 offset 15，CR 的 13 对 LF 的 10；将其用 UTF-8 文本读取并重新编码后，逐字节等于 Linux LF 控制组。正文、题目及 JSON 内容没有被改写。

自然中文及初版中文构建器另有未显式指定文本编码的读取/写入。这是应复核的独立可移植性风险；本轮未模拟 Windows locale，不能声称已经证明所有默认编码问题。压缩器版本和压缩级别也会影响一般的跨环境字节复现；本轮没有把这些未测因素当作本次已知首差的根因。

## 后续最小修复方案及边界

本轮 M5 不扩展旧人评工具开发。独立批准后建议：

1. 明确固定页面的 UTF-8/LF 字节，使用 `write_bytes(page.encode('utf-8'))`，或显式 `encoding='utf-8', newline='\n'`；读取也明确 UTF-8。
2. 在 ZIP 的固定日期、顺序和属性之外，明确固定 `create_system=3`，使现有 Linux 封存字节保持不变；核验所有旧 manifest，不更新哈希掩盖变化。
3. 保留原题、答案、封存和断言。新增仅针对构建行为的跨平台回归，不能仅移除字节比较或跳过 Windows 测试。
4. 在实际 Windows / Python 3.12.16 下重建，保存不含答卷的完整差异与元数据，并运行原 7 条测试；必要时记录环境编码与 zlib 版本。缺少实际产物时维持“受控反例已确认、实机重验待办”。

本报告不能证明 14 条失败已经全部解释，也不证明旧人评工具的普通用户可用性、真人评分质量、真实模型表现或念晴 QQ 投递。封存包和原测试保持原样。

# M5-D：夹具分发与 Windows 剩余失败审计

2026-12-03（Asia/Shanghai）。基线 `446bdc54 / v0.6.0a41 / Schema 9`。本报告只处理可验证的测试输入与对照证据，不修改原始记忆、旧答案、旧报告或数据库。`recovery.py` 的兼容设计与测试由本轮独立恢复专项说明；这里不对未运行的 Windows 软件或物理 SSD 作通过声明。

## 证据分层

| 依据 | 本轮能确认什么 | 不能推导什么 |
| --- | --- | --- |
| 用户提供的《真实模型测试报告-12场景.md》第六节 | DSH 报告 132 failed、13 errors、589 passed；145 条被分为 101 平台、30 环境、14 未定 | 这不是本轮重新执行的 Windows 结果；另有新上传的14条脱敏复核，已可精确匹配nodeid和错误摘要哈希；完整145记录和Windows栈仍未提供 |
| 当前工作树、Git 跟踪与旧封存 SHA-256 | 11 份已知不可变测试输入存在且字节符合基线，包含两份被引用的 docs/baselines 报告 | 不代表所有动态输入和第三方依赖均齐全 |
| 从 `446bdc5` 单独导出的干净 Git archive | 不依赖工作区未跟踪文件，也能取得相同 11 份输入；原有选定测试在 Linux 通过 | 不能替代 Windows 对照；14条的精确匹配另用本轮两份全量JUnit，不以文件级控制组冒充逐项映射 |
| 原 GitHub Actions #66 的可读元数据与注释 | 提交 `446bdc54` 的测试步骤失败；静态检查通过，公开失败注释只有退出码 1 | 不是 Windows 报告；没有具体用例和栈，不能认定与上述 14 条同因。旧下载受限状态不通过重跑掩盖 |

原始报告、14条脱敏复核及机器上的完整 `failure-records.json` / `failure-classification-final.json` 是不同证据。完整两份机器记录仍未提供，但新复核已经给出14个准确nodeid、call阶段摘要及原报错SHA-256；下文不再将它们保留为空槽，也不补造未给出的Windows栈。两份重复上传的复核文件SHA-256相同，为 `a247a451d065784dccd8bf0c8f946ecbc359bfc94eea55c29aa23ff3166f6f7e`。没有上传原报告正文、真实答卷、配置或凭据到 Git。本轮保存的[机器审计](baselines/M5/windows-audit/summary.json)仅含合成测试结果与必要元数据。

## 已定位的夹具读取路径

`experiments/memory_m4b4/quality/lab.py:OLD_FILES` 引用 6 份原输入，旧封存 `quality/package/sealed/legacy_snapshot.json` 固定了对应 SHA-256。其中 `docs/memory-v2/baselines/M4-B2-quality.json` 和 `M4-B3-m3-quality.json` 都已被 Git 跟踪；旧三臂 `model_eval.__main__.offline_report` 也读取前者。其余 5 份现有 `tests/fixtures` 数据或迁移源代码一并纳入本轮分发清单，共 11 份。

工作树核对和干净归档核对都通过。本轮没有发现主仓库这 11 份输入缺失，因此没有重新生成历史报告、复制新答案替代旧文件或修改封存根。DSH 报告所述“evalhost 没拷 docs”属于宿主副本分发问题的报告证据，不能据此声称主仓库缺少原件。

报告将 15 条环境失败归因为 `test_daily_provider_entry` 的 docs 缺失，但当前该测试文件及其入口未找到直接读取上述 docs/baselines 的代码；确切逐条依赖与失败栈仍须原始记录核对。不能仅凭归纳描述宣布这 15 条已修复。

新增只读诊断：

```sh
python scripts/audit_memory_test_fixtures.py --repository <待测试的完整源码副本>
```

诊断使用[固定输入清单](baselines/M5/windows-audit/fixture-inventory.json)，报告 `MATCH`、`MISSING`、`CHANGED`、链接或不可读状态；副本缺失/变更时退出码为 2。它不下载内容、不执行被检查的迁移代码、不修复文件、不修改答案，也不授予生产运行或恢复权限。Windows 大小写重名和路径越界不能当作两个合法输入。

DSH 补齐步骤：

1. 保留原 evalhost、运行记录、密钥配置和角色数据库，不在原位置清理或覆盖。
2. 在新的评估源码目录准备完整的、已核验提交的源码副本，保留 `docs/`、`tests/fixtures/`、实验包及原封存材料。不要只复制 `main.py` 和 `nianqing/`。
3. 对新副本运行上面的只读审计。若缺历史文件，从可信提交取回原始字节；不得运行新基准生成“差不多”的旧报告来满足哈希。
4. 清单全部匹配后再执行原测试，保存原失败和新结果。清单通过只说明这 11 份已知输入齐全，不证明 Winsock、音频、本地安全文件原语或 Windows 目录持久化已通过。

## Linux 对照：明确范围，不冒充 Windows 全清

对照使用固定 Python 3.12.16、SQLite 3.46.1 和从 Git 归档得到的原始 `446bdc5`，不加载本轮的生产兼容修复。所有数据库与删除操作仅发生在临时合成副本。

| 对照组 | 目的 | 本轮实际结果 |
| --- | --- | --- |
| 原 `test_m4b4_quality.py`、`test_m4b4_model_eval.py`、`test_m4b4_portable.py` | 验证干净源码中已有夹具、封存、编排和原始平台探针 | [81 passed，0 failed/0 skipped，5.01秒](baselines/M5/windows-audit/linux-fixture-controls.xml) |
| 原 `test_activity.py`、`test_emote_send.py`、`test_m4b6_recovery.py` | 为报告提到的活动回退、表情并发和恢复相关文件建立独立 Linux 控制组 | [64 passed，0 failed/0 skipped，21.77秒](baselines/M5/windows-audit/linux-representative-controls.xml) |
| 新夹具审计专项 | 缺失、篡改、错误目录、链接、路径越界、Windows 大小写重名和无 Git 的离线副本 | [17 passed，0 failed/0 skipped](baselines/M5/windows-audit/fixture-audit-tests.xml) |

前两组数量相加恰为 145，是不同选择范围下的计数巧合，**不是 DSH 145 条 Windows 失败的逐项 Linux 复测**。不把三个对照组合并为新的完整业务回归；完整回归由主交付报告另记。测试中的模型是明确替身，真实模型调用为 0，不能据此产生真实模型准确率或自然度分数。

后续 M5 首次完整 Linux 回归另观察到一次 `test_failed_accepted_effect_is_erased_from_old_quarantined_backup` 拒绝：实际在 Runtime.seed 第7轮，尚未进入 backup/restore；单例诊断通过，首次具体拒绝原因仍未确定。新复核现已确认它就是编号13的相同nodeid，且两端都是同一安全撤回提示表象；这是跨平台实际复现，不是Windows独有结论。独立文件级控制组和后续全量通过都不能消除首轮拒绝事实，具体拒绝分支仍未确定。原始[首次全量](baselines/M5/full-first.xml)和[单例诊断](baselines/M5/refusal-targeted-diagnostic.json)均保留，生产安全预算不放宽。

另一个必须保留的边界：`test_portable_synthetic_case[directory_fsync]` 调用的是 `experiments/memory_m4b4/portable/probe.py` 自有的 POSIX 目录原语，不是 `recovery._json_file`。修复后者不应自动改变前者的原始能力观测；Windows 上它仍可能明确失败，不能通过跳过或更改安全断言让它消失。

## 14 条复核：准确关联、证据强度与剩余限制

对应[逐条机器登记](baselines/M5/windows-audit/reported-windows-failures.json)。已保存用户提供的准确nodeid和每条原始错误摘要SHA-256，并用两份已完成的Linux全量JUnit精确选择同一节点：首次13过、编号13失败；诊断全量14条均过。选择结果仅复用已有运行，不另算14次新测试，也不以一次通过抹掉首次失败。完整Windows traceback、状态列表、实际产物及修后Windows运行仍缺失。

| 编号 | 准确 nodeid | Linux首次 / 诊断 | 当前结论 |
| --- | --- | --- | --- |
| 1 | `tests/test_emote_send.py::test_same_event_concurrency_never_submits_twice` | PASS / PASS | 影像安全原语不足可产生相同表象；原Win待证 |
| 2 | `tests/test_emotes.py::test_authorization_revocation_is_visible_without_restart` | PASS / PASS | 影像安全原语不足可使初始命中为空；原Win待证 |
| 3 | `tests/test_history_validation.py::test_dependency_validation_budget_exhaustion_does_not_deliver_partial_history[MAX_SECONDS-0]` | PASS / PASS | 明确预算边界代码缺陷已修；原Win tick机制未验 |
| 4 | `tests/test_image_port.py::test_image_budget_and_same_event_concurrency_do_not_bypass_shared_ledger` | PASS / PASS | 影像安全原语不足可产生相同表象；原Win待证 |
| 5 | `tests/test_m4b4_focused_review.py::test_trial_is_deterministic_and_keeps_answer_intent_out_of_zip` | PASS / PASS | ZIP系统字段差异，精确哈希反例；未改旧builder |
| 6 | `tests/test_m4b4_natural_review.py::test_deterministic_rebuild_and_committed_release_current` | PASS / PASS | HTML换行差异，精确哈希反例；未改旧builder |
| 7 | `tests/test_m4b4_portable.py::test_portable_synthetic_case[managed_quarantine]` | PASS / PASS | 恢复errno9具体位置未定，缺完整栈 |
| 8 | `tests/test_m4b4_reviewer_ui.py::test_standalone_pages_preserve_exact_original_fields_and_bytes[development]` | PASS / PASS | HTML换行差异，精确哈希反例；未改旧builder |
| 9 | `tests/test_m4b4_reviewer_ui.py::test_standalone_pages_preserve_exact_original_fields_and_bytes[validation]` | PASS / PASS | HTML换行差异，精确哈希反例；未改旧builder |
| 10 | `tests/test_m4b4_reviewer_ui.py::test_standalone_pages_preserve_exact_original_fields_and_bytes[holdout]` | PASS / PASS | HTML换行差异，精确哈希反例；未改旧builder |
| 11 | `tests/test_m4b4_reviewer_ui.py::test_rebuild_is_reproducible_and_committed_release_current` | PASS / PASS | HTML换行差异，精确哈希反例；未改旧builder |
| 12 | `tests/test_m4b4_scenario_review.py::test_format_blindness_and_reproducibility` | PASS / PASS | ZIP系统字段差异，精确首差反例；未改旧builder |
| 13 | `tests/test_m4b6_recovery.py::test_failed_accepted_effect_is_erased_from_old_quarantined_backup` | FAIL / PASS | Linux也实际出现同node安全拒绝；根因仍未定 |
| 14 | `tests/test_voice_port.py::test_final_wav_validation_await_cannot_hide_withdrawn_voice_authorization` | PASS / PASS | 语音出站前安全原语不足的受控反例；原Win待证 |

### 1、2、4、14：安全平台门的源码与受控反例

`images._local_bytes` 首先要求 `O_NOFOLLOW` 和 `os.open in os.supports_dir_fd`。`EmoteCatalog._load/_raw` 通过该函数读取清单和资源，能力不够会被安全拒绝，搜索变空；因此并发成功数为0并不单独证明去重损坏。语音 `VoiceSendService.before_dispatch → audio._read_local → images._local_bytes` 也执行该门，且在进入driver之前就做第一次核验；不能为了进入后续测试阶段放宽文件或来源权限。

在正常夹具初始化后，仅临时把Linux的 `os.supports_dir_fd` 置空，得到[受控状态记录](baselines/M5/windows-audit/media-platform-counterexamples.json)：编号1与4的四路结果全为denied，returned=0，捕获发送和QQ操作账本均为0；编号2命中从正常1变为0；编号14为denied/voice_withdrawn_before_dispatch，撤权回调未走到、port_entered=0、捕获发送0、任务cancelled。没有模型或真实QQ请求。该反例证明能力不足能产生相同断言表象，但没有替原Windows运行补造四路状态。

探索脚本首次误以为语音driver会先进入一次，该脚本自己的断言失败；复读源码后记录真实port_entered=0，未修改正式测试预期、生产代码或安全门。该探索过程已写进同一机器记录。

### 3：预算边界缺陷已确证并作最小修正

独立真实SQLite受控时钟验证发现：原 `elapsed > MAX_SECONDS` 在同一时钟tick下允许零预算请求，且恰好250ms时也放行。[修前6项中2失败、4通过](baselines/M5/windows-audit/clock-boundary-before.xml)，修为 `>=` 后[6新增加原history集合72项通过](baselines/M5/windows-audit/clock-boundary-after.xml)。预算仍为0.25秒，64/1024/16等限制未放宽。

这是确定的边界代码问题，不仅是对Windows平台的猜测；但没有原Windows时钟序列，不能断言其具体tick机制已实测。编号13发生在普通预算下，不能借这个零预算反例给编号13定因。

### 5、6、8、9、10、11、12：平台格式差异已精确重现

见[格式专项](M5-format-counterexamples.md)及[可重放机器记录](baselines/M5/windows-audit/format-counterexamples.json)。在临时构建中，仅改变ZIP `create_system` 或HTML文本写入的LF/CRLF，即精确重建6对用户报告哈希和编号12的首差offset 29738、字节00/03。编号6必须正确读取左右关系：committed LF是 `0e553e…674c`，生成CRLF是 `182042…89a4`。

这些是内容相同但封存输出字节未完全固定的构建可移植性问题，不是记忆真实性或权限结论；旧builder、题目、答案、封存与断言均未修改，86份受保护原工具文件字节保持一致。实际Windows原产物与修后重测仍待取得，不能将7条标为Windows已修。

### 7、13：仍须保留未定位问题

编号7只有 `RecoveryError → OSError errno9` 摘要，缺具体调用点。不能据此选择“目录fsync”“只读fd的文件fsync”或其它位置当成已证实根因；本轮Windows恢复能力提前拒绝也不等于原问题已经解决。

编号13在Linux首次全量真实失败，后续单例诊断和诊断全量通过。检查显示失败在Runtime.seed第7轮、尚未执行backup/restore，事件为interrupted/privacy_revision_changed；不能按测试文件名将它归因于恢复目录。约369ms整轮耗时与250ms历史验证预算值得继续定位，但整轮耗时不是具体验证阶段耗时，GC/调度或其它拒绝条件尚不能定论。原始首次失败与诊断保留，不能把后来通过说成已修复。

### 后续取证与验收

14个nodeid和原报错摘要哈希已齐全；后续需要的是完整脱敏Windows栈、1/4各路返回列表和账本、14的driver进入与撤权回调状态、格式原产物及元数据、7的errno9调用点，以及13的拒绝分支计时/审计。无需API Key、真实聊天记录、角色数据库或完整环境变量。明确区分源码确证、受控Linux反例、实际跨平台复现、待证假说和未进行的真实Windows重测。

本轮没有触发 Windows 云 runner、真实手机/SSD 测试或任何付费服务。原未运行、deselect 与不可收集项目不被换算成通过。正式恢复激活、融合、rank、compact 及 M4 生产资格边界均不由本报告改变。

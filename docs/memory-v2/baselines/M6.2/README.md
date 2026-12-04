# M6.2 公开验证证据索引

2026-12-04。本目录应保存本次软件验证与公开 CI 元数据的可审计子集，不是 DSH 原运行目录，也不是新的真实模型结果。最终工具源码为 `2e43e30458592e55880ef39363fe63f6a5726b37`；原业务源64、C2业务源2d与工具提交分别记录，不能混用。

**原 M6 根因仍 UNKNOWN，真实续跑资格未通过。** M6.1 DSH 报告两个源均 NO_REPRODUCTION；本轮只有诊断软件、测试和隔离交接。本轮真实模型/QQ请求0，原37已9余28授权保留但技术门关闭。不得把B、C、0退出码、CI绿或包完整性解释为原故障修复。

## 保存原则

- 原始已结束的 XML、控制台结果、对应源码冻结/摘要及修复后的新结果分别保存。重叠专项不累计为独立总数。
- 正在写入的CI结果不得提前复制或填通过数；没有完整JUnit的人工中断不推测全量统计。当前已结束的3562项全量可保存原XML/控制台及冻结图。
- 公开目录只保留合成软件测试、固定源码哈希、公开GitHub run/job/annotations/artifact元数据及脱敏审查。原始DSH报告只登记必要SHA与大小，不复制私人正文或路径。
- 不复制父数据库、WAL/SHM、privacy journal、原五轮完整回复、模型上下文、HTTP正文、Provider配置、密钥、headers或实际诊断目录。此处的合成pytest失败栈不等于允许真实诊断保存消息/堆栈。
- `evidence-manifest.json` 应覆盖其余已公开文件的SHA-256，不递归包含自身。源码与交付Commit分开，最终交付状态由对应固定SHA实际核验，不自引用。

## 应保留的源码与环境证据

| 组别 | 应保存的原记录或匹配文件 | 说明 |
| --- | --- | --- |
| 最终源码身份 | 固定工具commit、330 Python冻结前后图、77生产文件及四运行模块对照 | 2e43相对bb1只加两个map的attributes规则，Python字节不变；全量启动/结束跨提交时只按冻结源码兼容性报告 |
| 两份业务源 | map/ZIP摘要、叶节点审核与来源回执 | 旧64=124文件，C2=99文件；不复制运行数据，不改固定字节或SHA |
| 安全设计与独立审查 | `m62-readonly-design.md`、`m62-implementation-review.{json,md}`等已结束脱敏报告 | 合作Python链路的传输/审计边界，不是OS内核/恶意DLL沙箱 |
| 用户补充报告标识 | 9057字节、SHA256 `1d6fd39d6575542c18063c8ac94845a952290904f8b97d4850227a9017d749d9` | 只记录标识与必要解读；不公开原报告正文或私有路径；其授权建议不能覆盖用户最新28授权仍有效的决定 |

## 已结束的专项结果及红记录

| 组别 | 原始文件模式 | 已知范围 |
| --- | --- | --- |
| 网络门 | `m62-network-*.{xml,txt,json}` | 最终63 passed，9.05秒；保留初期/扩展运行，不累计 |
| 原生路由 | `m62-native-route-*.{xml,txt,json}` | 最终22 passed，46.26秒；保留冷SDK导入11失败与后续环境名/值探针 |
| 实际双源插件链 | `m62-chain-*.{xml,txt,json}` | 最终19 passed，108.72秒；素材明确test-double parent，不能冒充原五轮真实数据 |
| controller | `m62-controller-*.{xml,txt,json}` | 最终87 passed，17.99秒；保留最初map误配、跨字段、总体scope/已知runtime红测试等，不修改旧答案 |
| 打包器前期 | `m62-package-builder-*`、`m62-package-env-*` | 原45等局部结果及环境遍历拒绝单独保留，不作为最终49计数 |
| 打包合同漂移 | `m62-builder-contract-drift.{xml,txt}` | ccf工具检查点42 passed、3 failed，1.62秒；严格合同拒绝，没有正式包或真实请求 |
| 打包合同修正 | `m62-builder-contract-final.{xml,txt}`、`m62-builder-contract-verification.json` | 精确同步两新字段及四个负例，49 passed，1.97秒；不放宽预算、SHA或权限 |

所有已列最终专项均0 failed/errors/skipped。它们是不同、存在重叠的软件运行，不能相加，也不能覆盖后述旧 CI 的真实失败。

## 全量中断与新运行

- 旧工具ccf的 `m62-full-interrupted.txt`、`m62-full-interrupted-source-freeze.json`、`m62-full-interruption.json` 必须保留。状态为 MANUALLY_INTERRUPTED_NOT_COMPLETED、exit143、无完整JUnit。SIGINT造成的async夹具收尾E不是原M6或产品根因，也不是完整失败统计，不能推算通过/失败/跳过数。
- 新完整回归 `m62-final-full.*` 已实际结束：3562 passed、0 failed/errors/skipped，1018.26秒、361项tests.integration，仅原audioop弃用警告。收录其XML、控制台、运行诊断和330Python冻结/核验，前后源码哈希完全一致。
- 新全量从bb1启动、至2e43完成，期间只加`.gitattributes`，330 Python完全一致；只能如实报告冻结Python源码兼容性。后续两个出版测试/脚本与新增Windows检出测试不包含在上述全量，须单独验证并由最终交付CI另报；不补签新代码。Windows检出行为和最终源CI分别记录。

## CI 必须按三个工具提交区分

| 工具源码 / run | 已取得的实际结果 | 解读限制 |
| --- | --- | --- |
| ccf / Native12 `47255798544` | Linux485项：482 pass、3 fail、0 error/skip；Windows485项：438 pass、7 fail、40 error、0 skip | 真实失败保留，不作为最终源资格 |
| bb1 / Native13 `47256782461` | Linux489项全通过；Windows489项：445 pass、4 fail、40 error、0 skip | 已取得annotations显示严格来源摘要拒绝；Linux真实Git检出模拟复现两个controller提取和两个builder叶校验原断言，不冒充取得完整CI JUnit |
| ccf / Plugin84 `47255798542` | 3558项：3554 pass、3 fail、0 error、1 skip；三项同打包合同 | 实际失败及annotations144782656729保留，不搬用本地中断结论 |
| bb1 / Plugin85 `47256782456` | SUCCESS：3561 pass、0 fail/error、1 skip，共3562；job144785933263 | 与本地3562全通过分开，不是最终2e43 Plugin86验收 |
| 最终2e43 / Native14 `47258385110` | SUCCESS：Windows3.12.10 job144791406367、Linux3.12.16 job144791406812各489 pass、0 fail/error/skip | Hosted合成，不是DSH原现场/SSD/ACL验收 |
| 最终2e43 / Plugin86 `47258385048` | 仍在执行，待实际核验 | 不预填绿色、数量、版本或失败原因 |

应保留 `m62-ci-initial.json`、`m62-ci-finalsource.json`、`m62-ci-jobs-*.json`、`m62-ci-annotations-*.json` 及后续实际run/artifact元数据。若只取得有界annotations与artifact ID/digest而没有完整下载体，明确说明未获取远端完整JUnit，不能把前10条注释冒充全部失败清单。

## Windows检出字节实验

应保存 `m62-windows-checkout-evidence.json`、原始annotations、`m62-windows-checkout-red.{xml,txt}` 与修复合同 `m62-windows-checkout-final.{xml,txt}`（早期tests版本也保留）。脚本如需公开，逐项检查后按文本证据保存；不要在源码冻结期间加入未登记的可执行Python文件。

实验使用真实Git clone、core.autocrlf=true/core.eol=crlf，范围是 **LINUX_GIT_WINDOWS_EOL_EMULATION_NOT_NATIVE_WINDOWS**。原ZIP SHA保持不变，两个map只发生LF→CRLF，导致controller/builder严格拒绝；四个原精确检查实际4失败。新增仅两map的`.gitattributes -text`后，map检出SHA等于Git blob、124/99叶节点全部核验、3项合同测试通过（0.45秒）。不改map、ZIP、固定SHA或安全断言。

这定位的是工具Git检出一致性问题，不是原M6第六轮原因，本实验自身不等于Native Windows验收；最终源Native14已另有两平台各489通过的实际记录，但仍不是DSH实机通过。四项Linux真实检出复现为 `test_business_archive_extracts_only_exact_frozen_bytes[legacy/candidate]` 及 `test_exact_archives_verify_every_leaf_without_expanding_runtime_or_grants[legacy-source64.zip/candidate-source2d.zip]`；精确完整nodeid以red.xml为准，不代替尚未取得的远端完整JUnit。普通ordinary.txt仍转CRLF，证明仅两个精确map路径免转换。

## 封存软件结果与发布后证据

- 实际封装的固定SourceCommit/源码文件图、封装校验、解包子集测试、下载器原始拒绝测试与静态检查；不能用打包器49项代替最终包验收。
- 固定公开Commit的实际HTTPS下载、SHA/ZIP/来源核验回执，明确只下载不启动模型；此流程有GitHub软件获取网络，不是DeepSeek请求。
- 最终main与远端一致、工作区干净和真实CI结果；不以“已提交”代替“已推送/已验证”。

## DSH 原现场仍待执行

DSH应直接取得固定公开交付，核验后只运行plan/diagnose，读原parent并为两源分别建立新快照，不重放前五轮或删除失败标记。先看summary/finished/CLI一致的总体分类和acceptance_scope：parent未verified/有gaps、不是原Windows或Python/SQLite已知值不匹配时，总体C / SOFTWARE_TEST_ONLY，即使内部两源B也不能升级。

历史OpenAI/HTTPX身份未记录、不补签；当前两源七项SDK摘要只用于同次比较。B、C、D或退出码0都不等于原根因修复或剩余28执行资格。完整私有输出由DSH通过已有通道直接反馈；没有通道则保留并报告待接收，不让用户搬运，不公开上下文、数据库、原回复或Key。

完整本地全量完成不解除原根因未知或DSH尚待执行状态。源码CI、实际封装/解包和发布后最终CI各有单独证据，不能由3562这个数字覆盖。

### 已完成的封装与独立复核

- `m62-c6-package-sdk.{xml,txt}`及verification：实际C6解包7测试文件346通过、0失败/错误/跳过，201.02秒，127源码前后SHA不变。测试不读docs，最终仅文档变化应再核同一源码图，不冒充新源码重测。
- `m62-powershell-c6-27/summary.json`：最终Get/runner在PowerShell7.7/Linux离线27/27通过，0真实模型/外下载，不等于Windows5.1实机。完整fixture/失败反例如需公开只保留明确合成的软件证据。
- `m62-windows-checkout-repo-final.{xml,txt}`：新增repo检出测试3通过、1.00秒。原stage3通过/0.45秒、红4失败/0.50秒各保留，均不得补签进冻结3562全量。
- `m62-final-readonly-review.{json,md}`：当前C6/controller摘要的最终只读复核，77生产文件+3依赖/许可字节不变、0新阻断；与旧review分开，不冒充实际DSH或模型验证。

最终封存后的出版static检查应单独保存实际结果，不预填未执行数量。公开HTTPS下载与最终交付CI在发布后按固定交付SHA核验，实际结果见最终交接/公开基线；不把未来结果、自身Commit或自身摘要写回包内文档造成循环重封。

## 最终封存后实际检查

- `m62-publication-sealed-final.{xml,txt}`：13项发布完整性＋3项新检出回归，实际16 passed、0 failed/errors/skipped，0.73秒；不补签进此前冻结330份Python的3562全量。
- `m62-powershell-sealed-27-summary.json` / `.txt`：对最终封存十文件、最终Get脚本的27项离线拒绝/提取检查全部通过；Linux PowerShell7.7，非Windows5.1/DSH实机，不运行诊断或模型。先前draft/C6的27项记录分别保留，不累计。
- `final-package-code-equivalence.json`：最终包135载荷、127源码与实际解包346项测试及固定Git对象逐字节一致，六份内外文档相同；测试后封存文档变化没有改变源码。
- 发布后下载和交付CI须再按实际交付SHA核验，最终交接给出结果；本目录不伪造含自身Commit的循环证明。

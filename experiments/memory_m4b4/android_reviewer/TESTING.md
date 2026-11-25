# Android 开发测试版验证记录

测试仅使用新建的模拟器、虚构开发组材料和以 TEST_ONLY 标记的临时答卷。测试应用、答卷、签名私钥均未放入交给评审者的 APK。试用者实际作答的结果仍须由本人交回。

## 自动化与格式

| 检查 | 本轮结果 |
| --- | --- |
| Android 安装包专项和四组既有评审回归 | 80 通过，0 失败，0 跳过。含新增 5 项打包边界检查。 |
| APK 签名与安装内容 | Android SDK 验证 v2、v3 签名及 4 字节对齐。正式 APK 的清单没有任何权限申请，只打入开发组 V2 单页。 |
| 材料与规则 | 与固定哈希的桌面 V2 比对 12 题、34 条证据、24 段回答及评分与 CSV 函数字节。原封存包保留。 |
| 手机尺寸浏览器流程 | 在 360 × 740 的 Chromium 测试窗口，加载签名 APK 内实际页面，通过选择、切题、刷新、编号隔离、漏填阻断、12 题逐项确认和最后主动确认。此层使用测试存储桥。 |
| 导入兼容 | 将同一份完整合成进度交给原桌面 V2。两份 CSV 均逐字节相同。既有导入工具在测试模式接受 24 行回答和 12 行题目评审，正式准入拒绝合成身份，计入真人答案为 0。 |

## 复测方法

在仓库根目录执行以下命令。第二条需要 Node.js、Playwright、JSZip 和 Chromium；指定一个尚不存在的临时目录。页面由测试驱动读取 APK，用本机请求拦截提供页面字节。

```sh
pytest -q tests/test_m4b4_android_review.py tests/test_m4b4_scenario_review.py tests/test_m4b4_natural_review.py tests/test_m4b4_quality.py tests/test_m4b4_qualification.py
node experiments/memory_m4b4/android_reviewer/tests/web_check.cjs /tmp/reviewer-synthetic
python -m experiments.memory_m4b4.natural_review_v1.verify_exports /tmp/reviewer-synthetic
```

从本目录构建独立的模拟器测试 APK。目标为干净的、专用于此项测试的 Android 模拟器。测试会自动填写合成答卷，只在测试进程内运行，不能作为真人参加评审的手段。

```sh
python build.py --sdk "$ANDROID_HOME" --keystore "$REVIEW_KEYSTORE" --password-file "$REVIEW_PASSWORD_FILE" --test-apk --synthetic-outputs /tmp/reviewer-synthetic --out /tmp/reviewer-instrumentation.apk
adb -e install -r release/NianQing-Memory-Reviewer-1.0.0-test1.apk
adb -e install -r /tmp/reviewer-instrumentation.apk
adb -e shell am instrument -w -e mode partial org.nianqing.reviewer.test/.TrialInstrumentation
adb -e shell am force-stop org.nianqing.reviewer
adb -e shell am instrument -w -e mode recover org.nianqing.reviewer.test/.TrialInstrumentation
adb -e reboot
```

等待模拟器系统完全启动并解锁，再运行 `recover`，然后依次运行 `complete`、`share` 和 `folder`。每次都应看到对应的 PASS。分享验收还应从独立测试接收应用读取结果，文件夹验收应打开文件管理器，在刚选择的位置核对 ZIP 与内部清单。系统界面测试使用英语 AOSP 文件选择器。回归测试还提供 `nativePartial`、`nativeRecover`、`nativeArchive`、`nativeExport`、`nativeFolder`，可以独立区分存储、ZIP、系统分享、文件选择和网页渲染问题。多台模拟器同时连接时请将 `-e` 换成 `-s emulator-端口`。

```sh
adb -e exec-out run-as org.nianqing.reviewer.test cat files/received.zip > /tmp/received.zip
python -m experiments.memory_m4b4.android_reviewer.verify_result /tmp/received.zip
```

最后一条由仓库根目录运行。格式核验独立于人工身份核验。卸载、清除应用数据、硬件故障及永久丢失手机等情况不能依靠同机草稿恢复。

## 手机验收

请在个人 Android 手机上用协调者提供的试用编号操作。先答一项，退出再打开，检查所选内容；再重启手机、切换编号并返回。完成后分别尝试微信或 QQ 接收一次、保存到「下载」一次，核对文件名、附件可打开且题数正确。取消分享后应能返回并再次导出。记录 Android 与 System WebView 版本、出现问题的步骤和提示；无需提供真实账号、私聊截图或整份私人文件目录。

## 本次模拟器与设备结果

| 路径 | 实际观察 |
| --- | --- |
| 首次安装与更新 | 官方 AOSP Android 14、15 x86_64 映像可通过 Android 安装服务安装 APK。Android 14 同证书覆盖安装后仍读到原部分答卷。 |
| 草稿与编号 | Android 14 原生测试写入部分答卷，拒绝过期写入版本，换编号得到独立存档。强制停止再启动、整台模拟器重启后，原选择、所在步骤与未完成状态一致。设备启动标识在重启前后不同。 |
| 完成与重复导出 | Chromium 走完全套答题及确认。Android 14 另用该合成答卷运行实际 SQLite 和 ZIP 写入，重复生成得到同一已登记结果。两类检查分别执行。 |
| 分享与保存 | Android 14 从应用的原生结果预览打开系统分享面板，选中另一应用。接收应用通过系统授予的临时 URI 权限读到 ZIP。系统文件选择器同时成功写入「下载」。两份文件均为 4,227 字节，SHA-256 相同。由接收文件重新核验四个成员、三个内容摘要，再运行原导入工具通过。 |
| 模拟器整套答题 | **未通过端到端验收。** 本机构建环境没有 KVM，采用软件 CPU 模拟。Android 14 的系统 WebView 出现 SIGTRAP，Android 15（WebView 124）在最终 APK 的首页检查超时，系统界面出现无响应。另装一个不含题库、桥接或存储的最小应用，只加载一行本地 HTML，也收到了系统的 renderer lost=true 回调。这定位到本机模拟器上的 WebView 渲染路径；真实 ARM 手机上是否有同样现象尚待验证。早期从测试进程提前结束的跨应用交接也失败过。改用独立原生结果预览并等待接收方实际读完文件后，系统分享通过。电脑 Chromium 验证不能替代 Android WebView 全流程。 |
| 真实手机 | 0 台。真实微信、QQ、邮件接收、厂商系统的安装提示、手机重启与异常退出后的实际体验，均待实机试用。断电发生在具体磁盘写入指令时的持久性没有实测。 |

本版本的验收用途是小范围安装体验。完整 Android 答题路径仍应在硬件加速模拟器或实体机上从头到尾复核后，再决定是否发给更多人。

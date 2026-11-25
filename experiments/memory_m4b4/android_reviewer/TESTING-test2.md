# 1.0.0-test2 离线加载修复与复测

## OPPO 现场问题与改动

用户在 test1 上看到 `data:text/html;charset=utf-8;base64` 页面及 `net::ERR_HTTP_RESPONSE_CODE_FAILURE`。test1 的主页面使用 `loadDataWithBaseURL`，同一个 WebViewClient 对所有交给它的请求统一返回 403，合法的首页没有受支持的本地取件路径。现场错误由用户报告，本轮没有 OPPO 真机日志。

test2 由原生 Activity 调用 `loadUrl`，只注册一个固定虚拟地址 `https://appassets.androidplatform.net/review/index.html`。命中后直接打开安装包的 `assets/review.html`，返回 HTTP 语义的 200、`text/html`、UTF-8 和 `Cache-Control: no-store`。题库、样式和脚本都在这个文件中。页面内「回看材料」可跳到同一文档的 `#history`。未知路径、主机、请求方法及子框架得到 403，安装包自身缺少文件时返回 404。拦截器始终给出本地响应，路径与文件名均不取自用户输入。

应用清单没有权限声明，保持 WebView 的 `setBlockNetworkLoads(true)`、禁止外部导航、文件访问和内容 URI 访问。内容安全策略只准许打包的脚本哈希，禁止网络连接和子框架。系统分享使用的是单独的 Android 组件，只在评审者选择时把已生成的 ZIP 授予所选接收应用临时只读权限。

## 版本与兼容

| 项目 | 核验结果 |
| --- | --- |
| 包名与版本 | `org.nianqing.reviewer`，`1.0.0-test2`，versionCode 2 |
| 新 APK SHA-256 | `7ed076d0b8a17051972596510ceb925f9ab8fee484d64a5ef372427496377a50` |
| 签名 | test1、test2 的证书 SHA-256 均为 `a2d801b527379ee709ddc131ca14a0dd22f9a4b157aa2c6bbc78edcd032d8f19`，test2 通过 Android SDK v2、v3 签名与 zipalign 校验 |
| 旧包与题库 | test1 APK 哈希保留；新旧包中的 12 题、34 条材料、24 段待评回答逐项相等。保留 V2 的评分逻辑、独立 SQLite 文件和存档格式 |
| 存储与导出 | 沿用本机独立的评审数据库和四成员 ZIP 格式。新生成包写入 test2 版本号。已经由 test1 完成并生成过的相同答卷可复用原 ZIP，保留原生成版本与时间 |

## 可复现检查

- 运行 [上一版测试说明](TESTING.md) 列出的五个 pytest 模块。此次 **82 通过，0 失败，0 跳过**，包含安装包内容、版本递增、本地入口和旧包完整性。
- 使用 `node tests/web_check.cjs 临时输出目录` 检查签名 APK 内页面。Chromium 在离线模式下通过本地请求拦截读取包内字节，走完 12 题并确认。把同一份合成进度交给原桌面 V2，两份 CSV 逐字节一致。此项使用浏览器测试桥。
- 按 [构建说明](README.md) 构建独立 instrumentation APK，传入上一步的 `--synthetic-outputs`。在本目录用 `bash tests/offline_check.sh emulator-端口 测试APK路径 全新临时目录` 重跑 Android 全流程。需要官方 SDK 的 adb 在 PATH。脚本仅接受未安装评审应用的空白模拟器；断网、安装、重启、断言或接收 ZIP 任一环节未成功都会停止。
- `routes` 模式在 Android 内运行实际 APK 的资源拦截器，核对首页和历史页锚点的响应码、类型、编码与完整资产哈希。另有 13 个拒绝用例，包括外部域、未知端口、相似地址、未知文件、查询串、非 GET、子框架与 data/file/content 地址。此层独立于渲染进程。

## Android 14 飞行模式检查

全新 x86_64 模拟器在安装前查询不到评审包。启用飞行模式、关闭 Wi-Fi 和移动数据后，系统报告 `airplane_mode_on=1`、`mobile_data=0`、`Wifi is disabled`、`Active default network: none`。随后通过 adb 本机安装 test2 和独立测试包。直接调用已安装 APK 的实际资源处理器，页面与 APK 资产字节一致，13 个拒绝用例均通过。

在页面启动测试中，测试监听器把请求原样交给实际客户端，记录了 `https://appassets.androidplatform.net/review/index.html 200 text/html`。这直接验证 WebView 在断网时确实走了 APK 的 200 响应。该模拟器随后报告 `renderer gone, didCrash=true`，系统日志为 WebView 的 CrRendererMain SIGTRAP。其整套界面答题验收失败，保留失败记录。普通 Chromium 离线答题通过不能替代这项检查。另尝试 ARM 软件模拟，Android 系统自身在启动期间反复出现 lmkd 错误，该设备未用于验收。


## 原位更新、重启与离线结果

另一台 Android 14 模拟器先核对已装版本为 test1，写入隔离的部分合成草稿。全程开飞行模式，以同一签名执行覆盖安装并核验版本已变为 test2。强制停止应用后，实际 SQLite 存档里仍有原来的一项选择、原步骤和未完成状态。重启整台模拟器后，启动标识改变；重新核实断网状态后，上述存档复核再次通过。测试未清除应用数据。

在该机把浏览器走完 12 题得到的完整合成答卷交给实际原生存储和导出路径，重复导出得到同一结果。通过 Android Sharesheet 选中独立测试应用，接收方凭临时只读授权拿到了 4,230 字节的 ZIP。清单内的版本为 `1.0.0-test2`，三项 SHA-256 复算全部一致，CSV 与进度备份逐字节匹配输入。对接收的文件运行原导入程序通过，得到 24 条回答与 12 条题目评审，正式评分接收的真人答卷为 0。此处的原生组件验证与浏览器 12 题验证分别执行。

## OPPO 验收入口

真实手机测试数量为 **0**。请保留 test1，直接覆盖安装 test2，断开网络，使用原编号先完成一项，退出、重启手机并继续。重点核对能否进入题目、回看证据、恢复已选内容，以及最终能否在系统文件夹保存一个 ZIP。正式发放仍等待真实手机及普通评审者试用。

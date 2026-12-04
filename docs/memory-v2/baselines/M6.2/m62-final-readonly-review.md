# M6.2 最终固定工具独立只读审查

固定工具 `2e43e30458592e55880ef39363fe63f6a5726b37`。本审查没有修改仓库、运行诊断/SDK、读取DSH私有parent或调用外部网络和真实模型。所读文件摘要及逐项断言见同名JSON。

结论：所声明的零请求诊断工具范围内未发现阻断问题。不是原M6根因已定位/修复，也不是DSH实机或真实连续对话验收。

## 本次精确复核

- controller最新已知Windows/Python3.12.10/SQLite3.49.1及parent缺口门统一影响summary、finished和CLI；逐源B不能绕过总体C。当前七项SDK源摘要只用于两源比较，不补签未知历史依赖。
- A/B严格跨字段核验、受信五字段、输出32KiB限制、原始类型白名单、当前环境签名匹配和D方向均可追踪；预期HTTP停止不被当作原异常。
- 静态plan及builder精确AST合同保持0请求、原37已9余28，run硬拒绝，没有force；Get只下载/核验/解压，拒绝旧付费入口。
- 实际Context/Manager/Provider/OpenAI/HTTPX保留。guard先于SDK导入和客户端构造，非转发transport无代理/挂载/环境回退；唯一BaseException信号避开普通重试。六个环境值按名读取，真实凭据不读取。
- 独立工具namespace保持哨兵身份，旧业务源不插入新工具。原parent只读与SQLiteBackup复用，五轮来源由parent核验，不seed；新attempt和原事件/认知表前后核验保持。
- 逐字节比对77份生产文件及另外3份依赖/许可证文件，均与c870原字节相同；两个冻结源码ZIP的124+99项全部匹配各自Git对象及固定SHA。
- `.gitattributes`仅固定两个精确来源map为原字节，不改变map/ZIP/SHA或安全断言。
- 直接读取本地完整JUnit确认3562 tests、0failure/error/skip。它只覆盖冻结330源码兼容性；后续出版脚本/测试及新增检出测试需另核验，不重复统计。

## 必须保留的边界

云端没有DSH原数据库，原异常仍UNKNOWN。新增原生Context路由和fail-fast是有记录的差异，未运行付费NativeBackend授权/请求预留钩子；所有A/B/C/D均不自动解锁28。Python审计不是恶意原生代码或全系统防火墙证明。setup失败可能通过专用子进程退出回收，始终C。Windows目录持久化、ACL、物理掉电和SSD实机仍未验收，生产strict与所有关闭开关不变。

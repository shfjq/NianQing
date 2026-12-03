# 已获授权的 DSH 最小方案交接材料

Windows兼容修复后，专属授权Profile显式选择 `synthetic-windows-file-sync-v1`：仅新建、精确路径绑定的M6隔离库允许缺失目录屏障。生产及普通M6默认仍strict，不使用环境变量/全局开关，不降低文件fsync、发布、来源或权限检查。此次交付先零调用实机预检，不自动启动37次真实对话。

仅供 DSH 在隔离 Windows 环境执行本次 `USER-M6-MINIMUM-DSH-20261203`。这不是通用默认配置：两份原 `profile.*.example.json` 继续默认关闭，生产开关不变，Codex 不在云端调用。

`m6-minimum-authorized.json` 无 API Key，固定37次总请求、400输出Token、flash、最小语料指纹；不授权91次推荐方案、额外探针或重试。`authorization.json` 是明确用户授权的非秘密记录，不是签名凭证或实测证据。

由交付包复制本目录的两份JSON到包根，使用[DSH交接说明](../../../docs/memory-v2/M6-DSH-handoff.md)和 `python -m experiments.memory_m6.dsh_once`，不直接运行通用 `run` 绕过一次性登记。

一次性登记只防正常操作中的误重启或并发启动；它不能抵抗手工删文件、复制整包、另一个目录/电脑使用相同授权或整盘回滚。授权37次的总范围不会因此重置。任何不确定情况先交回原记录审查，禁止自动重跑。

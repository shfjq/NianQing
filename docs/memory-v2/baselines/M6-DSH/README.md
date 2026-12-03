# M6 最小方案 DSH 交接的软件验证记录

本次只交接用户已经批准的DSH Windows实测；Codex真实模型及QQ请求均为0。授权为20聊天+17抽取、总37请求、单次400输出Token、flash、无探针/重试，91次方案没有授权。真实结果与四维质量保持 `PENDING_DSH_RESULT` / `NOT_REVIEWED`。

| 文件 | 实际范围 |
| --- | --- |
| [verification.json](verification.json) | 固定授权、实际软件测试、未验证Windows及真实质量边界 |
| [once-final.xml](once-final.xml) | 54项离线一次性入口检查：重复/并发/取消/崩溃、完整grant、固定目录、无秘密回显 |
| [native-compatibility.json](native-compatibility.json) | 5项新增原生SDK检查及原91 Provider、29 M6入口，合计125项通过 |
| [native-sandbox-attempts.json](native-sandbox-attempts.json) | 初次sandbox线程等待/超时、实际await链及在扩展权限下保留socket拒绝的验证范围；不是模型或Windows结果 |
| [tested-code.json](tested-code.json) | 本次完整回归前冻结的304份Python源码 |
| [protected-inputs.json](protected-inputs.json) | 原98份保护输入中97份不变，仅独立评估Backend增加9行无重试契约；生产/配置/Schema不变 |
| [full-final.xml](full-final.xml) / [日志](full-final.txt) | 本次完整3061通过、0失败/0跳过，706.75秒；新增59项已包含 |
| [full-runtime-diagnostics.json](full-runtime-diagnostics.json) | 原恢复夹具的首次运行只读诊断，不改变原安全门或M6模型质量结论 |

原生AstrBot4.29.4已把SDK `max_retries` 设为0。本次显式核验隔离实例，测试故意改变原生创建对象的默认值后验证恢复为0，不替换SDK/HTTPX实例；只把原HTTPX传输替为内存MockTransport。429、500、连接失败各只有一次模拟传输，startup-check零次，不把“模型调用次数”与这些替身计数混淆。

一次性本地started标记防正常操作误重复；不声称它是抗复制、抗整盘回滚或跨电脑的可信额度服务。实际API上限仍由原发送前hook控制，DSH必须遵守整个授权只能执行一次的规则。

本轮完整回归在同一固定Python3.12.16 / AstrBot4.29.4环境实际执行，**3061 passed、0 failed、0 skipped（706.75秒）**，352项在真实AstrBot框架集成目录。新增59项已包含，不与专项重复相加；304份Python前后冻结一致，Ruff/格式通过，仅原audioop警告。Windows journal目录持久化、真实DeepSeek可用性、事实/人格/自然度/记忆更新和实际usage都仍待DSH记录。

[交接说明](../../M6-DSH-handoff.md)规定Windows零调用prepare不通过就拒绝实测；不跳过fsync、不换WSL、不动生产库。DSH完成或失败都交回一个包含原始逐轮记录、SQLite/journal和控制证据的ZIP，由Codex另作结果审查。

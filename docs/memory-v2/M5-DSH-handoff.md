# M5：DSH 实机测试交接清单

本轮只准备；真实请求数 **0**。模型限定 `deepseek-flash`，Provider 限定 `nianqing-deepseek-flash`。保留生产 v0.6.0a41 / Schema 9、人格与所有既定关闭开关。API Key 只留 DSH 实机 AstrBot 配置或受保护环境变量，不复制到 Profile、Git、日志或聊天。

## 0. 先保留并核对本轮CI失败

[GitHub Actions #67](https://github.com/shfjq/NianQing/actions/runs/47056612555)在`10040c5`完整测试失败；本地终验2939通过不能代替远端通过。该次诊断及artifact上传成功，但本环境下载主机被网络策略拒绝，尚无具体失败节点。请从该运行下载`python31216-test-evidence`原ZIP（full.xml、history-recheck.xml、history-diagnostics.json等，以实际包为准），交回定位，不需要密钥或角色数据库。不要先重跑覆盖原证据；先完成这一差异验收，再考虑真实模型授权。旧14条Windows nodeid与摘要已收到，不是再次索取它们。后续追加提交仅记录CI状态，Python源码和本地冻结集合不变；由普通push自动触发的检查另看，不被解释为根因已修。

## 1. 使用完整、独立的评估源码

保留正在运行的念晴、原 evalhost、角色数据、原 M4 结果及失败记录。在新目录获取本轮交付的完整 Git 提交，保留 `docs/`、`tests/fixtures/`、实验包和封存输入；不把新文件覆盖到生产目录，不从今天最新 revision 补签旧证据。

```sh
python scripts/audit_memory_test_fixtures.py --repository <完整评估源码目录>
```

十一项均应 MATCH；缺失或变更先从可信提交补齐原字节，不重生成旧报告。此检查不验证整个 Windows 环境。[Windows 风险、14 条待归因及 Linux 控制组](M5-Windows-audit.md)必须一并阅读。

## 2. 零请求准备与对照

在仓库根目录、固定 Python 3.12 / AstrBot 4.29.4 依赖环境运行。以下示例输出目录须不存在、且在源码仓库之外；路径按实际主机替换，不粘贴配置内容。

```sh
python -m experiments.memory_m5 plan
python -m experiments.memory_m5 compare --output <仓库外全新准备目录>
```

`compare` 准备 8 个合成场景，并对同一原输入离线追加候选表达后缀。它不会请求模型，不会把 codec 编码包发给模型。也可运行 `prepare --output <新目录> --variant baseline` 或 `--variant candidate`，只准备选定变体。`--max-cases 1..8` 只选固定顺序前 N 案，不算完整八案验收。

检查 `manifest.json`、`summary.json`、`prepared/case-*.json`、`planning-analysis.json`、`candidate-planning-analysis.json` 与 `offline-style-comparison.json`：

- 完整八案应为 PREPARED_NOT_SUBMITTED / READY，raw_reply 和 final_reply 均为空，real_model_calls 为 0。
- context_turns 为 6；实际安全历史首案可为 4，其余为 6，不强补被过滤的旧轮。
- 首案实际 input.versions 同时含旧红茶 superseded、新乌龙茶 current；纠错案不能含旧错误正文。
- 每轮 turn 中的合成 fixture 与未来末轮请求必须分开；前置固定回复不算模型结果。
- 信息缺口、版本/权限失败或预算不足时，停止并保留目录；不要注入答案或改断言。

Windows 上若在 journal/目录持久化处被拒绝，不要忽略 fsync 异常或沿用未审阅补丁声称合格。保留诊断，使用已合格隔离测试环境；Windows 成功持久化仍需专门验证。不要在运行中的真实数据库上试修。

## 3. 明确 Provider 配置，只读检查

复制[默认禁调用模板](../../experiments/memory_m5/profile.example.json)到仓库外安全目录。保持 allow_calls=false、allow_cloud=false、approval_reference 与 corpus_sha256 为空。模型、Provider、六轮及预算是严格字段，不能换成 pro 或提高到 9 次/401 输出。

```sh
python -m experiments.memory_m5 check --profile <安全目录/m5.json> --astrbot-config <原AstrBot配置路径>
python -m experiments.memory_m5 startup-check --profile <安全目录/m5.json> --astrbot-config <原AstrBot配置路径>
```

check 仅解析明确指定配置；startup-check 在临时宿主中核对原生类、模型和地址，均零模型请求，不验证账户余额或连通性，不授真实调用权。第一版只支持现有 OpenAI-compatible 原生 Provider、单凭据、无未经核验额外 body/headers/显式代理；不匹配即拒绝，不换当前默认 Provider。不要把 API Key 发给 Codex，也不要上传完整 cmd_config.json。

## 4. 授权前交回的非秘密信息

选择 **一个**变体，交回实际 Provider ID/模型、准备状态、所选授权指纹、输入规划区间、当时单价及拟批准的请求数/Token 预算。完整 baseline 指纹为 `d99cabbb13d8ff452ad88241b00d38d204c8dfc2d3bf118e5df68a0aad2c2a8b`；candidate 为 `d86caa876dcd0ecd241940e0886d53e4ed5c7fa5681aa00268ca48b173064d74`。两者不能共用授权。

默认计划最多 **8 次末轮请求、每次 400 输出、合计 3200 输出 Token**，没有隐藏探测、不自动重试、也不调用 pro。完整成对 A/B 需要 16 次，当前不执行。前置合成历史不等于真实连续多轮；若目标改为连续真实多轮，先重新分配请求预算与语料，不静默增加调用。

baseline 输入约 7152（宽区间 4652–14300），candidate 约 8560（5592–17116）；均是启发式，不是 DeepSeek tokenizer 实测或账单。沿用用户 M4 未核验报价的 baseline 条件估价约 USD 0.00299、宽区间 0.00262–0.00407；不是已核实今日价格或费用上限。以新准备产物及 DSH 核价为准，实际费用仍未测。

## 5. 仅在以后获得明确授权后执行

当前不要执行下列命令。获得针对该变体、请求数和预算的明确批准后，才在对应 Profile 设置 allow_calls/allow_cloud、授权说明、完整指纹及批准的上限，再运行：

```sh
python -m experiments.memory_m5 run --profile <已授权安全Profile> --astrbot-config <原AstrBot配置路径> --output <仓库外全新运行目录>
```

run 会先用合成库离线核验所有所选场景，再加载唯一指定原生 Provider；每案在真实调用前重核实际输入，并继续沿用原权限/来源/提交门。失败或结果未知时停止，不能为补齐样本再次用同一授权开新目录；每次新运行需新的明确批准。预算是本次进程的上限，不是跨账号全局计费限额。

保留 prepared/、evaluation/、native-wire-requests.json、summary.json 与 manifest.json。wire 预留不证明服务收到或计费；真实模式 real_model_calls 可为未知，usage 缺失保持未测。原始回复仅 assistant 可见正文，不采集隐藏推理或 headers，不允许工具执行。

## 6. 结果与尚缺诊断

事实与自然度分别人工阅读：先核对人物/时间/确切证据/未知/冲突/隐私，再看表达是否自然。COMPLETED 不等于这两项通过，不以 Agent 自评充当独立人评。保存原始参数、模型返回与最终输出，不能改旧黄金答案迎合新回复。

已收到完整14条脱敏nodeid与摘要并逐项对照，参见[M5-D审计](M5-Windows-audit.md)；不要再次重复收集相同清单。仍需第7条errno9完整调用位置、第13条拒绝时序及必要原Windows返回状态/环境，以完成实机归因；不需要密钥、私人聊天或角色库。第3条已修严格截止边界，但尚未经原Windows重验。旧 CI #66 也缺可下载日志，不能仅由退出码断定与这14条同因。所有既有失败记录继续保留，不靠跳过、宽松断言或无依据重跑造绿。

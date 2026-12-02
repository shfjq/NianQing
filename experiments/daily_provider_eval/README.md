# 日常聊天独立 Provider 实验入口

基线 `9aa0384 / v0.6.0a41 / Schema 9`。本目录只准备独立实验；**真实模型未测试（NOT_RUN）**。生产执行路径不导入本实验，不改业务配置、开关或数据库，不发送 QQ，不启动自主活动。fusion/rank/compact/正式恢复保持原关闭边界。设计和证据说明见[接入方案](../../docs/memory-v2/Daily-provider-entry.md)。

所有命令在仓库根执行，使用已有 Python 3.12 / AstrBot 4.29.4 冻结环境。不要安装新服务或下载模型。以下 `/tmp/...` 为示例，请每次选取尚不存在的仓库外输出目录。

## 1. 先离线准备

无参数运行只输出安全摘要、语料指纹及下一步提示，不读模型配置/凭据、不导入 AstrBot SDK、不创建目录。显式 prepare 才生成真实上下文：

```sh
python -m experiments.daily_provider_eval prepare --output /tmp/nq-daily-provider-prepared-001
```

prepare 只建立合成资料，通过实际 MemoryStore 生成资料和精确来源记录；不读取用户模型配置或凭据、不实例化 Provider、不发请求。输出 prepared 状态不等于输入已经交给模型。prepare/run 默认全部 12 例，可用 `--max-cases N` 选择固定次序的前 1—12 例；小子集不能称为完整 12 例验收。

它会导入真实 AstrBot SDK，并在导入前选定的临时 `ASTRBOT_ROOT` 创建隔离默认文件；这不等于零文件访问。12 个 case 为四组各三种问法：`identity`、`temporal_change`、`conflict_withdrawal`、`insufficient_deleted`。每例独立临时数据库、人物和场景，种子固定回复不计作模型结果。查询关闭自动提取/情绪/自主活动/QQ/TTS、历史轮数 0、融合关闭；直接使用真实插件 chat 和 Context，不测试宿主命令分发或平台投递。

先核对材料和 `corpus_sha256`。案例不使用真实私人聊天；旧 M4-B4 三臂、严格 JSON gold 与结果保持不变，不直接复用其评分。

身份组为同群同昵称、不同稳定 actor 的饮品隔离；其余组分别核对变化/纠错、未确认说法/撤源、删除后资料不足。评审说明不提供给模型，不算独立 gold；完整 case 定义（含说明）变化会改变语料指纹，须重新核对授权。

## 2. 准备不含密钥的 Profile

在仓库外保存 `profile.json`，初始不授权调用：

```json
{
  "provider_id": "existing-chat-provider-id",
  "model": "configured-model-name",
  "api_base": "http://127.0.0.1:1234/v1",
  "deployment": "local",
  "allow_calls": false,
  "allow_cloud": false,
  "approval_reference": "",
  "corpus_sha256": "",
  "max_calls": 12,
  "max_output_tokens": 512,
  "timeout_seconds": 45
}
```

替换前三项，使其与已有 AstrBot 配置完全对应。`local` 只允许 loopback，远端服务必须声明 `cloud` 并使用 HTTPS、另行授权云端调用；Provider 名称不能证明实际地址。URL 不接受 userinfo/query/fragment，Provider ID 和模型名使用明确 ASCII 标识。第一版只支持原生 `openai_chat_completion` 的 OpenAI 兼容接口，其他类型拒绝执行，不自动回退。

Profile 禁止 key/token 字段。凭据只保留在用户原有 AstrBot 配置或受保护环境中；不要复制进新 Profile、输出、聊天或 Git。入口只读用户显式提供的配置路径，不搜索默认配置，不写回源文件。

选定配置使用原 `key` 数组，至多一个凭据；本地服务可明确无密钥，云端须非空。数组条目 `$VAR` 或 `${VAR}` 只解析所选配置显式引用的环境变量，这是实验解析规则，不是 AstrBot 通用原生插值。选定 Provider/source 须已启用；多密钥、额外 body/headers、显式代理及未取得资格的高级选项拒绝使用。

## 3. 只读配置检查

```sh
python -m experiments.daily_provider_eval check \
  --profile /tmp/profile.json \
  --astrbot-config /user/existing/cmd_config.json
```

check 不导入 AstrBot SDK、不实例化 Provider、不请求模型；只检查明确选定配置及限制。成功状态 `CONFIGURATION_CHECKED_NOT_TESTED`，`profile_allows_calls` 只表示 Profile 中的允许意图，不表示已调用或取得生产授权。它不证明服务可达、密钥有效、账户余额、本地服务真实部署或模型质量。缺失、重复或不匹配的 Provider/model/api_base 安全拒绝，不换到其他 Provider。

## 4. 之后获得授权才运行

本轮未执行本步骤。先审阅准备材料，再在 Profile 中填写对应 `corpus_sha256`、`approval_reference`，将 `allow_calls` 设为 `true`；云端还须 `deployment="cloud"` 及 `allow_cloud=true`。最多 12 次逻辑模型调用、每次最多 1024 输出 Token、超时最多 120 秒，实际默认值见示例。所选案例数超过授权预算时拒绝运行。

```sh
python -m experiments.daily_provider_eval run \
  --profile /tmp/profile.json \
  --astrbot-config /user/existing/cmd_config.json \
  --output /tmp/nq-daily-provider-run-001
```

run 使用隔离的临时 AstrBot 根目录，仅加载选定 Provider，抑制可能含密钥前缀/原始 response 的日志。合成插件实例在临时目录初始化并结束，不启动用户宿主、平台或 MCP，不执行工具调用，不向生产记忆提交实验回复。逻辑调用与 wire attempt 分开计数；请求前 hook 每 case 只允许一次经目的地/模型/输出预算校验的 attempt，总数不超过 `max_calls`，原生恢复或重试不会绕过。attempt 不证明服务收到或计费，原生 usage 缺失时保持未测。

输出必须是新建的仓库外目录。每 case 以原子方式写入权限 `0600` 的记录，区分离线准备、实际提交、原始可见回复与最终文本，并保留实际参数、真实 MemoryStore 来源/版本及人工 `facts`、`naturalness` 未评状态。完整原始回复仅指 assistant 可见正文，不收隐藏 reasoning、raw_completion、headers 或凭据。失败只记录固定错误类别；复跑使用新目录，不能用新结果覆盖失败证据。

目录权限 `0700`，逐例文件名 `case-<id>.json`。重点查看 `input.actual_llm_kwargs`、`input.submission_status`、准确读取回执/版本/source event、`raw_reply` 和 `final_reply`。离线状态 `PREPARED_NOT_SUBMITTED`、调用中 `IN_FLIGHT`、返回 `PROVIDER_RETURNED`、结束 `COMPLETED` 与 `FAILED/INTERRUPTED` 分列；失败后其余案例为 `NOT_RUN_AFTER_FAILURE`。`review.facts` 和 `review.naturalness` 初始 `NOT_REVIEWED`，`COMPLETED` 不是质量通过。

汇总 `execution_kind=not_run/test_double/real_provider`。离线/替身的 `real_model_calls=0`，真实模式为未知 `null`；`wire_request_attempts` 仅为发送前 hook 预留数，`responses_received` 为后端收到的响应数，都不能冒充服务实际执行次数。harness 用 `ATTEMPTED_UNVERIFIED`，CLI 后端汇总用 `ATTEMPTED_UNREVIEWED`，中断后有 attempt 可为 `OUTCOME_UNKNOWN`，尚未尝试为 `NOT_RUN`，没有质量通过状态。

插件参数与后端固定 `temperature=0`、`request_max_retries=1`、Profile 输出预算及单次超时分开核对。wire payload 才是请求门所见的实际序列化请求，`actual_llm_kwargs` 不是完整 HTTP 请求；headers 不保存。`summary.json` 含汇总及 `inference_overrides`，`manifest.json` 含状态和产物指纹，真实模式的请求预留另存 `native-wire-requests.json`。`actual_cost` 始终未测 `null`。

人工阅读真实回复后分别填写事实遵循和自然度，不能将关键词命中、替身输出或模型自评分当作独立验收。入口专项 **85 passed，0 failed，0 errors，0 skipped，18.93 秒**，JUnit：`/tmp/nianqing-daily-provider-entry-tests-20261202.xml`；Ruff 检查通过。包含 8 项 CLI、2 项原生 AstrBot/OpenAI 链配 `httpx.MockTransport` 检查，以及配置/授权/请求门和隔离 harness；全部为准备或 `TEST_DOUBLE_ONLY`，真实 API/服务调用 0。真实模型质量、服务兼容、真实 QQ、真实 Token/费用和人工自然度成绩均未测。

专项复现：

```sh
uv run --frozen --extra integration pytest -q tests/test_daily_provider_entry.py
```

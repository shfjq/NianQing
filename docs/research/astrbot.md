# AstrBot 官方能力调查

调查日期：2026-11-04。这里只记录已读取的官方文档和源码；QQ 账号、DeepSeek 云端调用和 Windows 平台仍需单独验收。

## 固定兼容基线

- 官方项目：[AstrBotDevs/AstrBot](https://github.com/AstrBotDevs/AstrBot)。
- GitHub `releases/latest` 当日重定向至稳定版 [v4.29.4](https://github.com/AstrBotDevs/AstrBot/releases/tag/v4.29.4)。
- 对应提交：`61335414433db721b3f7ecc93f90deafe0a59d78`。
- `pyproject.toml` 声明 Python `>=3.12`，许可证 `AGPL-3.0-or-later`。
- 本项目通过 `integration` extra 固定 `astrbot==4.29.4`；安装依赖由 `uv.lock` 固定。
- 官方文档源码：[AstrBotDevs/AstrBot-docs](https://github.com/AstrBotDevs/AstrBot-docs)，调查提交 `b19f604b380e7a9f2545a668aa1d3aa0168ee4d9`。阅读该官方源仓库，不需要增加文档网站的网络权限。

## 复用决定

| 能力 | 官方依据 | 念晴的决定 |
|---|---|---|
| 插件加载 | `astrbot/core/star/base.py`、`star_manager.py`；文档 `zh/dev/star/guides/simple.md` | `main.py` 中继承 `Star`，自动注册；不用已废弃的 `@register` 装饰器 |
| 生命周期 | `Star.initialize()` / `Star.terminate()` | 数据库初始化、启动恢复与安全关闭都在生命周期内完成 |
| 配置管理 | `_conf_schema.json`；文档 `zh/dev/star/guides/plugin-config.md` | 用原生管理界面，配置经 Pydantic 二次校验；不新建管理服务器 |
| 模型选择 | `Context.get_current_chat_provider_id(umo)` | 默认沿用消息场景绑定的 Provider，也允许指定已配置的 Provider ID |
| 模型调用 | `Context.llm_generate()`；文档 `zh/dev/star/guides/ai.md` | 不编写通用 DeepSeek 客户端，不收集或保存 Provider 密钥 |
| 消息与命令 | `filter.command()`、`AstrMessageEvent`；`CommandFilter.GreedyStr` | 使用框架解析、消息链和结果；保留带空格的完整问题 |
| 持久数据路径 | `StarTools.get_data_dir()`；`astrbot/core/utils/astrbot_path.py` | 存入 `data/plugin_data/astrbot_plugin_nianqing/`；相对自定义路径以该目录为基准 |
| 人格、上下文、知识库 | `Context.persona_manager`、`conversation_manager`、`kb_manager` | P1 仅建立人格配置和无跨场景历史的基础调用；P2 设计长期记忆适配层时再整合，避免重复摘要系统 |
| Agent 与工具 | `Context.tool_loop_agent()`、`ToolSet` | 后续按权限显式接入；P1 不提供模型可执行的工具 |
| 自主活动调度 | `Context.cron_manager`、`astrbot/core/cron/manager.py` 已有 APScheduler | P4 优先复用原生统一调度，不再引入竞争心跳 |
| QQ 接入 | 官方 `aiocqhttp` 平台适配器及 OneBot 消息事件 | 由 AstrBot 对接 NapCat；真实账号操作需要 P5 独立验收，不能用本地模型测试冒充 QQ 验收 |

## 插件与模型合约

正式加载器会读取 `metadata.yaml`、检查 `astrbot_version`、根据 `_conf_schema.json` 生成插件配置、实例化插件、绑定事件 handler，并调用 `initialize()`。`terminate()` 在禁用和重载时释放资源。插件可声明支持 `aiocqhttp` 平台。

新的 Provider 调用入口为：

```python
provider_id = await context.get_current_chat_provider_id(event.unified_msg_origin)
response = await context.llm_generate(
    chat_provider_id=provider_id,
    prompt=question,
    system_prompt=character_prompt,
)
text = response.completion_text
```

`llm_generate()` 不自动执行工具。它会查找 Provider 并验证其为官方 `Provider` 子类；模型返回的文本不具备数据库或 QQ 操作权限。

## 可重现的集成验收

从仓库根执行：

```bash
uv sync --extra integration --frozen
uv run --extra integration --frozen pytest tests/integration -q
```

集成测试导入安装的真实 AstrBot 4.29.4，使用官方 `PluginManager`、`Context.llm_generate()`、`AstrMessageEvent` 和 `CommandFilter`，验证配置注入、加载、命令多词解析、Provider 选择、错误处理、群/私聊隔离以及重载。额外使用真实 `PipelineScheduler` 调度 `WakingCheckStage`、`ProcessStage` 和 `RespondStage`，断言私聊与群聊命令各交付一次，重复事件不再交付。访问控制、内容检查、限流等其他框架阶段未纳入这组命令到回复的管线测试。模型边界使用确定性本地 `Provider` 子类，平台发送边界由事件子类捕获，不消耗付费 API，也不发送 QQ 消息。

这条真实管线验证发现并修复了一个加载测试无法发现的问题：在 `yield event.plain_result(...)` 之前调用 `event.stop_event()` 会使调度器跳过发送阶段。插件需要在结果交付、生成器恢复后停止传播；用当前版本的 `event.should_call_llm(True)` 抑制默认 Agent 重复回答（该字段命名反直觉，测试固定其实际行为）。

测试在临时 `ASTRBOT_ROOT` 中初始化真实框架数据库，复制必要插件文件，不复制 `.git`、`.venv` 或用户数据。关闭官方 Metrics，不启动公网管理端口。默认仅安装开发依赖时，缺少 AstrBot 的集成测试会明确跳过；完整验收命令必须安装 extra 并实际执行全部集成测试。

这些测试不能证明 DeepSeek 服务可用、NapCat 已登录、QQ 消息实际送达或 Windows 便携运行正常。对应外部联调保持待验收状态。

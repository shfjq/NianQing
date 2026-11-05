# P6.1 工具选型与原生接口

日期：2026-11-05。范围仅为技术取舍和统一工具权限基础；本轮不安装、启用或调用外部图片、语音、搜索服务，不实现 P6.2—P6.6。

复用 [既有组件调查](components.md)，不重新克隆和重复核查已经确认的候选。宿主继续固定 AstrBot 4.29.4（AGPL-3.0-or-later）；没有新 LLM 客户端、协议客户端、记忆库或调度器。

| 能力 | 优先方案 | 本轮结论及后续条件 |
| --- | --- | --- |
| 图片理解 | AstrBot 官方多模态 Provider，`Context.llm_generate(image_urls=...)` | 后续按 Provider 能力接入真实已获取图片；本轮不下载、分析图片 |
| 表情资源 | 已核实的 meme_manager 5.3.4 / MIT | 复用既有调查；以后先验证授权导入与资源隔离，不启用云同步或第二套自动发送 |
| 语音 | 宿主 `TTSProvider` / `STTProvider` | 官方 Provider 已有多种后端；后续核对音色授权、费用和实际结果，本轮不合成或识别 |
| 搜索/阅读 | AstrBot 内置 `web_search_tools.py` 的已配置工具 | 已有 Tavily、Brave、Bocha、Exa、DeepSeek 等适配；服务可能收费，需宿主配置与独立授权，不重复造搜索客户端 |
| 图片生成 | 官方兼容 Provider 或已登记的 gpt_image 候选 | gpt_image 所在合集许可正文仍未确认，保留候选，不复制代码、不安装；费用与生成接口留后续验收 |

## 最小原生调用合同

源码复核范围为已固定的 `core/star/context.py`、`core/provider/func_tool_manager.py`、`core/astr_agent_tool_exec.py`、`core/astr_agent_context.py` 和 `core/tools/web_search_tools.py`。

1. `context.get_llm_tool_manager().get_full_tool_set().get_tool(name)` 取得宿主注册工具。返回的权限代理会保留 WebUI 的 member/admin 限制；不能绕过代理直接调用 `func_list` 中的原 handler。
2. 核对准确工具名、活动状态及念晴自己的显式允许范围。普通已注册工具默认并不意味着允许念晴调用；宿主禁止也不能被念晴配置覆盖。
3. 使用真实事件创建 `AstrAgentContext(context=context, event=event)`，再包装为同模块的 `AgentContextWrapper`。通过官方 `FunctionToolExecutor.execute(tool, run_context, **arguments)` 消费异步生成器，沿用宿主工具行为与权限检查。
4. 异步生成器本身不是另一个 Agent 调度器。后续需要完整模型工具循环时，优先接 `Context.tool_loop_agent`，在调用边界经过念晴权限与预算，不将所有宿主工具自动暴露给模型。
5. 内置工具另有自身权限与配置检查，`get_builtin_tool(工具类型)` 不等于已获使用许可；本轮不自动注册、激活任何内置网络或系统工具。后台任务及 handoff 等脱离有界执行的类型也不默认接入。

官方 TTS/STT 选择入口为 `get_using_tts_provider_async(umo)` 与 `get_using_stt_provider_async(umo)`，均复用会话 Provider。检索、生成或模型输出只有在实际成功取回并核验后才可能形成知识/作品记忆；本轮统一接口的结果不自动升级为真实事实。

## 下一阶段入口与停止点

后续仅在新的明确任务中选择一个具体能力，注册受信工具描述及输入校验，绑定官方已配置工具；先验证权限拒绝、失败/超时、预算、来源和隐私边界，再接 P4 候选与实际内容流程。P2—P5 已有调度、数据权威与 QQ 权限继续保留。

本轮不接入图片下载/发送、TTS/STT、网页搜索、自动学习、绘画或任何真实 QQ 操作；不启动后台活动，不开发便携启动器。P6.1 完成并提交后停止，等待下一次指令。

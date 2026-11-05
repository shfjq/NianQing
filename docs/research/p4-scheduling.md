# P4 原生调度与 Agent 接口核实

核实日期：2026-11-05。继续固定 AstrBot 4.29.4、Python 3.12；本次不引入新的调度依赖。

## 复用范围与许可证

- AstrBot 4.29.4 为 AGPL-3.0-or-later，与项目许可证一致。直接阅读 `astrbot/core/cron/manager.py`、`astrbot/core/core_lifecycle.py` 与 `astrbot/core/star/context.py`，并通过已安装的真实框架集成测试验证。
- AstrBot 已依赖 APScheduler；锁文件实际版本 3.11.3，MIT。本项目使用 `context.cron_manager.scheduler` 已有的 AsyncIOScheduler，不创建第二个 scheduler、轮询线程或无限 heartbeat。
- 规划模型继续通过 AstrBot 官方 `Context.llm_generate` 和已配置 Provider 调用，不创建独立 LLM 客户端。规划仅产生候选数据；P4 执行器负责校验和白名单执行，不将模型输出直接交给 Agent 调用任意工具。

源码依据：[CronJobManager](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.4/astrbot/core/cron/manager.py)、[核心生命周期](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.4/astrbot/core/core_lifecycle.py)、[Context](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.4/astrbot/core/star/context.py)。

## 实际 API 与取舍

`CronJobManager.add_basic_job` 适合 cron 表达式，自动生成 job ID，并将配置写入 AstrBot cron 表。其内部 `add_job` 固定 misfire 宽限，未公开 coalesce、max_instances 或固定 ID 参数。P4 需要明确控制这些边界，因而在同一个公开 scheduler 上注册一个插件回调：

- 固定 ID `astrbot_plugin_nianqing:activity`，reload 使用 `replace_existing=True`，防止注册重复。
- interval 触发；`coalesce=True`、`max_instances=1`、有限 `misfire_grace_time`，控制同一进程调度拥塞。
- 下次执行时间始终为当前 UTC 加配置间隔。任务本身由 P4 SQLite 状态持久化，调度回调不写入 AstrBot 持久任务表，重启不会补跑停机期间的 interval。
- 插件初始化可以在 scheduler 尚未启动时添加 pending job；启动由 AstrBot 核心生命周期统一完成。插件不调用 scheduler.start/shutdown。
- 插件终止只移除自己的固定 job，然后关闭业务服务，不清理其他插件任务。
- 缺少 CronJobManager 时，只保留事件入口和内部状态服务，明确记录未启用原生定时唤醒；不得声称已有无人聊天时的定时活动。

调度只负责唤醒。权限、预算、急停、幂等、过期和目标状态以项目 SQLite 中 P4 数据为准，不能依赖内存 scheduler job 代替业务持久化。

## 真实框架验证边界

集成 fixture 构造真实 CronJobManager、官方 Context 和 PluginManager，启动管理器已有 scheduler。测试通过将已注册 job 的 `next_run_time` 调整到当前时间，等待 APScheduler 的真实执行事件，再检查持久化活动结果；这一过程没有注入聊天消息，也不是直接调用 wake 冒充定时执行。

本地测试 Provider 只替换模型网络边界，继续经过官方 Context 解析接口。验证不启动 QQ、HTTP 面板、真实 DeepSeek、网页搜索或外部消息发送，不代表这些环境已验收。

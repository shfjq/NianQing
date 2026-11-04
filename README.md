# 念晴（NianQing）

念晴是从零开发的 **AstrBot 插件**，目标是具有长期记忆、稳定人格、持续情绪、多维关系和自主成长能力的 AI 角色系统。插件名不限制角色名。当前代码进入 **P2 长期记忆、三层人格与有限上下文**；P3—P8 保留在路线图中，未提前开发便携启动器。

## 当前能力

- 显式 `/念晴 内容`（别名 `/nianqing`）调用 AstrBot Provider，相关授权记忆、人格和有限历史实际参与模型请求。
- 稳定平台、账号与用户 ID 关联人物；同 QQ 跨群属于同一人物，私聊和各群权限分别隔离。
- 一个 SQLite 权威库，使用 FTS5/BM25 和 jieba 检索，保存来源引用、可信度和收到陈述的 UTC 事件时间。
- 自动提取明确陈述，支持去重、同槽更新、纠正、删除、显式共享及带来源依赖的合并摘要。
- 持久三层人格：配置管理稳定核心，有证据约束的服务接口管理慢变与短期层。
- 消息去重、异常处理、重载恢复、基础审计与 SQLite 在线备份开发接口。

普通消息不会自动接管；命令仍需满足 AstrBot 唤醒规则。检索是词法匹配与有限近期回退，没有 Embedding 服务，不保证任意改写都可语义命中。人格变更接口不是已经完成的自主成长循环或完整管理界面。

## 使用

目标为 **Python 3.12、AstrBot 4.29.4、念晴 v0.2.0**。兼容声明 `>=4.29.4,<4.30.0`，实际验证范围见[项目进度](PROGRESS.md)。

1. 按[部署说明](docs/deployment.md)安装对应版本并启用插件。
2. 在 AstrBot 原生配置中设置 Provider，可优先使用 DeepSeek；密钥只填宿主受保护配置，不填入念晴字段、仓库或聊天。
3. 设置角色名称、背景、性格、核心价值及原则；`provider_id` 留空使用当前会话 Provider。
4. 发送 `/念晴 我喜欢喝绿茶。`，再问 `/念晴 我喜欢喝什么？`，检查实际记忆联动。

| 命令内容（接在 `/念晴` 后） | 作用 |
| --- | --- |
| `记忆 列表` | 查看当前人物、当前场景有权访问的记忆及 ID |
| `记忆 纠正 ID 新内容` | 纠正并清理失效摘要和相关上下文 |
| `记忆 删除 ID` | 删除记忆及派生内容、相关人格证据和上下文 |
| `记忆 共享 ID` / `记忆 取消共享 ID` | 允许/撤销同一人物跨场景使用，不是向所有群成员公开 |
| `记忆 总结 ID1 ID2` | 合并 2—8 个来源引用；`合并` 同义，不额外调用模型概括 |
| `人格 查看` | 查看核心及当前场景有权看到的经历人格字段 |

P0、P1 基线已推送至同一仓库 `main`（`2155f94`）。P2 的提交与推送状态以[阶段进度](PROGRESS.md)为准；不要将已同步 P1 当作已同步 P2。

## 上下文、成本与隐私

默认每轮最多召回 6 条记忆，保留同一人物、同一场景最近 6 轮且合计不超过 8000 字的历史。字数预算不是精确 Token 计费上限。`automatic_extraction=false` 关闭新记忆自动提取，已有记忆与有限历史仍可使用。

自动提取开启时，成功生成回复后至多额外调用一次 Provider，抽取最多等待 10 秒，失败回退保守规则。只使用用户当轮原文引用，不从助手输出建立事实，不将推测、虚构或角色扮演当作真实经历。用户陈述及可信度不表示外部事实已独立核实。

数据库默认位于 `data/plugin_data/astrbot_plugin_nianqing/nianqing.sqlite3`，支持相对/绝对目录。**P2 记忆和有限对话会保存敏感正文与模型回复；基础审计仍不保存正文、密钥或隐藏推理。** 保护目录和备份，运行中不要只复制 SQLite 主文件。

删除与纠正处理活动库的索引、派生摘要、相关人格证据和历史，不会自动擦除离线备份。恢复旧备份可能恢复已删除内容，须重新执行删除并重新验收。P7 完整管理恢复尚未实现。记录“文本已生成”不等于 QQ 已确认送达。

## 开发验证

在仓库根目录执行：

```bash
uv sync --frozen --extra integration
uv run --frozen --extra integration pytest -q
uv run --frozen --extra integration ruff check .
uv run --frozen --extra integration ruff format --check .
```

`integration` 安装固定真实 AstrBot；未安装时集成测试显式跳过，不能据此认定兼容验证完成。本地 Provider、平台发送捕获器与真实 QQ/DeepSeek 分开报告，结果见[项目进度](PROGRESS.md)。

## 项目资料

- [原始任务书](docs/requirements-v1-pasted.txt)与[正式 P2 补充和验收续文](docs/requirements-supplement-p2.md)
- [完整路线图](docs/roadmap.md)、[架构](docs/architecture.md)、[验收计划](docs/acceptance.md)
- [AstrBot 调查](docs/research/astrbot.md)、[候选评估](docs/research/components.md)、[P2 LivingMemory 复核](docs/research/p2-memory.md)
- [部署与排障](docs/deployment.md)、[阶段进度](PROGRESS.md)

## 许可证

本项目采用 [AGPL-3.0-or-later](LICENSE)，与宿主许可方向兼容。候选只调查和针对性测试，当前未复制代码或启用第二个记忆实例；后续复用须继续核实许可和兼容性。

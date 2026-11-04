# 念晴（NianQing）

念晴是一个从零开发的 **AstrBot 插件**，目标是构建具有长期记忆、稳定人格、持续情绪、多维关系和自主成长能力的 AI 角色系统。插件名称不限制角色名称。当前交付范围是 **P0 技术调查和 P1 最小插件**；后续功能按阶段实现，尚不提供 Windows 便携启动器。

## 当前能力

- 在 AstrBot 中加载插件、读取并校验原生插件配置。
- 使用 `/念晴 想说的话`（别名 `/nianqing`）进行单轮文本交互，调用 AstrBot 已配置的聊天 Provider。
- 配置角色名称、背景、性格、Provider、数据目录、超时和输入长度。
- 使用 SQLite 保存配置快照、运行记录、事件去重状态和基础审计；重启不重放旧消息。
- 对超时、异常或不合法模型结果给出明确反馈，不自动重试。

当前不会自动接管普通私聊；群内命令还需要满足 AstrBot 的唤醒规则。每次模型调用使用空会话上下文（`contexts=[]`），因此**没有多轮上下文或长期记忆**。三层人格、情绪、关系、自主活动、QQ 高影响操作和多模态仍在后续路线图中。

## 使用

目标环境为 **Python 3.12、AstrBot 4.29.4**。插件当前声明的 AstrBot 范围为 `>=4.29.4,<4.30.0`，实际验证版本及限制见[项目进度](PROGRESS.md)。

1. 按[部署说明](docs/deployment.md)将当前代码安装到 AstrBot 插件目录，安装依赖并启用插件。
2. 在 AstrBot 原生模型配置中设置聊天 Provider，可优先选择 DeepSeek。密钥只填在 AstrBot 的受保护配置中，不填入本仓库、聊天或念晴配置。
3. 在念晴插件配置中设置角色信息。`provider_id` 留空使用当前会话 Provider，也可填写已有 Provider 的 ID。
4. 发送 `/念晴 请用一句话介绍你自己。`。群聊需按宿主设置添加唤醒前缀或采用其支持的唤醒方式。

本次工作区代码尚未推送到远端，直接克隆远端 `main` 可能仍得到初始空项目。当前部署请复制工作区版本；合并发布后再从远端安装，详见部署说明。

## 开发验证

在仓库根目录运行：

```bash
uv sync --frozen --extra integration
uv run --frozen --extra integration pytest -q
uv run --frozen --extra integration ruff check .
uv run --frozen --extra integration ruff format --check .
```

`integration` 安装固定版本的真实 AstrBot，供插件加载、配置、命令及 Provider 接口集成检查使用。未安装该额外依赖时，集成测试会显式跳过；跳过不能视为兼容验证完成。真实 QQ、NapCat 登录和真实模型服务需要另行验收，测试适配器不能代替这些结果。具体执行证据以[项目进度](PROGRESS.md)为准。

## 数据与边界

标准部署中，默认数据库为 AstrBot 根目录下的 `data/plugin_data/astrbot_plugin_nianqing/nianqing.sqlite3`。`data_path` 留空使用默认目录，填写相对路径时以该插件数据目录为基准，也支持绝对路径。迁移前关闭插件并备份完整目录；不要在运行时只复制 SQLite 主文件。

数据库保存必要的场景和人物标识，不保存消息正文、模型回复正文或密钥。它仍包含敏感标识，应保护数据目录和备份。P1 审计记录的是模型文本是否生成，不能证明 QQ 已收到消息；重复事件被抑制也不等于外部消息“恰好发送一次”。运行中一致备份已有开发接口，完整管理、恢复界面及保留策略在 P7 实现。

## 项目资料

- [用户任务书原文](docs/requirements-v1-pasted.txt)：附件在第十二章“场景 A”中途截断，未收到的部分尚待补充。
- [需求追踪与 P0—P8 路线图](docs/roadmap.md)
- [架构与隐私边界](docs/architecture.md)
- [测试验收计划](docs/acceptance.md)
- [AstrBot 技术调查](docs/research/astrbot.md)与[候选开源组件评估](docs/research/components.md)
- [部署与排障](docs/deployment.md)及[当前进度](PROGRESS.md)

## 许可证

本项目采用 [AGPL-3.0-or-later](LICENSE)，与 AstrBot 宿主的许可方向兼容。候选插件仅作技术调查，当前未复制其代码；后续复用须逐项核实许可证与兼容性。

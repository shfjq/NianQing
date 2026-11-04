# P2 长期记忆与人格选型复核

调查日期：2026-11-04（Asia/Shanghai）。本次在 P0 静态调查基础上读取真实候选源码并执行针对性测试，目的是决定可复用边界，不把候选单元测试当成 QQ 或完整插件兼容验收。

## 1. LivingMemory 的真实版本与维护证据

来源：[lxfight-s-Astrbot-Plugins/astrbot_plugin_livingmemory](https://github.com/lxfight-s-Astrbot-Plugins/astrbot_plugin_livingmemory)。

本地 HEAD 与此次 `git ls-remote origin HEAD` 一致，均为 `9baad49689a4cdc4ef289d0d3ebcf9178140a6b2`。`metadata.yaml` 标识 **2.9.0**；最近提交时间为 **2026-11-03 11:42:52 +08:00**。有持续维护、发布及大量测试，不能视为已经停止维护。

许可证正文为 **GNU AGPL v3**，与念晴选定的 AGPL 许可路线兼容；若将来复制或修改其代码，须保留相应许可、署名和源代码义务。本次只调查和测试，没有复制候选代码，没有安装、启用第二个记忆插件。

其 `metadata.yaml` 没有 `astrbot_version` 范围。README 的管理视图版本要求不能代替完整运行兼容声明。本次能够在现有 Python 3.12 / AstrBot 4.29.4 依赖环境中导入并执行部分能力测试，但没有在真实 QQ、Embedding 服务上完成整套插件初始化和长期运行验收。

## 2. 核查到的能力及复用成本

以下路径均固定到上述提交，可用 GitHub 的 `blob/<SHA>/<路径>` 复查。

| 实际源码 | 已有能力 | 对念晴的适配判断 |
| --- | --- | --- |
| `core/managers/memory_engine.py`、`memory_engine_crud.py` | 统一增删改查、访问统计、重建、原文来源、替换和去重 | 能力完整，但不是独立发布的轻量库；引擎构造和写入依赖 AstrBot `FaissVecDB` 的 documents 存储、向量检索、BM25、原子和可选图谱组件 |
| `core/plugin_initializer.py`、`plugin_initializer_finalize.py` | Provider 就绪检查、后台重试、向量库和索引初始化 | 正常插件初始化要求 **Embedding Provider 和聊天 Provider**；没有 Embedding 时进入未就绪/重试，不能把搜索回退理解为完整插件无需 Embedding |
| `core/memory_scope.py` | session/user/global 模式、适配器边界、身份别名、隔离会话和访问白名单 | session 模式有实用边界；user 模式会让同人在私聊和群聊使用同一记忆 scope，global 模式扩大共享。念晴需要将稳定身份、来源场景和授权共享分别建模，不能直接开启 user/global 以实现跨群识人 |
| `core/memory_scope.py:resolve_event_identity()` | 平台 ID、用户 ID、昵称/别名和会话回退 | 支持人工别名，但存在昵称回退。念晴的身份主键应使用稳定平台/账号/用户 ID，不能以昵称缺省匹配或自动合并人物 |
| `storage/atom_store.py`、`core/models/memory_atom.py` | SQLite 记忆原子、类别、可信度、事件时间、生命周期、FTS | 相对独立，但仍是插件内部存储，依赖其 parent memory、作用域上下文和模型；缺少念晴需要的独立 actor/场景/共享授权及派生删除合约，直接采用要改写接口和迁移 |
| `core/retrieval/bm25_retriever.py`、`processors/text_processor.py` | SQLite FTS5/BM25、jieba 分词、中文二元组补充与 scope 条件 | 证明小规模记忆不必先部署外部向量服务。念晴采用成熟 SQLite FTS5 和 jieba 能力，保留单库事务，不另写向量数据库或通用搜索引擎 |
| `core/managers/memory_engine_write_ops.py` | 查询缓存带 scope、persona、adapter 和 generation；写入清缓存 | 是可借鉴的失效策略；念晴 P2 可以先不使用跨请求检索缓存，减少删除后的残留路径 |
| `core/managers/consolidation_manager.py` | 同场景整合、来源 ID、旧记录归档或删除 | 记忆总结已有完整实现，但 `consolidated_from` 溯源并不自动提供删除来源时级联删除摘要的保证，见下节 |

因此，直接挂接整个 LivingMemory 并非简单适配几行调用：会额外引入独立数据库/FAISS 文件、Embedding 配置、反思与衰减调度、缓存和独立插件初始化。与念晴并行写两套记忆会产生权威来源冲突。复制其内部引擎后再重写权限与删除语义，也不比使用现有 SQLite 接口做小范围领域适配更稳妥。

## 3. 删除与派生摘要的核验结果

已经核实其正常删除会维护 BM25、向量 documents、原文来源以及查询缓存，不能笼统说它“没有删除能力”。但其当前合约和本次用户要求仍有差距：

1. `MemoryEngineCrudMixin.delete_memory()` 先删除主索引与原文，随后分别删除图谱和原子。图谱/原子删除抛错会被记录，函数仍可能返回主删除成功。跨存储部分失败不等于所有派生数据已经清空。
2. `MemoryConsolidationManager._consolidate_group()` 把来源 ID 写入摘要 metadata 的 `consolidated_from`。本次全仓搜索发现其他使用点为展示、统计和测试；单条 `delete_memory(source_id)` 没有遍历反向摘要依赖的逻辑。
3. 通过真实 `MemoryEngine` 配合上游 `_FakeFaissDB` 进行可控验证：插入来源记忆和 `consolidated_from=[source_id]` 的派生摘要，模拟图谱/原子删除故障。返回结果为：

```json
{
  "source_delete_returned_success": true,
  "source_gone": true,
  "derived_summary_still_present": true,
  "graph_delete_attempts": 1,
  "atom_delete_attempts": 1
}
```

这证明的是该合约在此受控场景下的行为，不是宣称所有部署都会发生泄漏，也不是完整安全审计。要满足念晴“删除后不能从索引、缓存、上下文、生成摘要再次召回”，需要显式管理派生依赖及失败事务，不能把候选的单条删除成功直接当作验收通过。

## 4. 已执行的候选测试

从固定候选源码目录运行：

```bash
/workspace/NianQing/.venv/bin/pytest \
  tests/test_memory_scope.py \
  tests/test_memory_forget_tool.py \
  tests/test_consolidation_manager.py \
  tests/test_memory_dedup.py \
  tests/test_memory_engine.py -q
```

结果：**122 passed，0 skipped，1 条 AstrBot 上游 audioop 弃用警告，3.67 秒**。pytest-asyncio 同时提示候选测试未设置默认 fixture loop scope。

这些测试使用真实候选业务代码、SQLite，以及候选自己的可控 Faiss/Provider 边界。测试夹具可以在依赖不可导入时安装桩；因此此计数只作为候选单元能力证据，不能代替念晴的真实 AstrBot 加载和发送管线测试。

上述额外删除边界脚本成功退出，位于本次调研目录 `/workspace/research/p2-validation/check_livingmemory.py`。调研目录不属于插件运行依赖，也不随插件分发；关键源码路径、条件及观测已记录在本文，便于独立复查。

## 5. AstrBot 原生能力的复用边界

宿主固定到 AstrBot 4.29.4，提交 `61335414433db721b3f7ecc93f90deafe0a59d78`。继续复用宿主 Provider、消息事件、配置和生命周期，不另建 DeepSeek 客户端或完整管理后台。

### Provider 与消息格式

`Context.llm_generate()` 直接调用正式 Provider；`Provider.text_chat()` 接受 `list[Message]` 或 OpenAI 格式字典。`astrbot.core.agent.message` 提供 `Message`、`UserMessageSegment`、`AssistantMessageSegment`，正式 Provider 的 `_ensure_message_to_dicts()` 会完成格式转换。念晴的有限上下文采用这些结构及宿主调用入口即可，无须重新实现通用消息协议。

记忆检索结果应作为有来源、有限量的参考数据进入请求，不获得系统指令权限。已删除、未授权场景的事实不得先发给模型再要求模型忽略。

### 会话上下文

原生 `ConversationManager` 已支持按 `unified_msg_origin` 选会话、`get_conversation()`、`update_conversation(history=...)` 和 `add_message_pair()`。然而，群聊默认会话按群共享，不自动成为“群内每个发言者独立的念晴上下文”。若直接读默认群会话，还可能读到其他处理链路保存的内容。

若使用该管理器，需显式创建念晴专属、包含 actor 的会话命名空间和 conversation ID，并在删除记忆时清理该历史。P2 若把有限上下文保存在唯一念晴数据库中以便事务性删除，也应复用宿主消息结构，不再建设另一套无限聊天历史或竞争摘要系统。

### 人格

原生 `PersonaManager.get_persona()` 和 `get_default_persona_v3()` 能读取宿主人格。它管理静态人格配置、开始对话和工具设置，不直接提供念晴的三层成长状态、变化事件依据与范围限制。

可以将经配置选定的原生 Persona 作为稳定核心的输入或快照。缓慢演变与短期状态由念晴单一持久状态记录，组合后通过 `system_prompt` 实际参与调用。不应让一次聊天自动覆盖宿主全局 Persona，从而影响其他会话、插件或角色。

## 6. 本阶段决定

- 使用现有 SQLite 数据库作为念晴的**唯一权威记忆与人格来源**，按版本迁移，不启用 LivingMemory 副实例，不复制其内部引擎。
- 使用成熟的 SQLite FTS5/BM25 与 jieba 分词提供受权限约束的词法检索；P2 不增加 Embedding 服务、FAISS 文件或其他独立数据库。该方案不等于已经具备任意语义相似检索。
- 复用 AstrBot Provider 提取/生成能力、正式消息结构及原生配置；Persona 读取接口已评估，P2 核心以插件显式配置为准，不修改宿主全局人格。模型提案经过 Pydantic 和事实/权限规则验证，不直接执行数据库命令。
- 将稳定人物 ID、来源私聊/群 scope、显式共享授权分开；默认不跨 scope 召回。同人关联不自动分享私聊事实。
- 明确区分用户陈述、推测、虚构角色设定、真实执行经历和已验证知识，保留来源与可信度；没有外部工具执行证据时不生成真实自主活动记录。
- 对事实纠正、删除和遗忘处理，清理来源记忆及所有受影响的派生摘要和有限上下文；检索索引从同一事务内的权威数据维护，不依赖“给模型一句忽略指令”。

未来若 LivingMemory 提供满足这些合约的稳定独立库或接口，可以重新评估替换检索适配器；替换前仍需通过同一批隐私、删除、重启与真实框架测试，不能并行启用两个权威写入源。

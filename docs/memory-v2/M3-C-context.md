# M3-C 受信上下文选择、组织与可逆压缩

开发基线37b47a6 / v0.6.0a35 / Schema9，2026-11-23（Asia/Shanghai）。本阶段不启用生产融合、rank或正式恢复，不改QQ、冻结检查点协议、Schema及既有黄金答案。

## 审查与方案

原prepare已核验当前记忆与有限历史；fusion已有来源/版本、权威投影全等检查、4000字符预算及安全退空；M3-B新增排序和显式事件域。D2已有实际读取回执、辅助manifest、历史闭包和在线删除传播。这些继续作为权威，不新建上下文数据库或权限系统。

现有缺口：融合的事件提示只有状态摘要，没有完整进展与原句组织；预算单一且逐条装入；重复正文和字段未因式分解；没有压缩片段到确切读取集合的独立元数据。人格/社会/目标辅助提示有自己的受信manifest，不能在本阶段无证据改写。旧历史未知依赖继续过滤，历史版本正文沿原限制不擅自开放。

采用确定性方案：显式`prepare(...,fuse=True,compact=True,rank=False/True)`，默认compact=False；同一输入分别与旧融合对照。先复用权限/版本投影，再生成完整原句及有证据的事件原子单元，按需求分配事实/人物关系/事件预算；保留独立有限历史预算。不用LLM摘要、Embedding或第二个检索器。

压缩只做可逆字段表、重复字符串引用与完全相同语义单元共享；不截断句子、不合并不同人物/事件/时态或证据性质、不生成因果、结果或未知时间。优先完整保留原子单元，装不下则显式省略/拒绝，不把省略称为无损。编码必须可还原为所选逻辑文档并逐字相等，压缩不省空间则用原格式。

事件作为整体选择，使用C3原视图与准确关联版本，当前状态、conflict/pending/gap、timeline/coverage/truncated不能被删除。只展示有权限、有原版本依据的完整原句；未经确认的模型/结构媒体不作为真实正文。参与人物只来自受信稳定ID关联；没有依据的起因/后续影响明确未知，不从时间顺序推因果。

每个披露单元形成最小依赖集合，含mid、revision、source_event、角色与实际使用的关联版本/上游依赖。Schema9原dialogue_memory_reads继续存确切读取；coverage JSON可增加受控`context_v1`片段索引，不复制私人正文或正文hash。历史消费必须核验新manifest与现有读取集合和人物关联，无未知字段绕过；删除沿原回执/依赖闭包清理。输出变化、来源/版本/权限变化须在模型前后与提交事务拒绝。

## 验收与限制

专项、真实AstrBot框架替身、完整回归、独立合成质量/保留率/来源准确率/事件冲突/上下文用量与性能报告将单独保存。输入漏召、选择省略与编码损失分开计算，不用M3-C掩盖M3-B召回下降。只测字符预算，不把字数或响应JSON当真实Token。

本轮交付v0.6.0a36 / Schema9。实际质量、规模与测试数量见[验收报告](M3-C-results.md)及[机器记录](baselines/M3-C-verification.json)。以下为实现契约，不把可逆编码等同真实模型理解能力。

## 入口与调用顺序

```python
# 隔离测试/受信调用者显式选择；不增加面向模型的权限开关。
context = await store.prepare(owner, scope, prompt, fuse=True,
                              compact=True, rank=False, compress=True)
```

`compact`、`rank`默认False，`memory_fusion_enabled`默认False。原ChatService不自动传入compact，原配置及QQ入口未改。`compress=False`提供相同选择器的原始结构对照；`compact=False`仍使用原融合/默认prepare。新接口的结果继续通过原`context_valid → capture_reads → Provider → context_valid → commit_turn`链路，事务内再次核验。

顺序为：原有候选入口 → 当前owner/scope/来源/版本的权威投影核对 → 需求类型和只读单元构造 → 选择及预算 → 最终实际读取冻结。候选的整个item必须和权威投影相等，不能只比memory_id。M3-C不接管召回、不新增排序器、不把模型输出当权限。为避免掩盖M3-B漏召，compact路径不使用旧prepare事实补集，仍保留D2安全验证后的有界对话历史；原路径不变。

### 需求与选择

`needs_for`根据有限显式词识别current/person/relationship/event/history/preference/promise/unresolved/opinion/uncertainty；没有命中按current。不是任意自然语言语义分类。人物/关系/偏好/约定/观点/未完成需求可按原结构类型和受控线索过滤候选；没有匹配允许空。不补昵称映射、不改关联，也不凭亲密度判定真值。

已有候选顺序保留为同类单元的稳定顺序，前置优先级依次考虑明确需求、来源证据性质和M3-B已有可验证重要性，不重新训练权重。事实、人物关系、事件是三个分区；一个单元包含完整原句、状态及其依赖。相同原子内容可共享表示，但来源集仍完整保留，不合并不同人物/事件/版本，也不因重复提高confidence。

### 预算

| 项目 | 实现约束 |
| --- | --- |
| 长期记忆总量 | 不超过原`memory_fusion_max_chars`，缺省4000字符、硬上限12000；包括说明、来源、JSON及状态 |
| 事实/人物关系/事件初始配额 | 通常5:2:3；事件/历史/不确定任务2:1:7；人物/关系任务3:6:1；只对实际有候选的区分配 |
| 未用预算 | 在接纳低优先级单元前借用其他区剩余额度，不为了填满而插入无关信息 |
| 对话历史 | 独立于记忆总量，最多调用者上限及原`context_max_chars`的较小值；非历史/事件/关系任务再取75% |
| 历史裁剪 | 按最新完整user/assistant轮对选择，不能拆句或跳过过大的最新轮再捡更旧内容；实际回执只包含保留轮 |
| 资源保护 | 至多40输入单元、20输出单元、256确切来源、128人物关联；原候选Budget继续有效，预算失败安全退空/拒绝 |

这些是字符和逻辑条目预算，不是通用Tokenizer；人格/情绪/关系/目标辅助提示仍由原受信渲染及各自限制控制，未实现跨全部系统prompt的统一Token调度。`truncated`与metrics记录输入截断、拒绝和选择省略。

## 原句、事件与可逆编码

事实使用完整授权原句，不能用候选snippet截去末尾否定。结构化JSON、无法确认的媒体/推断正文不任意转成事实，按原投影仅保留允许的元数据或拒绝。`text_coverage`明确complete_quote或metadata_only；本人陈述不等于独立核实。

事件采用原C3受信视图，原子包含主题、稳定参与人物、完整阶段原句、准确版本、progress/timeline、conflict/pending/gap/coverage/truncated及已有时间。只用已受信关联，不把候选成员作为进展或把时间先后写成因果；`causes`、`consequences`无证据时为unknown。无法验证一个必要来源，或整体装不下预算，则拒绝/省略整个事件，不保留一个失去冲突对方的“结果”。

显式历史问题可读取同场景、当前ACL与历史版本原ACL均允许的合法superseded原句，当前head也作为依赖。已纠正版本只记录必要证据状态，不披露已认定错误的旧正文。没有扩大跨场景历史共享权限，普通当前事实仍不冒充历史。

`context_codec.py`实现有版本、可验证还原的JSON因式分解：

| 编码 | 含义 |
| --- | --- |
| `nq-context/raw1` | 原始逻辑文档；压缩没有空间收益时自动使用 |
| `nq-context/1`中`[0,n,...]` | 按schemas[n]的字段顺序还原对象 |
| `[1,...]` | 数组；与原始值数组区分 |
| `[2,n]` | strings[n]原字符串，不增加证据数量 |
| `[3,...]` | 按原顺序拼接原文本片段，无改写、删句或补充 |

长原句仅按标点作可逆分段以复用重复句；共享字符串需实际格式成本有收益。每次验证`decode(encode(document)) == document`，不省空间自动回原格式。编码/解码有20000节点、24深度、200000字符/展开上限，拒绝恶意索引、损坏格式及解压膨胀。选择省略是有损的，所选文档编码可逆；两者必须分开报告。

不使用LLM摘要、Embedding、外部API或第二数据库，也没有生成新持久化摘要。模型直接消费带格式说明的结构化上下文，真实模型对表编码的理解和实际Token收益尚未验收；若这不可靠，未来可保留raw表示而不是降低来源要求。

## 读取回执与安全闭包

逻辑文档的每个part带sources引用，包含memory_id、revision_id、source_event、source_kind、epistemic、版本状态及confidence；人物和事件时间继续来自已有受信结构。推断、冲突、历史及待核实标记不可由编码消除。

Schema9原`dialogue_memory_reads`记录实际选择的direct/hard_dependency/event_evidence；未选候选不进入读取账本，已有历史继续记录history/inherited依赖。必要来源闭包和确切旧版本也必须登记，不能只登记“压缩后的摘要”。读取表示进入Provider上下文的内容，不能证明模型的隐藏注意力。

原coverage JSON增加受控`context_v1`元数据：

```text
format: 1
codec: nq-context/1 | nq-context/raw1
segments: [片段序号, [memory_id, revision_id, source_event, role, via_event]...]
associations: [id, source_revision, relation_type, target_person, evidence_revision, status]...
historical: [memory_id, revision_id, source_event, revision_status]...
```

不复制私人正文、完整prompt、模型推理或正文hash。`segments`映射实际披露的逻辑片段；可逆共享表只变表示，不丢原始来源。新manifest与实际SQL读取集合必须严格相等，人物关联版本/状态也要一致。内存输出摘要绑定memory_prompt/history/memories/retrieval，在模型前后及提交中拒绝篡改；该摘要不落库。

D2历史读取实时核验新manifest、来源、精确版本及当前ACL；只有manifest明确记录的合法旧版才走专用历史检查。不能借新metadata补造legacy/partial依赖。普通失效和隐私删除继续沿既有读取边/来源闭包处理，删除受影响dialogue、回执、索引及版本内容；不重新累计人格、情绪、关系、目标或QQ操作。manifest损坏、版本/权限/关联变化、依赖预算不足均保守拒绝。

这是同Schema的metadata扩展，不是迁移。旧客户端不能视为安全兼容消费者，需固定a36；遇到未知coverage必须保守拒绝。`recovery_privacy.py`等隔离恢复辅助路径没有因本轮而取得完整新manifest消费资格，仍隔离、报告未知、不正式激活；独立journal/pending/检查点安全边界不变。

## 剩余风险及后续

1. 所选文档可逆不代表召回完整：rank仍漏人物、历史和改述，M3-C没有补造缺失输入；小预算可能完全省略一个事件。整体保留率及失败场景见结果，不声称100%语义保留。
2. 新逻辑只在显式compact隔离调用生效，未接生产默认聊天；M3-B生产质量门仍未通过。真实模型表编码理解、目的地授权、Windows/SSD实际性能均待独立授权验收。
3. 原人格/社会/目标辅助manifest复用但未全面重写；未覆盖writer、未知旧历史、媒体临时文件、外部Provider已收内容、离线备份及SSD物理残留限制保留。在线逻辑删除不是取证擦除。
4. M4可另行设计基于精确依赖的巩固/降权/归档，优先保留合法历史与删除闭包，不能用新的摘要替代原证据或重新累计状态。本轮不实施M4、复杂事件推理或语义摘要。

无需采购或开通服务。Trusted Checkpoint2-B仍未授权；M4、D1—D5、P6—P8、T1-C/D/E、Portable及未完成安全恢复计划全部保留。

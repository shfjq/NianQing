# Trusted Checkpoint Phase 1：协议与状态机冻结稿

2026-11-22（Asia/Shanghai）。文档基线 `91269a1`，业务代码基线 `599896b` / **v0.6.0a34 / Schema 9**。D方案已获用户正式确认，不重新选型。本稿的MUST/禁止是**未来实现必须满足的合同**，不是现有代码能力。协议版本1；仅文档冻结，待审阅，不实施生产功能或Phase 2。

配套文档：[交接/量产](trusted-checkpoint-phase1-handoff.md)、[故障模型](trusted-checkpoint-phase1-fault-model.md)、[合成设计用例](../research/trusted-checkpoint-phase1-synthetic-cases.json)、[原架构与威胁模型](trusted-checkpoint-architecture.md)。

## 1. 已确认的产品规则与可信边界

最终架构为云端强一致元数据锚点、独立认证凭据、可选合格独立硬件离线锚点、Windows TPM本机辅助。联网便携版可经受信交接跨Windows使用；严格离线版依赖实际验证过的独立硬件。无网络且无当前合格硬件authority时只进入诊断模式，禁止业务读取私人记忆、调用任何模型及QQ出站。旧缓存、Windows时间、旧签名和普通FIDO2计数器均不能提供例外。

沿用原威胁模型：受信客户端与宿主、正确认证及独立根是前提。元数据服务不能独自证明客户端真的删除了隐藏正文；已经复制的明文备份或恶意Windows中的解锁明文/API Key不受本协议自动保护。应用拒绝读不是对旧文件工具的物理封禁。独立根本身回滚或丢失、不可验证时必须拒绝，不把数据解密口令当最新状态证明。

## 2. 统一编码与签名合同

### 2.1 基本类型

| 类型 | 版本1规则 |
| --- | --- |
| `Id32` | 32个小写十六进制字符；随机身份，不编码QQ号、用户名、主机名或路径 |
| `D64` | JSON **字符串**，十进制无符号64位数，范围0—18446744073709551615；仅`0`或无前导零数字；禁止负数、浮点、指数、空白及bool。达到上限后拒绝增长，不回绕 |
| `Hash32` | SHA-256结果的64个小写十六进制字符；空串不是未知或genesis |
| `B64u32` | 32字节随机值的base64url无填充编码，43字符；由当前可信进程/硬件CSPRNG生成，不从可回滚SSD恢复伪随机种子 |
| `UtcMillis` | `YYYY-MM-DDTHH:mm:ss.sssZ`；仅审计，不能推导活动发生、过期许可或比较最新性 |
| `KeyId` | 1—64字符，限定`[A-Za-z0-9._-]`；无URL、路径或密钥正文 |

元数据JSON必须UTF-8、无重复键；所有键及协议字符串均为受限ASCII，无用户自由文本。使用RFC8785 JCS规范化。版本1只允许结构号等小整数作JSON number；全部业务计数用D64，避免大整数经JavaScript浮点损失。对象的键顺序不构成语义，数组顺序按合同固定；未知键、未知枚举、未知版本均拒绝。单个签名envelope最多64KiB，单次证据页最多256项；不能用截断结果宣称完整。

### 2.2 签名envelope

固定三键：`{protected, payload, signature}`，不允许未签名附加header。

| 位置 | 字段/类型 | 必填及范围 |
| --- | --- | --- |
| `protected` | `protocol_version: integer` | 必须为1 |
| `protected` | `type: enum` | `CHECKPOINT/FRESHNESS/OPERATION/EVIDENCE/HANDOFF/KEY_TRANSITION`之一；不同类型不能互用 |
| `protected` | `algorithm: enum` | 版本1只允许`ES256`（ECDSA P-256 + SHA-256），不自动协商或回退算法 |
| `protected` | `issuer_id: Id32` | 当前受信签发根/注册组件身份，须有对应角色及世代授权 |
| `protected` | `key_id: KeyId` | 从已信任的密钥登记按issuer/用途/世代查找；不得信任请求内自带的新公钥 |
| `payload` | 本节后续的严格类型对象 | 全部字段、null及子对象均进入签名范围 |
| 顶层 | `signature: base64url` | 64字节定长`r || s`、无填充（86字符），不接受ASN.1 DER作为本wire格式。r/s合法范围、曲线及low-S规则须由经评审库检查/规范化；空签名/零值拒绝 |

待签名的准确字节为 `ASCII("NIANQING-TC/1/SIGN\n") || JCS({protected,payload})`，ES256按标准对该输入签名。实现阶段必须复用经评估密码库，不自行实现曲线；硬件原始证明若格式不同，须经资格适配验证，不能把WebAuthn认证签名或任意quote直接视为TC签名。算法合同不指定硬件型号、价格或安全等级。

checkpoint承诺为 `SHA256(ASCII("NIANQING-TC/1/CHECKPOINT\n") || JCS({protected,payload}))`；只有`type=CHECKPOINT`适用。排除signature避免签名表现形式影响身份，但**不排除protected、key_id或任何payload字段**。回执缓存不进入其自身被签状态根，防止自引用。普通签名仅证明声明来源；准入还必须现场验证最新性。

### 2.3 CHECKPOINT payload逐项合同

所有下列键必填；“可null”指必须显式写null，不能省略或用0/空串替代。任何未列字段须先修改协议版本，不以忽略extra兼容。

| 字段 | 类型及约束 | 语义/条件 |
| --- | --- | --- |
| `deployment_id` | Id32 | 首次个性化部署身份；跨电脑/换SSD保留；复制不能自动重置 |
| `dataset_id` | Id32 | 角色/数据集身份；与部署、QQ actor和物理文件实例分开 |
| `lineage_epoch` | D64，≥1 | 仅获授权的RESTORE等新谱系事务递增；普通换电脑不改变；不允许沿新谱系降低删除底线 |
| `authority_epoch` | D64，≥1 | 根交接或安全重登记时递增，旧世代不再取得新授权；不能仅靠增大该数自选新根 |
| `checkpoint_seq` | D64，≥1 | 当前合法根每生成一个新状态记录精确+1；挑战查询不增加。跨根沿已证明的前驱继续，不能各自重开序列 |
| `previous_checkpoint_commitment` | Hash32或null | 仅第一条INITIALIZING记录可null；之后等于准确上一记录承诺，不能只比较数值 |
| `operation_id` | Id32 | 产生本次状态变化的操作；同一操作可有多个阶段checkpoint，但其effect不可变 |
| `journal_checkpoint` | `JournalCheckpoint`或null | 最后一次COMMITTED快照的原三字段。尚无已准入快照时可null，否则保留；PREPARED不把候选journal伪装为已提交 |
| `dataset_generation` | D64≥1或null | 最后一次已准入状态版本；首次准入前null，首次COMMITTED为1；不是Schema号或外部seq |
| `state_commitment` | Hash32或null | 与上述generation对应的一致受保护manifest承诺；三个已提交快照字段必须同时null或同时有值 |
| `manifest_format` | enum | 固定`NQ-TC-STATE-1`：覆盖DB、完整journal前缀和权限/执行/凭据库等必要辅助版本；不上传正文或裸低熵事实哈希 |
| `schema_version` | integer | 本稿兼容映射仅为9；不因此在现有Schema9中创建generation字段。其他结构版本须明确实现准入，不能数字更大就接受 |
| `privacy_floor` | JournalCheckpoint | 当前不可降低的必需删除登记前缀；初始值由可信初始化确定，不能根据旧镜像随意设genesis |
| `policy_epoch` | D64≥1 | 权限/认证政策变化时递增；普通数据写可保持，不能回退 |
| `session_id` | Id32或null | 仅当前唯一业务会话；无有效会话为null。COMMITTED不代表自动获得会话 |
| `fencing_token` | D64 | 数据集全局不回退/不复用，跨authority_epoch也不清零；新会话、冻结/安全换权须递增 |
| `authority_mode` | enum | 仅`CLOUD/HARDWARE/NONE`；TPM不是跨设备主根。NONE无业务写权，不表示没有控制事务保管者 |
| `authority_id` | Id32 | 当前合法根/冻结事务保管者。NONE期间仍必须有可追溯的控制权，模型不能选择 |
| `status` | enum | `INITIALIZING/PREPARED/COMMITTED/RECOVERY_BLOCKED/MIGRATING/REVOKED` |
| `pending` | `Pending`或null | PREPARED/MIGRATING及有未决事务的RECOVERY_BLOCKED必须有；COMMITTED必为null；未知事务不得清空 |
| `authority_updated_at` | UtcMillis或null | 云根/云控制保管者必须有值；硬件根/硬件控制保管者无合格可信时钟时可null（包括NONE期间），不能填Windows时间来伪装可信时间 |

`JournalCheckpoint`精确为`{ledger_id:Id32, sequence:D64, head:Hash32}`。序号0的head必须是该真实ledger的genesis摘要。协议v1不支持悄悄更换ledger_id；需要另审迁移合同，不能靠新lineage_epoch清空旧删除记录。

`Pending`精确为`{operation_id:Id32, kind:enum, effect_commitment:Hash32, candidate_commitment:Hash32|null, required_journal_checkpoint:JournalCheckpoint, required_privacy_floor:JournalCheckpoint, resume_status:PREPARED|MIGRATING}`。kind取下一节列举的操作。candidate表示已可靠登记的候选manifest/本地提交证据承诺，首次APPLY可由null固定为值，此后不可换成另一结果。

COMMITTED时，已提交journal必须包含privacy_floor的准确前缀，且全部本地清理/证据/权限门通过。PREPARED或MIGRATING期间floor可以先于最后已提交快照提升，表示该旧快照**已不能用于业务读取**；不能因此把floor降回快照的旧journal。无最新登记时只保留阻止读取的证据，不从hash推导丢失的目标ID。

### 2.4 操作、现场挑战与证据

操作语义kind冻结为 `ENROLL/WRITE/PRIVACY_WITHDRAW/SESSION_CHANGE/MOVE_STORAGE/RESTORE/DELEGATE_HARDWARE/RETURN_CLOUD/ROTATE_CREDENTIAL/REVOKE`。权限判断在认证策略和现有来源门完成，模型建议不能成为这些操作的授权。

一个operation的effect精确包括`kind、base_checkpoint_commitment、base_lineage_epoch、base_authority_epoch、target_dataset_generation、local_plan_commitment、required_journal_checkpoint、required_privacy_floor、target_authority_mode、target_authority_id、target_session_id、target_policy_epoch`，所有键必填。kind取上述枚举；base承诺为Hash32且仅ENROLL可null；两个base epoch为D64≥1；target_dataset_generation为D64≥1；local_plan_commitment为Hash32，绑定可靠准备的本地计划（无数据变更也须绑定空计划及用途，不用null）；两个required字段为完整JournalCheckpoint；target_authority_mode为CLOUD/HARDWARE/NONE；target_authority_id为Id32；target_session_id为Id32或null；target_policy_epoch为D64≥1。effect_commitment按域分离`NIANQING-TC/1/EFFECT\n`及JCS(effect)计算。

| kind | 目标数据/谱系 | 根、会话与政策约束 |
| --- | --- | --- |
| ENROLL | base epoch均为1；目标generation=1，基线证据齐全 | 先CLOUD完成注册；目标session须明确Id32，fence首次非零；离线产品再受信委派，不凭空创建第二根 |
| WRITE | manifest变更，generation=当前+1；lineage保持 | 当前根/当前session；policy保持，floor不得回退 |
| PRIVACY_WITHDRAW | generation=当前+1；lineage保持；准确登记所需journal/floor后继 | 当前根/session；先阻断旧内容，未决时不能继续业务；不把所有纠错都物理删除 |
| SESSION_CHANGE | manifest不变，generation保持、lineage保持；如有持久数据变更改用WRITE | 当前根；target_session_id为新Id32或null（关闭）；fence严格递增 |
| MOVE_STORAGE | 受保护字节/封存根不变则generation保持，否则+1；lineage保持 | 当前根；旧实例冻结、目标实例核验后新session/fence；不改写旧online_v1证明 |
| RESTORE | 目标generation=当前+1，lineage=当前+1；继承最新floor | 当前根及独立恢复授权；未知旧writer仍拒绝；当前生产恢复关闭 |
| DELEGATE_HARDWARE | 无其他数据变更，generation/lineage保持 | CLOUD→指定合格HARDWARE，authority_epoch+1，指定目标session，fence递增；policy保持 |
| RETURN_CLOUD | 同上，保持generation/lineage | HARDWARE→指定CLOUD，authority_epoch+1，新session/fence，policy保持；完整返回链必需 |
| ROTATE_CREDENTIAL | 只改外部控制认证则generation保持；改变受保护凭据库则+1；lineage保持 | 当前根，policy_epoch+1、authority_epoch+1、新session/fence；新key有受信转换证据 |
| REVOKE | 不执行隐含正文擦除，generation/lineage保持；保留floor及未决元数据 | target_mode=NONE、target_session=null；目标authority_id为原控制保管者，policy_epoch+1、fence递增；终止后不能重注册旧ID |

除上述授权变化外，不得自行增加epoch/policy。required_privacy_floor必须是当前floor本身或经验证的同ledger后继；required_journal_checkpoint精确绑定计划所需前缀，不能只填写一个较大序号。跨根的MIGRATING记录先预留目标authority_epoch；目标接管沿用该值，不再因激活重复递增。注册的第一个INITIALIZING只绑定同operation_id；ENROLL effect在该记录生成后以其实际基线冻结，首次RESERVE的base承诺仍为null，不形成自引用。

OPERATION payload固定为`{deployment_id:Id32,dataset_id:Id32,lineage_epoch:D64,authority_epoch:D64,operation_id:Id32,effect,effect_commitment:Hash32,expected_checkpoint_commitment:Hash32,session_id:Id32|null,fencing_token:D64,phase,phase_payload_commitment:Hash32,request_id:Id32,challenge_nonce:B64u32}`。expected承诺指本阶段的准确当前根；phase仅`RESERVE/APPLY/FINALIZE/RECONCILE`。phase payload为独立证据envelope的有序承诺清单，其承诺使用`NIANQING-TC/1/PHASE\n`和JCS(list)，空清单只准于无需新增证据的控制RESERVE；证据正文必须可完整获取验证。effect在RESERVE后不可变；APPLY可首次绑定最终candidate及不可变本地提交回执，此前不得声称已COMMITTED。请求签名者为已注册的操作客户端/控制主体，不能因此冒充当前根。

幂等键为`(deployment_id,dataset_id,创建时lineage_epoch,operation_id)`。同键不同effect一律`OPERATION_CONFLICT`；同阶段不同已接纳的phase payload一律冲突。相同effect/阶段payload只返回原结果，不再次清理、计费或增加状态影响。新随机挑战、传输认证刷新或查询当前head不等于改变effect；旧操作成功回执也不能充当当前读写许可。重试可以查询原operation，不可把新base/新目标装进旧operation_id来重写历史。

FRESHNESS payload固定包括`deployment_id,dataset_id,lineage_epoch,authority_epoch,checkpoint_seq,checkpoint_commitment,authority_mode,authority_id,status,session_id,fencing_token,request_id:Id32,challenge_nonce:B64u32,authority_observed_at:UtcMillis|null`。所有字段均签名；上下文必须与CHECKPOINT一致。请求nonce必须是本次会话现场生成且未用过，不能接受旧磁盘缓存或另一个dataset的签名。现场根应做强一致查询/硬件当前状态证明，不能对旧缓存重签。本地钟不决定其有效性；证据只对本次核验的线性化点有效，生成后/提交前/出站前仍须复核。

EVIDENCE/HANDOFF/KEY_TRANSITION也使用同一签名envelope，但payload是各自严格合同：`evidence_type:enum、operation_id:Id32、effect_commitment:Hash32、deployment_id:Id32、dataset_id:Id32、lineage_epoch:D64≥1、authority_epoch:D64≥1、source_checkpoint_commitment:Hash32、target_commitment:Hash32、evidence_manifest_commitment:Hash32、challenge_nonce:B64u32`，以及交接文档明确定义的额外绑定。evidence_type只取该文档的类型表，type必须匹配；每个Hash32都须指向完整可验证对象，不允许零值冒充缺失。不能只传自由文本理由、一个布尔值或模型判断。分页运输清单固定为`{transfer_id:Id32,page_index:D64,first_seq:D64,last_seq:D64,previous_page_commitment:Hash32|null,items:[Hash32],final_manifest_commitment:Hash32}`；页索引自0连续、每页最多256项，首前页承诺为null，其余准确延伸，按页整体承诺核验，未齐全不得完成。分页只是已签证据的运输层，不是新授权；未知/截断页不允许FINALIZE。

### 2.5 版本和信任键兼容

本稿所有未列明的字段/证据类型均为禁止值，后续扩展需受控新协议版本，不能用“optional所以忽略”放宽解析。协议升级须旧根授权、双版本边界及原floor连续；未知客户端停留诊断。key_id不是自注册入口，密钥更换需KEY_TRANSITION及认证恢复策略，不改变用户记忆内容。客户端自报版本不是可信执行证明；旧明文读者/恶意客户端绕过门的边界继续成立，须后续加密、签名发布和独立解锁设计治理。

## 3. 六状态的语义与准入

| 状态 | 业务读/模型/QQ | 业务写 | 必需保留及允许动作 |
| --- | --- | --- | --- |
| INITIALIZING | 全部禁止 | 禁止 | 初始化未准入，mode=NONE、无会话；只允许受信注册/隔离核验 |
| PREPARED | 全部禁止 | 仅匹配pending操作的受控提交/对账 | 当前根仍可保管事务，但没有新业务许可；保留base、candidate和已提升floor |
| COMMITTED | 仅在现场验新、有效唯一会话及原权限门均通过时允许 | 仅当前session/fencing，并经下一次RESERVE | pending=null，mode=CLOUD或HARDWARE；无会话时仍禁止业务运行 |
| RECOVERY_BLOCKED | 全部禁止 | 仅证据充分的原操作恢复或受信恢复准备 | mode=NONE、会话失效；保存未决操作/floor，不能清空异常 |
| MIGRATING | 全部禁止 | 仅同一迁移/交接事务 | mode=NONE、原会话已冻结；保持source/target/effect精确绑定 |
| REVOKED | 全部禁止 | 禁止 | 当前dataset终止，保留最小防复活墓碑；不可重新注册同ID归零 |

受信隔离验证可在用户授权下读取必要本地字节作完整性/删除核验，不能把这些内容提供给模型、QQ或正常业务；它不是表中业务读取的例外。恢复激活仍是独立门，当前a34始终关闭。

状态属于**当前合法authority签发的记录**。若云端联系不到已委派硬件，只能返回`DIAGNOSTIC_REQUIRED/AUTHORITY_UNREACHABLE`等查询结果，不能伪造更大seq的RECOVERY_BLOCKED或REVOKED来宣称硬件已经停写。云端路由里保存的委派基点不是硬件离线期间的最新CHECKPOINT。

## 4. 状态转换表

除首次INITIALIZING外，每条被接纳的新状态精确`checkpoint_seq+1`并引用当前承诺；所有未列转换禁止。只读查询、幂等重发和分页传输不生成新数据状态。

| 当前→下一状态 | 前置条件/操作 | 失败处理及恢复条件 |
| --- | --- | --- |
| 无记录→INITIALIZING | ENROLL认证、唯一dataset绑定、可信新空数据或人工确认的当前基线；未知旧镜像不能自证最新 | 保留注册操作或拒绝；不得同ID重置 |
| INITIALIZING→PREPARED | 同一ENROLL，基线/真实ledger/floor齐备，签名与身份验证完成 | 不准入私人数据；缺证据转BLOCKED |
| PREPARED→COMMITTED | 同一effect，可靠本地提交/manifest、journal/floor和既有门都验证；唯一会话/根明确 | SQL提交但确认未知不重复执行；查询operation，未证不完成 |
| COMMITTED→PREPARED | 数据/权限状态改变；CAS精确前驱，唯一session/fence，登记不可变effect；私人intent先提升required floor | 网络/SQL异常保留pending，不因超时回退 |
| COMMITTED→COMMITTED | SESSION_CHANGE等不改变manifest的受信控制事务；换会话增fence，epoch不冒充generation | CAS失败拒绝；不存在“新seq就天然正确” |
| COMMITTED→MIGRATING | MOVE_STORAGE/RESTORE/根交接/认证更换；旧会话已冻结且没有其他未决事务 | 不确定则继续冻结，不恢复旧租约 |
| MIGRATING→COMMITTED | 同一effect；目标状态、floor、源释放和目标接纳等必要证据齐全 | 一侧结果未知保持0个写者，不自动改目标 |
| INITIALIZING/PREPARED/COMMITTED/MIGRATING→RECOVERY_BLOCKED | 当前根能可靠持久化阻断并使session/fence失效；证据缺口/实际不一致 | 保留原pending和已知水位；根本身不可达时只返回诊断，不伪造转换 |
| RECOVERY_BLOCKED→PREPARED | 原未决普通操作，受信对账、新修复会话，原effect不变且完整前提可证 | 不得用新操作盖掉旧失败；仍未知就维持BLOCKED |
| RECOVERY_BLOCKED→MIGRATING | 恢复同一迁移effect，或已无未决变更并获受信恢复授权 | 原floor不变或上升；来源不明禁止 |
| 非REVOKED→REVOKED | 当前根授权退役；会话已冻结，未决事务得到保全且floor不丢；不是注销凭据后的自动跳转 | 丢失/失联旧根不能假造退役证书；只有可证明的退役才可写状态 |
| REVOKED→任何状态 | **禁止** | 新空角色用新dataset；旧私人数据不得作为新空数据绕过审查 |

`MIGRATING`和`RECOVERY_BLOCKED`不自动回退到旧COMMITTED。版本1不提供超时取消交接；恢复必须继续原操作并验证，不能让新operation_id隐式撤销其effect或隐私底线。

## 5. 核心安全不变量（冻结编号）

| 编号 | 不变量 |
| --- | --- |
| I01 | 无现场可信根或有效会话，诊断模式：私人业务读、模型、QQ均为零 |
| I02 | seq精确延伸当前承诺，旧有效签名不可覆盖已确认head；当前根的服务自身旧备份也不能自证最新 |
| I03 | Schema9、dataset_generation、checkpoint_seq、人物epoch、硬件物理counter各有含义，禁止互相代用 |
| I04 | privacy_floor只能保持或推进到同ledger的准确后继前缀；更大数字、同seq异head或新lineage不能洗掉删除 |
| I05 | 每个dataset同时最多一个业务authority和一个有效session/fencing；NONE及非COMMITTED状态无业务写权 |
| I06 | CLOUD与HARDWARE不可同时主写；权威只按完整交接证书改变，不能按可连接性、较大数值或租约超时选根 |
| I07 | 同operation_id的effect唯一；同phase已接纳内容唯一；重试不重复清理、状态累计、消息或费用 |
| I08 | 原状/本地提交/外部结果未知时阻断；PREPARED和floor不因清pending、日志清理或断电而消失 |
| I09 | 候选manifest、journal及来源权限齐全才COMMITTED；外部签名不替代a34来源/历史/隐私/出站门 |
| I10 | 身份与根、key_id、nonce、用途和数据集绑定；FIDO认证不等于离线counter资格，TPM不自动变成便携主根 |
| I11 | 本地时间、缓存、时戳、普通签名或同盘哈希链不单独授予最新性；nonce查询也不产生永久许可 |
| I12 | 元数据不上传聊天/私人事实/QQ身份/路径/API Key；根承诺不包含自身签名缓存，无未签名附加权限 |
| I13 | 换SSD/主机不更换逻辑dataset来洗白；旧online_v1原文件证明不被改写成新实例 |
| I14 | 唯一离线根失联时，备用认证/解密key不自动证明最新floor，不能据此恢复旧数据 |
| I15 | 退役、账号恢复、服务迁出和协议/认证更新不能降低水位或让旧writer继续拿新许可 |
| I16 | 不能追回旧明文副本、恶意宿主秘密或已发出的QQ/Provider内容；测试替身不冒充真实硬件安全 |

## 6. generation、floor与本地提交的一致性

generation只在受保护manifest改变时增加1；空会话控制等不改数据则保持。首次准入为1；RESTORE建立新lineage且新generation，不能把旧备份的数值贴成当前。原actor、memory_id和事实来源合同不因此改变。

floor的“后继”必须在完整可信journal中核验确切前缀；权威metadata只保存必要承诺，不由数值猜因果。此核验依赖受信本地验证器及当前authority协议，云端看不到正文，不能声称独立检查了每条SQL事实。缺少删除日志/一致性证据时不给COMMITTED；一段旧hash不能重建目标列表。

事务顺序冻结为：可靠准备本地授权材料→外部RESERVE/PREPARED→在原本地事务提交并保留实际结果→APPLY固定候选→外部FINALIZE/COMMITTED→持久化外部回执，最后才能向用户确认。避免持SQLite写锁长时间等网络；重进本地事务须重核版本/权限/闭包。先本地删除再仅异步上传不能作为严格已确认保证。外部确认丢失须查询同operation，不是自动重做SQL。

当前Schema9没有该全局generation/协调器；a34 `privacy_applied`和`completed`只说明其现有本地事务合同，不能伪装为外部COMMITTED。正常记忆、人格、关系、情绪、目标及QQ状态不因协议查询、重试或交接重新累计。

## 7. 与现有代码的兼容冻结

| 现有合同 | Phase 1约束 |
| --- | --- |
| `privacy_journal._Checkpoint={ledger_id,sequence:int,head}` | 新wire的D64仅在未来经严格有界显式转换后传原接口；不改其解析器，不能把完整TC envelope塞进去 |
| Schema9 / `privacy_registry` | 保留ledger/audit绑定、所有旧迁移与启动拒绝；未来generation如需前向迁移另评审，本轮不建表 |
| `privacy_proof.online_v1.database_instance` | 本地文件实例辅助，与逻辑dataset/authority分离；不能改旧proof、忽略inode或拿云head覆盖缺口 |
| `PendingIntentReconciler` | 仍只处理有证据的新私人删除/来源撤销；旧或未知/非私人动作不因TC签名自动获得修复能力 |
| 恢复prepare/preflight | 三元组、新外部世代及候选封存必须共同匹配；隔离副本不是在线完成证据，正式激活保持关闭 |
| 既有读取/最终出站检查 | 保留并增加未来TC门，不能替换；全writer未覆盖及a34明文旧读者风险不因此解决 |

## 8. 冻结/变更与本轮验证边界

本稿冻结字段含义、签名范围、六状态及I01—I16、交接证书和故障判定；未选择云厂商、硬件SKU、价格、安全等级或新依赖。后续若实现无法满足合同，应提出新版本/变更审阅，不能在Phase 2静默放宽。

本轮只有文档及合成设计资料的结构/引用核对，**未实现协议解析器、签名器、状态机或云端服务，未运行密码学/安全协议测试，未重跑2038项业务完整回归**。状态转换和测试预期是未来验收依据，不能称为已经通过生产验证。完成后停止，等待审阅，不自动进入Phase 2。

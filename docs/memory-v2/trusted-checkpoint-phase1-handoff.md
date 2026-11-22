# Trusted Checkpoint Phase 1：交接、注册及量产生命周期

2026-11-22。D方案已确认；本文件与[协议冻结稿](trusted-checkpoint-phase1-protocol.md)共同定义版本1，属于文档，不实施服务/硬件/迁移。[故障矩阵](trusted-checkpoint-phase1-fault-model.md)给出后续纯合成验收计划。运行代码仍v0.6.0a34 / Schema9。

## 1. 权威、会话和证书的统一规则

`authority_id`识别根，`session_id`识别受信业务会话，`fencing_token`识别其代次，三者不能混用。CLOUD与HARDWARE共享数据集checkpoint链，只有当前根能继续链；硬件物理counter另外记录，不等于checkpoint_seq、dataset_generation或Schema9。TPM只是本机辅助，不进入authority_mode枚举。

每次交接以唯一operation_id、不可变effect及source/target身份锁定。无根能现场验证时禁止私人读取/模型/QQ；只有签名旧证书不够。云端在硬件离线期间保存的是委派基点/路由，不能把它作为当前最新CHECKPOINT返回。云端管理账户变更也不能伪装成硬件已执行了新政策。

交接的安全顺序固定为 **源冻结→目标可靠准备→源不可逆释放→目标激活**。源在冻结后已无业务写权；目标在源释放前也没有。允许暂时0个writer，禁止2个。结果未知时保持锁定，不采用租约过期、Windows时间、可连接性或比较两个裸序号来“选主”。版本1不提供自动取消/回退交接。

### 1.1 严格证据类型

证书采用协议的签名envelope，所有字段在签名范围；不得携带正文、QQ身份、路径、API Key。每个证书payload都包含协议规定的证据共同字段，并且必须增加以下**本类型固定键**，无自由extra：

| `evidence_type` / envelope类型 | 追加必填绑定 | 可信来源及限制 |
| --- | --- | --- |
| `BASELINE_ADMISSION` / EVIDENCE | `admission_id:Id32, journal_checkpoint, privacy_floor, manifest_format, schema_version:int, candidate_generation:D64, validator_id:Id32` | 受信注册/隔离验证组件；云端不因用户上传一个hash就断言旧数据最新 |
| `LOCAL_COMMIT` / EVIDENCE | `candidate_generation, journal_checkpoint, privacy_floor, candidate_state_commitment:Hash32, validator_id, local_operation_id:Id32` | 实际本地提交及现有来源/删除验证；不能自签一个成功布尔值，未知writer拒绝 |
| `SOURCE_FROZEN` / HANDOFF | `transfer_id:Id32, source_authority_id, target_authority_id, target_mode, frozen_checkpoint_commitment, next_authority_epoch:D64, released_session_id:Id32|null, next_fencing_token:D64, hardware_binding` | 源当前根现场冻结；source checkpoint必须是MIGRATING/NONE，旧会话已失效 |
| `TARGET_PREPARED` / HANDOFF | 同上交接绑定，加`source_frozen_commitment:Hash32, prepared_state_commitment:Hash32` | 目标可靠存储同一effect/冻结根且尚未激活；重放不能改target |
| `SOURCE_RELEASED` / HANDOFF | 同上交接绑定，加`source_frozen_commitment, target_prepared_commitment:Hash32` | 源可靠保存不可撤回的释放决定；没有该证据不能激活目标 |
| `TARGET_ACTIVATED` / HANDOFF | 同上交接绑定，加`source_release_commitment:Hash32, activated_checkpoint_commitment:Hash32` | 目标首个COMMITTED及准确前驱；丢回执只能查询同操作 |
| `KEY_ROTATION` / KEY_TRANSITION | `old_key_id:KeyId, new_key_id:KeyId, new_key_commitment:Hash32, target_policy_epoch:D64, target_authority_epoch:D64, recovery_policy_id:Id32` | 旧有效授权或预先登记的独立恢复政策；新key不能自证自己可信 |
| `ROOT_RECOVERY_FENCE` / EVIDENCE | `service_incarnation_id:Id32, witness_id:Id32, witnessed_checkpoint_commitment:Hash32, witnessed_checkpoint_seq:D64, control_state_commitment:Hash32, witness_epoch:D64` | 已登记、独立回滚域内的最新高水位见证；普通旧云备份/签名文件不是见证 |

此表的共同交接字段类型为Id32/Hash32，mode取CLOUD/HARDWARE；含硬件的一侧必须有`hardware_binding={hardware_id:Id32,namespace_id:Id32,provisioning_epoch:D64,physical_counter:D64,qualification_policy_id:Id32}`，纯云内文件迁移时此键必须为null。两个epoch类值≥1；计数及候选generation等类型沿协议，generation≥1；manifest_format固定NQ-TC-STATE-1、schema_version固定整数9。未标null的字段均不得为空。证书共同`source_checkpoint_commitment`指所引用的源根，`target_commitment`指本证书绑定的候选或被证明目标；其证书承诺按`NIANQING-TC/1/EVIDENCE\n || JCS({protected,payload})`计算，排除signature。evidence_manifest_commitment绑定证书使用的完整、已签输入证据清单，清单不包含该证书本身；证书链不得环、自引用或省缺；不明证据类型拒绝。

同一次交接中hardware_id、namespace_id、provisioning_epoch、qualification_policy_id固定；physical_counter是本证书所引用阶段的真实硬件证明值，不要求不同阶段都相等，但必须符合经资格验证的连续推进规则。云证书只能引用已验证的对应硬件证明，不能自填或用checkpoint_seq代替物理counter。next_fencing_token指目标激活预留的新值，应大于冻结checkpoint中已使旧会话失效的fence；它不是冻结时可以重新启用的业务许可。

ROOT_RECOVERY_FENCE的control_state_commitment还须覆盖根控制状态：全部已接纳effect/phase幂等索引、session/fence、委派路由、不可逆SOURCE_RELEASED及退役墓碑。只见证某个checkpoint_seq不够，因为源释放等辅助决定不生成新CHECKPOINT；同seq控制状态不同也必须被识别。每次向外确认此类控制决定前，须在独立见证域可靠保全对应最新承诺；见证及强一致确认次序需要Phase 2单独验证。硬件保护状态同样绑定其操作/释放防重放索引，不能把索引只放在可回滚SSD上。

云端不上传私有journal明细。前缀/本地结果的验证仍依赖受信客户端/验证组件，见证只保证其权威水位，不能独立证明SQL正文语义。若无法鉴别可信验证组件或其合同尚未实现，就不能签发可准入的证明；模型建议、FIDO登录成功和自报客户端版本不替代该前提。

## 2. 首次注册与取得云端唯一写入权

联网便携版流程冻结为（版本1也将其作为严格离线产品的首次可信建档入口）：

1. 使用无秘密软件母版；首次用户认证后生成deployment_id、dataset_id及独立认证材料。Provider API Key是另一个用途，不能拿它登录检查点服务。当前尚无设置向导或凭据库实现。
2. 云端强一致检查该dataset未注册/未退役；现有身份重试按operation_id幂等，不为复制件自动换ID。个人化克隆是同一数据集的副本，必须走迁移，不是新空角色。
3. 新空数据取得真实journal genesis；导入已有a34数据须用户明确选定可信当前源，先处理其pending、来源与读取缺口。仅“首次看到、数据库完整、seq很大”不能证明导入的旧镜像最新。无法证明就拒绝导入私人状态。
4. 创建INITIALIZING，authority_epoch/lineage_epoch/policy_epoch初值1，checkpoint_seq从1开始；没有已准入快照则generation/root/journal三字段为null，不伪造零代已提交状态。
5. 同一ENROLL进入PREPARED，验证BASELINE_ADMISSION及准确floor；成功后首次COMMITTED generation=1，首次有效session分配非零新fencing。用户确认之前不能让角色读取/调用模型/QQ。
6. 后续云会话获取/换机须当前根现场挑战及强一致CAS；新会话让旧会话失效、fence递增。关会话不删除数据，旧签名/本地租约不授权继续使用。

严格离线版随后按第3节注册合格硬件并完成独占委派，完成后离线运行不需要云端可达。**版本1不承诺从出厂、注册到运行全程永不联网**；完全隔离环境的初始硬件信任仪式、全局身份登记与后续云登记冲突处理须另行审阅，不能由出厂共享key或随意新建dataset代替。这是待用户审阅的流程边界，不改变已确认的离线运行产品方向。

强一致服务冷启动/灾难恢复也须验证已确认高水位。若从旧云备份恢复，必须取得独立ROOT_RECOVERY_FENCE，不能拿同备份里的“曾安全启动”标志自证当前；见证缺失/落后/签名失效时服务不发最新性许可。服务自身与所有见证一并回滚的情况仍超出其能自证的范围，不能向用户保证解决。

## 3. 云端→硬件独占离线委派

前置条件：合格硬件已用独立key/身份/namespace注册，受控NVM与掉电/重放/计数耗尽/重置行为有真实资格证明；不是普通FIDO计数器或同盘文件。当前云根COMMITTED，所有a34 pending及其他未决操作已处理，候选数据精确匹配最新generation/journal/floor。

1. **源冻结**：云端CAS锁定DELEGATE_HARDWARE effect，停止旧会话/新业务许可，fence递增。发MIGRATING/NONE，checkpoint_seq+1，authority_epoch保留值+1作为本次目标世代；数据generation不因换根自动增加。云仍是该冻结事务的控制保管者，不是业务writer。
2. **目标准备**：硬件现场验证源冻结证书、绑定身份/namespace/世代、源head、数据根和floor，将同一transfer可靠保存为不可业务使用的内部prepared登记，返回TARGET_PREPARED。它不是另起一条canonical PREPARED CHECKPOINT，唯一链仍停在源MIGRATING。准备失败/回执丢失则查询相同transfer，禁止重置counter重新准备。
3. **源释放**：云端在强一致存储中原子登记已委派/不可撤回决定，签发SOURCE_RELEASED，绑定准确TARGET_PREPARED。此后不能继续云业务链、另发替代租约或按超时把模式改回CLOUD。
4. **目标激活**：硬件只有验证释放证书且原prepared绑定相同才可激活。它发出首个COMMITTED/HARDWARE，以源MIGRATING为准确前驱、seq+1，使用目标authority_id与预留epoch。fence继续增加，不清零；用户会话取得后才能进行离线业务。返回TARGET_ACTIVATED。
5. 云端保管激活回执或未决转交状态，但其委派基点不再是最新数据head。激活回执丢失**不意味着硬件没激活**；云端保持禁止业务写，客户端现场查询硬件当前状态。

SOURCE_RELEASED是辅助交接证书，不自行创建另一条相竞争的CHECKPOINT；目标首个COMMITTED明确延伸唯一冻结checkpoint。只有合法目标在证书授权范围内继续链，不能由云和硬件分别从同一前驱各写一个“看起来更大”的head。

## 4. 硬件离线更新与重新联网

### 4.1 离线状态更新

硬件必须现场验证当前角色/namespace/证书、用户认证和会话；以条件更新约束当前counter/commitment，并执行与云端相同的PREPARED→COMMITTED、floor和幂等规则。物理counter可为内部步骤增加，不能拿它替代协议seq或推断发生了多少聊天。每条新checkpoint沿准确前驱；证据链/操作材料在SSD上受保护保存，硬件至少可靠保存其当前锚点及防重放状态。

断网期间云端保持委派，不能用缓存head签署CLOUD“最新”。云端账户侧紧急锁定可以阻止其在线认证，却不能谎称已撤销离线硬件内尚未收到的凭据；完成全局认证变更需要当前authority确实持久化新政策/会话世代。

计数器重置、namespace/key身份改变、容量不足或耗尽不能通过“从0开始且seq重新更大”绕过。应在安全余量不足前停新业务并受信交接；若已经不能产生可靠冻结/释放证明，则进入诊断，不能保证自动换设备恢复。无可信硬件时钟，不用Windows时间/重启时钟推断离线许可到期。

### 4.2 硬件→云端

1. 硬件先停止业务会话并可靠冻结最新状态，发MIGRATING/NONE（seq+1、authority_epoch+1、fence+1），签SOURCE_FROZEN，明确目标云根。冻结不能仅存在主机RAM中。
2. 向云端提交原委派、到当前冻结head的完整checkpoint/证据链、实际本地已提交状态和journal/floor证明。分页必须绑定连续摘要/序号及最终承诺，缺页、分叉、旧物理counter或仅“某个数字更大”均拒绝。最新数据或删除日志缺失时不能用metadata补造。
3. 云端只作为目标准备者验证，可靠登记TARGET_PREPARED；此时仍不能提供业务会话。源链可能比云端基点长，必须验证连续授权，不把“能访问云”当选主。
4. 硬件验证目标准备后可靠记录SOURCE_RELEASED，永久失去旧世代的数据写权，绑定同一transfer和目标准备承诺。重复旧激活证书在其新世代/已消耗transfer下必须失败。
5. 云端验证释放，才发准确延伸硬件MIGRATING的首个COMMITTED/CLOUD（seq+1），接管预留epoch、继续fence并建立新会话；硬件保管TARGET_ACTIVATED或“已释放、等待确认”的状态，不因响应丢失恢复离线旧权。

不得仅看旧云端记录、硬件最高计数或最后更新时间合并分叉。没有完整证据，保持无业务写权；不让用户为“继续使用”静默接受更低删除底线。

## 5. 中断、失联、硬件丢失与更换

| 交接阶段 | 唯一允许的业务writer | 断电/请求未知后的规则 |
| --- | --- | --- |
| 源尚未冻结 | 仍是合法源（其他普通门也通过） | 查询同operation；禁止假定RESERVE失败后换新target |
| 源已冻结，目标未准备 | 无 | 重取现场源冻结状态，继续同effect；无证据不退回旧会话 |
| 目标已准备，源未释放 | 无 | 两方仅作事务查询；目标不得凭prepared自激活 |
| 源已不可逆释放，目标结果未知 | 无，或已经激活的目标；源绝不是writer | 查询目标的现场持久状态；联系不上就诊断，不重发成另一个交接 |
| 目标已激活、回执丢失 | 只有目标 | 对相同transfer返回幂等结果；源不能恢复权力 |

唯一离线硬件丢失时，备用认证key、恢复口令、数据解密key和“最近一次签名”都不能证明后来没有新删除。云端有旧委派基点也不能冒充最新。版本1只有在**完整有效的源冻结/释放及目标准备材料已经独立保全、最新floor可证**的条件下，才继续原交接；否则锁定旧数据集，不能让替换硬件继承旧ID后从0开始。用户可另建空数据集，但不能导入旧私人内容绕过恢复准入。

硬件只是云端登录凭据且数据authority仍在云端时，丢key可经预先登记的备用认证/恢复政策取当前云根、旋转凭据与policy/authority epoch、使旧session/fence失效；角色记忆不被清空。该情况与丢失唯一离线数据authority必须分开显示。

## 6. 换SSD、换Windows及认证凭据

换电脑不等于换dataset；物理文件ID也不是QQ人物身份。云端同根换会话至少增加fence；只复制字节不能自动取得会话。硬件跨电脑仍须现场验证同一namespace/已委派世代并重新认证/换会话，不使用旧主机TPM缓存自证最新。

换SSD走MOVE_STORAGE：先在原可信实例处理全部原pending，再冻结源、验证候选manifest与最新删除登记，最后准入目标实例。逻辑数据根不变可保持generation；重加密/受保护manifest改变须generation+1。lineage不因物理搬家自动改变。源文件保持可用直至受信交接完成；中断不覆盖唯一可用源、不删除原journal。

现有a34 online_v1绑定原文件实例；未决记录不能复制后改inode摘要或改SQL marker来通过。本协议只规定未来迁移准入所需证据，不给a34添加跨文件恢复能力。无法在原可信实例解决pending或无法安全分离私有派生时，保持隔离和RECOVERY_BLOCKED/诊断。

ROTATE_CREDENTIAL必须在当前authority完成：验证旧授权或独立恢复政策，KEY_TRANSITION绑定新公钥承诺，policy_epoch/安全重登记的authority_epoch及fence增加，旧会话无效；数据generation和人格记忆不因登录凭据变化而清空。更换Provider/API Key属于另一个凭据库/受保护状态操作，不上传API Key，不把Provider凭据混作TC身份；该状态确实改变时需新的generation。

若硬件独占离线但不可达，云端仅可锁定其账户访问，不能宣布离线凭据轮换已经全局完成，也不能向替换设备发数据写权。用户看到的是待处理/诊断，不是“已恢复且安全”。

## 7. 服务退役、用户迁出与量产合同

服务退役不是让用户保存一份旧签名后永远离线运行。须先通知、清理未决事务，现场核验当前authority，迁出时走同一源冻结/准备/释放/目标激活流程：迁至另一个已信任强一致元数据根，或已合格且可携带的独立硬件。切换签名key/域名不能抹掉floor，证据须独立保全。

原服务不可达且没有当前合格离线根/可靠释放证明时，不能把“官方关服”变成信任旧镜像的例外。诊断、导出保全密文和客服审查可以提供，但不承诺旧角色必能重新激活。账户注销应受信退役并保留必要防复活边界/合法最小元数据策略；不允许同dataset重新注册为零水位。

| 产品/环节 | 冻结要求 | 成本/体验边界 |
| --- | --- | --- |
| 无秘密母版 | 软件/环境可统一复制；无API Key、QQ凭据、私人聊天/人格、认证私钥、个人dataset或硬件namespace | 公开验证材料可共用；每位用户首次个性化生成身份与认证 |
| 联网便携版首次注册 | 先用户认证/可信基线/云唯一会话，成功后才解锁业务 | 本地模型仍可能需要联网验新；不收费或收费方案均不能改变失败关闭规则 |
| 严格离线版注册 | 候选硬件真实资格、独立不可回退状态、个体key/namespace、恢复政策，然后受信委派；每设备测试掉电与重放 | 不预选型号、价格或安全等级；普通FIDO计数器不能过资格门 |
| 新电脑/新SSD | 保留角色身份，取当前根与新会话/实例准入，凭据库可迁移设计另行实现 | TPM不是唯一解锁根；不知道当前性时不承诺即插即读 |
| 丢失与备品 | 分清认证备用与最新离线水位备份；只有完整证据才换根 | 备品不自动知道离线新增删除；失去唯一根可能无法恢复旧角色 |
| 服务与供应链 | 真实强一致/见证/签名与运维恢复，SDK/固件/驱动和许可先评估，个体化秘密不得同批共享 | 费用由请求/见证/存储/维护、硬件及售后组成；无供应商报价或实测不报单价/寿命 |

安全拔出应冻结会话、处理在途结果、flush本地及根转换；强拔后按事实对账，不虚构停机活动或补跑过期任务。QQ缺少端到端幂等接口时，TC不能取消旧在途请求或保证exactly-once，现有未知结果不自动重发的边界保留。

## 8. 本轮不实施项

无生产服务、硬件采购/部署、签名调用、真实云费用、用户数据/备份操作或Schema迁移。加密库、可信验证组件、现场硬件资格、跨实例迁移和正式恢复仍为未来工作；不能因为本文件定义了证书就宣称证书已存在或可被当前代码验证。只完成设计资料核对，不执行本文件中的协议或模型测试，Phase 2须等待用户审阅后另行指令。

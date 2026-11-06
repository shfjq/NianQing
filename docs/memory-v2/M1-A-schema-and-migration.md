# Memory V2 M1-A：兼容结构与迁移基础

交付版本v0.6.0a8，schema7；开发基线M0提交`48e8cc2`、运行v0.6.0a7/schema6。依据[M0设计](M0-review-and-upgrade-plan.md)，只实现结构、当前快照、安全迁移和写入入口登记，不实施整个M1或M1-B。

## 1. 本轮实际能力

| 结构 | 已实现 | 尚未启用 |
| --- | --- | --- |
| memory_revisions | 稳定memory_id、版本序号/前版、current/superseded/corrected/retracted/legacy_invalidated状态，来源/可信度/认识性质，冻结owner/origin_scope/scope及授权依据；发生/陈述/记录/有效期/修订时间字段与迁移捕获时间 | 运行时全writer自动追加历史、六类冲突智能判定、历史内容查询 |
| memory_v2_meta | current_revision_id复合外键、七类逻辑分类可空、baseline/versioned/untracked/legacy_changed登记状态；一个memory最多一个current | 自动把所有旧kind猜成七类、切换当前检索到新表 |
| memory_associations | 受限类型及明确revision/person/event/social_event外键、单目标约束、证据版本和active/withdrawn基础 | 自动图谱构建、因果推断、关系遍历检索 |

`MemoryRevision`、`MemoryMetadata`、`MemoryAssociation`使用严格Pydantic；支持UTC感知时间、区间顺序、状态/类型/有限可信度及目标约束。SQL另有外键、版本序号唯一、同memory前版/head与current唯一约束，`integrity_check`检查SQLite、FK、head和当前快照一致性。这是存储契约，不是向模型或用户开放历史数据的权限API。

memories原14列、persons原2列及旧API/ID/FTS/共享/来源依赖不变。保留原人格、社会事件、关系同意、目标、活动、QQ及多模态权威状态；迁移不调用SocialService.apply，也不重放旧事件。普通启动仍会写runs/audit并按原逻辑恢复processing状态，不应把正常启动记录误当作事实数据丢失。

## 2. 旧数据回填与后续写入边界

- 每条现存记忆只生成一份`legacy_current_snapshot`，ID、内容、来源、confidence和reported/observed/inferred原样保存；primary_class不凭空猜测，默认NULL。
- `legacy_occurred_at`、`legacy_updated_at`、`legacy_processing_at`保留原值。真实事件、用户陈述、原始首次记录、有效期及修订时间不能证实时保持NULL；`captured_at`仅是本次迁移捕获快照的真实UTC，不冒充往事时间。
- owner、来源scope、捕获时scope冻结在revision中；grant_basis和privacy_caps保守标记未知，无历史读取接口，当前head共享不等于开放所有旧版本。
- 新的旧式INSERT只创建meta=`untracked`，不自动编造历史。旧UPDATE把原current标`legacy_invalidated`并清空head、撤下相关基础边，meta=`legacy_changed`；这表示跟踪快照失效，**不是判定过去事实错误**，也不是已经完成完整版本采集。
- 普通检索继续读memories当前值；纠正后旧快照不会被送进原FTS或Provider。隐私删除沿原MemoryStore闭环并通过外键级联清理所有伴随版本/元数据/关联，不留下隐藏历史内容供新接口召回。
- 类型边基础不替代`memory_links`硬依赖。全writer同事务版本捕获、版本化社会证据及安全历史ACL留后续；不能把本轮结构测试当作M1-B已完成。

完整入口责任见[写入者清单](writer-inventory.md)：聊天/纠错/共享/摘要/自身经历、兴趣/自主活动、QQ观察及回执、图片/STT与派生历史、语音偏好；人格/关系/目标仍各保留自己的权威模块。

## 3. 自动迁移顺序

1. 关闭旧插件实例及其他写入进程，保留整个用户数据目录；正常部署只支持单实例。升级后新连接先检查user_version，拒绝未来未知版本。
2. 首次空数据库直接按原1—6结构和新增7创建，没有用户旧数据可备份。已有schema1—6在`BEGIN IMMEDIATE`取得写锁后重新读取版本，保持旧journal模式且尚未修改业务表。
3. 复用原SQLite online backup，通过独立读连接复制旧库的已提交状态（包括WAL）；不对持有写事务的同一连接调用backup，以免死锁。备份位于`<数据目录>/backups/<数据库stem>.schema-<原版本>.before-7.<随机ID>.sqlite3`，独占创建，文件0600/新目录0700，不覆盖旧备份。
4. 只读打开备份，校验`integrity_check`、`foreign_key_check`和原schema版本；失败即停止，不能继续迁移。成功创建的备份可通过`Storage.last_migration_backup`查看。
5. 在仍持有写锁的同一原库事务内追加迁移7、逐行回填当前快照、安装登记/失效屏障，执行结构/head及SQLite/FK完整性检查，再设置user_version=7并记录固定迁移审计。保留1—6发布迁移正文不变。
6. 最后提交；安装或检查抛错会回滚DDL、快照和版本号，原事实仍在，已验证的升级前备份保留。再次启动不会重复回填；schema7普通启动也做完整性检查，发现损坏不悄悄重新创建结构或重置记忆。

备份和检查是升级前提，不提供“跳过备份继续”的配置。备份读取/空间/权限或旧库本身完整性失败需要先解决；不能通过吞掉异常、清表或降低版本号继续。

## 4. 备份恢复与旧程序边界

- 需要回退时先停全部写入，保留当前库及其WAL/SHM以供诊断，选一个已验证的升级前备份，复制到新的隔离恢复目录；不要直接在原始备份上启动程序。
- 只读检查备份完整性、FK、user_version及记忆/人格/关系/目标/权限等关键状态；用原兼容版本在恢复副本上启动并验收，确认后才切换数据目录。SQLite备份是独立数据库，不能把旧WAL/SHM混入恢复目录。
- 不能把schema7主库的user_version改为6称作回滚。测试使用仓库内固定的真实旧Storage6实现及真实schema6备份副本，证明旧代码能启动恢复副本并在正常初始化时拒绝schema7。
- 数据结构不能阻止持有文件权限的人手动使用SQLite工具读取。旧程序的受支持启动路径拒绝高版本；新Storage连接也拒绝未知高版本。这不等于文件级加密或阻止绕过生命周期的任意脚本。
- 旧备份可能含后来删除的内容；恢复副本应隔离，不自动启用QQ或Provider出站。最新删除清单/跨备份对账仍属M4/P7，不宣称本轮已解决旧备份隐私复活或完整SSD恢复产品。

数据库及迁移备份可随用户迁移设备，均含私人信息须保护；Provider/API Key不进入新表，不因更换Provider清空角色记忆。B1宿主音频、QQ登录材料及资源文件仍不自动包含在角色SQLite备份里。

## 5. 测试与已知限制

专项测试使用固定schema6完整旧Storage代码生成真实旧库，不靠降低当前数据库版本号伪造。覆盖来源、ID、依赖、FTS、私群/共享、inferred、人格/社会/目标等数据；备份失败、安装失败及后置检查失败回滚；真实旧版备份恢复；版本状态/类型约束、跨memory head拒绝、纠正失效和删除级联。

原来用于组装schema2/4/5的测试夹具现在先移除仅属新版本的伴随扩展，确保测试输入是真旧结构；生产迁移或回滚绝不使用该测试辅助函数，原断言未删减。M0的240项不能代替全套913项，实际全套数量/命令见[进度](../../PROGRESS.md)。

本轮不改变记忆抽取/排序，不自动保留所有后续修改，不提供历史检索、自然遗忘或新向量/图数据库；没有大规模人格/QQ重构、新多模态或SSD启动器。模型和QQ仍用测试替身，真实平台边界不变。

下一阶段M1-B的具体入口：按写入者清单将已登记入口逐个接入显式写入意图及同事务版本记录，确保未接入路径仍不会把过时快照当current；完成版本ACL及媒体出站限制证据后才考虑开放历史读取。M1-A提交推送核验后停止，等待新指令。

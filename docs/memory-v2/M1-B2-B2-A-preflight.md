# Memory V2 M1-B2-B2-A：最新登记核验与安全切换预检

版本 v0.6.0a12，仍为 Schema 8；基线为 B1 `7ea5d30`。本轮仅补强隔离候选的封装和恢复预检，不覆盖正式库、不移除隔离标记，也不启用实际切换。已发布迁移保持不变，复用原 SQLite、独立删除登记及[B1隔离恢复](M1-B2-B1-safe-recovery.md)。

## 1. 准备完成证据

`prepare_restore` 成功尾部生成 preparation_id，将 backup_id、原 checkpoint 和清理后候选的完整文件摘要写入当前角色库的 `recovery_prepared` 审计，并原子更新隔离标记为 prepared。结果返回相同的 preparation_id 与 candidate_sha256。

此封装是受信维护环境中的一致性证据，不是独立密码签名或外部新鲜度证明。修改候选、隔离标记或调用方报告，不能替代当前角色库原有封装；不能把旧报告的 checkpoint 改成最新值就放行旧候选。原 B1 只有隔离标记、没有完整准备证据的副本，须使用新路径重新执行准备，不直接追认为可用。

## 2. 受信预检入口

```python
prepared = await manager.prepare_restore(
    backup_path, isolated_path, trusted_checkpoint=trusted_latest_checkpoint,
)
report = await manager.preflight_restore(
    prepared, trusted_checkpoint=trusted_latest_checkpoint,
)
assert report["activation_enabled"] is False
assert report["requires_revalidation"] is True
```

`preflight_restore` 仅供受信维护代码调用，不是 QQ 命令或模型工具。外部最新 checkpoint 仍由可信调用者独立取得；接口也可接收自身返回的报告，再做完整复核。检查当前角色绑定、登记完整性/最新 head、备份撤销状态、原准备封装、候选摘要、Schema/FK/FTS、来源 applied 证据，以及关闭配置、运行急停和无待执行任务。

登记缺失、损坏、过期或无法证明时拒绝。准备后任何 head 变化都会使原候选及旧报告失效，包括新删除、权限撤销和备份撤销；应取得可信最新状态，再在新路径重新准备。检查通过不意味着数据已切换。

## 3. 并发、异常与审计

固定取锁顺序为：当前角色 SQLite 写锁 → 同路径 journal 锁 → 候选 SQLite reserved 写锁。当前库和候选库忙时安全拒绝；同进程 journal 锁覆盖数据库提交之外的完成标记与备份撤销追加，防止只持 SQLite 锁却漏掉登记变化。结束前重新检查候选路径、摘要和登记 head。

异常仅回滚预检事务、释放锁；正式数据库从未被替换，候选仍保持隔离。准备中断而未形成完整封装的候选不能预检通过。多个恢复管理器并发时，竞争者拒绝或在释放后重新核验，不产生不安全切换。

通过审计 `recovery_preflight` 对同一 preparation_id 仅写一条，重复核验保持幂等；拒绝审计使用固定结果和随机操作ID，数据库忙或不可写时尽力记录，审计失败不能变成放行。审计不保存记忆正文、原始路径或被删除的证据。

## 4. 预检不是切换许可

返回结果始终为 quarantined=True、activation_enabled=False、requires_revalidation=True。它只是该时刻的一次核验，不能保存后直接用于 rename、覆盖正式库或解除隔离；后续新增删除会使旧报告失效。

未来真正切换还必须停出站及相关运行实例，在同一受控持锁区间内重新核验并保持到切换完成，同时完成故障回退和落盘验收。本轮未实现这些激活步骤，不能宣称正式切换的完整 TOCTOU 窗口已经关闭。

## 5. 可信条件与验收边界

本方案仍为单实例设计；journal 锁仅覆盖本进程的协作线程，不是跨设备或任意外部写入者的同步服务。B1关于离线备份、管理员 raw copy、未加密登记、Windows/SSD落盘及当前库完全丢失的限制继续成立。

同盘 hash 链不能证明整块 SSD 未被旧镜像回退。缺少真正独立且最新的可信登记/检查点时，必须拒绝受支持恢复；接口不能自动证明调用方所提供锚点的来源，也不替代安全解锁或远端单调服务。

新增16项专项使用合成数据库，覆盖正常/缺损登记、删除后旧结果失效、伪造封装、并发/忙时拒绝、中途登记变化、异常放锁、幂等审计及历史/FTS隐私清理。完整回归实际计数见[进度](../../PROGRESS.md)，不沿用上轮1048项作为本轮结果。

完成本轮代码、测试、文档及原 GitHub main 提交核验后停止。下一入口仅待用户新指令细分正式切换前复核、停机与故障回退验收；不自动进入后续阶段、跨设备同步、检索/遗忘算法、P6或SSD启动器。

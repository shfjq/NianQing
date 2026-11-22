# Trusted Checkpoint Phase 2-A isolated reference model

本目录只用于合成数据的本地参考模型，**不是云SDK、生产服务、完整Phase 1实现或防回滚安全产品**。不从`nianqing`导入、不被`main.py`加载、不使用SQLite/用户文件/网络/云身份，没有新增依赖。模型本身不持久化到磁盘，所谓备份与重启仅为不可变内存快照/重建coordinator的故障模拟，不能证明真实断电耐久性。

从仓库根执行：

```sh
python experiments/trusted_checkpoint_phase2a/run_checks.py --report /tmp/nianqing-tc2a-model.json
```

只运行本目录的标准库`unittest`；不跑`tests/`或业务回归。报告列出实际模型通过/失败/错误/跳过、源码SHA-256，并将真实云、密码学、独立性、持久化、生产认证验证分别明确为false/0。`socket.create_connection`在测试中拒绝网络连接，生产包未导入也在runner中断言。

模型范围：随机身份/随机承诺；新空注册三状态；seq/前驱、持久操作索引的**内存抽象**、CAS冲突、有效session/fence、显式前缀fixture、主侧stage→见证CAS→publish及有限对账。见证覆盖全control state（含同seq辅助记录），不只看checkpoint_seq；缺失或不一致保留原材料、禁止业务准入。

`trusted_new_empty`、`local_proof_assumed`与`synthetic_independence_assumed`是明确注入的测试假设，**绝不是可由生产请求携带的授权开关**。原型没有鉴权、签名、nonce、严格D64/envelope/JCS、硬件交接或全部状态转换，不能直接复制为开放服务。操作/前缀预算是测试上限，不是量产容量。

`test_all_trust_domains_rollback_is_explicit_limitation`刻意演示所有根一起回滚时旧状态仍可被接受；该测试只验证限制被正确记录，**不是阻断成功**。其余拒绝断言也只在模型可信假设下有效；内存中两对象不证明真实两个云服务处在独立故障域。

完整选择依据、故障域/密钥/接口方案与Phase 1兼容性见[Phase 2-A报告](../../docs/memory-v2/trusted-checkpoint-phase2a-selection.md)。下一阶段须用户审阅并提供隔离账户、独立权限/恢复证据、预算与网络授权；本目录不会自动部署或启动Phase 2-B。

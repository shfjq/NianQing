# M4-B4独立生产资格评估

**人工评审正式发放暂停。** V2 答卷仅归档，新版供依次开展可用性试用。[暂停与重新设计](../../docs/memory-v2/M4-B4-usability-redesign.md)

基线`beb0f61`，业务v0.6.0a37 / Schema9。仅合成实验、评估工具、测试、文档和手动Windows CI准备；没有生产代码/迁移/真实用户数据变更，fusion/rank/compact/正式恢复保持关闭。

| 工作组 | 入口 | 结果性质 |
| --- | --- | --- |
| A | [混合图性能](performance/README.md) | 原MemoryStore、实际比例、1k—1M；超时与未执行不伪装为快速成功 |
| B | [人工评审包](quality/README.md) | 封存合成证据+候选、空白CSV、离线HTML；当前真人0，PENDING_HUMAN |
| C | [三臂模型评估](model_eval/README.md) | 可替换接口与授权/usage合同；真实模型NOT_RUN |
| D | [来源/删除审计](provenance/README.md) | 全源码入口矩阵、实际DB安全断言与分列的限制演示 |
| E | [Portable实验](portable/README.md) | Linux/注入/真实Windows/物理SSD证据分列；后两者未运行 |

完整评估与准入矩阵以`docs/memory-v2/M4-B4-assessment.md`为准。`qualification.py`只核验声明结构、固定文件hash和原始受保护代码；它不证明真人身份、实机环境或外部证据真实性，也不颁发生产授权。即使所有声明都通过，也只返回REVIEW_REQUIRED，不能自动启用或迁移。

`baselines/source-baseline.json`记录不可变Git基线中的原生产代码、既有测试/黄金、实验报告及冻结检查点文件。新增实验不进入生产import路径。hash只证明这些文件一致，不是跨回滚域最新性或物理删除证明。

所有命令在仓库根执行，使用原锁定Python3.12.16环境；managed机器可复用：

```sh
export LD_LIBRARY_PATH=/workspace/.nianqing-python/3.12.16-actions/lib
export UV_PROJECT_ENVIRONMENT=/workspace/.nianqing-m4b3-31216
export UV_CACHE_DIR=/tmp/nianqing-m4b4-uv-cache
uv run --frozen --no-sync --extra integration pytest -q tests/test_m4b4_*.py
```

普通受限sandbox若线程唤醒停滞，不能把未结束当通过；须依环境批准流程在同机器执行同一合成测试，不能绕过外部域名策略。正式性能计时与所有其他测试/生成器分开，失败/中断目录保留，修正后使用新目录。

人工填写从[development ZIP](quality/release/reviewer-development.zip)开始；解压后离线打开`index.html`，在包外保存填写后的CSV。不要将sealed/oracle发给评审，不把虚构示例或Agent标签混入真人结果。模型凭据只在用户授权配置环境中管理，不提交Git、日志或聊天。

本轮结束停止，不在后台继续24/72小时任务，不进入M4-C。真实模型、Windows/SSD和长期真实运行需要后续独立证据，不能由合成模拟替代。

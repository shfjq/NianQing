# M4-B4来源与删除审计复现

见[完整审计与风险前提](../../../../docs/memory-v2/M4-B4-provenance-audit.md)及[逐入口CSV](../../../../docs/memory-v2/M4-B4-writer-matrix.csv)。只读生产源码，实际数据验证仅在临时合成SQLite，未修生产代码、Schema或真实数据。

`catalog.py`按64个源文件逐函数枚举SQL/I/O和语义入口，产物`source_scan.json`与CSV是静态索引，不是所有运行时writer已经认证。`verification.json`固定本组产物与源文件hash，`safety-results.xml`记录本组六项安全断言。

`limitations.py`的三项独立复现分别涉及Goal直接writer、旧summary输入provenance和Social贡献的mutable ID。`limitations-result.json`明确`safety_acceptance=false`，它们是已知缺口证据，不能加入安全通过分母。部分案例故意使用合成raw故障注入，不等于默认QQ消息能够利用；具体调用前提、实际DB结果和下游过滤见审计正文。

```sh
uv run --frozen --no-sync --extra integration pytest -q tests/test_m4b4_provenance.py
uv run --frozen --no-sync --extra integration python experiments/memory_m4b4/provenance/limitations.py --help
```

实验命令以脚本实际参数为准；输出到新临时路径，勿把真实用户数据库/备份作为输入。语义审查应结合函数和实际SQL行，不根据registry名称数或静态未遗漏数推断100%隐私覆盖。真实外部Provider、媒体残留、离线副本和跨回滚域最新性仍未验证。

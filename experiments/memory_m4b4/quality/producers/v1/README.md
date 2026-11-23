# v1 producer原样快照

`producer_ref=22a82cf`。本目录的三个`.py.txt`文件是该本地检查点的精确源码字节，作为历史封存依据保存，不导入执行，也不是格式化检查的目标。`provenance.json`记录原始路径与SHA-256。

v1仍位于`quality/package`，根为`fa5b533cef8fb74f457a8e4e72d9834c869cf98febfd5deabee9acee39facbd1`；v1 ZIP在`quality/release`，实际旧接口观察在`quality/results/legacy-observation.json`。这些文件不因后来源码格式化而被覆盖或改写。

当前`lab.py`与`scenarios.py`只接受与这里原始源码AST等价的格式修复；新的封存元数据在独立v2路径生成。新增测试同时验证v1原始源码hash、当前producer的AST等价，以及v1/v2原始问题/证据/候选/oracle/HTML/CSV逐文件字节相同。测试自身随后为加入这一版本验证而作必要调整，不声称测试源码始终AST相同。

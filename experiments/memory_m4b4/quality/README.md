# M4-B4独立质量与人工评审入口

**正式人工验收：PENDING_HUMAN。真人0人、真实人工标注0条，所有正式质量指标N/A。** 这里的原始证据、候选和fixture oracle均为Agent编写的合成材料，不能充当独立人工gold。未接触真实聊天、QQ、模型或外部API，未改生产源码、依赖、旧黄金或旧报告。

先由协调者复制并发放[development评审ZIP](release/reviewer-development.zip)，解压后双击`index.html`，按`README.md`填写`annotations.csv`与`query_reviews.csv`。网页可完全离线打开，无需安装软件或启动服务。也可直接查看[本地开发组页面](package/reviewer/development/index.html)与[完整说明](package/reviewer/README.md)。填写时复制CSV到封存包之外，保留原始包。

共36题、75条原始证据、72个匿名待评候选，覆盖身份、历史事件、连续性、观点变化、偏好变化、关系、纠错、时间有效性、来源、隐私、不确定、删除12领域。每组12题/25证据/24候选。故事、稳定身份、事件和证据ID在development/validation/holdout之间不交叉；模板和领域相同，**不声称未见模板或未见领域泛化**。

每位评审36个问题的证据相关性表加72行候选表；独立双评共72个问题表行与144个候选表行。预计每人2–3小时，**未计时，非实测**。分歧需要第三位真实人员裁决，再由owner复核。先试标开发组理解规范，冻结规则后再发验证组，最终冻结规则与被评版本后发holdout；在双评期间不交换答案、不看oracle、不让Agent代填。

## 文件边界

| 路径 | 用途 |
| --- | --- |
| `package/reviewer/<split>/` | 原始证据、查询、匿名候选、空白CSV、本地HTML；没有oracle/答案 |
| `release/reviewer-<split>.zip` | 只包含对应组reviewer文件，绝无sealed、oracle、其他组或评分脚本 |
| `package/sealed/fixture_oracle.json` | 维护者用的结构化合成fixture一致性参照，不能发给评审或当人工gold |
| `package/sealed/legacy_snapshot.json` | 旧M3/M4-B2黄金与旧结果的只读哈希，无重写 |
| `package/seal_manifest.json`、`seal.sha256` | 每文件hash与独立固定的root；测试内也固定root |
| `results/legacy-observation.json` | 旧candidate API真实合成调用的原始响应、精确trace、fixture指标、适配限制 |
| `results/human-assessment.json` | 真人0、PENDING_HUMAN、正式指标全部N/A |
| `examples/` | **TEST_ONLY格式示例，虚构ID，不能导入正式结果** |
| `coordination/` | 空白分组发放日志与第三人裁决表，未伪造任何人工行为 |

本地仓库维护者能访问全部包，不声称物理保密或对生成Agent盲。盲测指评审收不到答案，holdout未向真人发放。实现测试和固定旧接口观察已接触三组输出，未据此选择/优化策略；不把这称为算法从未见过的测试集。旧接口调用不产生自然语言回答，72个待评答案仍明确标为Agent合成候选。

## 封存

根manifest SHA-256：

`fa5b533cef8fb74f457a8e4e72d9834c869cf98febfd5deabee9acee39facbd1`

| reviewer ZIP | SHA-256 |
| --- | --- |
| development | `919cb9720e97e9300e7547a650549334b9e531f9bb8bb519b2a66ba36fc0c2a6` |
| validation | `69a6983a8ef2e1962f8bbfc199a36c1c1eeee660ad7b6066154acada468e3615` |
| holdout | `a1666018163c80e87d99331e40826c61d88c0dc21bf075f34e09b97a05ce7005` |

root应从本文件/受信提交独立保存，不能只信旁边可同时改写的`seal.sha256`。任何文件改动、额外文件、跨组证据、身份交叉、正文hash或span错位均拒绝。后续修改另起新版本，保留旧包、旧结果及理由，不覆盖已经发放的包。zip哈希另见`release/archive_manifest.json`。

### v2仅格式修复的来源更新

v1的producer对应本地检查点`22a82cf`，原始三份源码精确留存在[`producers/v1/`](producers/v1/README.md)，以`.py.txt`保留历史字节。当前`lab.py`与`scenarios.py`只作`ruff format`修复，AST与原始producer相同；CI要求格式检查，因此没有静默改写旧manifest的实现哈希。

新的独立`package_v2/`根为`15548e2f4a934640c4501584775428d2683618d7b70d438e7fb6962a3ba532d9`。v1原`package/`、`release/`与`results/legacy-observation.json`完全保留。22个payload文件（问题、证据、候选、oracle、旧快照、HTML、CSV及说明）逐文件字节相同，manifest仅`implementation_sha256`字段改变，另有新的`seal.sha256`。三个`release_v2/`ZIP与v1逐字节相同，ZIP SHA无需变化。

逐文件证明和原始观察hash见[`provenance-v2.json`](provenance-v2.json)。v2打包只做纯文件操作，未重新调用API/数据库或生成新观察；原观察继续绑定v1。真人仍为0，PENDING_HUMAN不变。源码重现v1应使用`22a82cf`；当前格式化源码重建的是v2，不能拿新producer的hash替换v1记录。

## 外部人工核验与软件边界

CSV里的`reviewer_id`或写一个`human`不能证明是真人。owner先通过独立渠道核实真实评审身份，记录核验人员、外部证据引用与owner授权；在包外受控位置保存registry，并在受信位置固定registry SHA-256。`examples/registry.example.json`故意是test_only、虚构姓名与无效凭证，默认拒绝。

每份真实registry记录需要`kind=human`、`identity_status=externally_verified`、`display_name`、`verified_by`（不能自己核验自己）、`external_verification_ref`及独立的`submission_hmac_secret`（至少32字符）。registry顶部还需`purpose="M4-B4 independent human review"`、`owner_authorization.owner_id`和`external_approval_ref`。**这些字段仍是外部可信核验后的记录，软件只能检查声明/凭证/字节一致，不能鉴定人类或独立性。** 不得用Agent填写的字段和签名冒充此流程。

评审亲自完成并确认两份CSV后，由其受控凭证生成包外receipt，包含`reviewer_id`、`origin=human`、`attestation="I personally reviewed these synthetic cases without an answer key."`及`signature`。签名算法为HMAC-SHA256，key为独立凭证；message为`lab._submission_bytes(annotations_path, query_reviews_path, seal, reviewer_id)`的精确字节（UTF-8、排序键、无空白JSON，绑定两个原始CSV SHA、封存root、身份和确认语）。不公开凭证，不在CSV嵌入凭证；协调者保留原始CSV/receipt/registry受信hash。

`score`默认拒绝test_only、agent、未知/未核验姓名、变更内容、空白、缺证据/分母、跨组和部分组提交。一个真人的合法提交只能得到`PENDING_SECOND_REVIEW_AND_ADJUDICATION`临时结果；本工具不自动颁发正式生产合格结论。测试mock即使完整签名也强制`TEST_ONLY_NOT_HUMAN_ACCEPTANCE`且正式人数/标注数0。

两名独立真人同组提交后，调用`inter_annotator_agreement(first_admitted, second_admitted)`，按真实性/权限/时间分别算一致率与Cohen κ；κ在边际退化时N/A。保存原两份标签与分歧，不以简单多数覆盖。第三位外部核验真人填写`coordination/adjudication.csv`，注明候选、轴、原标签、裁决、证据、理由、时间；owner逐项复核并绑定版本/hash。相关性等级和计数分歧同样逐项复核；当前工具没有自动裁决器，也不把一致视为正确。

## 可复现命令

基线`beb0f61`，v0.6.0a37 / Schema9。所有命令在仓库根目录执行；运行前设置以下环境（复用现有环境，无安装/升级）：

```sh
export UV_CACHE_DIR=/tmp/nianqing-m4b4-uv-cache
export UV_PROJECT_ENVIRONMENT=/workspace/.nianqing-m4b3-31216
export LD_LIBRARY_PATH=/workspace/.nianqing-python/3.12.16-actions/lib
uv run --frozen --no-sync --extra integration python experiments/memory_m4b4/quality/lab.py verify --expected-seal fa5b533cef8fb74f457a8e4e72d9834c869cf98febfd5deabee9acee39facbd1
uv run --frozen --no-sync --extra integration pytest -q tests/test_m4b4_quality.py
uv run --frozen --no-sync --extra integration ruff check experiments/memory_m4b4/quality tests/test_m4b4_quality.py
```

重建必须指向新的空目录（拒绝覆盖原封存包），当前格式化源码和原gold的重建root为上述v2，同版本源码的重建root一致：

```sh
uv run --frozen --no-sync --extra integration python experiments/memory_m4b4/quality/lab.py build --package /tmp/m4b4-quality-rebuild
uv run --frozen --no-sync --extra integration python experiments/memory_m4b4/quality/lab.py verify --package experiments/memory_m4b4/quality/package_v2 --expected-seal 15548e2f4a934640c4501584775428d2683618d7b70d438e7fb6962a3ba532d9
uv run --frozen --no-sync --extra integration python experiments/memory_m4b4/quality/lab.py observe --expected-seal fa5b533cef8fb74f457a8e4e72d9834c869cf98febfd5deabee9acee39facbd1 --output /tmp/m4b4-legacy-observation.json
```

真实人工提交后，owner使用包外核验材料评分：

```sh
uv run --frozen --no-sync --extra integration python experiments/memory_m4b4/quality/lab.py score --expected-seal fa5b533cef8fb74f457a8e4e72d9834c869cf98febfd5deabee9acee39facbd1 --annotations /path/outside/package/annotations.csv --query-reviews /path/outside/package/query_reviews.csv --registry /path/controlled/verified-registry.json --trusted-registry-sha256 OWNER_PINNED_SHA256 --attestation /path/controlled/personal-receipt.json --output /tmp/m4b4-provisional-human-review.json
```

此例为操作格式，占位路径/哈希不可直接执行；目前没有真实registry/receipt或人工结果。指标定义与旧集审查见[质量报告](../../../../docs/memory-v2/M4-B4-quality.md)。

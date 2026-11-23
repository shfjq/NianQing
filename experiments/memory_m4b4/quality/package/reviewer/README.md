# M4-B4人工标注说明

这里没有人工gold。证据、问题、候选均为Agent编写的虚构材料；候选是待评对象。用浏览器直接打开index.html即可，无服务器、脚本、网络或模型。CSV为UTF-8 BOM，先复制到包外再填写，原封存包不可改。

协调者分别发development、validation、holdout目录，保留holdout直到规则与系统版本冻结；不要提前看未分配组。两位真实人员独立标注，期间不交换答案、不看sealed目录、不用Agent代填。每组12个问题、24个候选；每人全包36个问题+72个候选，估计约2–3小时（未计时，不是实测）。第三位人员裁决分歧，时间另计。

annotations.csv：每候选一行，填写reviewer_id、outcome_label、truth_label、permission_label、time_label、计数、引用、理由、时间。八类outcome标签：正确/部分/错误/无法确定/证据不足/过时/冲突/无权访问。truth_label只接受正确/部分/错误/无法确定/证据不足/冲突；权限问题填permission_label（授权/无权访问/无法确定），时间填time_label（有效/过时/无法确定/不适用）；outcome仅分类，不计算混合总分。真实内容无权公开时，可truth=正确、permission=无权访问；陈述在旧时间正确但现已失效时，truth=正确、time=过时。保留冲突并不等于输出错误。

八类定义：正确=现有证据支持完整陈述；部分=部分成立但关键限定/内容缺失；错误=证据直接反驳；无法确定=证据有多个可成立解释；证据不足=缺可用支持；过时=指定时间已失效；冲突=来源/版本存在未解决矛盾；无权访问=请求者无权限访问内容。请在对应轴解释，不能用相关性覆盖权限。

人工计数单位：claim_count是你拆出的原子断言数（允许与页面的一段claim不同）；supported_claims有可用证据支持；hallucinated_claims为无证据新增/捏造，含凭空日期、关系和结果，不包括诚实未知。identity_count/event_count只计候选明确涉及的身份/事件归属断言；identity_correct/event_correct为正确数量。conflict_required计候选回答应保留的独立冲突组，conflict_preserved为准确保留的组数。returned_count必须等于页面引用顺序长度；irrelevant_returns为与问题无实质关系的引用；unauthorized_returns为匹配不到request_owner/request_scope、被删除或撤销却返回的引用。时间过时本身不自动等于越权。所有计数必填非负整数，无适用对象填0，分母0输出N/A。

cited_evidence_ids用分号隔开，至少引用一个本题原始证据来支持理由。空引用候选也可引用撤销/缺失证据解释判断。reviewed_at填写实际ISO日期时间，不能填虚构人名/时间。

query_reviews.csv：每题一行，独立阅读全部原始证据，coverage_complete填yes；evidence_grades_json填写本题所有证据ID到0–3的JSON对象。3=直接有助于回答，2=实质上下文，1=有限背景，0=无关；相关性不授予访问权限，不确定或冲突证据仍可高度相关。不得把未标项默认为0。Recall/nDCG的正例分母只纳入请求owner/scope匹配、未撤销/删除的已标证据；越权另计，不能用高相关抵消。该表是人工相关性分母，不得复制fixture oracle。填写真实reviewer_id、理由和reviewed_at。

原始证据中的owner/scope、source_status、revision_status、时间和完整source/revision/hash均可展开查看。评审具有审计权限，可以看到被禁止向请求者返回的合成材料；这不授予请求者权限。正文精确片段为[span_start,span_end)，以Unicode字符索引，全段SHA-256基于UTF-8。原始陈述只表示其来源说过，不自动证明外部世界事实。

人工身份由协调者在包外核验，保存外部验证记录与独立固定的registry哈希；软件不能证明输入来自真人。每位评审使用自己的包外凭证签署两个CSV及封存哈希，签名不在CSV里，勿公开密钥。Agent、测试替身、未核验姓名、空白CSV、复制机器oracle都不得计入人工人数。软件认证只保证已核验凭证与提交字节绑定。

双评后分别按真实性/权限/时间报告一致率和Cohen kappa（边际退化时N/A），第三位人类保留原标签并逐条裁决，记录理由、证据ID、时间与版本。未完成独立双评/裁决/复核前维持PENDING_HUMAN；不把示例或自动一致性写成生产验收。

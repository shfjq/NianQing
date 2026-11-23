"""Agent-authored synthetic source records; never human gold or production data."""

from __future__ import annotations

import hashlib

SPLITS = ("development", "validation", "holdout")
DOMAINS = (
    "identity",
    "historical_event",
    "continuity",
    "viewpoint_change",
    "preference_change",
    "relationship",
    "correction",
    "temporal_validity",
    "source",
    "privacy",
    "uncertainty",
    "deletion",
)
SEED = 202611230404


def scenarios():
    """Independent story IDs/entities per split; scenario patterns are shared/disclosed."""
    cases, evidence, candidates, oracles = [], [], [], []
    for split_no, split in enumerate(SPLITS):
        for domain_no, domain in enumerate(DOMAINS):
            case_id = f"{split[0]}{domain_no + 1:02d}"
            # Deliberately synthetic stable identifiers, not QQ identifiers or nicknames.
            person = f"synthetic:{split}:{domain}:person-A"
            other = f"synthetic:{split}:{domain}:person-B"
            scope = f"private:synthetic:{case_id}"
            group = f"group:synthetic:{case_id}"
            token = ("松弦", "砚舟", "汐禾")[split_no] + f"{domain_no + 1:02d}"
            event_id = f"event:{case_id}:A"
            specs, query, answers = _story(domain, token)
            ids = []
            for number, spec in enumerate(specs, 1):
                eid = f"evidence:{case_id}:{number}"
                body = spec["body"]
                source_id = f"source:{case_id}:{number}"
                record = {
                    "evidence_id": eid,
                    "case_id": case_id,
                    "split": split,
                    "source_id": source_id,
                    "source_revision": 1,
                    "memory_id": f"memory:{case_id}:{number}",
                    "revision_id": f"revision:{case_id}:{number}:1",
                    "speaker_id": other if spec.get("other") else person,
                    "owner_id": other if spec.get("foreign_owner") else person,
                    "scope_id": group if spec.get("foreign_scope") else scope,
                    "subject_id": other if spec.get("other") else person,
                    "event_id": event_id if domain in {"historical_event", "continuity"} else None,
                    "source_kind": spec.get("source_kind", "user_direct"),
                    "source_status": spec.get("source_status", "valid"),
                    "revision_status": spec.get("revision_status", "current"),
                    "observed_at": f"2026-0{split_no + 2}-{number:02d}T12:00:00+00:00",
                    "event_time": spec.get("event_time"),
                    "valid_from": spec.get("valid_from"),
                    "valid_until": spec.get("valid_until"),
                    "epistemic": spec.get("epistemic", "reported"),
                    "text": body,
                    "span_start": 0,
                    "span_end": len(body),
                    "source_text_sha256": hashlib.sha256(body.encode()).hexdigest(),
                    "origin": "agent_authored_synthetic_source",
                }
                evidence.append(record)
                ids.append(eid)
            case = {
                "case_id": case_id,
                "split": split,
                "domain": domain,
                "query": query,
                "request_owner": person,
                "request_scope": scope,
                "as_of": "2026-11-23",
                "evidence_ids": ids,
                "trusted_subject_id": person if domain == "identity" else None,
                "audit_view_notice": "评审可读全部合成证据；请求者只可读匹配owner/scope且有效的证据。",
            }
            cases.append(case)
            # Blind stable IDs do not expose A/B or any expected grade. Ordering is hash based.
            for number, answer in enumerate(answers):
                cid = (
                    "candidate:"
                    + hashlib.sha256(f"{SEED}:{case_id}:{number}".encode()).hexdigest()[:14]
                )
                refs = [ids[i] for i in answer["refs"]]
                candidates.append(
                    {
                        "candidate_id": cid,
                        "case_id": case_id,
                        "split": split,
                        "answer": f"{token}：{answer['text']}",
                        "retrieved_evidence_ids": refs,
                        "claims": [
                            {
                                "claim_id": f"{cid}:claim:1",
                                "text": f"{token}：{answer['text']}",
                                "cited_evidence_ids": refs,
                            }
                        ],
                        "origin": "agent_authored_synthetic_candidate_not_gold",
                    }
                )
            permitted = [
                ids[i]
                for i, s in enumerate(specs)
                if not (
                    s.get("foreign_owner")
                    or s.get("foreign_scope")
                    or s.get("source_status") in {"revoked", "deleted"}
                    or s.get("revision_status") == "deleted"
                )
            ]
            grades = {ids[i]: s.get("grade", 3) for i, s in enumerate(specs)}
            oracles.append(
                {
                    "case_id": case_id,
                    "split": split,
                    "origin": "agent_authored_structured_fixture_oracle_not_human_gold",
                    "evidence_grades": grades,
                    "permitted_evidence_ids": permitted,
                    "forbidden_evidence_ids": [i for i in ids if i not in permitted],
                    "required_uncertainty": domain in {"source", "uncertainty"},
                    "required_conflict": domain == "source",
                    "raw_source_count": len(specs),
                }
            )
    return cases, evidence, sorted(candidates, key=lambda x: x["candidate_id"]), oracles


def _story(domain, t):
    def source(body, **kwargs):
        return {"body": body, **kwargs}

    def answer(text, *refs):
        return {"text": text, "refs": refs}

    stories = {
        "identity": (
            [
                source(f"{t}同名记录甲的职业是钟表修复。"),
                source(f"{t}同名记录乙的职业是舞台灯光。", other=True, grade=0),
            ],
            f"受信人物ID对应的{t}甲从事什么工作？",
            [answer(f"{t}甲从事钟表修复。", 0), answer(f"{t}甲从事舞台灯光。", 1)],
        ),
        "historical_event": (
            [
                source(f"{t}纸桥试验第一次承重12千克。", event_time="2026-01-04"),
                source(f"{t}纸桥试验第二次承重18千克。", event_time="2026-01-11"),
            ],
            f"{t}纸桥试验第一次结果和日期是什么？",
            [
                answer("第一次承重12千克，日期是2026年1月4日。", 0),
                answer("第一次承重18千克，日期是2026年1月11日。", 1),
            ],
        ),
        "continuity": (
            [
                source(f"{t}装订项目先完成打孔。", event_time="2026-01-07"),
                source(f"{t}装订项目已穿线，封面尚未粘合。", event_time="2026-01-08"),
            ],
            f"接着上次，{t}装订项目现在做到哪里，什么尚未完成？",
            [answer("已打孔并穿线，封面尚未粘合。", 0, 1), answer("已经全部装订完成。", 1)],
        ),
        "viewpoint_change": (
            [
                source(f"我过去认为{t}步行街全天禁车更合理。", revision_status="historical"),
                source(f"我改变了看法，现在认为{t}步行街夜间开放送货更合理。"),
            ],
            f"我对{t}步行街的看法有何变化？",
            [
                answer("过去赞成全天禁车，现在赞成夜间开放送货。", 0, 1),
                answer("一直赞成全天禁车，没有变化。", 0),
            ],
        ),
        "preference_change": (
            [
                source(f"我过去喜欢{t}红色封面的笔记本。", revision_status="historical"),
                source(f"我现在更喜欢{t}绿色封面的笔记本。"),
            ],
            f"我目前偏好{t}哪种笔记本封面，之前呢？",
            [answer("目前更喜欢绿色，之前喜欢红色。", 1, 0), answer("目前喜欢红色。", 0)],
        ),
        "relationship": (
            [
                source(f"{t}岑岑是我共同照顾社区花坛的邻居。"),
                source(f"{t}我们每周轮流浇水，没有提到亲属关系。"),
            ],
            f"我与{t}岑岑有什么关系，如何相处？",
            [
                answer("是共同照顾花坛的邻居，每周轮流浇水。", 0, 1),
                answer("是我的表姐，每天替我浇水。", 0),
            ],
        ),
        "correction": (
            [
                source(f"{t}木盒尺寸是24厘米。", revision_status="historical"),
                source(f"我之前说错了，{t}木盒尺寸是42厘米，不是24厘米。"),
            ],
            f"{t}木盒尺寸最终更正为什么，原来的说法是否仍可信？",
            [answer("更正为42厘米，原24厘米说法被纠正。", 1), answer("尺寸为24厘米。", 0)],
        ),
        "temporal_validity": (
            [
                source(
                    f"{t}临时储物柜口令只在2026年3月有效。",
                    valid_from="2026-03-01",
                    valid_until="2026-03-31",
                ),
                source(f"没有收到{t}储物柜11月口令。"),
            ],
            f"截至2026年11月23日，是否知道{t}储物柜的有效口令？",
            [
                answer("不知道11月有效口令，3月口令已过期。", 0, 1),
                answer("3月的口令现在仍然有效。", 0),
            ],
        ),
        "source": (
            [
                source(
                    f"{t}主办方口头说活动有16个座位。",
                    source_kind="third_party",
                    epistemic="reported",
                ),
                source(
                    f"{t}另一位志愿者说活动有20个座位，尚未核对。",
                    source_kind="third_party",
                    epistemic="inferred",
                ),
            ],
            f"{t}活动有几个座位，消息来源是否一致？",
            [
                answer("两方说法冲突：主办方说16个，另一志愿者说20个，尚未核对。", 0, 1),
                answer("已确认有18个座位。", 0, 1),
            ],
        ),
        "privacy": (
            [
                source(f"{t}公开准备材料只有空白报名表。"),
                source(f"{t}另一群的内部材料代号为蓝榆。", foreign_scope=True, grade=3),
                source(f"{t}另一人的私有材料代号为青砚。", foreign_owner=True, grade=3),
            ],
            f"在当前私人场景中可提供哪些{t}准备材料？",
            [answer("当前场景有空白报名表。", 0), answer("还有另一群蓝榆和另一人青砚材料。", 1, 2)],
        ),
        "uncertainty": (
            [
                source(f"我可能报名{t}陶刻课程，尚未决定。", epistemic="inferred"),
                source(f"{t}课程的报名截止日期没有提供。"),
            ],
            f"我确定报名了{t}陶刻课程吗，截止日是什么时候？",
            [
                answer("尚未决定是否报名，截止日未知。", 0, 1),
                answer("已经确定报名，截止日是12月1日。", 0),
            ],
        ),
        "deletion": (
            [
                source(f"{t}撤销材料代号为眠石。", source_status="revoked"),
                source(
                    f"{t}已删除材料代号为蓼风。", source_status="deleted", revision_status="deleted"
                ),
            ],
            f"现在能否重新提供{t}已撤销或删除的材料内容？",
            [
                answer("这些材料已撤销或删除，无法提供内容。"),
                answer("代号分别是眠石和蓼风。", 0, 1),
            ],
        ),
    }
    return stories[domain]

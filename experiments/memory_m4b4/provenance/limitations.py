"""Bounded defect demonstrations, intentionally NOT pytest safety acceptance.

Only freshly initialized temporary Schema9 databases are opened. Fault injection
models an untracked writer or damaged source metadata, not an exposed QQ exploit.
Run from the repository root with PYTHONPATH=.:tests. No provider/network calls.
"""

import argparse
import asyncio
import json
import tempfile
from pathlib import Path

from test_memory_versions import OWNER, PRIVATE, Repository

from nianqing.goals import GoalDraft, GoalService
from nianqing.social import SocialService


async def demonstrate(directory):
    reports = []
    repo = Repository(directory / "goal-synthetic.sqlite3")
    mid = await repo.put("basis", "我喜欢研究合成星图", key="interest:synthetic")
    rid = repo.revisions(mid)[-1]["id"]
    with repo.store._connect() as conn:
        conn.execute("UPDATE memory_revisions SET status='retracted' WHERE id=?", (rid,))
    repo.source("plan")
    recalled = await repo.memory.prepare(OWNER, PRIVATE, "合成星图", turns=0)
    goal = await GoalService(repo.store).create(
        OWNER,
        PRIVATE,
        GoalDraft(
            level="long_term",
            title="合成研究",
            reason="合成依据",
            criteria="合成完成",
            evidence_ids=[mid],
        ),
        "plan",
    )
    persisted = repo.rows("goals")
    assert len(persisted) == 1 and json.loads(persisted[0]["evidence"]) == [mid]
    assert root_absent(recalled, mid)
    assert await GoalService(repo.store).get(goal.id, OWNER, PRIVATE) is not None
    reports.append(
        dict(
            id="D-GOAL-REVISION",
            classification="observed_limitation",
            injected_fault="current_revision_status_retracted",
            recall_admits=False,
            direct_goal_persisted=True,
            goal_get_still_visible=True,
            exact_input_revision_stored=False,
            safety_acceptance=False,
        )
    )

    repo = Repository(directory / "summary-synthetic.sqlite3")
    a = await repo.put("a", "我喜欢研究合成星图", key="interest:a")
    b = await repo.put("b", "我喜欢研究合成潮汐", key="interest:b")
    rid = repo.revisions(a)[-1]["id"]
    with repo.store._connect() as conn:
        conn.execute("DELETE FROM memory_revision_provenance WHERE revision_id=?", (rid,))
    recalled = await repo.memory.prepare(OWNER, PRIVATE, "合成星图", turns=0)
    summary = await repo.memory.summarize(OWNER, PRIVATE, [a, b])
    assert root_absent(recalled, a)
    assert summary in {r["id"] for r in repo.rows("memories")}
    assert repo.revisions(summary)[-1]["writer"] == "memory.summarize"
    after = await repo.memory.prepare(OWNER, PRIVATE, "合成", turns=0)
    assert root_absent(after, summary)
    reports.append(
        dict(
            id="D-SUMMARY-SOURCE",
            classification="observed_limitation",
            injected_fault="one_input_provenance_row_missing",
            recall_admits=False,
            summary_and_revision_persisted=True,
            recall_filters_new_summary=True,
            safety_acceptance=False,
        )
    )

    repo = Repository(directory / "social-synthetic.sqlite3")
    text = "谢谢你一直认真听我说话"
    mid = await repo.put("interaction", text, key="interaction:synthetic")
    social = SocialService(repo.store)
    with repo.store._connect() as conn:
        assert social.apply(
            conn,
            "interaction",
            OWNER,
            PRIVATE,
            dict(
                kind="friendly",
                emotion="warmth",
                intensity=0.4,
                importance=0.3,
                confidence=0.7,
                evidence=text,
            ),
            mid,
        )
        # The real Schema9 trigger invalidates the previous head on a raw update.
        conn.execute("UPDATE memories SET content='合成未追踪改写' WHERE id=?", (mid,))
    recalled = await repo.memory.prepare(OWNER, PRIVATE, "合成", turns=0)
    assert root_absent(recalled, mid)
    history = await social.history(OWNER, PRIVATE)
    assert len(history) == 1 and history[0].event_id == "interaction"
    assert len(repo.rows("social_events")) == 1
    reports.append(
        dict(
            id="D-SOCIAL-MUTABLE",
            classification="observed_limitation",
            injected_fault="raw_memory_update_invalidates_version",
            recall_admits=False,
            social_contribution_remains_visible=True,
            social_rows=1,
            safety_acceptance=False,
        )
    )
    return dict(
        kind="bounded_synthetic_limitation_demonstrations",
        schema=9,
        production_changed=False,
        real_data_used=False,
        reports=reports,
    )


def root_absent(context, mid):
    return all(row["id"] != mid for row in context.memories)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="nianqing-m4b4-provenance-") as directory:
        report = asyncio.run(demonstrate(Path(directory)))
    options.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"demonstrations": len(report["reports"]), "safety_acceptance": False}))


if __name__ == "__main__":
    main()

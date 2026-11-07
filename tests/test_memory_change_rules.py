"""C1 bounded source-grounded rules; no model or external service is used."""

import pytest
from pydantic import ValidationError

from nianqing.memory_changes import ChangeDecision, classify_change, controlled_drafts


def classify(statement, old=None, key="residence", kind="fact", content=None, evidence=None):
    return classify_change(
        old={"content": old} if old is not None else None,
        content=content if content is not None else statement,
        evidence=evidence if evidence is not None else statement,
        statement=statement,
        kind=kind,
        key=key,
    )


@pytest.mark.parametrize(
    ("statement", "old", "category", "pending", "change_kind"),
    [
        ("我住在北京", None, "new_fact", False, "legacy_current_snapshot"),
        ("我搬到上海了", "我住在北京", "state_change", False, "temporal_update"),
        ("我现在住在上海", "我住在北京", "state_change", False, "temporal_update"),
        ("你记错了，我从来没有住过北京", "我住在北京", "correction", False, "fact_correction"),
        ("我之前说错了，我住在上海", "我住在北京", "correction", False, "fact_correction"),
        ("我可能准备搬到上海", "我住在北京", "uncertain", True, "unresolved_conflict"),
        ("我住在上海", "我住在北京", "source_conflict", True, "unresolved_conflict"),
        (
            "补充一下，我住在北京朝阳区",
            "我住在北京",
            "supplement",
            False,
            "legacy_current_snapshot",
        ),
        ("补充一下，我住在上海", "我住在北京", "source_conflict", True, "unresolved_conflict"),
    ],
)
def test_residence_changes_require_specific_original_evidence(
    statement, old, category, pending, change_kind
):
    result = classify(statement, old)
    assert (result.category, result.pending, result.change_kind) == (category, pending, change_kind)


@pytest.mark.parametrize(
    "statement", ["我猜小李现在住在上海", "有人说小李住在上海", "他说“我住在上海”"]
)
def test_third_party_and_quotes_never_gain_first_person_authority(statement):
    result = classify(statement, "我住在北京")
    assert result.pending and result.source_kind == "third_party"
    assert result.category == "source_conflict"


def test_proposed_content_cannot_remove_original_uncertainty():
    result = classify("我可能准备搬到上海", "我住在北京", content="我住在上海")
    assert result.pending and result.category == "uncertain"


def test_unknown_slot_and_ungrounded_evidence_remain_pending():
    assert classify("我喜欢音乐", "我住在北京").pending
    assert classify("我住在上海", evidence="我搬到上海了").pending
    assert classify("新的信息", "原来的信息", key="unrecognized").pending


def test_preferences_and_views_are_not_fact_errors():
    preference = classify("我喜欢咖啡", "我喜欢喝茶", key="preference:饮品")
    opinion = classify("我改变了看法，我现在认为这个方案更合理", "我认为旧方案合理", key="opinion")
    assert preference.category == "preference_change" and not preference.pending
    assert opinion.category == "opinion_change" and not opinion.pending


def test_social_statement_is_not_reinterpreted_as_a_fact_correction():
    result = classify("谢谢你认真倾听", key="social:event-1", kind="recent_event")
    assert result.category == "new_fact" and not result.pending


@pytest.mark.parametrize(
    "statement",
    ["我住在北京", "你记错了，我从来没有住过北京", "我可能准备搬到上海", "我猜小李现在住在上海"],
)
def test_controlled_extraction_preserves_complete_qualifiers(statement):
    drafts = controlled_drafts(statement)
    assert len(drafts) == 1 and drafts[0]["key"] == "residence"
    assert drafts[0]["content"] == drafts[0]["evidence"] == statement


def test_negative_preference_uses_existing_slot_and_unknown_fields_are_rejected():
    (draft,) = controlled_drafts("我现在不喜欢喝茶了")
    assert draft["key"] == "preference:饮品"
    with pytest.raises(ValidationError):
        ChangeDecision(
            category="state_change",
            reason="explicit_move",
            source_kind="user_direct",
            pending=False,
            change_kind="temporal_update",
            model_authorized=True,
        )


@pytest.mark.parametrize(
    ("old", "statement", "key", "reason"),
    [
        ("我住在北京", "我现在住在北京", "residence", "same_residence_value"),
        ("我喜欢喝茶", "我现在喜欢茶", "preference:饮品", "same_preference_value"),
        ("我不喜欢喝茶了", "我现在不喜欢茶", "preference:饮品", "same_preference_value"),
    ],
)
def test_obvious_restatements_have_explicit_no_new_information_reason(old, statement, key, reason):
    decision = classify(statement, old, key=key)
    assert decision.category == "supplement" and decision.reason == reason


def test_canonical_social_evidence_is_not_contaminated_by_unrelated_uncertain_sentence():
    decision = classify(
        "谢谢你认真倾听；我可能准备搬到上海",
        key="social:event",
        kind="recent_event",
        evidence="谢谢你认真倾听",
    )
    assert decision.category == "new_fact" and not decision.pending


def test_different_opinion_topics_are_not_silently_assumed_to_be_a_changed_view():
    decision = classify("我现在认为天空很美", "我认为苹果好吃", key="opinion")
    assert decision.pending and decision.category == "source_conflict"


def test_denial_of_past_location_cannot_correct_a_different_current_location():
    decision = classify("你记错了，我从来没有住过北京", "我现在住在上海")
    assert decision.pending and decision.category == "source_conflict"
    assert decision.reason == "correction_target_unproven"

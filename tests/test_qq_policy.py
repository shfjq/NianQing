"""Permission decisions use trusted state and never perform QQ operations."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from nianqing.qq_policy import PolicyState, QQPolicy, valid_qq_id

NOW = datetime(2026, 11, 6, 2, 0, tzinfo=UTC)  # 10:00 Asia/Shanghai
KNOWN = {"known": True, "is_friend": True}


def policy(**changes):
    return QQPolicy.model_validate({"enabled": True, "allow_private": True, **changes})


def decide(config=None, action="private", target="123", state=None, **changes):
    return (config or policy()).evaluate(
        action,
        target,
        now=changes.pop("now", NOW),
        timezone=changes.pop("timezone", "Asia/Shanghai"),
        state=KNOWN if state is None else state,
        **changes,
    )


def test_all_outbound_permissions_default_to_disabled():
    config = QQPolicy()
    assert config.enabled is False
    assert not any(value for key, value in config.model_dump().items() if key.startswith("allow_"))
    assert decide(config).reason == "social_disabled"
    assert decide(QQPolicy(enabled=True)).reason == "action_disabled"


@pytest.mark.parametrize("value", ["123", "10001", "12345678901234567890"])
def test_exact_qq_ids_accept_positive_ascii_strings(value):
    assert valid_qq_id(value)


@pytest.mark.parametrize(
    "value", ["", "0", "0123", " 123", "123 ", "-123", "１２３", 123, True, "1" * 21]
)
def test_exact_qq_ids_reject_coercion_and_ambiguous_values(value):
    assert not valid_qq_id(value)
    assert decide(target=value).reason == "invalid_target_id"


@pytest.mark.parametrize(
    "changes",
    [
        {"allow_private": "true"},
        {"start_hour": 24},
        {"end_hour": -1},
        {"private_daily_limit": -1},
        {"unanswered_limit": 0},
        {"protected_friends": [123]},
        {"protected_groups": ["0123"]},
        {"per_contact": {"bad": {"daily_limit": 1}}},
        {"per_group": {"123": {"daily_limit": "1"}}},
        {"unrecognized_permission": True},
    ],
)
def test_nested_json_configuration_rejects_invalid_or_ambiguous_values(changes):
    with pytest.raises(ValidationError):
        QQPolicy.model_validate(changes)


def test_nested_preferences_and_extension_declarations_are_normal_json_values():
    config = QQPolicy.model_validate(
        {
            "per_contact": {"123": {"daily_limit": 2, "dnd": True}},
            "per_group": {"999": {"blocked": True}},
            "qq_extensions": ["send_poke", "set_self_longnick"],
        }
    )
    assert config.per_contact["123"].daily_limit == 2
    assert config.per_group["999"].blocked
    assert config.qq_extensions == ["send_poke", "set_self_longnick"]


def test_default_contact_window_is_nine_inclusive_to_twenty_two_exclusive():
    assert decide(now=datetime(2026, 11, 6, 1, tzinfo=UTC)).allowed
    assert decide(now=datetime(2026, 11, 6, 13, 59, tzinfo=UTC)).allowed
    assert decide(now=datetime(2026, 11, 6, 0, 59, tzinfo=UTC)).reason == "outside_contact_window"
    assert decide(now=datetime(2026, 11, 6, 14, tzinfo=UTC)).reason == "outside_contact_window"


def test_contact_windows_support_cross_midnight_and_explicit_full_day():
    overnight = policy(start_hour=22, end_hour=7)
    assert decide(overnight, now=datetime(2026, 11, 6, 14, tzinfo=UTC)).allowed
    assert decide(overnight, now=datetime(2026, 11, 6, 22, tzinfo=UTC)).allowed
    assert decide(overnight).reason == "outside_contact_window"
    assert decide(policy(start_hour=0, end_hour=0)).allowed


def test_contact_window_uses_configured_timezone_instead_of_host_time():
    assert decide(now=NOW, timezone="UTC").reason == "outside_contact_window"
    assert decide(now=NOW, timezone="Asia/Shanghai").allowed
    assert decide(now=NOW.replace(tzinfo=None)).reason == "invalid_time"
    assert decide(timezone="missing/zone").reason == "invalid_timezone"


def test_existing_private_contact_defaults_to_one_proactive_message_per_day():
    assert decide(state={**KNOWN, "private_today": 0}).allowed
    assert decide(state={**KNOWN, "private_today": 1}).reason == "private_daily_limit"
    assert decide(policy(private_daily_limit=0)).reason == "private_daily_limit"


def test_two_unanswered_contacts_stop_future_proactive_contact_without_relationship_penalty():
    state = PolicyState(**KNOWN, unanswered=2)
    before = state.model_dump()
    assert decide(state=state).reason == "unanswered_limit"
    assert state.model_dump() == before
    assert decide(state=PolicyState(**KNOWN, unanswered=0)).allowed


def test_appropriate_interaction_must_explicitly_clear_refusal_in_trusted_state():
    declined = {
        **KNOWN,
        "declined": True,
        "declined_at": datetime(2026, 11, 5, tzinfo=UTC),
        "last_interaction_at": NOW,
    }
    assert decide(state=declined).reason == "contact_declined"
    assert decide(state={**declined, "declined": False}).allowed


@pytest.mark.parametrize(
    ("state", "reason"),
    [
        ({"halted": True}, "halted"),
        ({"blocked": True}, "contact_blocked"),
        ({"declined": True}, "contact_declined"),
        ({"dnd": True}, "do_not_disturb"),
        ({"privacy_allowed": False}, "privacy_denied"),
    ],
)
def test_real_request_does_not_bypass_halt_refusal_dnd_or_privacy(state, reason):
    assert decide(state={**KNOWN, **state}, explicit_request=True).reason == reason


def test_real_request_only_exempts_proactive_window_and_send_frequency():
    assert decide(
        state={**KNOWN, "private_today": 100},
        now=datetime(2026, 11, 6, 15, tzinfo=UTC),
        explicit_request=True,
    ).allowed
    assert decide(QQPolicy(), explicit_request=True).reason == "social_disabled"
    assert decide(policy(allow_private=False), explicit_request=True).reason == "action_disabled"
    assert decide(explicit_request="yes").reason == "invalid_request_flag"


def test_each_contact_has_independent_frequency_preferences():
    config = policy(per_contact={"123": {"daily_limit": 2}, "456": {"dnd": True}})
    assert decide(config, state={**KNOWN, "private_today": 1}).allowed
    assert (
        decide(config, target="789", state={**KNOWN, "private_today": 1}).reason
        == "private_daily_limit"
    )
    assert decide(config, target="456").reason == "do_not_disturb"


def test_contact_daily_zero_and_independent_hours_are_respected():
    assert decide(policy(per_contact={"123": {"daily_limit": 0}})).reason == "private_daily_limit"
    assert (
        decide(policy(per_contact={"123": {"start_hour": 13, "end_hour": 16}})).reason
        == "outside_contact_window"
    )


def test_unfamiliar_private_targets_require_real_known_identity_and_separate_permission():
    assert decide(state={}).reason == "unknown_contact"
    assert decide(state={"known": True}).reason == "stranger_private_disabled"
    assert decide(policy(allow_stranger_private=True), state={"known": True}).allowed


def test_group_uses_group_id_for_configuration_instead_of_member_id():
    config = policy(
        allow_group=True,
        allowed_groups=["999"],
        per_group={"999": {"daily_limit": 1}, "123": {"blocked": True}},
    )
    assert decide(config, action="group", group_id="999").allowed
    assert decide(config, action="group", group_id="888").reason == "group_not_allowed"
    assert (
        decide(config, action="group", group_id="999", state={"group_today": 1}).reason
        == "group_daily_limit"
    )
    assert decide(config, action="group", target="999").allowed


def test_group_and_private_daily_budgets_do_not_consume_each_other():
    config = policy(allow_group=True)
    assert decide(config, action="group", state={"private_today": 100}).allowed
    assert decide(config, state={**KNOWN, "group_today": 100}).allowed
    assert decide(config, action="group", state={"group_today": 3}).reason == "group_daily_limit"


def test_pokes_require_permission_and_bounded_independent_frequency():
    assert decide(action="poke").reason == "action_disabled"
    config = policy(allow_poke=True)
    assert decide(config, action="poke").allowed
    assert (
        decide(config, action="poke", state={**KNOWN, "poke_today": 1}).reason == "poke_daily_limit"
    )
    assert decide(config, action="poke", state={}).reason == "unknown_contact"


def test_group_poke_honors_group_dnd_and_whitelist():
    config = policy(allow_poke=True, allowed_groups=["999"], per_group={"999": {"dnd": True}})
    assert decide(config, action="poke", group_id="999").reason == "do_not_disturb"
    assert decide(config, action="poke", group_id="888").reason == "group_not_allowed"


def test_friend_deletion_requires_switch_precise_id_protection_and_real_evidence():
    assert decide(action="delete_friend", evidence_valid=True).reason == "action_disabled"
    config = policy(allow_delete_friend=True, protected_friends=["456"])
    assert decide(config, action="delete_friend").reason == "evidence_required"
    assert (
        decide(config, action="delete_friend", target="456", evidence_valid=True).reason
        == "protected_friend"
    )
    assert (
        decide(config, action="delete_friend", target="123x", evidence_valid=True).reason
        == "invalid_target_id"
    )
    assert (
        decide(config, action="delete_friend", evidence_valid="true").reason == "evidence_required"
    )
    # No per-action approval or mandatory cooling-off: trusted evidence authorizes immediately.
    assert decide(
        config, action="delete_friend", evidence_valid=True, state={**KNOWN, "unanswered": 0}
    ).allowed


def test_unanswered_messages_alone_do_not_authorize_deleting_friend():
    assert (
        decide(
            policy(allow_delete_friend=True),
            action="delete_friend",
            state={**KNOWN, "unanswered": 100},
            evidence_valid=False,
        ).reason
        == "evidence_required"
    )


def test_leave_group_has_independent_permission_and_protection():
    config = policy(allow_leave_group=True, protected_groups=["999"])
    assert (
        decide(config, action="leave_group", target="999", evidence_valid=True).reason
        == "protected_group"
    )
    assert decide(config, action="leave_group", target="888").reason == "evidence_required"
    assert decide(config, action="leave_group", target="888", evidence_valid=True).allowed
    assert decide(config, action="delete_friend", evidence_valid=True).reason == "action_disabled"


def test_outgoing_friend_request_requires_known_real_interaction_and_separate_switch():
    config = policy(allow_friend_requests=True)
    assert decide(config, action="friend_request", state={}).reason == "evidence_required"
    assert (
        decide(config, action="friend_request", state={"known": True}).reason == "evidence_required"
    )
    assert decide(
        config, action="friend_request", state={"known": True}, evidence_valid=True
    ).allowed
    assert decide(config, action="friend_request", evidence_valid=True).reason == "already_friend"


def test_accept_and_reject_are_separately_authorized_and_can_defer():
    config = policy(allow_accept_friend=True)
    assert decide(config, action="accept_friend").allowed
    assert decide(config, action="reject_friend").reason == "action_disabled"
    assert decide(policy(), action="accept_friend").reason == "action_disabled"


def test_signature_and_each_public_action_have_distinct_permissions():
    config = policy(allow_signature=True, allow_qzone_read=True, allow_qzone_like=True)
    assert decide(config, action="signature").allowed
    assert decide(config, action="qzone_read").allowed
    assert decide(config, action="qzone_like").allowed
    assert decide(config, action="qzone_comment").reason == "action_disabled"
    assert decide(config, action="qzone_post").reason == "action_disabled"


def test_dangerous_and_public_operations_have_separate_daily_budget():
    config = policy(allow_signature=True, allow_delete_friend=True, allow_qzone_post=True)
    for action in ("signature", "delete_friend", "qzone_post"):
        assert (
            decide(config, action=action, evidence_valid=True, state={"operation_today": 3}).reason
            == "operation_daily_limit"
        )
    assert decide(config, state={**KNOWN, "operation_today": 3}).allowed


@pytest.mark.parametrize(
    ("alias", "canonical", "changes", "state"),
    [
        ("private_message", "private", {}, KNOWN),
        ("group_message", "group", {"allow_group": True}, {}),
        ("add_friend", "friend_request", {"allow_friend_requests": True}, {"known": True}),
        ("qzone_feeds", "qzone_read", {"allow_qzone_read": True}, {}),
        ("qzone_publish", "qzone_post", {"allow_qzone_post": True}, {}),
    ],
)
def test_root_action_aliases_have_exactly_the_same_authorization(alias, canonical, changes, state):
    config = policy(**changes)
    assert decide(config, action=alias, state=state, evidence_valid=True) == decide(
        config, action=canonical, state=state, evidence_valid=True
    )


def test_invalid_state_and_nonexistent_actions_fail_closed():
    assert decide(action="invented_qq_tool").reason == "unknown_action"
    assert decide(state={"halted": "false"}).reason == "invalid_policy_state"
    assert decide(state=False).reason == "invalid_policy_state"
    with pytest.raises(ValidationError):
        PolicyState(last_interaction_at=NOW.replace(tzinfo=None))

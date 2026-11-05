"""Capture the real OneBot/NapCat API boundary; never connect to a QQ account."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from nianqing.qq_adapter import QQAdapter, QQResult, qq_id


class Bot:
    def __init__(self):
        self.calls = []
        self.responses = {
            "send_private_msg": {"message_id": 21},
            "send_group_msg": {"message_id": 22},
            "delete_friend": {"result": 0},
            "get_friend_list": [],
            "get_group_list": [],
            "get_group_member_info": {"group_id": 98765, "user_id": 12345},
            "set_self_longnick": {"result": 0},
            "get_qzone_feeds": {"feeds": []},
            "comment_qzone": {"comment_id": "comment-1"},
            "send_qzone_msg": {"tid": "post-1", "time": 7},
        }

    async def call_action(self, action, **params):
        self.calls.append((action, params))
        result = self.responses.get(action)
        if isinstance(result, BaseException):
            raise result
        if callable(result):
            return await result()
        return result


@pytest.fixture
def bot():
    return Bot()


def adapter(bot, *extensions, **kwargs):
    return QQAdapter("onebot-main", "99999", bot, extensions=set(extensions), **kwargs)


def test_capability_matrix_does_not_infer_extensions_from_an_account_or_model(bot):
    capabilities = adapter(bot).capabilities()
    assert capabilities["private_message"]["available"]
    assert capabilities["group_message"]["support"] == "standard"
    assert capabilities["delete_friend"]["support"] == "extension"
    assert not capabilities["delete_friend"]["available"]
    assert not capabilities["qzone_publish"]["available"]
    assert capabilities["add_friend"]["support"] == "unavailable"
    assert not capabilities["add_friend"]["available"]
    assert bot.calls == []


@pytest.mark.parametrize("target", ["", "012345", "-12345", "123.0", "12345 ", "张三", True, 12345])
async def test_exact_ids_are_required_without_implicit_coercion(bot, target):
    assert (await adapter(bot).execute("private_message", target, text="你好")).status == "failed"
    assert bot.calls == []


def test_positive_decimal_identifier_is_preserved_without_numeric_rounding():
    assert qq_id("12345678901234567890") == "12345678901234567890"
    with pytest.raises(ValueError):
        qq_id("123456789012345678901")


async def test_private_message_uses_segment_text_not_executable_cq_code(bot):
    text = "字面文本 [CQ:at,qq=all]"
    result = await adapter(bot).execute("private_message", "12345", text=text)
    assert result.status == "sent" and result.external_id == "21"
    assert result.data == {}  # No fictional receipt/read confirmation.
    assert bot.calls == [
        (
            "send_private_msg",
            {"user_id": "12345", "message": [{"type": "text", "data": {"text": text}}]},
        )
    ]


async def test_group_message_contains_an_explicit_single_member_mention(bot):
    result = await adapter(bot).execute("group_message", "98765", text="你好", at_id="12345")
    assert result.status == "sent" and result.external_id == "22"
    assert bot.calls[0] == (
        "send_group_msg",
        {
            "group_id": "98765",
            "message": [
                {"type": "at", "data": {"qq": "12345"}},
                {"type": "text", "data": {"text": "你好"}},
            ],
        },
    )


@pytest.mark.parametrize("action", ["private_message", "group_message"])
async def test_mention_all_cannot_be_smuggled_as_an_exact_target(bot, action):
    result = await adapter(bot).execute(action, "98765", text="你好", at_id="all")
    assert result.status == "failed" and not bot.calls


async def test_conflicting_group_identifiers_are_not_sent(bot):
    assert (
        await adapter(bot).execute("group_message", "98765", group_id="11111", text="你好")
    ).status == "failed"
    assert not bot.calls


async def test_stranger_private_evidence_never_becomes_a_public_group_fallback(bot):
    result = await adapter(bot).execute(
        "private_message", "12345", group_id="98765", text="私人交流"
    )
    assert result.status == "sent"
    assert bot.calls[0] == (
        "get_group_member_info",
        {"group_id": "98765", "user_id": "12345", "no_cache": True},
    )
    assert bot.calls[1][0] == "send_private_msg"
    assert bot.calls[1][1]["user_id"] == "12345"
    assert "group_id" not in bot.calls[1][1]
    assert all(name != "send_group_msg" for name, _ in bot.calls)


async def test_invalid_member_response_cannot_authorize_a_stranger_private_send(bot):
    bot.responses["get_group_member_info"] = {"group_id": 98765, "user_id": 77777}
    result = await adapter(bot).execute("private_message", "12345", group_id="98765", text="你好")
    assert result.status == "failed" and result.error == "unverified_group_member"
    assert len(bot.calls) == 1


@pytest.mark.parametrize("response", [None, {}, {"status": "ok", "retcode": 0, "data": None}])
async def test_send_without_external_message_id_is_unknown_not_success(bot, response):
    bot.responses["send_private_msg"] = response
    result = await adapter(bot).execute("private_message", "12345", text="你好")
    assert result.status == "unknown" and not result.success
    assert len(bot.calls) == 1  # Adapter has no retry loop.


@pytest.mark.parametrize("identifier", [True, "not-an-id", "123\nsecret", "1" * 21])
async def test_malformed_external_message_identifier_is_not_a_send_receipt(bot, identifier):
    bot.responses["send_private_msg"] = {"message_id": identifier}
    result = await adapter(bot).execute("private_message", "12345", text="你好")
    assert result.status == "unknown" and result.external_id is None


@pytest.mark.parametrize(
    "response",
    [
        {"status": "failed", "retcode": 0, "data": {"message_id": 4}},
        {"status": "ok", "retcode": 1200, "data": {"message_id": 4}},
        {"valid": False, "message": "秘密业务异常"},
        {"success": False},
        {"result": 5},
        {"retCode": "100"},
        {"data": {"code": -6}},
        False,
    ],
)
async def test_platform_envelope_and_business_failures_never_become_success(bot, response):
    bot.responses["delete_friend"] = response
    result = await adapter(bot, "delete_friend").execute("delete_friend", "12345")
    assert result.status == "failed" and result.error == "platform_rejected"
    assert not result.success
    assert bot.calls == [
        ("delete_friend", {"user_id": "12345", "temp_block": False, "temp_both_del": False})
    ]
    assert "秘密" not in result.model_dump_json()


async def test_successful_friend_deletion_requires_platform_list_confirmation(bot):
    result = await adapter(bot, "delete_friend").execute("delete_friend", "12345")
    assert result.status == "verified" and result.data["absent_from_platform_list"]
    assert bot.calls == [
        ("delete_friend", {"user_id": "12345", "temp_block": False, "temp_both_del": False}),
        ("get_friend_list", {}),
    ]


@pytest.mark.parametrize(
    "response",
    [
        [{"user_id": 12345}],
        None,
        [{"nickname": "缺少ID"}],
        [{"user_id": "invalid"}],
        [{"user_id": True}],
    ],
)
async def test_unconfirmed_friend_deletion_is_unknown_and_never_retried(bot, response):
    bot.responses["get_friend_list"] = response
    result = await adapter(bot, "delete_friend").execute("delete_friend", "12345")
    assert result.status == "unknown" and not result.success
    assert len(bot.calls) == 2


async def test_friend_deletion_cannot_target_this_account_or_group_context(bot):
    qq = adapter(bot, "delete_friend")
    assert (await qq.execute("delete_friend", "99999")).status == "failed"
    assert (await qq.execute("delete_friend", "12345", group_id="98765")).status == "failed"
    assert not bot.calls


async def test_group_leave_explicitly_avoids_dismissal_and_confirms_membership(bot):
    result = await adapter(bot).execute("leave_group", "98765")
    assert result.status == "verified"
    assert bot.calls == [
        ("set_group_leave", {"group_id": "98765", "is_dismiss": False}),
        ("get_group_list", {}),
    ]


async def test_remaining_group_membership_is_not_a_successful_leave(bot):
    bot.responses["get_group_list"] = [{"group_id": 98765}]
    assert (await adapter(bot).execute("leave_group", "98765")).status == "unknown"


@pytest.mark.parametrize("approve", [True, False])
async def test_friend_request_uses_actual_event_flag_and_an_explicit_decision(bot, approve):
    result = await adapter(bot).execute(
        "friend_request", "12345", request_flag="real-flag", approve=approve
    )
    assert result.status == "accepted"
    assert bot.calls == [
        ("set_friend_add_request", {"flag": "real-flag", "approve": approve, "remark": ""})
    ]


async def test_friend_request_missing_decision_or_flag_does_not_execute(bot):
    qq = adapter(bot)
    assert (await qq.execute("friend_request", "12345", request_flag="f")).status == "failed"
    assert (await qq.execute("friend_request", "12345", approve=True)).status == "failed"
    assert bot.calls == []


async def test_outgoing_friend_application_is_unavailable_not_emulated(bot):
    assert (await adapter(bot, "add_friend").execute("add_friend", "12345")).status == "unsupported"
    assert not bot.calls


@pytest.mark.parametrize("group", [None, "98765"])
async def test_poke_uses_real_napcat_payload_and_reports_acknowledgement_only(bot, group):
    result = await adapter(bot, "send_poke").execute("poke", "12345", group_id=group)
    assert result.status == "accepted" and result.external_id is None
    assert bot.calls == [
        ("send_poke", {"user_id": "12345", **({"group_id": group} if group else {})})
    ]


async def test_group_poke_support_does_not_infer_private_poke_support(bot):
    qq = adapter(bot, "group_poke")
    assert (await qq.execute("poke", "12345")).status == "unsupported"
    assert not bot.calls
    assert (await qq.execute("poke", "12345", group_id="98765")).status == "accepted"
    assert bot.calls[0][0] == "group_poke"


async def test_signature_uses_longnick_not_a_different_profile_field(bot):
    result = await adapter(bot, "set_self_longnick").execute(
        "signature", text="今天继续认真观察世界。"
    )
    assert result.status == "accepted"
    assert bot.calls == [("set_self_longnick", {"longNick": "今天继续认真观察世界。"})]


async def test_signature_cannot_modify_another_account_or_overflow_length(bot):
    qq = adapter(bot, "set_self_longnick")
    assert (await qq.execute("signature", "12345", text="签名")).status == "failed"
    assert (await qq.execute("signature", text="长" * 121)).status == "failed"
    assert not bot.calls


async def test_qzone_feed_fetch_is_real_bounded_data_not_invented_knowledge(bot):
    bot.responses["get_qzone_feeds"] = {
        "feeds": [
            {
                "uin": 12345,
                "tid": "real-post",
                "content": "一段真实动态",
                "content_complete": True,
                "html": "<script>bad</script>",
                "cookie": "secret",
            }
        ]
        * 20,
        "next_cursor": "opaque",
    }
    result = await adapter(bot, "get_qzone_feeds").execute("qzone_feeds")
    assert result.status == "verified" and len(result.data["feeds"]) == 10
    assert result.data["feeds"][0] == {
        "uin": 12345,
        "tid": "real-post",
        "content": "一段真实动态",
        "content_complete": True,
    }
    assert bot.calls == [("get_qzone_feeds", {"page_num": 1, "count": 10})]
    assert "secret" not in result.model_dump_json() and "<script>" not in result.model_dump_json()


async def test_qzone_like_ack_does_not_invent_a_like_identifier(bot):
    result = await adapter(bot, "like_qzone").execute("qzone_like", "12345", item_id="real-post")
    assert result.status == "accepted" and result.external_id is None
    assert bot.calls == [("like_qzone", {"tid": "real-post", "target_uin": "12345", "abstime": 0})]


async def test_qzone_comment_and_reply_use_actual_parent_identifiers(bot):
    qq = adapter(bot, "comment_qzone")
    result = await qq.execute("qzone_comment", "12345", item_id="post", text="有意思")
    assert result.status == "sent" and result.external_id == "comment-1"
    result = await qq.execute(
        "qzone_reply",
        "12345",
        item_id="post",
        text="谢谢回应",
        comment_id="parent",
        comment_user_id="67890",
    )
    assert result.status == "sent"
    assert bot.calls[-1] == (
        "comment_qzone",
        {
            "tid": "post",
            "target_uin": "12345",
            "content": "谢谢回应",
            "comment_id": "parent",
            "comment_uin": "67890",
        },
    )


async def test_qzone_reply_missing_parent_or_owner_is_not_sent(bot):
    qq = adapter(bot, "comment_qzone")
    result = await qq.execute(
        "qzone_reply", "12345", item_id="post", text="回复", comment_id="parent"
    )
    assert result.status == "failed" and bot.calls == []


async def test_qzone_publish_defaults_to_friends_and_requires_real_tid(bot):
    qq = adapter(bot, "send_qzone_msg")
    result = await qq.execute("qzone_publish", text="今天的学习计划")
    assert result.status == "sent" and result.external_id == "post-1"
    assert bot.calls == [("send_qzone_msg", {"content": "今天的学习计划", "ugc_right": 4})]
    bot.responses["send_qzone_msg"] = {}
    assert (await qq.execute("qzone_publish", text="今天的学习计划")).status == "unknown"


async def test_qzone_public_visibility_is_explicit_and_unsupported_target_rules_rejected(bot):
    qq = adapter(bot, "send_qzone_msg")
    assert (await qq.execute("qzone_publish", text="公开计划", visibility=1)).status == "sent"
    assert bot.calls[0][1]["ugc_right"] == 1
    for visibility in (True, 16, 128, 0):
        assert (
            await qq.execute("qzone_publish", text="计划", visibility=visibility)
        ).status == "failed"
    assert len(bot.calls) == 1


async def test_transport_timeout_is_unknown_without_retry(bot):
    async def wait_forever():
        await asyncio.Event().wait()

    bot.responses["send_private_msg"] = wait_forever
    result = await adapter(bot, timeout_seconds=0.01).execute(
        "private_message", "12345", text="你好"
    )
    assert result.status == "unknown" and result.error == "transport_timeout"
    assert len(bot.calls) == 1


async def test_cancellation_propagates_instead_of_becoming_retryable_failure(bot):
    started = asyncio.Event()

    async def wait_forever():
        started.set()
        await asyncio.Event().wait()

    bot.responses["send_private_msg"] = wait_forever
    task = asyncio.create_task(adapter(bot).execute("private_message", "12345", text="你好"))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(bot.calls) == 1


async def test_transport_exceptions_do_not_leak_tokens_or_message_text(bot):
    bot.responses["send_private_msg"] = RuntimeError("Authorization: secret; text=private")
    result = await adapter(bot).execute("private_message", "12345", text="private")
    assert result.status == "unknown" and result.error == "transport_error"
    assert "secret" not in result.model_dump_json() and "private" not in result.model_dump_json()


async def test_missing_api_is_unsupported_instead_of_simulated_success(bot):
    unavailable = type("ApiNotAvailable", (Exception,), {})
    bot.responses["send_poke"] = unavailable("no action")
    result = await adapter(bot, "send_poke").execute("poke", "12345")
    assert result.status == "unsupported" and not result.success


async def test_friend_query_distinguishes_confirmed_friend_absence_and_failed_observation(bot):
    qq = adapter(bot)
    bot.responses["get_friend_list"] = [{"user_id": 12345}, {"user_id": "67890"}]
    assert await qq.is_friend("12345") is True
    assert await qq.is_friend("11111") is False
    bot.responses["get_friend_list"] = [{"nickname": "missing"}]
    assert await qq.is_friend("12345") is None
    bot.responses["get_friend_list"] = RuntimeError("unavailable")
    assert await qq.is_friend("12345") is None


async def test_member_query_requires_matching_group_and_member_ids(bot):
    qq = adapter(bot)
    assert await qq.is_group_member("98765", "12345") is True
    bot.responses["get_group_member_info"] = {"group_id": 11111, "user_id": 12345}
    assert await qq.is_group_member("98765", "12345") is None
    bot.responses["get_group_member_info"] = {"group_id": 98765, "user_id": 11111}
    assert await qq.is_group_member("98765", "12345") is None


def test_result_success_does_not_include_unknown_or_unsupported():
    for status in ("unknown", "unsupported", "failed", "cancelled"):
        assert not QQResult(status=status).success


async def test_permission_withdrawal_during_member_lookup_blocks_private_dispatch(bot):
    entered, release = asyncio.Event(), asyncio.Event()
    permitted = True

    async def member_lookup():
        entered.set()
        await release.wait()
        return {"group_id": 98765, "user_id": 12345}

    async def guard():
        return permitted

    bot.responses["get_group_member_info"] = member_lookup
    task = asyncio.create_task(
        adapter(bot).execute(
            "private_message", "12345", group_id="98765", text="私人消息", before_dispatch=guard
        )
    )
    await entered.wait()
    permitted = False
    release.set()
    result = await task
    assert result.status == "cancelled" and result.error == "dispatch_permission_withdrawn"
    assert [name for name, _ in bot.calls] == ["get_group_member_info"]


@pytest.mark.parametrize(
    ("action", "target", "options", "extension"),
    [
        ("private_message", "12345", {"text": "你好"}, ""),
        ("group_message", "98765", {"text": "你好", "at_id": "12345"}, ""),
        ("friend_request", "12345", {"request_flag": "real", "approve": True}, ""),
        ("delete_friend", "12345", {}, "delete_friend"),
        ("leave_group", "98765", {}, ""),
        ("poke", "12345", {}, "send_poke"),
        ("poke", "12345", {}, "friend_poke"),
        ("poke", "12345", {"group_id": "98765"}, "group_poke"),
        ("signature", "", {"text": "签名"}, "set_self_longnick"),
        ("qzone_like", "12345", {"item_id": "post"}, "like_qzone"),
        ("qzone_comment", "12345", {"item_id": "post", "text": "评论"}, "comment_qzone"),
        ("qzone_publish", "", {"text": "动态"}, "send_qzone_msg"),
    ],
)
async def test_every_side_effect_checks_final_dispatch_permission(
    bot, action, target, options, extension
):
    guard = AsyncMock(return_value=False)
    result = await adapter(bot, *([extension] if extension else [])).execute(
        action, target, **options, before_dispatch=guard
    )
    assert result.status == "cancelled" and not result.success
    guard.assert_awaited_once_with()
    assert bot.calls == []


async def test_concurrent_executions_on_same_adapter_keep_their_own_guard(bot):
    entered, release = asyncio.Event(), asyncio.Event()

    async def member_lookup():
        entered.set()
        await release.wait()
        return {"group_id": 98765, "user_id": 12345}

    bot.responses["get_group_member_info"] = member_lookup
    qq = adapter(bot)
    allow, deny = AsyncMock(return_value=True), AsyncMock(return_value=False)
    pending = asyncio.create_task(
        qq.execute(
            "private_message", "12345", group_id="98765", text="授权消息", before_dispatch=allow
        )
    )
    await entered.wait()
    denied = await qq.execute("group_message", "98765", text="未授权消息", before_dispatch=deny)
    assert denied.status == "cancelled"
    release.set()
    assert (await pending).status == "sent"
    allow.assert_awaited_once_with()
    deny.assert_awaited_once_with()
    assert [name for name, _ in bot.calls] == ["get_group_member_info", "send_private_msg"]


async def test_guard_context_is_reset_after_cancelled_or_failed_execution(bot):
    qq = adapter(bot)
    deny = AsyncMock(return_value=False)
    assert (
        await qq.execute("private_message", "12345", text="一", before_dispatch=deny)
    ).status == "cancelled"
    assert (await qq.execute("private_message", "12345", text="二")).status == "sent"
    deny.assert_awaited_once_with()
    assert len(bot.calls) == 1


async def test_guard_error_fails_closed_without_logging_private_exception(bot):
    guard = AsyncMock(side_effect=RuntimeError("token=secret"))
    result = await adapter(bot).execute(
        "private_message", "12345", text="私聊", before_dispatch=guard
    )
    assert result.status == "cancelled" and "secret" not in result.model_dump_json()
    assert bot.calls == []


async def test_halt_after_platform_dispatch_does_not_hide_real_deletion_confirmation(bot):
    permitted = True

    async def delete():
        nonlocal permitted
        permitted = False
        return {"result": 0}

    async def guard():
        return permitted

    bot.responses["delete_friend"] = delete
    result = await adapter(bot, "delete_friend").execute(
        "delete_friend", "12345", before_dispatch=guard
    )
    assert result.status == "verified" and not permitted
    assert [name for name, _ in bot.calls] == ["delete_friend", "get_friend_list"]

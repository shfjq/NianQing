"""Real QQ service/adapter/SQLite integration with a captured OneBot boundary.

No transport connects to QQ; captured feeds and API receipts are explicit fixtures.
"""

import json
from datetime import UTC, datetime, timedelta

import pytest

from nianqing.config import Settings
from nianqing.qq import QQInbound
from nianqing.qq_adapter import QQAdapter
from nianqing.service import ChatService
from nianqing.storage import Storage

PLATFORM = "qq-space-captured"
SELF = "99999"
FRIEND = "12345"
OTHER = "67890"
SECRET = "绝密蓝色茶杯的藏匿位置"
EXTENSIONS = {
    "get_qzone_feeds",
    "like_qzone",
    "comment_qzone",
    "send_qzone_msg",
    "set_self_longnick",
}


class CapturedBot:
    def __init__(self):
        self.calls = []
        self.responses = {
            "get_friend_list": [{"user_id": FRIEND}],
            "get_qzone_feeds": {
                "feeds": [
                    {
                        "uin": FRIEND,
                        "tid": "actual-post",
                        "content": "今天完成了重要项目，非常开心！",
                        "content_complete": True,
                    }
                ]
            },
            "like_qzone": None,
            "comment_qzone": {"comment_id": "actual-comment"},
            "send_qzone_msg": {"tid": "own-actual-post", "time": 123},
            "set_self_longnick": {"result": 0},
        }

    async def call_action(self, action, **payload):
        self.calls.append((action, payload))
        result = self.responses.get(action)
        if isinstance(result, BaseException):
            raise result
        return result


class Runtime:
    def __init__(self, path):
        self.path = path
        self.now = datetime(2026, 11, 6, 2, tzinfo=UTC)  # 10:00 in Asia/Shanghai.
        self.bot = CapturedBot()
        self.counter = 0

    async def start(self):
        settings = Settings.model_validate(
            {
                "activity_interval_minutes": 1,
                "activity_daily_limit": 100,
                "qq": {
                    "enabled": True,
                    "allow_qzone_read": True,
                    "allow_qzone_like": True,
                    "allow_qzone_comment": True,
                    "operation_daily_limit": 100,
                },
            }
        )
        self.chat = ChatService(settings, Storage(self.path))
        self.chat.activity.clock = lambda: self.now
        self.chat.social.clock = lambda: self.now
        await self.chat.start()
        self.register()

    def register(self, extensions=EXTENSIONS):
        self.adapter = QQAdapter(PLATFORM, SELF, self.bot, extensions=set(extensions))
        self.chat.qq.register(self.adapter)

    def advance(self, *, days=0):
        self.now += timedelta(minutes=2, days=days)

    def route(self, user=FRIEND, group=None):
        return {
            "platform_id": PLATFORM,
            "self_id": SELF,
            "user_id": user,
            "group_id": group,
            "actor": json.dumps(["aiocqhttp", SELF, user]),
            "scope": json.dumps([PLATFORM, SELF, f"group:{group}" if group else f"private:{user}"]),
        }

    async def contact(self, *, user=FRIEND, group=None, text="谢谢你的理解"):
        self.counter += 1
        event = QQInbound.model_validate(
            {
                **self.route(user, group),
                "message_id": str(self.counter),
                "event_id": f"space-contact:{self.counter}",
                "text": text,
            }
        )
        await self.chat.qq.observe(event)
        return event.model_dump()

    async def rows(self):
        raw = await self.chat.qq.ledger.db(
            lambda conn: [
                dict(row) for row in conn.execute("SELECT * FROM qq_operations ORDER BY rowid")
            ]
        )
        for row in raw:
            for field in ("payload", "result", "evidence"):
                row[field] = json.loads(row[field])
        return raw

    async def receipt_events(self):
        return await self.chat.qq.ledger.db(
            lambda conn: [
                dict(row)
                for row in conn.execute("SELECT * FROM events WHERE id LIKE 'qq-operation:%'")
            ]
        )


@pytest.fixture
async def runtime(tmp_path):
    rig = Runtime(tmp_path / "qq-space.sqlite3")
    await rig.start()
    yield rig
    await rig.chat.close()


async def test_actual_feed_read_receipt_enqueues_a_source_linked_comment_then_dispatches(runtime):
    await runtime.contact()
    assert (await runtime.chat.qq.tick())["status"] == "verified"
    rows = await runtime.rows()
    assert [(row["kind"], row["status"]) for row in rows] == [
        ("qzone_feeds", "verified"),
        ("qzone_comment", "pending"),
    ]
    read, comment = rows
    assert read["payload"]["observed_items"] == [[FRIEND, "actual-post"]]
    assert comment["payload"]["feed_receipt"] == read["id"]
    assert comment["payload"]["item_id"] == "actual-post" and comment["evidence"] == []
    assert comment["user_id"] == FRIEND
    assert [name for name, _ in runtime.bot.calls] == ["get_friend_list", "get_qzone_feeds"]
    runtime.advance()
    result = await runtime.chat.qq.tick()
    assert result["status"] == "sent" and result["external_id"] == "actual-comment"
    assert runtime.bot.calls[-1] == (
        "comment_qzone",
        {
            "tid": "actual-post",
            "target_uin": FRIEND,
            "content": "为你的好消息感到高兴，祝接下来也顺利。",
        },
    )
    assert len(await runtime.receipt_events()) == 2


async def test_like_is_an_alternative_when_comment_permission_is_disabled(runtime):
    runtime.chat.settings.qq.allow_qzone_comment = False
    await runtime.contact()
    await runtime.chat.qq.tick()
    queued = (await runtime.chat.qq.ledger.pending())[0]
    assert queued["kind"] == "qzone_like" and queued["payload"]["item_id"] == "actual-post"
    runtime.advance()
    assert (await runtime.chat.qq.tick())["status"] == "accepted"
    assert runtime.bot.calls[-1] == (
        "like_qzone",
        {"tid": "actual-post", "target_uin": FRIEND, "abstime": 0},
    )


async def test_read_and_later_reaction_share_the_existing_p4_daily_budget(runtime):
    runtime.chat.settings.activity_daily_limit = 1
    await runtime.contact()
    assert (await runtime.chat.qq.tick())["status"] == "verified"
    runtime.advance()
    before = len(runtime.bot.calls)
    assert (await runtime.chat.qq.tick())["status"] == "deferred"
    assert len(runtime.bot.calls) == before
    assert (await runtime.chat.qq.ledger.pending())[0]["kind"] == "qzone_comment"


@pytest.mark.parametrize(
    "response",
    [{}, {"status": "failed", "retcode": 1200, "data": None}, RuntimeError("token=private")],
)
async def test_missing_or_failed_platform_feed_data_never_fabricates_read_receipts(
    runtime, response
):
    runtime.bot.responses["get_qzone_feeds"] = response
    await runtime.contact()
    result = await runtime.chat.qq.tick()
    assert result["status"] in {"unknown", "failed"}
    assert await runtime.chat.qq.ledger.pending() == []
    assert await runtime.receipt_events() == []
    rows = await runtime.rows()
    assert len(rows) == 1 and rows[0]["status"] == result["status"]
    assert "private" not in json.dumps(rows[0]["result"])


async def test_empty_but_real_feed_response_records_only_a_read_not_invented_reactions(runtime):
    runtime.bot.responses["get_qzone_feeds"] = {"feeds": []}
    assert (await runtime.chat.qq.tick())["status"] == "verified"
    assert await runtime.chat.qq.ledger.pending() == []
    assert len(await runtime.receipt_events()) == 1
    assert (await runtime.rows())[0]["payload"]["observed_items"] == []


async def test_unknown_feed_author_is_not_contacted_or_automatically_befriended(runtime):
    await runtime.contact()
    runtime.bot.responses["get_qzone_feeds"]["feeds"][0]["uin"] = OTHER
    assert (await runtime.chat.qq.tick())["status"] == "verified"
    assert await runtime.chat.qq.ledger.pending() == []
    assert await runtime.chat.qq.ledger.contact(PLATFORM, SELF, OTHER) is None


async def test_known_but_unconfirmed_nonfriend_feed_author_is_not_contacted(runtime):
    runtime.bot.responses["get_friend_list"] = []
    await runtime.contact()
    assert (await runtime.chat.qq.ledger.contact(PLATFORM, SELF, FRIEND))["is_friend"] is False
    await runtime.chat.qq.tick()
    assert await runtime.chat.qq.ledger.pending() == []


@pytest.mark.parametrize("flag", ["declined", "blocked", "dnd"])
async def test_explicit_refusal_or_dnd_stops_reactions_to_even_positive_friend_feed(runtime, flag):
    await runtime.contact()
    await runtime.chat.qq.ledger.set_contact(PLATFORM, SELF, FRIEND, **{flag: True})
    await runtime.chat.qq.tick()
    assert await runtime.chat.qq.ledger.pending() == []


@pytest.mark.parametrize(
    "content", ["今天失败了，非常难过", "今天不开心，项目没成功", "只是一段普通记录"]
)
async def test_feed_interpretation_does_not_send_generic_congratulations_for_negative_or_neutral_posts(
    runtime, content
):
    await runtime.contact()
    runtime.bot.responses["get_qzone_feeds"]["feeds"][0]["content"] = content
    await runtime.chat.qq.tick()
    assert await runtime.chat.qq.ledger.pending() == []


@pytest.mark.parametrize("complete", [False, None])
async def test_incomplete_feed_text_cannot_establish_a_positive_event_to_react_to(
    runtime, complete
):
    await runtime.contact()
    runtime.bot.responses["get_qzone_feeds"]["feeds"][0]["content_complete"] = complete
    await runtime.chat.qq.tick()
    assert await runtime.chat.qq.ledger.pending() == []


@pytest.mark.parametrize("kind", ["qzone_like", "qzone_comment", "qzone_reply"])
async def test_space_reaction_cannot_invent_an_unfetched_post_as_its_source(runtime, kind):
    route = await runtime.contact()
    identifier = await runtime.chat.qq.enqueue(
        route,
        kind,
        payload={
            "item_id": "invented-post",
            "feed_receipt": "missing-read",
            "comment": "祝贺",
            "comment_id": "parent",
            "comment_user_id": FRIEND,
        },
    )
    before = len(runtime.bot.calls)
    assert (await runtime.chat.qq.execute(identifier))["status"] == "denied"
    assert len(runtime.bot.calls) == before


async def test_actual_feed_receipt_does_not_authorize_a_different_post_identifier(runtime):
    route = await runtime.contact()
    await runtime.chat.qq.tick()
    read = next(row for row in await runtime.rows() if row["kind"] == "qzone_feeds")
    identifier = await runtime.chat.qq.enqueue(
        route,
        "qzone_comment",
        payload={"item_id": "unfetched-post", "feed_receipt": read["id"], "comment": "祝贺"},
        dedup_key="different-object",
    )
    before = len(runtime.bot.calls)
    assert (await runtime.chat.qq.execute(identifier))["status"] == "denied"
    assert len(runtime.bot.calls) == before


async def test_same_actual_post_is_not_commented_again_after_a_new_days_read(runtime):
    await runtime.contact()
    await runtime.chat.qq.tick()
    runtime.advance()
    await runtime.chat.qq.tick()
    runtime.advance(days=1)
    assert (await runtime.chat.qq.tick())["status"] == "verified"
    assert await runtime.chat.qq.ledger.pending() == []
    rows = await runtime.rows()
    assert len([row for row in rows if row["kind"] == "qzone_feeds"]) == 2
    assert len([row for row in rows if row["kind"] == "qzone_comment"]) == 1
    assert len([call for call in runtime.bot.calls if call[0] == "comment_qzone"]) == 1


@pytest.mark.parametrize("shared", [False, True])
async def test_private_or_person_shared_memory_cannot_be_evidence_for_public_comment(
    runtime, shared
):
    route = await runtime.contact(text=SECRET)
    memories = await runtime.chat.memory.list(route["actor"], route["scope"])
    assert memories
    source = memories[0]["id"]
    if shared:
        assert await runtime.chat.memory.share(route["actor"], route["scope"], source)
    await runtime.chat.qq.tick()
    read = next(row for row in await runtime.rows() if row["kind"] == "qzone_feeds")
    identifier = await runtime.chat.qq.enqueue(
        route,
        "qzone_comment",
        payload={"item_id": "actual-post", "feed_receipt": read["id"], "comment": SECRET},
        evidence=[source],
        dedup_key=f"private-public-{shared}",
    )
    before = len(runtime.bot.calls)
    assert (await runtime.chat.qq.execute(identifier))["status"] == "denied"
    assert len(runtime.bot.calls) == before


@pytest.mark.parametrize("kind", ["signature", "qzone_publish"])
async def test_self_public_action_rejects_private_evidence_even_if_text_could_be_written(
    runtime, kind
):
    route = await runtime.contact(text=SECRET)
    memories = await runtime.chat.memory.list(route["actor"], route["scope"])
    setattr(
        runtime.chat.settings.qq,
        "allow_signature" if kind == "signature" else "allow_qzone_post",
        True,
    )
    identifier = await runtime.chat.qq.enqueue(
        {**route, "user_id": SELF}, kind, payload={"text": SECRET}, evidence=[memories[0]["id"]]
    )
    before = len(runtime.bot.calls)
    assert (await runtime.chat.qq.execute(identifier))["status"] == "denied"
    assert len(runtime.bot.calls) == before


async def test_signature_and_post_candidates_use_only_self_account_generic_templates(runtime):
    runtime.chat.settings.qq.allow_qzone_read = False
    runtime.chat.settings.qq.allow_signature = True
    runtime.chat.settings.qq.allow_qzone_post = True
    await runtime.contact(text=SECRET)
    assert (await runtime.chat.qq.tick())["status"] == "accepted"
    runtime.advance()
    assert (await runtime.chat.qq.tick())["status"] == "sent"
    rows = await runtime.rows()
    assert [row["kind"] for row in rows] == ["signature", "qzone_publish"]
    assert all(row["user_id"] == SELF and row["evidence"] == [] for row in rows)
    assert all(row["scope"].startswith("@qq-public:") for row in rows)
    assert SECRET not in json.dumps(runtime.bot.calls, ensure_ascii=False)
    assert (
        runtime.bot.calls[-1][0] == "send_qzone_msg" and runtime.bot.calls[-1][1]["ugc_right"] == 4
    )
    assert runtime.bot.calls[-2][0] == "set_self_longnick"


async def test_missing_napcat_extension_is_unsupported_without_api_call_or_success_receipt(runtime):
    runtime.register(extensions=())
    assert (await runtime.chat.qq.tick())["status"] == "unsupported"
    assert runtime.bot.calls == [] and await runtime.receipt_events() == []
    assert (await runtime.rows())[0]["status"] == "unsupported"


async def test_p4_emergency_stop_prevents_queued_space_reaction_dispatch(runtime):
    await runtime.contact()
    await runtime.chat.qq.tick()
    pending = (await runtime.chat.qq.ledger.pending())[0]
    await runtime.chat.activity.halt()
    runtime.advance()
    before = len(runtime.bot.calls)
    assert (await runtime.chat.qq.tick())["status"] == "deferred"
    assert (await runtime.chat.qq.execute(pending["id"]))["status"] in {"denied", "cancelled"}
    assert len(runtime.bot.calls) == before


async def test_business_rejection_of_a_space_write_does_not_create_success_experience(runtime):
    await runtime.contact()
    await runtime.chat.qq.tick()
    runtime.bot.responses["comment_qzone"] = {
        "status": "ok",
        "retcode": 0,
        "data": {"valid": False},
    }
    runtime.advance()
    assert (await runtime.chat.qq.tick())["status"] == "failed"
    rows = await runtime.rows()
    comment = next(row for row in rows if row["kind"] == "qzone_comment")
    assert comment["status"] == "failed"
    assert all(
        event["id"] != "qq-operation:" + comment["id"] for event in await runtime.receipt_events()
    )
    assert len(await runtime.receipt_events()) == 1  # The prior successful read remains true.

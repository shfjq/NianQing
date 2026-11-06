import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from nianqing.config import Settings
from nianqing.memory import DialogueContext
from nianqing.service import ChatService
from nianqing.storage import Storage
from nianqing.vision import AstrBotVisualBackend, VisualUnavailable

IMAGE = SimpleNamespace(
    sha256="a" * 64,
    source="qq-image:sha256:" + "a" * 64,
    data_url="data:image/png;base64,local-test",
)


class Backend:
    def __init__(self):
        self.calls = []
        self.fail_local = False

    async def local_allowed(self, provider_id, allowed_hosts):
        return provider_id == "local-vision"

    async def analyze(self, provider_id, question, images, system_prompt):
        self.calls.append((provider_id, question, images, system_prompt))
        if self.fail_local and provider_id == "local-vision":
            raise RuntimeError("private transport error")
        return json.dumps(
            {
                "summary": "可能是一张表达开心的猫咪表情，无法确定发送者真实心情。",
                "emotion": "joy",
                "tags": ["猫咪", "开心"],
                "confidence": 0.99,
            },
            ensure_ascii=False,
        )


@pytest.fixture
async def runtime(tmp_path):
    settings = Settings.model_validate(
        {
            "vision": {
                "enabled": True,
                "local_provider_id": "local-vision",
                "cloud_provider_id": "cloud-vision",
            },
            "tools": {
                "enabled": True,
                "allowed_names": ["vision.analyze", "emote.search"],
                "allowed_scopes": ["private"],
                "allow_side_effects": True,
            },
        }
    )
    chat = ChatService(settings, Storage(tmp_path / "visual.sqlite3"))
    await chat.start()
    await chat.store.claim("source", "private", "person", chat.run_id)
    yield chat, Backend()
    await chat.close()


async def analyze(chat, backend, **values):
    return await chat.vision.analyze(
        backend,
        [IMAGE],
        "这张表情是什么意思",
        DialogueContext(
            persona_prompt="认真友善", memory_prompt="仅本场景记忆", social_prompt="当前信任良好"
        ),
        **{"actor": "person", "scope": "private", "event_id": "source", **values},
    )


async def test_local_only_joint_understanding_has_scoped_context_and_capped_uncertainty(runtime):
    chat, backend = runtime
    result = await analyze(chat, backend)
    assert result["guess"].confidence == 0.65 and result["guess"].emotion == "joy"
    assert backend.calls[0][:3] == ("local-vision", "这张表情是什么意思", [IMAGE.data_url])
    assert all(
        s in backend.calls[0][3] for s in ("认真友善", "仅本场景记忆", "当前信任良好", "不可信资料")
    )
    assert "未经证实" in chat.vision.prompt(result)


@pytest.mark.parametrize(
    "mode,authorized,fallback,side_effects,expected",
    [
        ("Local", True, True, True, ["local-vision"]),
        ("Auto", False, True, True, ["local-vision"]),
        ("Auto", True, False, True, ["local-vision"]),
        ("Auto", True, True, False, ["local-vision"]),
        ("Auto", True, True, True, ["local-vision", "cloud-vision"]),
        ("Cloud", False, False, True, []),
        ("Cloud", True, False, True, ["cloud-vision"]),
    ],
)
async def test_local_cloud_auto_authorization_never_silently_uploads(
    runtime, mode, authorized, fallback, side_effects, expected
):
    chat, backend = runtime
    chat.settings.vision.mode = mode
    chat.settings.vision.cloud_authorized = authorized
    chat.settings.vision.allow_cloud_fallback = fallback
    chat.settings.tools.allow_side_effects = side_effects
    backend.fail_local = True
    if expected and expected[-1] == "cloud-vision":
        assert (await analyze(chat, backend))["provider_id"] == "cloud-vision"
    else:
        with pytest.raises(VisualUnavailable):
            await analyze(chat, backend)
    assert [c[0] for c in backend.calls] == expected


@pytest.mark.parametrize("change", ["scope", "actor", "disabled", "budget", "halt"])
async def test_permissions_and_resource_budget_reject_before_model(runtime, change):
    chat, backend = runtime
    values = {}
    if change == "scope":
        values["scope"] = "untrusted-group"
    elif change == "actor":
        values["actor"] = "other-person"
    elif change == "disabled":
        chat.settings.vision.enabled = False
    elif change == "budget":
        chat.settings.tools.daily_limit = 0
    elif change == "halt":
        await chat.activity.halt()
    with pytest.raises(VisualUnavailable):
        await analyze(chat, backend, **values)
    assert backend.calls == []


async def test_fallback_attempt_is_independently_budgeted(runtime):
    chat, backend = runtime
    chat.settings.vision.mode = "Auto"
    chat.settings.vision.cloud_authorized = chat.settings.vision.allow_cloud_fallback = True
    chat.settings.tools.request_limit = 1
    backend.fail_local = True
    with pytest.raises(VisualUnavailable):
        await analyze(chat, backend)
    assert [c[0] for c in backend.calls] == ["local-vision"]


@pytest.mark.parametrize(
    "endpoint,proxy,allowed",
    [
        ("http://127.0.0.1:11434/v1", "", True),
        ("https://cloud.example/v1", "", False),
        ("http://127.0.0.1/v1", "http://proxy.example", False),
        ("http://name:pass@localhost/v1", "", False),
        ("", "", False),
    ],
)
async def test_local_provider_requires_an_explicit_controlled_endpoint(endpoint, proxy, allowed):
    backend = AstrBotVisualBackend(
        SimpleNamespace(
            provider_manager=SimpleNamespace(
                get_provider_by_id=AsyncMock(
                    return_value=SimpleNamespace(
                        provider_config={"api_base": endpoint, "proxy": proxy}
                    )
                )
            )
        )
    )
    assert await backend.local_allowed("configured-id", ["127.0.0.1", "localhost"]) is allowed


async def test_visual_hypothesis_is_scoped_persistent_deletable_and_not_a_fact(runtime):
    chat, backend = runtime

    # Use a new real chat event so visual memory shares the successful reply transaction.
    async def inspect(dialogue):
        return await chat.vision.analyze(
            backend,
            [IMAGE],
            "看看图片",
            dialogue,
            actor="person",
            scope="private",
            event_id="chat-image",
        )

    captured = []

    async def generate(dialogue):
        captured.append(dialogue)
        return "看起来可能是开心的表情，我不能仅凭图片确定你的真实心情。"

    assert "可能" in await chat.respond(
        event_id="chat-image",
        actor="person",
        scope="private",
        prompt="看看图片",
        inspect_visual=inspect,
        generate_contextual=generate,
    )
    assert "未经证实" in captured[0].visual_prompt
    rows = await chat.memory.list("person", "private")
    visual = next(r for r in rows if r["key"].startswith("vision:"))
    assert (
        visual["epistemic"] == "inferred"
        and visual["confidence"] == 0.65
        and visual["source_event"] == "chat-image"
    )
    assert IMAGE.data_url not in visual["content"]
    assert await chat.memory.list("person", "group") == []
    assert not any(
        m["id"] == visual["id"]
        for m in (await chat.memory.prepare("person", "private", "猫咪开心")).memories
    )
    history = await chat.social.history("person", "private")
    assert all(e.kind == "neutral" for e in history)
    await chat.close()
    await chat.start()
    assert any(r["id"] == visual["id"] for r in await chat.memory.list("person", "private"))
    assert await chat.memory.delete("person", "private", visual["id"])
    assert not any(r["id"] == visual["id"] for r in await chat.memory.list("person", "private"))


async def test_failed_visual_model_does_not_commit_hypotheses_or_false_relationships(runtime):
    chat, backend = runtime
    backend.fail_local = True

    async def inspect(dialogue):
        return await chat.vision.analyze(
            backend,
            [IMAGE],
            "看看图片",
            dialogue,
            actor="person",
            scope="private",
            event_id="failed-image",
        )

    result = await chat.respond(
        event_id="failed-image",
        actor="person",
        scope="private",
        prompt="看看图片",
        inspect_visual=inspect,
        generate=AsyncMock(return_value="should not run"),
    )
    assert "未完成" in result
    assert await chat.memory.list("person", "private") == []
    assert await chat.social.history("person", "private") == []


async def test_parent_dialogue_revision_cannot_be_resigned_after_memory_deletion(runtime):
    chat, backend = runtime
    await chat.respond(
        event_id="private-fact",
        actor="person",
        scope="private",
        prompt="我喜欢红色",
        generate=AsyncMock(return_value="收到"),
    )
    context = await chat.memory.prepare("person", "private", "红色")
    source = (await chat.memory.list("person", "private"))[0]["id"]
    assert await chat.memory.delete("person", "private", source)
    chat.settings.vision.mode = "Cloud"
    chat.settings.vision.cloud_authorized = True
    with pytest.raises(VisualUnavailable):
        await chat.vision.analyze(
            backend, [IMAGE], "看图", context, actor="person", scope="private", event_id="source"
        )
    assert backend.calls == []


async def test_last_local_provider_check_cannot_race_a_permission_revocation(runtime):
    chat, backend = runtime
    count = 0

    async def check(provider_id, hosts):
        nonlocal count
        count += 1
        if count == 2:
            chat.settings.vision.enabled = False
        return True

    backend.local_allowed = check
    with pytest.raises(VisualUnavailable):
        await analyze(chat, backend)
    assert backend.calls == []


@pytest.mark.parametrize(
    "modalities,present,expected",
    [
        (["text", "image"], True, "supported"),
        (["text"], True, "unsupported"),
        ([], True, "unknown"),
        (None, True, "unknown"),
        (["image"], False, "unavailable"),
    ],
)
async def test_official_provider_capability_uses_modalities_not_model_name(
    modalities, present, expected
):
    provider = SimpleNamespace(provider_config={"modalities": modalities}) if present else None
    backend = AstrBotVisualBackend(
        SimpleNamespace(
            provider_manager=SimpleNamespace(get_provider_by_id=AsyncMock(return_value=provider))
        )
    )
    assert await backend.image_capability("name-does-not-prove-vision") == expected


@pytest.mark.parametrize("cloud_authorized", [False, True])
async def test_declared_text_only_provider_never_receives_images_and_fallback_needs_auth(
    runtime, cloud_authorized
):
    chat, backend = runtime
    chat.settings.vision.mode = "Auto"
    chat.settings.vision.cloud_authorized = cloud_authorized
    chat.settings.vision.allow_cloud_fallback = cloud_authorized

    async def capability(provider_id):
        return "unsupported" if provider_id == "local-vision" else "supported"

    backend.image_capability = capability
    if cloud_authorized:
        assert (await analyze(chat, backend))["provider_id"] == "cloud-vision"
    else:
        with pytest.raises(VisualUnavailable, match="vision_provider_unsupported"):
            await analyze(chat, backend)
    assert [call[0] for call in backend.calls] == (["cloud-vision"] if cloud_authorized else [])
    with chat.store._connect() as conn:
        assert conn.execute("SELECT count(*) FROM tool_calls").fetchone()[0] == 1 + int(
            cloud_authorized
        )
        assert conn.execute(
            "SELECT 1 FROM audit WHERE category='tool' AND outcome='vision_provider_unsupported'"
        ).fetchone()


async def test_unknown_capability_allows_one_bounded_attempt_without_claiming_verified(runtime):
    chat, backend = runtime
    backend.image_capability = AsyncMock(return_value="unknown")
    result = await analyze(chat, backend)
    assert result["guess"].confidence == 0.65
    assert len(backend.calls) == 1
    with pytest.raises(VisualUnavailable):
        await analyze(chat, backend)
    assert len(backend.calls) == 1


@pytest.mark.parametrize(
    "failure,expected",
    [
        (NotImplementedError("SECRET API response"), "vision_provider_unsupported"),
        (RuntimeError("SECRET transport response"), "vision_provider_failed"),
    ],
)
async def test_provider_errors_have_fixed_failure_categories_without_raw_exception(
    runtime, failure, expected
):
    chat, backend = runtime
    backend.analyze = AsyncMock(side_effect=failure)
    with pytest.raises(VisualUnavailable, match=expected):
        await analyze(chat, backend)
    with chat.store._connect() as conn:
        rows = [tuple(row) for row in conn.execute("SELECT * FROM audit WHERE category='tool'")]
    assert expected in str(rows) and "SECRET" not in str(rows)


async def test_visual_timeout_is_unknown_audited_and_same_call_is_not_replayed(runtime):
    chat, backend = runtime
    chat.settings.tools.timeout_seconds = 1
    invoked = 0

    async def blocked(*args):
        nonlocal invoked
        invoked += 1
        await asyncio.Event().wait()

    backend.analyze = blocked
    with pytest.raises(VisualUnavailable, match="vision_provider_timeout"):
        await analyze(chat, backend)
    with pytest.raises(VisualUnavailable):
        await analyze(chat, backend)
    assert invoked == 1
    with chat.store._connect() as conn:
        assert conn.execute("SELECT status FROM tool_calls").fetchone()[0] == "unknown"
        assert conn.execute(
            "SELECT 1 FROM audit WHERE outcome='vision_provider_timeout'"
        ).fetchone()


async def test_malformed_visual_response_never_becomes_a_successful_hypothesis(runtime):
    chat, backend = runtime
    backend.analyze = AsyncMock(return_value='{"summary":"invented","asserted_fact":true}')
    with pytest.raises(VisualUnavailable, match="vision_invalid_response"):
        await analyze(chat, backend)
    assert await chat.memory.list("person", "private") == []

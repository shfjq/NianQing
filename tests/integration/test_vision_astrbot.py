"""Actual AstrBot pipeline and multimodal Provider API, with local test outputs."""

import base64
import hashlib
import io
import json
import sys

import pytest
from PIL import Image as PILImage
from test_astrbot import dialogue_keys, official_pipeline

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def picture_bytes():
    output = io.BytesIO()
    PILImage.new("RGB", (3, 3), "red").save(output, format="PNG")
    return output.getvalue()


def picture():
    from astrbot.api.message_components import Image

    return Image.fromBase64(base64.b64encode(picture_bytes()).decode())


async def load_visual(runtime, event, **overrides):
    _, scope = dialogue_keys(event)
    return await runtime.load(
        {
            "data_path": "p62-" + str(event.message_obj.message_id),
            "vision": {
                "enabled": True,
                "local_provider_id": "session-model",
                "cloud_provider_id": "configured-model",
                **overrides,
            },
            "tools": {
                "enabled": True,
                "allowed_names": ["vision.analyze", "emote.search"],
                "allowed_scopes": [scope],
                "allow_side_effects": True,
            },
        }
    )


@pytest.mark.parametrize("remote", [False, True])
async def test_p62_real_multimodal_api_receives_verified_bytes_and_chat_state(
    loaded_plugin, monkeypatch, remote
):
    from astrbot.api.message_components import Image

    runtime = loaded_plugin.runtime
    event = runtime.event("念晴 这张表情可能是什么意思，谢谢你", message_id="joint-" + str(remote))
    plugin = await load_visual(runtime, event)
    if remote:
        private_url = "https://gchat.qpic.cn/test?private_signed_token=never-persist"
        event.message_obj.message.append(Image.fromURL(private_url))
        calls = []

        async def fetch(url, max_bytes):
            calls.append(url)
            return picture_bytes()

        monkeypatch.setattr(sys.modules[plugin.__class__.__module__], "bounded_qq_fetch", fetch)
    else:
        event.message_obj.message.append(picture())
    pipeline = await official_pipeline(runtime)
    await pipeline.execute(event)
    provider = runtime.providers.providers["session-model"]
    assert len(provider.vision_calls) == 1 and len(provider.calls) == 1
    call = provider.vision_calls[0]
    assert "这张表情" in call["prompt"] and call["image_urls"][0].startswith(
        "data:image/png;base64,"
    )
    assert all(
        value in call["system_prompt"]
        for value in ("念晴", "授权记忆", "社交与情绪提示", "不可信资料")
    )
    assert "未经证实" in provider.calls[0]["system_prompt"]
    assert "可能" in event.sent_texts[0] or "这张表情" in event.sent_texts[0]
    actor, scope = dialogue_keys(event)
    memory = next(
        m for m in await plugin.service.memory.list(actor, scope) if m["key"].startswith("vision:")
    )
    assert memory["epistemic"] == "inferred" and memory["confidence"] == 0.65
    assert "data:image" not in memory["content"] and "private_signed_token" not in memory["content"]
    if remote:
        assert calls == [private_url]
    assert runtime.providers.providers["configured-model"].vision_calls == []


@pytest.mark.parametrize("authorized", [False, True])
async def test_p62_auto_fallback_is_only_used_when_user_authorized(loaded_plugin, authorized):
    runtime = loaded_plugin.runtime
    event = runtime.event("念晴 看图", message_id="auto-" + str(authorized))
    event.message_obj.message.append(picture())
    await load_visual(
        runtime, event, mode="Auto", cloud_authorized=authorized, allow_cloud_fallback=authorized
    )
    runtime.providers.providers["session-model"].failure = RuntimeError("local unavailable")
    results = await runtime.dispatch(event)
    cloud = runtime.providers.providers["configured-model"]
    assert len(cloud.vision_calls) == int(authorized)
    assert len(cloud.calls) == int(authorized)
    assert ("未完成" in results[0]) is not authorized


async def test_p62_revoking_cloud_after_analysis_prevents_cloud_reply(loaded_plugin, monkeypatch):
    runtime = loaded_plugin.runtime
    event = runtime.event("念晴 看图", message_id="revoke-cloud")
    event.message_obj.message.append(picture())
    plugin = await load_visual(runtime, event, mode="Cloud", cloud_authorized=True)

    async def revoke(*args, **kwargs):
        plugin.settings.vision.cloud_authorized = False
        return []

    monkeypatch.setattr(plugin.service.vision, "search_emotes", revoke)
    results = await runtime.dispatch(event)
    cloud = runtime.providers.providers["configured-model"]
    assert len(cloud.vision_calls) == 1 and cloud.calls == []
    assert "未完成" in results[0] or "本次结果已撤回" in results[0]
    actor, scope = dialogue_keys(event)
    assert await plugin.service.memory.list(actor, scope) == []


async def test_p62_private_image_interpretation_is_not_sent_to_another_group(loaded_plugin):
    runtime = loaded_plugin.runtime
    private = runtime.event("念晴 看图", message_id="privacy-private")
    group = runtime.event("念晴 看群图片", group="77777", message_id="privacy-group")
    plugin = await load_visual(runtime, private)
    _, group_scope = dialogue_keys(group)
    plugin.settings.tools.allowed_scopes.append(group_scope)
    provider = runtime.providers.providers["session-model"]
    provider.visualizer = lambda call: {
        "summary": "私人秘密红色钥匙",
        "emotion": "neutral",
        "tags": ["钥匙"],
        "confidence": 0.6,
    }
    private.message_obj.message.append(picture())
    await runtime.dispatch(private)
    provider.visualizer = None
    group.message_obj.message.append(picture())
    await runtime.dispatch(group)
    assert "私人秘密红色钥匙" not in provider.vision_calls[-1]["system_prompt"]
    actor, scope = dialogue_keys(group)
    assert all(
        "私人秘密红色钥匙" not in m["content"]
        for m in await plugin.service.memory.list(actor, scope)
    )


async def test_p62_authorized_emote_lookup_uses_gateway_without_image_send(loaded_plugin):
    runtime = loaded_plugin.runtime
    event = runtime.event("念晴 表情 查找 开心", message_id="emote-lookup")
    actor, scope = dialogue_keys(event)
    plugin = await load_visual(runtime, event)
    root = runtime.root / "authorized-emotes"
    root.mkdir(exist_ok=True)
    data = picture_bytes()
    (root / "happy.png").write_bytes(data)
    manifest = root / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "items": [
                    {
                        "id": "happy",
                        "file": "happy.png",
                        "tags": ["开心"],
                        "aliases": ["高兴"],
                        "actors": [actor],
                        "scopes": [scope],
                        "source": "用户授权测试包",
                        "license": "用户自有",
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                ],
            },
            ensure_ascii=False,
        )
    )
    plugin.settings.vision.emote_manifest = str(manifest)
    plugin.settings.vision.emote_root = str(root)
    results = await runtime.dispatch(event)
    assert "happy" in results[0] and str(root) not in results[0]
    assert runtime.providers.providers["session-model"].vision_calls == []
    assert runtime.qq_bot.calls == []

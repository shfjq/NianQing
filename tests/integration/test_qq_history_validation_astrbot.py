"""B1 social provider resolution cannot upload a stale retained reply."""

import pytest
from test_memory_candidates_astrbot import provider_calls
from test_prepare_safety_astrbot import fail_source, introduce

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


async def test_social_provider_selection_await_revalidates_history_before_llm(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "b1-social-provider-await"})
    provider, owner, scope, memory = await introduce(runtime, plugin, "b1-social-source")
    snapshot = await plugin.service.activity.context(owner, scope, "qq_social")
    assert snapshot["history"]
    before = provider_calls(runtime)
    exception = plugin.service.memory.__class__.__module__.rsplit(".", 1)[0] + ".memory"
    import importlib

    MemoryContextChanged = importlib.import_module(exception).MemoryContextChanged

    async def resolve():
        fail_source(plugin, memory)
        return provider

    monkeypatch.setattr(plugin.context, "get_using_provider_async", resolve)
    with pytest.raises(MemoryContextChanged):
        await plugin._generate_social(snapshot)

    assert provider_calls(runtime) == before
    assert runtime.qq_bot.calls == []

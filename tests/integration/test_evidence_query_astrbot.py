"""C3-A trusted commands through real AstrBot; all model/platform IO is captured."""

import json

import pytest
from test_astrbot import dialogue_keys, extraction_rows

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def head(plugin, memory_id):
    with plugin.store._connect() as conn:
        return conn.execute(
            "SELECT current_revision_id FROM memory_v2_meta WHERE memory_id=?", (memory_id,)
        ).fetchone()[0]


def model_calls(runtime):
    provider = runtime.providers.providers["session-model"]
    return tuple(
        len(getattr(provider, name))
        for name in ("calls", "extraction_calls", "appraisal_calls", "planning_calls")
    )


def watch_queries(plugin, monkeypatch):
    captured = []
    original = plugin.service.memory.evidence

    async def inspect(owner, scope, memory_id, **kwargs):
        result = await original(owner, scope, memory_id, **kwargs)
        captured.append((owner, scope, memory_id, kwargs, result))
        return result

    monkeypatch.setattr(plugin.service.memory, "evidence", inspect)
    return captured


async def confirmed_fact(runtime, plugin, prefix):
    event = runtime.event("念晴 我可能准备搬到上海", message_id=prefix + "-candidate")
    await runtime.dispatch(event)
    actor, scope = dialogue_keys(event)
    claim = next(
        row
        for row in await plugin.service.memory.list(actor, scope)
        if row["key"].startswith("claim:")
    )
    result = await runtime.dispatch(
        runtime.event(
            f"念晴 记忆 确认 {claim['id']} 我现在住在上海", message_id=prefix + "-confirmation"
        )
    )
    assert "不是外部独立验证" in str(result)
    fact = next(
        row for row in await plugin.service.memory.list(actor, scope) if row["key"] == "residence"
    )
    return actor, scope, claim["id"], fact["id"]


async def test_c3a_command_uses_trusted_context_and_exact_evidence_without_provider(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3a-framework-exact"})
    actor, scope, claim, fact = await confirmed_fact(runtime, plugin, "c3a-exact")
    fact_revision, claim_revision = head(plugin, fact), head(plugin, claim)
    captured = watch_queries(plugin, monkeypatch)
    before = model_calls(runtime)
    with plugin.store._connect() as conn:
        state = {
            table: conn.execute(f"SELECT * FROM {table}").fetchall()
            for table in ("persona", "persona_history", "social_events", "goals", "goal_history")
        }
    query = runtime.event(f"念晴 记忆 依据 {fact}", message_id="c3a-exact-inspection")
    response = await runtime.dispatch(query)
    owner, scene, memory_id, kwargs, result = captured[-1]
    assert (owner, scene, memory_id) == (actor, scope, fact)
    assert kwargs["request_event"] == json.dumps([scope, "c3a-exact-inspection"])
    assert kwargs["run_id"] == plugin.service.run_id
    assert result["status"] == "available"
    assert result["current_revision_id"] == fact_revision
    valid = [item for item in result["sources"] if item["supports_current"]]
    assert len(valid) == 1 and valid[0]["revision_id"] == claim_revision
    assert valid[0]["memory_id"] == claim and valid[0]["role"] == "primary"
    assert result["independent_sources"] == 1
    assert fact_revision in str(response) and claim_revision in str(response)
    assert "上海" not in str(result) and "上海" not in str(response)
    assert model_calls(runtime) == before and runtime.qq_bot.calls == []
    with plugin.store._connect() as conn:
        assert all(
            conn.execute(f"SELECT * FROM {table}").fetchall() == value
            for table, value in state.items()
        )


async def test_c3a_summary_command_binds_formation_to_exact_source_versions(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3a-framework-summary"})
    runtime.providers.providers["session-model"].extractor = extraction_rows
    event = runtime.event("念晴 我喜欢喝乌龙茶", message_id="c3a-summary-drink")
    await runtime.dispatch(event)
    await runtime.dispatch(runtime.event("念晴 我的爱好是木工", message_id="c3a-summary-hobby"))
    actor, scope = dialogue_keys(event)
    sources = [
        row
        for row in await plugin.service.memory.list(actor, scope)
        if row["key"] in {"preference:饮品", "hobby:木工"}
    ]
    assert len(sources) == 2
    expected = {row["id"]: head(plugin, row["id"]) for row in sources}
    before = model_calls(runtime)
    await runtime.dispatch(
        runtime.event("念晴 记忆 总结 " + " ".join(expected), message_id="c3a-summary-create")
    )
    summary = next(
        row for row in await plugin.service.memory.list(actor, scope) if row["kind"] == "summary"
    )
    summary_revision = head(plugin, summary["id"])
    with plugin.store._connect() as conn:
        links = conn.execute(
            "SELECT target_revision,evidence_revision FROM memory_associations "
            "WHERE source_revision=? AND relation_type='derived_from' AND status='active'",
            (summary_revision,),
        ).fetchall()
    assert {tuple(row) for row in links} == {(revision, revision) for revision in expected.values()}
    captured = watch_queries(plugin, monkeypatch)
    response = await runtime.dispatch(
        runtime.event(f"念晴 记忆 依据 {summary['id']}", message_id="c3a-summary-query")
    )
    result = captured[-1][-1]
    assert result["status"] == "available" and result["current_revision_id"] == summary_revision
    actual = {
        item["memory_id"]: item["revision_id"]
        for item in result["sources"]
        if item["supports_current"]
    }
    assert actual == expected
    assert all(revision in str(response) for revision in expected.values())
    assert "乌龙茶" not in str(response) and "木工" not in str(response)
    assert model_calls(runtime) == before


async def test_c3a_private_evidence_is_isolated_and_deleted_history_stays_unavailable(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3a-framework-privacy"})
    actor, scope, claim, fact = await confirmed_fact(runtime, plugin, "c3a-private")
    fact_revision, claim_revision = head(plugin, fact), head(plugin, claim)
    captured = watch_queries(plugin, monkeypatch)
    before = model_calls(runtime)
    for index, options in enumerate(({"group": "20001"}, {"group": "20002"}, {"sender": "10002"})):
        response = await runtime.dispatch(
            runtime.event(
                f"念晴 记忆 依据 {fact}", message_id=f"c3a-private-deny-{index}", **options
            )
        )
        report = captured[-1][-1]
        assert report["status"] == "unavailable"
        assert report["sources"] == report["derived"] == []
        assert fact_revision not in str(response) and claim_revision not in str(response)
    await runtime.dispatch(
        runtime.event(f"念晴 记忆 删除 {claim}", message_id="c3a-private-delete")
    )
    response = await runtime.dispatch(
        runtime.event(f"念晴 记忆 依据 {fact}", message_id="c3a-private-query-after-delete")
    )
    assert captured[-1][-1]["status"] == "unavailable"
    assert fact_revision not in str(response) and claim_revision not in str(response)
    assert await plugin.service.memory.list(actor, scope) == []
    with plugin.store._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM memory_revisions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM memory_associations").fetchone()[0] == 0
    assert model_calls(runtime) == before and runtime.qq_bot.calls == []


async def test_c3a_actual_shared_current_fact_does_not_grant_private_evidence_queries(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3a-framework-shared-current"})
    introduced = runtime.event("念晴 我喜欢喝乌龙茶", message_id="c3a-shared-origin")
    await runtime.dispatch(introduced)
    actor, scope = dialogue_keys(introduced)
    fact = next(
        row
        for row in await plugin.service.memory.list(actor, scope)
        if row["key"] == "preference:饮品"
    )
    revision = head(plugin, fact["id"])
    result = await runtime.dispatch(
        runtime.event(f"念晴 记忆 共享 {fact['id']}", message_id="c3a-share-current-grant")
    )
    assert "已授权" in str(result)
    captured = watch_queries(plugin, monkeypatch)
    before = model_calls(runtime)
    for group in ("20001", "20002"):
        event = runtime.event(
            f"念晴 记忆 依据 {fact['id']}", group=group, message_id="c3a-shared-denial-" + group
        )
        _, group_scope = dialogue_keys(event)
        assert any(
            row["id"] == fact["id"] for row in await plugin.service.memory.list(actor, group_scope)
        )
        response = await runtime.dispatch(event)
        assert captured[-1][-1]["status"] == "unavailable"
        assert revision not in str(response) and "乌龙茶" not in str(response)
    await runtime.dispatch(
        runtime.event(f"念晴 记忆 依据 {fact['id']}", message_id="c3a-shared-private-query")
    )
    assert captured[-1][-1]["status"] == "available"
    assert model_calls(runtime) == before


async def test_c3a_reassessment_queries_only_the_independent_current_evidence(
    loaded_plugin, monkeypatch
):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "c3a-framework-reassessment"})
    actor, scope, first, fact = await confirmed_fact(runtime, plugin, "c3a-reassess")
    old_fact_revision = head(plugin, fact)
    await runtime.dispatch(
        runtime.event("念晴 我可能住在上海", message_id="c3a-reassess-candidate-b")
    )
    second = next(
        row
        for row in await plugin.service.memory.list(actor, scope)
        if row["key"].startswith("claim:") and row["id"] != first
    )
    await runtime.dispatch(
        runtime.event(
            f"念晴 记忆 确认 {second['id']} 我目前住在上海", message_id="c3a-reassess-proof-b"
        )
    )
    second_revision = head(plugin, second["id"])
    await runtime.dispatch(
        runtime.event(f"念晴 记忆 撤销证据 {first}", message_id="c3a-reassess-withdraw-a")
    )
    captured = watch_queries(plugin, monkeypatch)
    before = model_calls(runtime)
    await runtime.dispatch(runtime.event(f"念晴 记忆 依据 {fact}", message_id="c3a-reassess-query"))
    result = captured[-1][-1]
    assert result["status"] == "available"
    assert result["current_revision_id"] != old_fact_revision
    valid = [item for item in result["sources"] if item["supports_current"]]
    assert {item["revision_id"] for item in valid} == {second_revision}
    assert all(item["bound_revision_id"] == result["current_revision_id"] for item in valid)
    assert result["independent_sources"] == 1
    assert not any(
        item["supports_current"] for item in result["sources"] if item["memory_id"] == first
    )
    assert model_calls(runtime) == before

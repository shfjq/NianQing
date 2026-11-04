import asyncio
import json
import sqlite3
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from nianqing.config import Settings
from nianqing.service import ChatService
from nianqing.storage import Storage


def rows(store, table):
    with sqlite3.connect(store.path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]  # test constants only


@pytest.fixture
async def service(tmp_path):
    store = Storage(tmp_path / "state" / "nianqing.sqlite3")
    service = ChatService(Settings(), store)
    await service.start()
    yield service
    await service.close()


async def respond(service, generate, event_id="event-1", prompt="你好"):
    return await service.respond(
        event_id=event_id, scope="private:123", actor="qq:123", prompt=prompt, generate=generate
    )


def test_schema_matches_validated_defaults():
    schema = json.loads((Path(__file__).parents[1] / "_conf_schema.json").read_text())
    assert {key: value["default"] for key, value in schema.items()} == Settings().model_dump()


@pytest.mark.parametrize(
    "config",
    [
        {"enabled": "true"},
        {"character_name": "  "},
        {"model_timeout_seconds": 0},
        {"model_timeout_seconds": 181},
        {"max_input_chars": -1},
        {"api_key": "must-not-be-accepted"},
    ],
)
def test_invalid_config_fails_closed(config):
    with pytest.raises(ValidationError):
        Settings(**config)


def test_config_validation_errors_do_not_echo_accidental_secrets():
    with pytest.raises(ValidationError) as exc:
        Settings(api_key="SECRET-SHOULD-NOT-BE-LOGGED")
    assert "SECRET-SHOULD-NOT-BE-LOGGED" not in str(exc.value)


def test_data_path_is_cwd_independent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    default = tmp_path / "plugin_data"
    assert Settings().resolve_data_path(default) == default
    assert Settings(data_path="state").resolve_data_path(default) == default / "state"
    assert Settings(data_path=str(tmp_path / "ssd")).resolve_data_path(default) == tmp_path / "ssd"


async def test_replay_is_suppressed_across_restart(service):
    generate = AsyncMock(return_value="你好呀")
    assert await respond(service, generate) == "你好呀"
    assert await respond(service, generate) is None
    await service.close()
    restarted = ChatService(Settings(), service.store)
    await restarted.start()
    try:
        assert await respond(restarted, generate) is None
        assert generate.await_count == 1
        event = rows(service.store, "events")[0]
        assert event["status"] == "generated"  # explicitly NOT proof of QQ delivery
        assert event["created_at"].endswith("+00:00")
    finally:
        await restarted.close()


async def test_audit_does_not_store_prompt_reply_or_secret(service):
    secret = "API-KEY-SHOULD-NOT-APPEAR"
    await respond(service, AsyncMock(return_value="private response"), prompt="private prompt")
    generate = AsyncMock(side_effect=RuntimeError(f"https://example.com/?key={secret}"))
    answer = await respond(service, generate, event_id="failure")
    data = json.dumps(rows(service.store, "audit") + rows(service.store, "events"))
    assert secret not in answer + data
    assert "private prompt" not in data
    assert "private response" not in data
    assert rows(service.store, "events")[-1]["status"] == "failed"


@pytest.mark.parametrize("output", [None, 123, "", "   ", "a" * 20001])
async def test_invalid_model_result_fails_without_replay(service, output):
    generate = AsyncMock(return_value=output)
    assert "未完成" in await respond(service, generate)
    assert await respond(service, generate) is None
    assert generate.await_count == 1
    assert rows(service.store, "events")[0]["status"] == "failed"


async def test_model_timeout_is_bounded(service):
    service.settings.model_timeout_seconds = 1

    async def never_finishes():
        await asyncio.Event().wait()

    assert "未完成" in await respond(service, never_finishes)
    assert rows(service.store, "audit")[-1]["outcome"] == "timeout"


async def test_cancelled_model_is_not_replayed(service):
    entered = asyncio.Event()

    async def blocked():
        entered.set()
        await asyncio.Event().wait()

    task = asyncio.create_task(respond(service, blocked))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert rows(service.store, "events")[0]["status"] == "interrupted"
    assert await respond(service, AsyncMock()) is None


async def test_recovery_marks_inflight_and_does_not_fabricate_experiences(tmp_path):
    store = Storage(tmp_path / "state.sqlite3")
    old_run = await store.initialize(Settings().model_dump())
    assert await store.claim("lost", "scope", "person", old_run)
    new_run = await store.initialize(Settings().model_dump())
    assert rows(store, "events")[0]["status"] == "interrupted"
    assert not await store.claim("lost", "scope", "person", new_run)
    await store.stop(new_run)
    another_run = await store.initialize(Settings().model_dump())
    recovery = [row for row in rows(store, "audit") if row["category"] == "recovery"]
    assert len(recovery) == 1
    assert len(rows(store, "events")) == 1
    await store.stop(another_run)


async def test_concurrent_deliveries_have_one_model_call(service):
    generate = AsyncMock(return_value="once")
    results = await asyncio.gather(*(respond(service, generate) for _ in range(8)))
    assert results.count("once") == 1
    assert results.count(None) == 7
    generate.assert_awaited_once()


async def test_database_claim_is_atomic_across_connections(service):
    store2 = Storage(service.store.path)
    claimed = await asyncio.gather(
        service.store.claim("race", "scope", "person", service.run_id),
        store2.claim("race", "scope", "person", service.run_id),
    )
    assert sorted(claimed) == [False, True]


async def test_empty_disabled_or_oversize_input_does_not_call_model(service):
    generate = AsyncMock()
    assert "请使用" in await respond(service, generate, prompt="  ")
    assert "过长" in await respond(service, generate, prompt="a" * 4001)
    service.settings.enabled = False
    assert "停用" in await respond(service, generate)
    generate.assert_not_awaited()
    assert rows(service.store, "events") == []


async def test_close_waits_for_active_generation_and_blocks_new_calls(service):
    entered, proceed = asyncio.Event(), asyncio.Event()

    async def generate():
        entered.set()
        await proceed.wait()
        return "done"

    pending = asyncio.create_task(respond(service, generate))
    await entered.wait()
    closing = asyncio.create_task(service.close())
    await asyncio.sleep(0)
    assert not closing.done()
    proceed.set()
    assert await pending == "done"
    await closing
    assert "关闭" in await respond(service, AsyncMock(), event_id="new")
    assert rows(service.store, "runs")[0]["stopped_at"] is not None


async def test_online_backup_has_committed_data_and_refuses_overwrite(service, tmp_path):
    await respond(service, AsyncMock(return_value="backup me"))
    backup_path = tmp_path / "backup.sqlite3"
    await service.store.backup(backup_path)
    backup = Storage(backup_path)
    assert rows(backup, "events") == rows(service.store, "events")
    with sqlite3.connect(backup_path) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    with pytest.raises(ValueError):
        await service.store.backup(backup_path)
    with pytest.raises(ValueError):
        await service.store.backup(service.store.path)


async def test_unknown_database_version_is_not_downgraded(tmp_path):
    store = Storage(tmp_path / "future.sqlite3")
    with sqlite3.connect(store.path) as conn:
        conn.execute("PRAGMA user_version=999")
    with pytest.raises(RuntimeError, match="newer"):
        await store.initialize(Settings().model_dump())
    with sqlite3.connect(store.path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 999


async def test_concurrent_backups_cannot_overwrite(service, tmp_path):
    target = tmp_path / "race-backup.sqlite3"
    results = await asyncio.gather(
        service.store.backup(target), service.store.backup(target), return_exceptions=True
    )
    assert results.count(None) == 1
    assert sum(isinstance(result, ValueError) for result in results) == 1
    with sqlite3.connect(target) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


async def test_failed_audit_write_rolls_back_claim_and_does_not_call_model(service):
    with sqlite3.connect(service.store.path) as conn:
        conn.execute(
            "CREATE TRIGGER fail_audit BEFORE INSERT ON audit BEGIN SELECT RAISE(ABORT, 'test'); END"
        )
    generate = AsyncMock(return_value="must not be called")
    with pytest.raises(sqlite3.IntegrityError):
        await respond(service, generate)
    generate.assert_not_awaited()
    assert rows(service.store, "events") == []
    with sqlite3.connect(service.store.path) as conn:
        conn.execute("DROP TRIGGER fail_audit")


async def test_missing_identity_does_not_call_model(service):
    generate = AsyncMock()
    assert "来源" in await respond(service, generate, event_id="")
    generate.assert_not_awaited()

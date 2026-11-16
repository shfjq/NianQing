"""B2-A actual authoritative rows, not simulated cleanup acknowledgements."""

import asyncio
import json
import sqlite3

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository
from test_dialogue_reads import commit, prepare
from test_history_validation import reply, validate

from nianqing.memory import MemoryDraft, MemoryStore
from nianqing.privacy_journal import JournalError

SECRET = "碧玉松针茶"


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "online-cleanup.sqlite3")


async def unrelated(repository):
    # A separate scope with no known dependency on the private source.
    await reply(repository, "unrelated-group", owner=OWNER, scope=GROUP, text="独立群聊正文")


async def chain(repository):
    root = await repository.put("source", "我喜欢" + SECRET)
    companion = await repository.put("independent", "我叫小林", key="name", kind="person")
    first = await repository.memory.summarize(OWNER, PRIVATE, [root, companion])
    second = await repository.memory.summarize(OWNER, PRIVATE, [root, first])
    await reply(repository, "quoted", SECRET, text="你喜欢" + SECRET)
    await reply(repository, "quoted-again", text="继续回顾" + SECRET)
    return root, first, second, companion


async def test_private_cleanup_erases_transitive_summaries_versions_fts_and_exact_dialogue(
    repository,
):
    root, first, second, companion = await chain(repository)
    await unrelated(repository)
    assert validate(repository, "quoted") is not None

    assert await repository.memory.delete(OWNER, PRIVATE, root)

    for table, column in (
        ("memories", "id"),
        ("memory_revisions", "memory_id"),
        ("memory_fts", "memory_id"),
    ):
        assert not {root, first, second}.intersection(r[column] for r in repository.rows(table))
    assert companion in {r["id"] for r in repository.rows("memories")}
    assert {r["event_id"] for r in repository.rows("dialogue")} == {"unrelated-group"}
    assert validate(repository, "quoted") is None
    for table in (
        "dialogue_read_receipts",
        "dialogue_memory_reads",
        "dialogue_history_reads",
        "audit",
    ):
        assert SECRET not in json.dumps(repository.rows(table), ensure_ascii=False)
    with repository.store._connect() as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM memory_fts WHERE memory_fts MATCH ?", (SECRET,)
            ).fetchone()[0]
            == 0
        )
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchone() is None
    recalled = await repository.memory.prepare(OWNER, PRIVATE, SECRET)
    assert recalled.memories == [] and SECRET not in recalled.memory_prompt


async def test_correction_keeps_allowed_root_history_and_unrelated_dialogue(repository):
    root, first, second, companion = await chain(repository)
    await unrelated(repository)
    retained = {r["event_id"]: r["response"] for r in repository.rows("dialogue")}
    assert await repository.correct("correct", root, "我只喜欢白开水")
    assert [(r["content"], r["status"]) for r in repository.revisions(root)] == [
        ("我喜欢" + SECRET, "corrected"),
        ("我只喜欢白开水", "current"),
    ]
    assert {r["event_id"]: r["response"] for r in repository.rows("dialogue")} == retained
    assert validate(repository, "quoted") is None
    assert validate(repository, "unrelated-group", scope=GROUP) is not None
    assert not {first, second}.intersection(r["id"] for r in repository.rows("memories"))
    assert companion in {r["id"] for r in repository.rows("memories")}
    assert SECRET not in str((await repository.memory.prepare(OWNER, PRIVATE, SECRET)).history)


async def test_same_turn_independent_user_statement_is_not_guessed_to_be_reply_derived(repository):
    root = await repository.put("source", "我喜欢" + SECRET)
    context = await prepare(repository, "derived-turn", SECRET)
    await repository.memory.capture_reads(OWNER, PRIVATE, context)
    statement = "我收藏" + SECRET + "的配方"
    assert await commit(
        repository,
        "derived-turn",
        context,
        prompt=statement,
        drafts=[MemoryDraft(kind="knowledge", key="recipe", content=statement, evidence=statement)],
    )
    derived = next(r["id"] for r in repository.rows("memories") if r["key"] == "recipe")
    assert not any(r["derived_id"] == derived for r in repository.rows("memory_links"))
    await reply(repository, "uses-derived", "配方", text=statement)

    assert await repository.memory.delete(OWNER, PRIVATE, root)

    assert derived in {r["id"] for r in repository.rows("memories")}
    assert repository.revisions(derived)
    assert not {"derived-turn", "uses-derived"}.intersection(
        r["event_id"] for r in repository.rows("dialogue")
    )
    # A receipt observes the assistant inputs, not dependencies of every
    # independent user statement extracted from that same turn's prompt.
    intents = [r for r in repository.store.privacy_journal.load() if r["kind"] == "intent"]
    targets = {t["memory_id"] for r in intents for t in r["targets"]}
    assert root in targets and derived not in targets
    assert SECRET not in json.dumps(intents, ensure_ascii=False)


async def test_sharing_revocation_keeps_private_history_but_blocks_group_consumption(repository):
    root = await repository.put("source", "我喜欢" + SECRET)
    assert await repository.memory.share(OWNER, PRIVATE, root) == root
    await reply(repository, "private-quote", SECRET, text="私人回顾" + SECRET)
    await reply(repository, "group-quote", SECRET, scope=GROUP, text="已授权群聊回顾" + SECRET)

    assert await repository.memory.share(OWNER, PRIVATE, root, revoke=True) == root

    assert validate(repository, "group-quote", scope=GROUP) is None
    assert validate(repository, "private-quote") is not None
    assert (await repository.memory.prepare(OWNER, GROUP, SECRET)).history == []
    assert SECRET in str((await repository.memory.prepare(OWNER, PRIVATE, SECRET)).history)
    assert root in {r["id"] for r in repository.rows("memories")}


async def test_sharing_revocation_preserves_origin_summary_with_still_legal_sources(repository):
    root = await repository.put("source", "我喜欢" + SECRET)
    other = await repository.put("private-other", "我叫小林", key="name", kind="person")
    assert await repository.memory.share(OWNER, PRIVATE, root) == root
    summary = await repository.memory.summarize(OWNER, PRIVATE, [root, other])

    assert await repository.memory.share(OWNER, PRIVATE, root, revoke=True) == root

    assert summary in {r["id"] for r in repository.rows("memories")}
    assert summary in {r["memory_id"] for r in repository.rows("memory_fts")}
    assert summary in {r["id"] for r in await repository.memory.list(OWNER, PRIVATE)}
    assert summary not in {r["id"] for r in await repository.memory.list(OWNER, GROUP)}


async def test_cleanup_sql_failure_rolls_back_all_online_rows_and_requires_journal_review(
    repository,
):
    root, *_ = await chain(repository)
    before = {
        name: repository.rows(name)
        for name in (
            "memories",
            "memory_revisions",
            "memory_links",
            "memory_fts",
            "dialogue",
            "dialogue_read_receipts",
            "dialogue_memory_reads",
            "dialogue_history_reads",
            "audit",
        )
    }
    with repository.store._connect() as conn:
        conn.execute(
            "CREATE TRIGGER refuse_cleanup BEFORE DELETE ON memories BEGIN SELECT RAISE(ABORT,'synthetic_failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="synthetic_failure"):
        await repository.memory.delete(OWNER, PRIVATE, root)
    assert {name: repository.rows(name) for name in before} == before
    # The external durable intent cannot be rolled back with SQLite. Reopening
    # must fail closed for reconciliation, not pretend there was no deletion.
    with pytest.raises(JournalError, match="privacy_reconciliation_required"):
        repository.store._initialize({})


async def test_repeated_privacy_delete_and_restart_do_not_recreate_dependencies(repository):
    root, *_ = await chain(repository)
    assert await repository.memory.delete(OWNER, PRIVATE, root)
    before = {
        name: repository.rows(name)
        for name in (
            "dialogue_read_receipts",
            "dialogue_memory_reads",
            "dialogue_history_reads",
            "audit",
        )
    }
    assert not await repository.memory.delete(OWNER, PRIVATE, root)
    assert {name: repository.rows(name) for name in before} == before
    repository.store._initialize({})
    repository.memory = MemoryStore(repository.store)
    assert SECRET not in str(await repository.memory.list(OWNER, PRIVATE))
    assert SECRET not in str((await repository.memory.prepare(OWNER, PRIVATE, SECRET)).history)


async def test_cross_person_hard_dependency_corruption_refuses_without_partial_cleanup(repository):
    root = await repository.put("source", "我喜欢" + SECRET)
    other = await repository.put("other", "我喜欢蓝色", key="color", owner="qq:other-cleanup")
    with repository.store._connect() as conn:
        conn.execute("INSERT INTO memory_links VALUES(?,?)", (root, other))
    before = repository.rows("memories")
    with pytest.raises(RuntimeError):
        await repository.memory.delete(OWNER, PRIVATE, root)
    assert repository.rows("memories") == before
    assert not [r for r in repository.store.privacy_journal.load() if r["kind"] == "intent"]


async def test_concurrent_sharing_revocation_and_private_delete_remain_consistent(repository):
    root = await repository.put("source", "我喜欢" + SECRET)
    assert await repository.memory.share(OWNER, PRIVATE, root) == root
    await reply(repository, "private-consumer", SECRET)
    await reply(repository, "group-consumer", SECRET, scope=GROUP)

    deleted, revoked = await asyncio.gather(
        repository.memory.delete(OWNER, PRIVATE, root),
        repository.memory.share(OWNER, PRIVATE, root, revoke=True),
    )

    assert deleted is True and revoked in (None, root)
    assert not repository.revisions(root)
    assert not repository.rows("dialogue")
    assert not (await repository.memory.prepare(OWNER, GROUP, SECRET)).memories
    with repository.store._connect() as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchone() is None
    repository.store._initialize({})

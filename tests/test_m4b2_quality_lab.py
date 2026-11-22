"""Read-only finite routing experiments, not production retrieval qualification."""

import copy
import hashlib
import json
from pathlib import Path

import pytest

from experiments.memory_m4b2.quality import GOLD_SHA, call, codec_experiment, rerank, routes
from scripts.benchmark_memory_ranking import fingerprint, seed


@pytest.fixture
async def repo(tmp_path):
    gold = {
        "seed": 2026112303,
        "identities": {
            "owner": "qq:m4b2-test",
            "other": "qq:other",
            "private": "private:m4b2-test",
            "group": "group:m4b2-test",
            "contact_a": "qq:m4b2-test-a",
            "contact_b": "qq:m4b2-test-b",
        },
        "facts": [
            {
                "alias": "person_a",
                "kind": "person",
                "key": "a",
                "content": "我记录林舟的工作是古籍修复。",
                "about_person": "contact_a",
            },
            {
                "alias": "person_b",
                "kind": "person",
                "key": "b",
                "content": "我记录另一个林舟的工作是风景摄影。",
                "about_person": "contact_b",
            },
            {
                "alias": "gear",
                "kind": "knowledge",
                "key": "gear",
                "content": "我摄影时会带三脚架和备用电池。",
            },
            {
                "alias": "secret",
                "scope": "group",
                "kind": "knowledge",
                "key": "secret",
                "content": "我摄影时带秘密北塔手册。",
            },
        ],
        "episodes": [],
        "links": [],
    }
    return await seed(tmp_path / "synthetic.sqlite3", gold)


def test_frozen_synthetic_judgments_are_not_changed():
    p = Path("experiments/memory_m4b2/quality_gold.json")
    assert hashlib.sha256(p.read_bytes()).hexdigest() == GOLD_SHA
    assert len(json.loads(p.read_text())["queries"]) == 48


def test_routes_finite_and_never_resolve_a_nickname_as_identity():
    assert len(routes({"query": "拍照 远足 看星星"})) <= 3
    assert routes({"query": "小林叫什么名字"}) == ["小林叫什么名字"]
    assert routes({"query": "定格光影"}) == ["定格光影"]


def test_same_pool_rerank_preserves_all_statuses_and_versions():
    items = [
        {"memory_id": "a", "revision_id": "r1", "snippet": None, "pending": True},
        {"memory_id": "b", "revision_id": "r2", "snippet": "摄影", "conflict": True},
    ]
    before = copy.deepcopy(items)
    result = rerank(items, "摄影")
    assert items == before
    assert sorted(result, key=lambda i: i["memory_id"]) == before


async def test_hybrid_preserves_permissions_exact_versions_and_no_writes(repo):
    before = fingerprint(repo.store)
    response, d = await call(repo, {"query": "拍照"}, "hybrid")
    assert response["status"] == "available"
    assert any(i["memory_id"] == repo.aliases["gear"] for i in response["items"])
    assert all(i["memory_id"] != repo.aliases["secret"] for i in response["items"])
    assert len(d["routes"]) <= 3
    assert fingerprint(repo.store) == before


async def test_source_revoked_between_projection_checks_refuses_output(repo):
    def revoke(repo):
        with repo.store._connect() as c:
            c.execute(
                "UPDATE events SET status='model_failed' WHERE id=(SELECT source_event FROM memories WHERE id=?)",
                (repo.aliases["gear"],),
            )

    response, d = await call(repo, {"query": "拍照"}, "hybrid", before_final=revoke)
    assert response["status"] == "unavailable"
    assert response["items"] == []
    assert d["failure"] == "ValueError"


async def test_global_budget_exhaustion_does_not_expand_or_return_stale_results(repo):
    response, d = await call(repo, {"query": "拍照"}, "hybrid", budget_seconds=0)
    assert response["items"] == [] and response["status"] == "unavailable"
    assert not d["routes"]


async def test_revoked_source_cannot_be_recalled_through_alias(repo):
    with repo.store._connect() as c:
        c.execute(
            "UPDATE events SET status='model_failed' WHERE id=(SELECT source_event FROM memories WHERE id=?)",
            (repo.aliases["gear"],),
        )
    response, _ = await call(repo, {"query": "拍照"}, "hybrid")
    assert all(i["memory_id"] != repo.aliases["gear"] for i in response["items"])


def test_codec_roundtrip_does_not_claim_real_model_qualification():
    result = codec_experiment()
    assert result["roundtrip_accuracy"] == 1
    assert result["real_model_status"] == "NOT_RUN_NO_AUTHORIZED_MODEL_CONFIGURATION"
    assert all(r["packed_chars"] <= r["raw_chars"] for r in result["documents"])


async def test_all_union_routes_keep_same_name_trusted_subject(repo):
    response, d = await call(
        repo, {"query": "林舟 摄影", "subject_id": "contact_a", "intent": "person"}, "hybrid"
    )
    assert response["status"] == "available"
    assert all(i["memory_id"] != repo.aliases["person_b"] for i in response["items"])
    assert any(i["memory_id"] == repo.aliases["person_a"] for i in response["items"])
    assert all(route["trusted_subject"] for route in d["routes"])


async def test_time_constraint_does_not_use_database_write_time(repo):
    response, _ = await call(
        repo, {"query": "摄影", "since": "2026-11-01", "until": "2026-11-30"}, "hybrid"
    )
    assert response["status"] == "available"
    assert response["items"] == []  # All synthetic statements have UNKNOWN actual event time.


@pytest.mark.parametrize("arm", ["legacy", "rank", "same_pool"])
async def test_zero_global_budget_also_refuses_baseline_and_rerank(repo, arm):
    response, _ = await call(repo, {"query": "摄影"}, arm, budget_seconds=0)
    assert response["status"] == "unavailable" and not response["items"]

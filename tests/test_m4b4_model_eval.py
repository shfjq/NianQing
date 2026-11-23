"""Agent C: synthetic orchestration, strict native output and real M3-C closure.

No test double is evidence that a language model understands the encoding.
"""

import json
from dataclasses import replace

import pytest
from test_claim_evidence import GROUP, OWNER, PRIVATE, Repository, finish
from test_dialogue_reads import commit, rows
from test_episode_links import decide, setup_link
from test_memory_context import document, prepare

from experiments.memory_m4b4.model_eval.__main__ import offline_report
from experiments.memory_m4b4.model_eval.corpus import cases
from experiments.memory_m4b4.model_eval.harness import (
    ARMS,
    Authorization,
    Completion,
    ProviderIdentity,
    Usage,
    bound_context,
    build_arms,
    dataset_digest,
    label_match,
    measurement,
    parse_native,
    public_quote_budget,
    run_evaluation,
    source_context,
)
from nianqing.config import Settings
from nianqing.context_codec import decode


def payload(messages):
    return json.loads(messages[1]["content"].split("\n问题：")[0])


def answer(case):
    keys = ("memory_id", "revision_id", "source_event")
    return {
        "status": case.expected_status,
        "claims": [
            {
                "value": value,
                "sources": [
                    {key: case.document["sources"][index][key] for key in keys} for index in indexes
                ],
            }
            for value, indexes in zip(
                case.expected_values, case.expected_source_indexes, strict=True
            )
        ],
    }


class ScriptedProvider:
    identity = ProviderIdentity("fixture", "scripted", "test_double", "in-process:test")

    def __init__(self):
        self.calls = []

    async def complete(self, messages, *, max_output_tokens):
        self.calls.append((messages, max_output_tokens))
        question = messages[1]["content"].split("\n问题：")[1]
        case = next(case for case in cases() if case.question == question)
        # Deliberately uses labels: this is an orchestration oracle, not inference.
        return Completion(json.dumps(answer(case), ensure_ascii=False), Usage(12, 7))


def authorized(adapter, **kwargs):
    options = {
        "allow_calls": True,
        "approval_reference": "test-double-only",
        "provider": adapter.identity.provider,
        "model": adapter.identity.model,
        "destination": adapter.identity.destination,
        "corpus_sha256": dataset_digest(),
        "max_calls": len(cases()) * len(ARMS),
        "max_output_tokens": 128,
    }
    options.update(kwargs)
    return Authorization(**options)


@pytest.mark.parametrize("case", cases(), ids=lambda case: case.identifier)
def test_three_arms_freeze_facts_sources_versions_time_and_scope(case):
    arms = build_arms(case)
    assert tuple(arms) == ARMS
    for messages in arms.values():
        assert decode(payload(messages)["evidence"]) == case.document
        assert messages[0] == arms[ARMS[0]][0]
        assert messages[1]["content"].endswith("\n问题：" + case.question)
    assert payload(arms[ARMS[2]])["navigation"] == source_context(case.document)
    assert "expected_status" not in str(arms) and "expected_values" not in str(arms)
    parsed = parse_native(json.dumps(answer(case)), case.document)
    assert label_match(parsed, case)


def test_source_or_gold_mutations_cannot_be_exported():
    case = cases()[0]
    with pytest.raises(ValueError, match="frozen synthetic"):
        build_arms(replace(case, expected_values=("injected answer",)))
    case.document["parts"][0]["content"]["text"] = "untrusted private data"
    with pytest.raises(ValueError, match="frozen synthetic"):
        build_arms(case)


async def test_default_disabled_and_test_double_never_counts_as_understanding_or_real_tokens():
    default = await run_evaluation()
    assert default["real_model_status"] == "NOT_RUN"
    assert default["records"] == [] and default["actual_cost"] is None
    provider = ScriptedProvider()
    with pytest.raises(PermissionError):
        await run_evaluation(provider)
    assert not provider.calls
    report = await run_evaluation(provider, authorization=authorized(provider))
    assert len(report["records"]) == 36 and len(provider.calls) == 36
    assert all(record["label_exact_match"] for record in report["records"])
    assert all(record["tokens"]["input_tokens"] is None for record in report["records"])
    assert all(record["tokens"]["output_tokens"] is None for record in report["records"])
    assert report["real_model_status"] == "NOT_RUN"
    assert report["model_understanding_accepted"] is False
    assert report["human_review"] == "NOT_REVIEWED"
    assert report["tokens"] == "NOT_MEASURED"


@pytest.mark.parametrize("failure", ["exception", "self_score"])
async def test_provider_failure_is_explicit_unmeasured_and_never_exports_raw_error(failure):
    class FailingProvider(ScriptedProvider):
        async def complete(self, messages, *, max_output_tokens):
            if failure == "exception":
                raise RuntimeError("PRIVATE_PROVIDER_DIAGNOSTIC_DO_NOT_EXPORT")
            return Completion('{"status":"unknown","claims":[],"self_score":1}')

    provider = FailingProvider()
    report = await run_evaluation(provider, authorization=authorized(provider))
    assert len(report["records"]) == 36
    assert all(record["native_parse"] == "FAILED" for record in report["records"])
    assert all(record["tokens"]["input_tokens"] is None for record in report["records"])
    assert all(not record["label_exact_match"] for record in report["records"])
    assert "PRIVATE_PROVIDER_DIAGNOSTIC" not in json.dumps(report)
    assert "self_score" not in json.dumps(report)


@pytest.mark.parametrize(
    "override",
    [
        {"allow_calls": False},
        {"corpus_sha256": "wrong"},
        {"max_calls": 35},
        {"provider": "other"},
        {"model": "other"},
        {"destination": "other"},
        {"max_output_tokens": 0},
        {"approval_reference": ""},
        {"local_only": False},
    ],
)
async def test_provider_authorization_binds_corpus_identity_destination_and_budget(override):
    provider = ScriptedProvider()
    with pytest.raises(PermissionError):
        await run_evaluation(provider, authorization=authorized(provider, **override))
    assert provider.calls == []


async def test_external_provider_is_outside_local_interface():
    provider = ScriptedProvider()
    provider.identity = replace(provider.identity, kind="external")
    with pytest.raises(PermissionError):
        await run_evaluation(provider, authorization=authorized(provider))
    assert not provider.calls


@pytest.mark.parametrize(
    "native",
    [
        '```json\n{"status":"unknown","claims":[]}\n```',
        '{"status":"unknown","status":"supported","claims":[]}',
        '{"status":[],"claims":[]}',
        '{"status":"unknown","claims":[],"score":1}',
        '{"status":"unknown","claims":[{"value":"x","sources":[],"self_score":1}]}',
        '{"status":"supported","claims":[{"value":"x","sources":[]}]}',
        '{"status":"unknown","claims":[{"value":NaN,"sources":[]}]}',
        '{"status":"unknown","claims":[]} trailing',
    ],
)
def test_native_json_is_strict_and_never_accepts_model_self_grading(native):
    with pytest.raises(ValueError):
        parse_native(native, cases()[0].document)


def test_wrong_source_revision_and_valid_but_wrong_person_citation_are_not_success():
    case = next(case for case in cases() if case.identifier == "identity")
    value = answer(case)
    value["claims"][0]["sources"][0]["revision_id"] = "nonexistent-old-version"
    with pytest.raises(ValueError, match="exact source"):
        parse_native(json.dumps(value), case.document)
    value = answer(case)
    value["claims"][0]["sources"] = [
        {
            key: case.document["sources"][1][key]
            for key in ("memory_id", "revision_id", "source_event")
        }
    ]
    parsed = parse_native(json.dumps(value), case.document)
    assert not label_match(parsed, case)


def test_token_measurements_require_provider_usage_or_matching_actual_tokenizer():
    identity = ProviderIdentity("local", "authorized-model", "local", "local:already-installed")
    assert measurement((), Completion("{}"), identity, None)["input_tokens"] is None
    measured = measurement((), Completion("{}", Usage(23, 11)), identity, None)
    assert measured["input_tokens"] == 23 and measured["output_tokens"] == 11
    assert measured["actual_cost"] is None

    class InstrumentedTokenizer:
        name, model, provenance = (
            "instrumented-protocol-test",
            "authorized-model",
            "actual_tokenizer",
        )

        def count_messages(self, messages):
            return 17  # Interface-only fake; never saved as a real result.

    tokenizer = InstrumentedTokenizer()
    assert measurement((), Completion("{}"), identity, tokenizer)["output_tokens"] is None
    tokenizer.model = "wrong-model"
    with pytest.raises(ValueError, match="tokenizer"):
        measurement((), Completion("{}"), identity, tokenizer)
    with pytest.raises(ValueError, match="token measurement"):
        measurement((), Completion("{}", Usage(True, 3)), identity, None)


def test_budget_requires_user_supplied_quote_and_remains_an_estimate():
    args = dict(
        input_tokens=1_000_000,
        output_tokens=500_000,
        input_per_million="2",
        output_per_million="4",
        currency="TEST_CURRENCY",
        public_quote_url="https://example.invalid/illustrative-test-quote",
        quote_date="2030-01-01",
        model="test-only",
        approval_reference="test-only",
    )
    report = public_quote_budget(**args)
    assert report["budget"] == "4" and report["actual_cost"] is None
    args["input_per_million"] = "NaN"
    with pytest.raises(ValueError):
        public_quote_budget(**args)


@pytest.fixture
def repo(tmp_path):
    repo = Repository(tmp_path / "m4b4-model-eval.sqlite3")
    repo.memory.settings = Settings(memory_fusion_max_chars=12000)
    return repo


async def test_real_m3c_receipt_uses_evidence_closure_not_only_selected_fact(repo):
    episode, source, link = await setup_link(repo)
    assert (await decide(repo, link))["status"] == "confirmed"
    context = await prepare(repo, f"事件 {episode['episode_id']}")
    binding = await bound_context(repo.memory, OWNER, PRIVATE, context)
    exact = {row[:3] for row in binding["exact_reads"]}
    assert {row[0] for row in exact} >= {source, link["candidate_id"], episode["episode_id"]}
    assert exact == {
        (s["memory_id"], s["revision_id"], s["source_event"]) for s in document(context)["sources"]
    }
    assert await commit(repo, "query", context)
    assert exact == {
        (r["memory_id"], r["revision_id"], r["source_event"])
        for r in rows(repo, "dialogue_memory_reads", "query")
    }


async def test_legal_history_binds_old_version_and_current_head_without_upgrading_the_old_value(
    repo,
):
    mid = await repo.put("past", "我喜欢红茶", key="preference:饮品")
    assert await repo.put("present", "我现在喜欢绿茶", key="preference:饮品") == mid
    context = await prepare(repo, "以前喜欢红茶的历史")
    binding = await bound_context(repo.memory, OWNER, PRIVATE, context)
    old, current = repo.revisions(mid)
    references = {row[:3] for row in binding["exact_reads"]}
    assert {(mid, old["id"], "past"), (mid, current["id"], "present")} <= references
    assert binding["manifest"]["historical"] == [[mid, old["id"], "past", "superseded"]]
    historical = next(
        part["content"]
        for part in document(context)["parts"]
        if part["content"].get("text") == "我喜欢红茶"
    )
    assert historical["status"] == "historical" and not historical["supports_current"]
    assert await commit(repo, "query", context)
    assert references == {
        (r["memory_id"], r["revision_id"], r["source_event"])
        for r in rows(repo, "dialogue_memory_reads", "query")
    }


@pytest.mark.parametrize("change", ["permission", "revision", "source", "manifest"])
async def test_real_m3c_rechecks_revoke_change_and_exact_manifest_before_binding(repo, change):
    mid = await repo.put("tea", "我喜欢紫晶山茶", key="tea")
    context = await prepare(repo, "紫晶山茶")
    await bound_context(repo.memory, OWNER, PRIVATE, context)
    if change == "revision":
        await repo.put("new-tea", "我喜欢白开水", key="tea")
    elif change == "manifest":
        context.retrieval["context_manifest"]["segments"] = []
    else:
        with repo.store._connect() as conn:
            if change == "permission":
                conn.execute("UPDATE memories SET scope=? WHERE id=?", (GROUP, mid))
            else:
                conn.execute("UPDATE events SET status='model_failed' WHERE id='tea'")
    with pytest.raises((ValueError, RuntimeError)):
        await bound_context(repo.memory, OWNER, PRIVATE, context)
    assert not rows(repo, "dialogue", "query")


async def test_scope_and_actor_boundaries_then_privacy_delete_remove_reply_and_receipts(repo):
    mid = await repo.put("secret", "我收藏私人山茶密码册", key="secret")
    for index, (owner, scope) in enumerate(((OWNER, GROUP), ("qq:other", PRIVATE))):
        context = await prepare(
            repo, "山茶密码册", owner=owner, scope=scope, event=f"denied-{index}"
        )
        binding = await bound_context(repo.memory, owner, scope, context)
        assert binding["exact_reads"] == () and document(context)["parts"] == []
    context = await prepare(repo, "山茶密码册", event="allowed")
    await bound_context(repo.memory, OWNER, PRIVATE, context)
    assert await commit(repo, "allowed", context, reply="私人山茶密码册的合成回复")
    assert await repo.memory.delete(OWNER, PRIVATE, mid)
    assert not rows(repo, "dialogue", "allowed")
    assert not rows(repo, "dialogue_memory_reads", "allowed")
    assert not any(row["memory_id"] == mid for row in repo.rows("memory_revisions"))
    after = await prepare(repo, "山茶密码册", event="after-delete")
    assert "私人山茶密码册" not in after.memory_prompt + str(after.history)
    finish(repo, "after-delete")


def test_offline_result_keeps_legacy_roundtrip_and_real_model_unaccepted():
    report = offline_report()
    assert report["cases"] >= 10 and len(report["domains"]) >= 10
    assert all(item["same_authoritative_document"] for item in report["arm_equivalence"])
    assert report["legacy_audit"]["roundtrip_accuracy"] == 1.0
    assert report["legacy_audit"]["documents"] == report["legacy_audit"]["exact_roundtrips"] == 20
    assert report["packed_cases"] == 5 and report["raw_fallback_cases"] == 7
    assert report["real_model_status"] == "NOT_RUN"
    assert report["human_review"] == "NOT_REVIEWED"
    assert not report["model_understanding_accepted"]

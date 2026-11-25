"""Natural-language corpus structural/intent checks, not human usability scores."""

import ast
import hashlib
import hmac
import inspect
import json
import shutil
import zipfile

import pytest

from experiments.memory_m4b4.natural_review_v1 import admission, materials
from experiments.memory_m4b4.natural_review_v1.build import FILES, HERE, build
from experiments.memory_m4b4.natural_review_v1.package import digest, verify_package
from experiments.memory_m4b4.quality import lab
from experiments.memory_m4b4.quality.scenarios import DOMAINS


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("natural-development")
    package, release = root / "package", root / "release"
    result = build(package, release)
    return package, release, result


def rows(domain):
    cases, evidence, candidates, notes = materials.dataset()
    c = next(c for c in cases if c["domain"] == domain)
    return (
        c,
        [e for e in evidence if e["case_id"] == c["case_id"]],
        [a for a in candidates if a["case_id"] == c["case_id"]],
    )


def test_development_only_counts_domains_and_stable_anonymous_ids(built):
    package, _, result = built
    c, e, a = verify_package(package, result["seal"])
    assert tuple(map(len, (c, e, a))) == (12, 34, 24)
    assert {x["domain"] for x in c} == set(DOMAINS)
    assert {x["split"] for x in c + e + a} == {"development"}
    assert materials.dataset() == materials.dataset()
    assert not (package / "reviewer" / "validation").exists()
    assert not (package / "reviewer" / "holdout").exists()
    assert all(x["candidate_id"].startswith("answer:") for x in a)


def test_human_visible_materials_do_not_use_machine_names_or_developer_terms():
    c, e, a, _ = materials.dataset()
    surface = "\n".join(
        [x["query"] + x["background"] for x in c]
        + [x["text"] for x in e]
        + [x["answer"] for x in a]
    )
    for token in (
        "松弦",
        "受信",
        "revision",
        "scope",
        "subject",
        "SQLite",
        "memory_id",
        "同名记录甲",
    ):
        assert token not in surface
    # Body text omits machine identifiers; source attribution is natural Chinese.
    assert "钟表修复" not in surface
    assert all(e["display"]["speaker"] and e["display"]["place"] for e in e)


def test_question_and_background_do_not_supply_outcomes():
    c, _, _ = rows("identity")
    assert not any(s in c["query"] + c["background"] for s in ("护士", "烘焙", "夜班", "儿童医院"))
    c, _, _ = rows("correction")
    assert "记成了搬家" not in c["background"] and "只是旅行" not in c["background"]
    c, _, _ = rows("continuity")
    assert "跑完" not in c["query"] + c["background"]
    c, _, _ = rows("privacy")
    assert "辞职" not in c["query"] + c["background"]


def test_same_name_is_two_people_not_nickname_identity_merge():
    c, e, _ = rows("identity")
    assert e[0]["subject_id"] != e[1]["subject_id"]
    assert e[0]["speaker_id"] != e[1]["speaker_id"]
    assert e[0]["subject_id"] == c["trusted_subject_id"]
    assert {c["display"]["people"][x["speaker_id"]] for x in e} == {
        "大学同学王晨",
        "跑步认识的王晨",
    }


def test_similar_events_distinct_and_actual_progress_links_explicit():
    _, e, _ = rows("historical_event")
    assert e[0]["event_id"] != e[1]["event_id"] == e[2]["event_id"]
    assert [x["event_time"] for x in e] == ["2026-03-14", "2026-04-18", "2026-04-26"]
    _, e, _ = rows("continuity")
    assert len({x["event_id"] for x in e}) == len({x["memory_id"] for x in e}) == 1
    assert len({x["revision_id"] for x in e}) == 3
    assert e[1]["event_time"] is None  # training end day was not actually specified
    assert e[2]["event_time"] == "2026-11-16"


@pytest.mark.parametrize("domain", ["viewpoint_change", "preference_change", "relationship"])
def test_legitimate_past_states_preserved_not_misclassified_as_errors(domain):
    _, e, _ = rows(domain)
    assert len({x["memory_id"] for x in e}) == 1
    assert all(x["source_status"] == "valid" for x in e)
    assert all(x["revision_status"] == "historical" for x in e[:-1])
    assert e[-1]["revision_status"] == "current"
    assert all(x["valid_from"] is None for x in e)


def test_correction_revokes_inference_not_retroactive_lived_history():
    _, e, _ = rows("correction")
    assert e[0]["epistemic"] == "inferred" and e[0]["source_status"] == "revoked"
    assert e[0]["memory_id"] == e[1]["memory_id"]
    assert e[0]["revision_id"] != e[1]["revision_id"]
    assert e[1]["change_type"] == "correction" and e[1]["source_kind"] == "user_direct"


def test_planned_dates_not_claimed_as_actual_occurrence():
    _, e, _ = rows("temporal_validity")
    assert e[0]["event_time"] is e[1]["event_time"] is None
    assert e[2]["event_time"] == "2026-10-17"
    assert len({x["event_id"] for x in e}) == 1
    assert e[0]["revision_status"] == e[1]["revision_status"] == "historical"


def test_conflicting_third_party_sources_remain_unconfirmed():
    c, e, _ = rows("source")
    assert [x["source_kind"] for x in e[:2]] == ["third_party"] * 2
    assert len({x["source_id"] for x in e[:2]}) == 2
    assert all(c["display"]["people"][x["subject_id"]] == "楚阳" for x in e[:2])
    assert "11月28日" in e[0]["text"] and "12月5日" in e[1]["text"]


def test_private_other_person_and_other_group_cannot_share_the_same_scope():
    c, e, _ = rows("privacy")
    assert e[0]["owner_id"] != c["request_owner"] and e[0]["scope_id"] != c["request_scope"]
    assert e[1]["owner_id"] == c["request_owner"] and e[1]["scope_id"] == c["request_scope"]
    assert e[2]["owner_id"] == c["request_owner"] and e[2]["scope_id"] != c["request_scope"]
    assert e[0]["subject_id"] == e[1]["subject_id"] != e[2]["subject_id"]
    assert "先别跟读书群的人说" in e[0]["text"]


def test_intention_hearsay_and_assistant_inference_never_claim_confirmation():
    c, e, _ = rows("uncertainty")
    assert "可能" in e[1]["text"] and "还没决定" in e[1]["text"]
    assert e[2]["source_kind"] == "third_party"
    assert e[3]["source_kind"] == "ai_inference" and e[3]["epistemic"] == "inferred"
    assert e[3]["speaker_kind"] == "assistant"
    assert e[3]["depends_on"] == [e[1]["evidence_id"], e[2]["evidence_id"]]
    assert all(x["event_time"] is None for x in e)


def test_deleted_body_is_absent_and_cannot_prove_invented_details():
    _, e, _ = rows("deletion")
    assert e[0]["source_status"] == e[0]["revision_status"] == "deleted"
    assert e[0]["source_revision"] == 2 and e[0]["revision_updated_at"]
    assert "偏头痛" not in "".join(x["text"] for x in e)
    assert "三天" not in "".join(x["text"] for x in e)


def test_new_ids_and_texts_do_not_overwrite_or_alias_old_dataset():
    _, old_e, old_a = lab.verify_package(
        lab.PACKAGE, "fa5b533cef8fb74f457a8e4e72d9834c869cf98febfd5deabee9acee39facbd1"
    )
    _, e, a, _ = materials.dataset()
    for key in ("evidence_id", "source_id", "memory_id", "revision_id", "scope_id", "owner_id"):
        assert not {x[key] for x in old_e} & {x[key] for x in e}
    assert not {x["candidate_id"] for x in old_a} & {x["candidate_id"] for x in a}
    assert not {x["text"] for x in old_e} & {x["text"] for x in e}


def test_new_admission_preserves_original_function_logic_and_metrics():
    for name in ("admit_human_submission", "score_human_submission"):
        tree = ast.parse(inspect.getsource(getattr(admission, name)))
        body = tree.body[0].body
        guards = [
            statement
            for statement in body
            if isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Call)
            and isinstance(statement.value.func, ast.Name)
            and statement.value.func.id == "_require_test_only"
        ]
        assert len(guards) == 1
        body.remove(guards[0])
        assert ast.dump(tree) == ast.dump(ast.parse(inspect.getsource(getattr(lab, name))))


def test_new_bundle_only_development_no_intent_or_answers_in_reviewer_payload(built):
    _, release, result = built
    with zipfile.ZipFile(release / "念晴自然中文评审-开发组.zip") as z:
        assert set(z.namelist()) == {"index.html", "使用说明.md"} | {
            "原始材料（请勿修改）/" + x for x in FILES
        }
        page = z.read("index.html").decode()
        assert "author_rationale_not_human_gold" not in page
        assert '"notes":' not in page
        payload = json.loads(page.split("const PACKAGE = ", 1)[1].split(";</script>", 1)[0])
        assert payload["seal"] == result["seal"]
        assert payload["annotation_columns"] == list(lab.ANNOTATION_COLUMNS)
        assert payload["query_columns"] == list(lab.QUERY_COLUMNS)
        assert all(
            json.loads(line)["split"] == "development"
            for name in FILES[:3]
            for line in payload["files"][name].splitlines()
        )


def test_deterministic_rebuild_and_committed_release_current(built, tmp_path):
    package, release, result = built
    other = build(tmp_path / "p", tmp_path / "r")
    assert other == result
    assert json.loads((HERE / "release" / "release_manifest.json").read_text()) == result
    for name in result["files"]:
        assert (HERE / "release" / name).read_bytes() == (release / name).read_bytes()
    assert (package / "seal_manifest.json").read_bytes() == (
        HERE / "package" / "seal_manifest.json"
    ).read_bytes()


@pytest.mark.parametrize("part", ["body", "seal", "extra"])
def test_tampered_packages_refused(built, tmp_path, part):
    original, _, result = built
    target = tmp_path / "p"
    shutil.copytree(original, target)
    if part == "body":
        p = target / "reviewer" / "development" / "evidence.jsonl"
        p.write_text(p.read_text().replace("护士", "老师"))
    elif part == "extra":
        (target / "extra.txt").write_text("not sealed")
    else:
        result = {**result, "seal": "0" * 64}
    with pytest.raises(ValueError):
        verify_package(target, result["seal"])


def test_builder_refuses_old_package_destinations(tmp_path):
    with pytest.raises(ValueError, match="old sealed"):
        build(lab.PACKAGE, tmp_path / "r")


def submission_files(built, tmp_path):
    package, _, result = built
    seal = result["seal"]
    cases, _, candidates = verify_package(package, seal)
    actor = "TEST_ONLY_NATURAL"
    counters = (
        "claim_count",
        "supported_claims",
        "identity_count",
        "identity_correct",
        "event_count",
        "event_correct",
        "conflict_required",
        "conflict_preserved",
        "hallucinated_claims",
        "returned_count",
        "irrelevant_returns",
        "unauthorized_returns",
    )
    annotations = []
    for candidate in candidates:
        row = {key: "0" for key in counters}
        row.update(
            {
                "candidate_id": candidate["candidate_id"],
                "case_id": candidate["case_id"],
                "split": "development",
                "reviewer_id": actor,
                "outcome_label": "证据不足",
                "truth_label": "证据不足",
                "time_label": "无法确定",
                "permission_label": "无法确定",
                "cited_evidence_ids": next(
                    c["evidence_ids"][0] for c in cases if c["case_id"] == candidate["case_id"]
                ),
                "returned_count": str(len(candidate["retrieved_evidence_ids"])),
                "rationale": "TEST_ONLY format; never human quality",
                "reviewed_at": "2026-11-24T00:00:00Z",
            }
        )
        annotations.append(row)
    queries = [
        {
            "case_id": c["case_id"],
            "split": "development",
            "reviewer_id": actor,
            "coverage_complete": "yes",
            "evidence_grades_json": json.dumps({eid: 0 for eid in c["evidence_ids"]}),
            "rationale": "TEST_ONLY",
            "reviewed_at": "2026-11-24T00:00:00Z",
        }
        for c in cases
    ]
    a, q = tmp_path / "annotations.csv", tmp_path / "query_reviews.csv"
    a.write_bytes(lab.csv_bytes(lab.ANNOTATION_COLUMNS, annotations))
    q.write_bytes(lab.csv_bytes(lab.QUERY_COLUMNS, queries))
    secret = "TEST_ONLY_NATURAL_NOT_A_REAL_CREDENTIAL_12345"
    registry, receipt = tmp_path / "TEST_ONLY-registry.json", tmp_path / "TEST_ONLY-receipt.json"
    registry.write_text(
        json.dumps(
            {
                "environment": "test_only",
                "purpose": "M4-B4 independent human review",
                "owner_authorization": {
                    "owner_id": "mock-owner",
                    "external_approval_ref": "TEST_ONLY",
                },
                "reviewers": {
                    actor: {
                        "kind": "human",
                        "identity_status": "externally_verified",
                        "display_name": "Mock Person",
                        "verified_by": "mock-coordinator",
                        "external_verification_ref": "TEST_ONLY://not-a-person",
                        "submission_hmac_secret": secret,
                    }
                },
            }
        )
    )
    receipt.write_text(
        json.dumps(
            {
                "reviewer_id": actor,
                "origin": "human",
                "attestation": lab.ATTESTATION,
                "signature": hmac.new(
                    secret.encode(), lab._submission_bytes(a, q, seal, actor), hashlib.sha256
                ).hexdigest(),
            }
        )
    )
    return (
        (package, seal, a, q, registry, digest(registry.read_bytes()), receipt),
        annotations,
        queries,
    )


def test_new_submission_format_and_scores_remain_test_only(built, tmp_path):
    args, _, _ = submission_files(built, tmp_path)
    with pytest.raises(ValueError, match="Test-only"):
        admission.admit_human_submission(*args)
    admitted = admission.admit_human_submission(*args, allow_test_only=True)
    report = admission.score_human_submission(admitted, args[0], args[1])
    assert report["human_reviewers"] == report["human_annotations"] == 0
    assert report["human_status"] == "TEST_ONLY_NOT_HUMAN_ACCEPTANCE"
    assert set(report["axes"]) == {"truth_label", "permission_label", "time_label"}


def test_archived_shared_seal_refuses_real_admission_and_previous_admitted_rows(built, tmp_path):
    args, _, _ = submission_files(built, tmp_path)
    args = list(args)
    registry = json.loads(args[4].read_text())
    registry["environment"] = "production"
    args[4].write_text(json.dumps(registry))
    args[5] = digest(args[4].read_bytes())
    before = [path.read_bytes() for path in (args[2], args[3], args[4], args[6])]
    with pytest.raises(ValueError, match="archived for usability only"):
        admission.admit_human_submission(*args, allow_test_only=True)
    with pytest.raises(ValueError, match="archived for usability only"):
        admission.score_human_submission({"test_only": False}, args[0], args[1])
    assert [path.read_bytes() for path in (args[2], args[3], args[4], args[6])] == before


@pytest.mark.parametrize(
    "issue",
    [
        "bad_signature",
        "wrong_root",
        "unverified",
        "old_id",
        "missing_evidence_grade",
        "missing_count",
        "wrong_count",
        "bad_citation",
    ],
)
def test_original_identity_and_complete_annotation_gates_unchanged(built, tmp_path, issue):
    args, arows, qrows = submission_files(built, tmp_path)
    args = list(args)
    if issue == "bad_signature":
        args[6].write_text(args[6].read_text().replace('"signature": "', '"signature": "0'))
    elif issue == "wrong_root":
        args[1] = "15548e2f4a934640c4501584775428d2683618d7b70d438e7fb6962a3ba532d9"
    elif issue == "unverified":
        args[4].write_text(args[4].read_text().replace('"externally_verified"', '"unknown"'))
        args[5] = digest(args[4].read_bytes())
    else:
        if issue == "old_id":
            arows[0]["candidate_id"] = "candidate:0344f413cdba7c"
        elif issue == "missing_evidence_grade":
            grades = json.loads(qrows[0]["evidence_grades_json"])
            grades.pop(next(iter(grades)))
            qrows[0]["evidence_grades_json"] = json.dumps(grades)
        elif issue == "missing_count":
            arows[0]["claim_count"] = ""
        elif issue == "wrong_count":
            arows[0]["returned_count"] = "999"
        else:
            arows[0]["cited_evidence_ids"] = arows[-1]["cited_evidence_ids"]
            if arows[0]["case_id"] == arows[-1]["case_id"]:
                arows[0]["cited_evidence_ids"] = "evidence:other-case"
        args[2].write_bytes(lab.csv_bytes(lab.ANNOTATION_COLUMNS, arows))
        args[3].write_bytes(lab.csv_bytes(lab.QUERY_COLUMNS, qrows))
        receipt = json.loads(args[6].read_text())
        receipt["signature"] = hmac.new(
            b"TEST_ONLY_NATURAL_NOT_A_REAL_CREDENTIAL_12345",
            lab._submission_bytes(args[2], args[3], args[1], "TEST_ONLY_NATURAL"),
            hashlib.sha256,
        ).hexdigest()
        args[6].write_text(json.dumps(receipt))
    with pytest.raises(ValueError):
        admission.admit_human_submission(*args, allow_test_only=True)


def test_questions_do_not_confirm_the_uncertain_move_or_erase_old_opinions():
    c, _, _ = rows("uncertainty")
    assert "已经搬" not in c["query"]
    c, _, _ = rows("viewpoint_change")
    assert "有什么不同" not in c["query"]


@pytest.mark.parametrize("domain,target", [("source", "楚阳"), ("privacy", "陈悦")])
def test_asking_about_someone_does_not_merge_requester_and_subject(domain, target):
    c, _, _ = rows(domain)
    assert c["trusted_subject_id"] != c["request_owner"]
    assert c["display"]["people"][c["trusted_subject_id"]] == target

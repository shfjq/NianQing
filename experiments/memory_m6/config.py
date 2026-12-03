"""Non-secret, experiment-only grants for continuous M6 conversations."""

import hashlib
import json
from typing import Literal

from pydantic import Field, model_validator

from experiments.daily_provider_eval.config import ConfigurationError, Profile, read_json

PERSISTENCE_PROFILES = (
    "production-strict-v1",
    "synthetic-windows-file-sync-v1",
)


def persistence_contract(profile="production-strict-v1"):
    """Report the environment choice separately from the unchanged conversation grant."""
    if profile not in PERSISTENCE_PROFILES:
        raise ConfigurationError("M6_PERSISTENCE_LEVEL_NOT_ALLOWED")
    contract = {
        "format": "nianqing-m6-persistence/1",
        "requested_profile": profile,
        "schema": 9,
        "synthetic_only": True,
        "scope": "one_new_database_and_default_journal_per_sequence",
        "campaign_fingerprint_includes_persistence": False,
    }
    return {
        **contract,
        "sha256": hashlib.sha256(
            json.dumps(contract, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
    }


def request_plan(plan_name="minimum"):
    """Count the real chat and native memory-extraction callbacks separately.

    Eligibility follows the current ChatService guard over the fixed user text.
    A rejected reply/failed request stops the campaign; these are ceilings, not
    proof that the service received or billed that many requests.
    """
    from nianqing.memory import ambiguous_statement

    from .scenarios import sequences

    chosen = sequences(plan_name)
    rows = []
    for sequence in chosen:
        rows.append(
            {
                "sequence_id": sequence.identifier,
                "turns": [
                    {
                        "turn": index,
                        "reply_requests": 1,
                        "eligible_extraction_requests": int(
                            not ambiguous_statement(turn.statement)
                        ),
                    }
                    for index, turn in enumerate(sequence.turns, 1)
                ],
            }
        )
    replies = sum(len(row["turns"]) for row in rows)
    extraction = sum(turn["eligible_extraction_requests"] for row in rows for turn in row["turns"])
    maximum = replies + extraction
    return {
        "plan_name": plan_name,
        "sequence_count": len(rows),
        "conversation_turns": replies,
        "reply_requests": replies,
        "eligible_extraction_requests": extraction,
        "maximum_requests": maximum,
        "protocol_hard_ceiling_requests": 2 * replies,
        "max_output_tokens_per_request": 400,
        "maximum_output_tokens": maximum * 400,
        "automatic_retry": False,
        "connectivity_probe_requests": 0,
        "social_analysis_requests": 0,
        "request_count_semantics": "Pre-send reservations and valid responses are recorded separately; a callback is not billing proof.",
        "sequence_request_schedule": rows,
    }


def campaign_sha256(plan_name="minimum"):
    from .scenarios import corpus_sha256

    contract = {
        "format": "nianqing-m6/1",
        "scenarios_sha256": corpus_sha256(plan_name),
        "plan_name": plan_name,
        "provider_id": "nianqing-deepseek-flash",
        "model": "deepseek-flash",
        "context_turns": 6,
        "automatic_extraction": True,
        "automatic_extraction_uses_the_same_authorized_native_provider": True,
        "prior_replies_must_be_actual_model_output": True,
        "prior_replies_remain_subject_to_current_D2_admission": True,
        "fixture_reply_or_extraction_for_real_run": False,
        "request_plan": request_plan(plan_name),
        "production_fusion_rank_compact": False,
        "autonomy_and_qq": False,
        "resume_or_retry_unknown_requests": False,
        "no_model_tools": True,
        "human_reviews_are_separate_and_not_automatically_scored": True,
    }
    return hashlib.sha256(
        json.dumps(contract, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class M6Profile(Profile):
    campaign: Literal["M6"] = "M6"
    provider_id: Literal["nianqing-deepseek-flash"] = "nianqing-deepseek-flash"
    model: Literal["deepseek-flash"] = "deepseek-flash"
    api_base: str = "https://api.deepseek.com"
    deployment: Literal["cloud"] = "cloud"
    purpose: Literal["evaluation"] = "evaluation"
    context_turns: Literal[6] = 6
    plan_name: Literal["minimum", "recommended"] = "minimum"
    persistence_profile: Literal["production-strict-v1", "synthetic-windows-file-sync-v1"] = (
        "production-strict-v1"
    )
    max_calls: int = Field(default=96, ge=1, le=96)
    max_output_tokens: int = Field(default=400, ge=1, le=400)

    @model_validator(mode="after")
    def official_destination(self):
        if self.api_base != "https://api.deepseek.com":
            raise ValueError("M6_DESTINATION_NOT_APPROVED")
        return self

    def require_authorized(self, expected_corpus_sha, cases=None, purpose="evaluation"):
        planned = request_plan(self.plan_name)["maximum_requests"]
        cases = planned if cases is None else cases
        if (
            expected_corpus_sha != campaign_sha256(self.plan_name)
            or purpose != "evaluation"
            or type(cases) is not int
            or cases != planned
        ):
            raise PermissionError("M6_PLAN_NOT_AUTHORIZED")
        return super().require_authorized(expected_corpus_sha, cases=cases, purpose=purpose)


def load_profile(path):
    try:
        return M6Profile.model_validate(read_json(path))
    except ConfigurationError:
        raise
    except ValueError:
        raise ConfigurationError("INVALID_M6_PROFILE") from None

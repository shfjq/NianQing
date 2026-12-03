"""M5 experiment-only grants; no model credentials or production configuration."""

import hashlib
import json
from typing import Literal

from pydantic import Field, model_validator

from experiments.daily_provider_eval.config import ConfigurationError, Profile, read_json


def campaign_sha256(variant="baseline"):
    from .prompts import variants_manifest
    from .scenarios import corpus_sha256

    variants = variants_manifest()
    if variant not in {"baseline", "candidate"}:
        raise ConfigurationError("UNKNOWN_PROMPT_VARIANT")
    contract = {
        "format": "nianqing-m5/1",
        "scenarios_sha256": corpus_sha256(),
        "prompt_definitions": variants,
        "selected_variant": variant,
        "context_turns": 6,
        "max_requests": 8,
        "max_output_tokens_per_request": 400,
        "fixture_history_is_not_real_model_output": True,
        "production_fusion_rank_compact": False,
        "compression_is_offline_roundtrip_only": True,
    }
    return hashlib.sha256(
        json.dumps(contract, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class M5Profile(Profile):
    campaign: Literal["M5"] = "M5"
    provider_id: Literal["nianqing-deepseek-flash"] = "nianqing-deepseek-flash"
    model: Literal["deepseek-flash"] = "deepseek-flash"
    api_base: str = "https://api.deepseek.com"
    deployment: Literal["cloud"] = "cloud"
    purpose: Literal["evaluation"] = "evaluation"
    context_turns: Literal[6] = 6
    prompt_variant: Literal["baseline", "candidate"] = "baseline"
    max_calls: int = Field(default=8, ge=1, le=8)
    max_output_tokens: int = Field(default=400, ge=1, le=400)

    @model_validator(mode="after")
    def official_destination(self):
        if self.api_base != "https://api.deepseek.com":
            raise ValueError("M5_DESTINATION_NOT_APPROVED")
        return self

    def require_authorized(self, expected_corpus_sha, cases=8, purpose="evaluation"):
        if (
            expected_corpus_sha != campaign_sha256(self.prompt_variant)
            or purpose != "evaluation"
            or type(cases) is not int
            or not 1 <= cases <= 8
        ):
            raise PermissionError("M5_CALLS_NOT_AUTHORIZED")
        return super().require_authorized(expected_corpus_sha, cases=cases, purpose=purpose)


def load_profile(path):
    try:
        return M5Profile.model_validate(read_json(path))
    except ConfigurationError:
        raise
    except ValueError:
        raise ConfigurationError("INVALID_M5_PROFILE") from None

"""Non-secret experiment configuration; never a production configuration writer."""

import ipaddress
import json
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ConfigurationError(ValueError):
    """A fixed, non-sensitive configuration diagnostic."""


def read_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ConfigurationError("DUPLICATE_JSON_FIELD")
            result[key] = value
        return result

    try:
        if Path(path).stat().st_size > 2_000_000:
            raise ConfigurationError("CONFIGURATION_TOO_LARGE")
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ConfigurationError("CONFIGURATION_UNREADABLE") from None


def endpoint(value):
    """Canonical non-secret API base. No inferred vendor or default endpoint."""
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or any(ord(c) < 33 for c in value)
            or parsed.port is not None
            and not 1 <= parsed.port <= 65535
        ):
            raise ValueError
        return urlunsplit(
            (parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), "", "")
        )
    except (ValueError, TypeError, AttributeError):
        raise ConfigurationError("UNSAFE_API_BASE") from None


def loopback(value):
    host = urlsplit(value).hostname
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)

    provider_id: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=200)
    api_base: str = Field(min_length=1, max_length=500)
    deployment: str = Field(pattern=r"^(local|cloud)$")
    purpose: str = Field(default="evaluation", pattern=r"^(evaluation|connectivity)$")
    allow_calls: bool = False
    allow_cloud: bool = False
    approval_reference: str = Field(default="", max_length=120)
    corpus_sha256: str = Field(default="", pattern=r"^(|[a-f0-9]{64})$")
    max_calls: int = Field(default=12, ge=1, le=12)
    max_output_tokens: int = Field(default=512, ge=1, le=1024)
    timeout_seconds: int = Field(default=45, ge=1, le=120)

    @field_validator("provider_id", "model")
    @classmethod
    def identifier(cls, value):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]*", value) or value.startswith("sk-"):
            raise ValueError("INVALID_MODEL_IDENTIFIER")
        return value

    @field_validator("api_base")
    @classmethod
    def api_url(cls, value):
        return endpoint(value)

    @model_validator(mode="after")
    def deployment_boundary(self):
        if self.deployment == "local" and not loopback(self.api_base):
            raise ValueError("LOCAL_ENDPOINT_NOT_LOOPBACK")
        if self.deployment == "cloud" and not self.api_base.startswith("https://"):
            raise ValueError("CLOUD_REQUIRES_HTTPS")
        return self

    def require_authorized(self, expected_corpus_sha, cases=12, purpose="evaluation"):
        if (
            self.allow_calls is not True
            or not self.approval_reference.strip()
            or self.corpus_sha256 != expected_corpus_sha
            or self.purpose != purpose
            or purpose == "connectivity"
            and cases != 1
            or type(cases) is not int
            or not 1 <= cases <= self.max_calls
            or self.deployment == "cloud"
            and (not self.allow_cloud or not self.api_base.startswith("https://"))
            or self.deployment == "local"
            and not loopback(self.api_base)
        ):
            raise PermissionError("MODEL_CALLS_NOT_AUTHORIZED")


def load_profile(path):
    try:
        profile = Profile.model_validate(read_json(path))
        if profile.deployment == "local" and not loopback(profile.api_base):
            raise ConfigurationError("LOCAL_ENDPOINT_NOT_LOOPBACK")
        if profile.deployment == "cloud" and not profile.api_base.startswith("https://"):
            raise ConfigurationError("CLOUD_REQUIRES_HTTPS")
        return profile
    except ConfigurationError:
        raise
    except ValueError:
        raise ConfigurationError("INVALID_NON_SECRET_PROFILE") from None

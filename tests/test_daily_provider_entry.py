"""Preparation gates use synthetic config only; no Provider or service is called."""

import copy
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from experiments.daily_provider_eval.backend import resolve_config
from experiments.daily_provider_eval.config import Profile, load_profile

ROOT = Path(__file__).resolve().parents[1]
CORPUS = "a" * 64
SECRET = "nq-synthetic-credential-never-log"
ENV_KEY = "NQ_DAILY_ENTRY_SYNTHETIC_KEY"
OTHER_ENV_KEY = "NQ_DAILY_ENTRY_UNSELECTED_KEY"


def profile_data(**changes):
    return {
        "provider_id": "selected-model",
        "model": "synthetic-model",
        "api_base": "http://127.0.0.1:1234/v1",
        "deployment": "local",
        **changes,
    }


def authorized_profile(**changes):
    return Profile(
        **profile_data(
            allow_calls=True,
            approval_reference="synthetic-explicit-approval",
            corpus_sha256=CORPUS,
            **changes,
        )
    )


def astrbot_data():
    return {
        "provider": [
            {
                "id": "selected-model",
                "provider_source_id": "selected-source",
                "model": "synthetic-model",
                "enable": True,
            },
            {
                "id": "unselected-model",
                "provider_source_id": "unselected-source",
                "model": "unselected-model",
                "enable": True,
            },
        ],
        "provider_sources": [
            {
                "id": "selected-source",
                "provider": "openai",
                "type": "openai_chat_completion",
                "provider_type": "chat_completion",
                "enable": True,
                "key": [SECRET],
                "api_base": "http://127.0.0.1:1234/v1",
            },
            {
                "id": "unselected-source",
                "provider": "unsupported-unselected",
                "type": "unsupported-unselected",
                "enable": False,
                "key": ["$" + OTHER_ENV_KEY],
                "api_base": "https://unselected.invalid/v1",
            },
        ],
        "provider_settings": {"default_provider_id": "unselected-model"},
        "synthetic_unrelated_config": {"private_value": SECRET},
    }


def save_json(tmp_path, data, name="astrbot.synthetic.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def isolated_python(tmp_path, script, *arguments, timeout=45):
    """A fresh host has no inherited credential/proxy environment or network IO."""
    guard = """
import logging
import sys
logging.disable(logging.CRITICAL)

def refuse_network(event, arguments):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.getaddrinfo'}:
        raise AssertionError('Network IO is forbidden in preparation tests')

sys.addaudithook(refuse_network)
"""
    return subprocess.run(
        [sys.executable, "-c", guard + script, *map(str, arguments)],
        cwd=tmp_path,
        env={
            "LD_LIBRARY_PATH": str(Path(sys.base_prefix) / "lib"),
            "PYTHONPATH": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
            "ASTRBOT_ROOT": str(tmp_path / "isolated-astrbot-root"),
            "ASTRBOT_DISABLE_METRICS": "1",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


def assert_safe_resolution_failure(path, profile=None):
    before = path.read_bytes()
    with pytest.raises((ValueError, PermissionError)) as error:
        resolve_config(path, profile or Profile(**profile_data()))
    assert SECRET not in str(error.value)
    assert path.read_bytes() == before


def test_profile_defaults_disable_all_calls_and_keep_small_budgets():
    profile = Profile(**profile_data())
    assert profile.allow_calls is profile.allow_cloud is False
    assert profile.approval_reference == profile.corpus_sha256 == ""
    assert profile.max_calls == 12 and profile.max_output_tokens == 512
    assert profile.timeout_seconds == 45
    with pytest.raises(PermissionError):
        profile.require_authorized(CORPUS)


@pytest.mark.parametrize(
    "change",
    [
        {"allow_calls": "true"},
        {"allow_cloud": 1},
        {"max_calls": True},
        {"max_calls": "12"},
        {"max_calls": 13},
        {"max_output_tokens": 1025},
        {"max_output_tokens": 0},
        {"timeout_seconds": 121},
        {"timeout_seconds": 0},
        {"model": 123},
        {"deployment": "auto"},
    ],
)
def test_profile_is_strict_and_enforces_bounds(change):
    with pytest.raises(ValidationError):
        Profile(**profile_data(**change))


@pytest.mark.parametrize("field", ["api_key", "key", "token", "credentials"])
def test_accidental_profile_credentials_are_rejected_without_echoing_values(field):
    with pytest.raises(ValidationError) as error:
        Profile(**profile_data(**{field: SECRET}))
    assert SECRET not in str(error.value)


@pytest.mark.parametrize(
    "endpoint",
    [
        f"http://user:{SECRET}@127.0.0.1:1234/v1",
        f"http://127.0.0.1:1234/v1?key={SECRET}",
        f"http://127.0.0.1:1234/v1#{SECRET}",
        "http://localhost.evil.invalid:1234/v1",
        "http://192.0.2.5:1234/v1",
        "http://0.0.0.0:1234/v1",
        "file:///tmp/model",
    ],
)
def test_local_profile_rejects_remote_or_credential_bearing_endpoints(endpoint):
    with pytest.raises(ValidationError) as error:
        Profile(**profile_data(api_base=endpoint))
    assert SECRET not in str(error.value)


@pytest.mark.parametrize(
    "endpoint",
    ["http://127.0.0.1:1234/v1", "https://localhost:1234/v1", "http://[::1]:1234/v1"],
)
def test_local_profile_accepts_only_explicit_loopback_service_addresses(endpoint):
    profile = Profile(**profile_data(api_base=endpoint))
    assert profile.api_base == endpoint
    assert profile.allow_calls is False


def test_cloud_profile_requires_https_and_a_separate_authorization_gate():
    with pytest.raises(ValidationError):
        Profile(**profile_data(deployment="cloud", api_base="http://cloud.invalid/v1"))
    profile = authorized_profile(deployment="cloud", api_base="https://cloud.invalid/v1")
    with pytest.raises(PermissionError):
        profile.require_authorized(CORPUS)
    allowed = authorized_profile(
        deployment="cloud", api_base="https://cloud.invalid/v1", allow_cloud=True
    )
    allowed.require_authorized(CORPUS)


def test_authorization_binds_approval_corpus_and_case_count_with_one_safe_message():
    messages = set()
    for changes, corpus, count in (
        ({"allow_calls": False}, CORPUS, 12),
        ({"approval_reference": ""}, CORPUS, 12),
        ({"approval_reference": "  "}, CORPUS, 12),
        ({"corpus_sha256": "b" * 64}, CORPUS, 12),
        ({}, "c" * 64, 12),
        ({"max_calls": 11}, CORPUS, 12),
        ({}, CORPUS, 13),
        ({}, CORPUS, 0),
        ({}, CORPUS, True),
    ):
        data = {
            **profile_data(),
            "allow_calls": True,
            "approval_reference": SECRET,
            "corpus_sha256": CORPUS,
            **changes,
        }
        profile = Profile(**data)
        with pytest.raises(PermissionError) as error:
            profile.require_authorized(corpus, cases=count)
        messages.add(str(error.value))
        assert SECRET not in str(error.value)
    assert len(messages) == 1
    authorized_profile().require_authorized(CORPUS, cases=12)


def test_load_profile_reads_only_the_explicit_json_file_without_modifying_it(tmp_path):
    data = profile_data()
    path = save_json(tmp_path, data, "profile.json")
    before, modified_at = path.read_bytes(), path.stat().st_mtime_ns
    profile = load_profile(path)
    assert profile.provider_id == data["provider_id"]
    assert profile.allow_calls is False
    assert path.read_bytes() == before and path.stat().st_mtime_ns == modified_at


@pytest.mark.parametrize(
    "suffix",
    [',"allow_calls":false,"allow_calls":true', ',"api_key":"' + SECRET + '"'],
)
def test_load_profile_rejects_duplicate_keys_or_secrets_without_echo(tmp_path, suffix):
    path = tmp_path / "invalid-profile.json"
    path.write_text(json.dumps(profile_data())[:-1] + suffix + "}", encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises((ValueError, ValidationError)) as error:
        load_profile(path)
    assert SECRET not in str(error.value) and path.read_bytes() == before


def test_resolve_config_selects_exact_provider_and_merges_source_read_only(tmp_path):
    config = astrbot_data()
    path = save_json(tmp_path, config)
    before, modified_at = path.read_bytes(), path.stat().st_mtime_ns
    resolved = resolve_config(path, Profile(**profile_data()))
    assert resolved["id"] == "selected-model"
    assert resolved["model"] == "synthetic-model"
    assert resolved["type"] == "openai_chat_completion"
    assert resolved["key"] == [SECRET]
    assert resolved["api_base"] == "http://127.0.0.1:1234/v1"
    resolved["key"].append("mutated-only-in-returned-dict")
    assert path.read_bytes() == before and path.stat().st_mtime_ns == modified_at
    assert resolve_config(path, Profile(**profile_data()))["key"] == [SECRET]


def test_resolve_config_uses_provider_override_before_model_and_endpoint_checks(tmp_path):
    config = astrbot_data()
    config["provider_sources"][0]["model"] = "source-model-is-overridden"
    config["provider_sources"][0]["api_base"] = "http://127.0.0.1:9999/v1"
    config["provider"][0]["api_base"] = "http://127.0.0.1:1234/v1"
    resolved = resolve_config(save_json(tmp_path, config), Profile(**profile_data()))
    assert resolved["model"] == "synthetic-model"
    assert resolved["api_base"] == "http://127.0.0.1:1234/v1"


@pytest.mark.parametrize("table", ["provider", "provider_sources"])
def test_resolve_config_rejects_duplicate_selected_provider_or_source_ids(tmp_path, table):
    config = astrbot_data()
    duplicate = copy.deepcopy(config[table][0])
    duplicate["synthetic_extra"] = SECRET
    config[table].append(duplicate)
    assert_safe_resolution_failure(save_json(tmp_path, config))


def test_resolve_config_rejects_duplicate_json_keys_in_provider_source(tmp_path):
    encoded = json.dumps(astrbot_data())
    path = tmp_path / "duplicate-config.json"
    path.write_text(
        encoded.replace('"enable": true', '"enable": false, "enable": true', 1),
        encoding="utf-8",
    )
    assert_safe_resolution_failure(path)


@pytest.mark.parametrize("location", ["provider", "provider_sources"])
def test_resolve_config_cannot_enable_a_disabled_provider_or_disabled_source(tmp_path, location):
    config = astrbot_data()
    config[location][0]["enable"] = False
    assert_safe_resolution_failure(save_json(tmp_path, config))


@pytest.mark.parametrize(
    "change",
    [
        {"type": "openai_responses"},
        {"type": "synthetic_test_double"},
        {"provider_type": "speech_to_text"},
        {"model": "different-model"},
        {"api_base": "http://127.0.0.1:9999/v1"},
        {"api_base": "http://192.0.2.5:1234/v1"},
        {"api_base": f"http://user:{SECRET}@127.0.0.1:1234/v1"},
        {"api_base": f"http://127.0.0.1:1234/v1?key={SECRET}"},
        {"api_version": "2025-01-01"},
    ],
)
def test_resolve_config_rejects_unsupported_type_or_mismatched_model_endpoint(tmp_path, change):
    config = astrbot_data()
    config["provider"][0].update(change)
    assert_safe_resolution_failure(save_json(tmp_path, config))


def test_resolve_config_rejects_nested_only_model_and_missing_source_or_endpoint(tmp_path):
    variants = []
    nested = astrbot_data()
    del nested["provider"][0]["model"]
    nested["provider"][0]["model_config"] = {"model": "synthetic-model"}
    variants.append(nested)
    missing_source = astrbot_data()
    missing_source["provider"][0]["provider_source_id"] = "absent-source"
    variants.append(missing_source)
    missing_endpoint = astrbot_data()
    del missing_endpoint["provider_sources"][0]["api_base"]
    variants.append(missing_endpoint)
    for index, config in enumerate(variants):
        assert_safe_resolution_failure(save_json(tmp_path, config, f"missing-{index}.json"))


@pytest.mark.parametrize("key", [[SECRET, "second-synthetic-key"], [123], SECRET])
def test_resolve_config_rejects_multiple_keys_or_nonstring_keys(tmp_path, key):
    config = astrbot_data()
    config["provider_sources"][0]["key"] = key
    assert_safe_resolution_failure(save_json(tmp_path, config))


@pytest.mark.parametrize("reference", ["$" + ENV_KEY, "${" + ENV_KEY + "}"])
@pytest.mark.parametrize("nested", [False, True])
def test_resolve_config_reads_only_the_selected_synthetic_environment_key(
    tmp_path, monkeypatch, reference, nested
):
    config = astrbot_data()
    config["provider_sources"][0]["key"] = [reference]
    path = save_json(tmp_path, config)
    reads = []

    class SyntheticEnvironment(dict):
        def get(self, name, default=None):
            reads.append(name)
            assert name == ENV_KEY, "resolver accessed an unrelated environment variable"
            return super().get(name, default)

        def __getitem__(self, name):
            reads.append(name)
            assert name == ENV_KEY, "resolver accessed an unrelated environment variable"
            return super().__getitem__(name)

    with monkeypatch.context() as patch:
        environment_value = reference.replace(ENV_KEY, OTHER_ENV_KEY) if nested else SECRET
        patch.setattr(os, "environ", SyntheticEnvironment({ENV_KEY: environment_value}))
        if nested:
            with pytest.raises(ValueError) as error:
                resolve_config(path, Profile(**profile_data()))
            assert str(error.value) == "NESTED_CREDENTIAL_REFERENCE_NOT_SUPPORTED"
        else:
            resolved = resolve_config(path, Profile(**profile_data()))
            assert resolved["key"] == [SECRET]
    assert reads and set(reads) == {ENV_KEY}
    assert reference in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("environment_value", [None, ""])
def test_resolve_config_missing_or_empty_selected_environment_key_fails_without_fallback(
    tmp_path, monkeypatch, environment_value
):
    config = astrbot_data()
    config["provider_sources"][0]["key"] = ["$" + ENV_KEY]
    path = save_json(tmp_path, config)
    if environment_value is None:
        monkeypatch.delenv(ENV_KEY, raising=False)
    else:
        monkeypatch.setenv(ENV_KEY, environment_value)
    assert_safe_resolution_failure(path)


@pytest.mark.parametrize("local_keys", [[], [""]])
def test_explicit_keyless_local_service_does_not_invent_cloud_credentials(tmp_path, local_keys):
    config = astrbot_data()
    config["provider_sources"][0]["key"] = local_keys
    resolved = resolve_config(save_json(tmp_path, config), Profile(**profile_data()))
    assert resolved["key"] in ([], [""])


def test_cloud_configuration_requires_one_nonempty_explicit_key(tmp_path):
    profile = Profile(**profile_data(deployment="cloud", api_base="https://cloud.invalid/v1"))
    for index, keys in enumerate(([], [""], [SECRET, "second-synthetic-key"])):
        config = astrbot_data()
        config["provider_sources"][0].update(api_base=profile.api_base, key=keys)
        assert_safe_resolution_failure(save_json(tmp_path, config, f"cloud-{index}.json"), profile)


def test_resolve_config_never_creates_missing_configuration(tmp_path):
    path = tmp_path / "does-not-exist.json"
    with pytest.raises((ValueError, FileNotFoundError)):
        resolve_config(path, Profile(**profile_data()))
    assert not path.exists()


@pytest.mark.parametrize(
    "options",
    [
        {"proxy": f"http://user:{SECRET}@proxy.invalid:8080"},
        {"custom_headers": {"Authorization": "Bearer " + SECRET}},
        {"custom_extra_body": {"model": "unapproved-model"}},
    ],
)
def test_unqualified_provider_options_cannot_redirect_or_override_the_approved_call(
    tmp_path, options
):
    config = astrbot_data()
    config["provider"][0].update(options)
    assert_safe_resolution_failure(save_json(tmp_path, config))


def test_selected_credential_cannot_be_exported_through_profile_metadata(tmp_path):
    config = astrbot_data()
    profile = Profile(**profile_data(approval_reference=SECRET))
    assert_safe_resolution_failure(save_json(tmp_path, config), profile)


async def test_native_wire_gate_is_closed_before_submission_and_rejects_a_second_request():
    from experiments.daily_provider_eval.backend import NativeBackend

    profile = authorized_profile()
    saved = []
    backend = NativeBackend(
        profile, {"key": [SECRET]}, save_wire=lambda rows: saved.append(copy.deepcopy(rows))
    )
    request = SimpleNamespace(
        method="POST",
        url=profile.api_base + "/chat/completions",
        content=json.dumps(
            {"model": profile.model, "max_tokens": 512, "stream": False, "messages": []}
        ).encode(),
    )
    with pytest.raises(PermissionError):
        await backend.before_request(request)
    assert backend.wire_requests == [] and saved == []
    backend._busy = True
    backend.logical_calls = 1
    await backend.before_request(request)
    assert len(backend.wire_requests) == len(saved) == 1
    assert "headers" not in saved[0][0] and SECRET not in json.dumps(saved)
    with pytest.raises(PermissionError):
        await backend.before_request(request)
    assert len(backend.wire_requests) == len(saved) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"model": "unapproved-model"},
        {"max_tokens": 1025},
        {"max_tokens": True},
        {"stream": True},
        {"tools": [{"type": "function"}]},
        {"functions": [{"name": "unapproved"}]},
        {"messages": [{"role": "user", "content": SECRET}]},
    ],
)
async def test_native_wire_gate_blocks_parameter_changes_without_sending_a_request(change):
    from experiments.daily_provider_eval.backend import NativeBackend

    profile = authorized_profile()
    backend = NativeBackend(profile, {"key": [SECRET]})
    backend._busy = True
    payload = {"model": profile.model, "max_tokens": 512, "stream": False, "messages": [], **change}
    request = SimpleNamespace(
        method="POST",
        url=profile.api_base + "/chat/completions",
        content=json.dumps(payload).encode(),
    )
    with pytest.raises(PermissionError) as error:
        await backend.before_request(request)
    assert SECRET not in str(error.value) and backend.wire_requests == []


def test_loading_config_and_profile_does_not_import_or_instantiate_astrbot(tmp_path):
    path = save_json(tmp_path, astrbot_data())
    profile_path = save_json(tmp_path, profile_data(), "profile.json")
    script = """
import importlib.abc
import sys

class RejectAstrBot(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'astrbot' or fullname.startswith('astrbot.'):
            raise AssertionError('Preparation imported the AstrBot runtime')
        return None

sys.meta_path.insert(0, RejectAstrBot())
from experiments.daily_provider_eval.config import load_profile
from experiments.daily_provider_eval.backend import resolve_config
profile = load_profile(sys.argv[1])
result = resolve_config(sys.argv[2], profile)
assert result['id'] == 'selected-model'
print('CONFIG_ONLY_OK')
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(profile_path), str(path)],
        cwd=tmp_path,
        env={
            "LD_LIBRARY_PATH": str(Path(sys.base_prefix) / "lib"),
            "PYTHONPATH": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
            "ASTRBOT_ROOT": str(tmp_path / "unused-astrbot-root"),
            "ASTRBOT_DISABLE_METRICS": "1",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "CONFIG_ONLY_OK"
    assert SECRET not in result.stdout + result.stderr
    assert not (tmp_path / "unused-astrbot-root").exists()


async def test_case_export_refuses_existing_artifact_without_overwriting_it(tmp_path):
    from experiments.daily_provider_eval.cases import cases
    from experiments.daily_provider_eval.harness import evaluate

    output = tmp_path / "existing-case-output"
    output.mkdir()
    original = output / f"case-{cases()[0].identifier}.json"
    original.write_text("EXISTING-SYNTHETIC-ARTIFACT\n", encoding="utf-8")
    before = original.read_bytes()
    with pytest.raises(FileExistsError):
        await evaluate(output, "selected-model", max_cases=1)
    assert original.read_bytes() == before
    assert list(output.iterdir()) == [original]


def test_unconfigured_harness_prepares_real_input_but_reports_model_not_run(tmp_path):
    output = tmp_path / "prepared-output"
    script = """
import asyncio
import contextlib
import io
import json
from pathlib import Path
from experiments.daily_provider_eval.harness import evaluate

with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    summary = asyncio.run(evaluate(Path(sys.argv[1]), 'selected-model', max_cases=1))
record = summary['records'][0]
assert summary['real_model_status'] == 'NOT_RUN'
assert summary['provider_calls'] == summary['real_model_calls'] == 0
assert record['status'] == 'PREPARED_NOT_SUBMITTED'
assert record['input']['submission_status'] == 'PREPARED_NOT_SUBMITTED'
assert record['input']['actual_llm_kwargs']
assert record['input']['read_receipt']
assert record['raw_reply'] is record['final_reply'] is None
assert record['seed_fixture']['kind'] == 'synthetic_fixture_not_model_result'
assert record['review']['facts'] == record['review']['naturalness'] == 'NOT_REVIEWED'
print(json.dumps({'status': summary['real_model_status'], 'cases': len(summary['records'])}))
"""
    result = isolated_python(tmp_path, script, output)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"status": "NOT_RUN", "cases": 1}
    artifacts = list(output.glob("case-*.json"))
    assert len(artifacts) == 1
    assert output.stat().st_mode & 0o777 == 0o700
    assert artifacts[0].stat().st_mode & 0o777 == 0o600
    record = json.loads(artifacts[0].read_text(encoding="utf-8"))
    assert record["raw_reply"] is record["final_reply"] is None


def test_explicit_test_double_cannot_count_as_a_real_model_result(tmp_path):
    output = tmp_path / "test-double-output"
    script = """
import asyncio
import contextlib
import io
import json
from pathlib import Path
from experiments.daily_provider_eval.harness import evaluate

async def synthetic_completion(kwargs):
    from astrbot.core.provider.entities import LLMResponse
    assert kwargs['chat_provider_id'] == 'selected-model'
    return LLMResponse(role='assistant', completion_text='你叫林禾。')

with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    summary = asyncio.run(evaluate(
        Path(sys.argv[1]), 'selected-model', synthetic_completion,
        execution_kind='test_double', max_cases=1,
    ))
record = summary['records'][0]
assert summary['provider_calls'] == 1
assert summary['real_model_calls'] == 0 and summary['real_model_status'] == 'NOT_RUN'
assert record['execution_kind'] == 'test_double'
assert record['raw_reply'] == '你叫林禾。'
assert isinstance(record['final_reply'], str) and record['status'] == 'COMPLETED'
assert record['input']['submission_status'] == 'HANDED_TO_PROVIDER'
assert record['review']['facts'] == record['review']['naturalness'] == 'NOT_REVIEWED'
print(json.dumps({'real_model_status': summary['real_model_status'], 'provider_calls': 1}))
"""
    result = isolated_python(tmp_path, script, output)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"real_model_status": "NOT_RUN", "provider_calls": 1}
    record = json.loads(next(output.glob("case-*.json")).read_text(encoding="utf-8"))
    assert record["raw_reply"] == "你叫林禾。"
    assert "raw_reply" in record and "final_reply" in record
    assert "你叫林禾。" not in result.stdout + result.stderr


NATIVE_MOCK_SETUP = """
import asyncio
import contextlib
import importlib.metadata
import io
import json
from experiments.daily_provider_eval.backend import NativeBackend, resolve_config
from experiments.daily_provider_eval.cases import corpus_sha256
from experiments.daily_provider_eval.config import Profile

async def bind_native(config_path, handler):
    import httpx
    from openai import AsyncOpenAI

    assert importlib.metadata.version('astrbot') == '4.29.4'
    profile = Profile(
        provider_id='selected-model', model='synthetic-model',
        api_base='http://127.0.0.1:1234/v1', deployment='local',
        allow_calls=True, approval_reference='synthetic-transport-test-only',
        corpus_sha256=corpus_sha256(), timeout_seconds=15,
    )
    selected = resolve_config(config_path, profile)
    backend = NativeBackend(profile, selected)
    await backend.open()
    from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial
    assert type(backend.provider) is ProviderOpenAIOfficial
    assert set(backend.manager.inst_map) == {'selected-model'}
    assert backend.provider.get_model() == profile.model
    assert str(backend.provider.client.base_url).rstrip('/') == profile.api_base
    old_client = backend.provider.client
    await old_client.close()
    backend.provider.client = AsyncOpenAI(
        api_key=selected['key'][0], base_url=profile.api_base, max_retries=0,
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            event_hooks={'request': [backend.before_request]},
        ),
    )
    return backend

ARGUMENTS = {
    'chat_provider_id': 'selected-model', 'prompt': '我叫什么名字？',
    'system_prompt': '只使用本次授权合成资料。', 'contexts': [],
}
"""


def test_native_openai_mocktransport_verifies_binding_and_withholds_credential_echo(tmp_path):
    """Actual pinned native classes, with HTTP replaced by an explicit test double."""
    config_path = save_json(tmp_path, astrbot_data())
    before = config_path.read_bytes()
    script = (
        NATIVE_MOCK_SETUP
        + """
async def exercise():
    import httpx
    requests = []
    visible = '这是替身返回的可见正文，不是模型质量结果。'
    reply = visible
    usage = {'prompt_tokens': 5, 'completion_tokens': 8, 'total_tokens': 13}

    async def transport(request):
        # Deliberately never inspect or serialize request headers.
        body = json.loads(request.content)
        requests.append(body)
        assert request.method == 'POST'
        assert str(request.url) == 'http://127.0.0.1:1234/v1/chat/completions'
        assert body['model'] == 'synthetic-model' and body['max_tokens'] == 512
        assert body['temperature'] == 0
        assert body['stream'] is False and not body.get('tools') and not body.get('functions')
        assert body['messages'][-1]['content'] == ARGUMENTS['prompt']
        payload = {
            'id': 'synthetic-completion', 'object': 'chat.completion', 'created': 0,
            'model': 'synthetic-model',
            'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': reply},
                         'finish_reason': 'stop'}],
        }
        if usage is not None:
            payload['usage'] = usage
        return httpx.Response(200, json=payload)

    backend = await bind_native(sys.argv[1], transport)
    try:
        response = await backend.complete(ARGUMENTS)
        assert response.completion_text == visible
        assert backend.responses == 1 and len(requests) == len(backend.wire_requests) == 1
        reply = 'nq-synthetic-credential-never-log'
        try:
            await backend.complete(ARGUMENTS)
        except PermissionError as error:
            assert str(error).replace('_', '').isupper()
            assert reply not in str(error)
        else:
            raise AssertionError('A credential echo was accepted as visible output')
        assert backend.responses == 1 and len(requests) == len(backend.wire_requests) == 2
        assert 'headers' not in json.dumps(backend.wire_requests)
        assert reply not in json.dumps(backend.wire_requests)
        reply = visible
        for invalid_tokens in ('nq-synthetic-credential-never-log', -1):
            usage['completion_tokens'] = invalid_tokens
            try:
                await backend.complete(ARGUMENTS)
            except PermissionError as error:
                assert str(error) == 'INVALID_PROVIDER_USAGE'
            else:
                raise AssertionError('Weakly typed native token usage was accepted')
        assert backend.responses == 1 and len(requests) == len(backend.wire_requests) == 4
        assert 'nq-synthetic-credential-never-log' not in json.dumps(backend.wire_requests)
        for incomplete_usage in (None, {'completion_tokens': 8, 'total_tokens': 8}):
            usage = incomplete_usage
            response = await backend.complete(ARGUMENTS)
            assert response.completion_text == visible
            assert response.usage is None
        assert backend.responses == 3 and len(requests) == len(backend.wire_requests) == 6
    finally:
        await backend.close()
    # The native checks above establish missing/partial usage as None. This
    # explicit callback double separately checks the CLI's presentation rule.
    from pathlib import Path
    from types import SimpleNamespace
    from astrbot.core.provider.entities import LLMResponse, TokenUsage
    from experiments.daily_provider_eval import __main__ as entry
    from experiments.daily_provider_eval.cases import connectivity_sha256

    class ProbeStub:
        def __init__(self, profile, configuration, **kwargs):
            self.profile, self.wire_requests = profile, []
            self.logical_calls = self.responses = 0
            self.failure_code, self._output_limit = None, 32

        async def open(self, cases, purpose):
            assert cases == 1 and purpose == 'connectivity'

        async def complete(self, arguments):
            self.logical_calls = self.responses = 1
            return LLMResponse(role='assistant', completion_text='连接正常。', usage=probe_usage)

        async def close(self):
            pass

    entry.NativeBackend = ProbeStub
    probe_profile = Profile(
        **{**backend.profile.model_dump(), 'purpose': 'connectivity',
           'corpus_sha256': connectivity_sha256(), 'max_calls': 1, 'max_output_tokens': 32}
    )
    for index, probe_usage in enumerate((None, TokenUsage(input_other=5, input_cached=0, output=8))):
        output = Path(sys.argv[1]).parent / ('mock-probe-usage-' + str(index))
        output.mkdir(mode=0o700)
        await entry.execute(SimpleNamespace(command='probe', max_cases=1), output, probe_profile, {})
        record = json.loads((output / 'probe.json').read_text())
        assert record['usage_status'] == ('NOT_MEASURED' if probe_usage is None else 'PROVIDER_REPORTED')
        assert (record['usage'] is None) == (probe_usage is None)
        assert 'raw_completion' not in record
    return {'mode': 'TEST_DOUBLE_ONLY', 'real_model_calls': 0, 'mock_requests': len(requests)}

with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    evidence = asyncio.run(exercise())
print(json.dumps(evidence))
"""
    )
    result = isolated_python(tmp_path, script, config_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "mode": "TEST_DOUBLE_ONLY",
        "real_model_calls": 0,
        "mock_requests": 6,
    }
    assert SECRET not in result.stdout + result.stderr
    assert SECRET[:12] not in result.stdout + result.stderr
    assert config_path.read_bytes() == before


def test_native_openai_mocktransport_does_not_retry_429_500_or_unknown_outcome(tmp_path):
    config_path = save_json(tmp_path, astrbot_data())
    before = config_path.read_bytes()
    script = (
        NATIVE_MOCK_SETUP
        + """
async def exercise():
    import httpx
    attempts = []
    for failure in (429, 500, 'unknown_outcome'):
        requests = 0

        async def transport(request):
            nonlocal requests
            requests += 1
            if failure == 'unknown_outcome':
                raise httpx.ReadTimeout('nq-synthetic-credential-never-log', request=request)
            return httpx.Response(failure, json={
                'error': {'message': 'nq-synthetic-credential-never-log',
                          'type': 'synthetic_failure', 'code': str(failure)},
            })

        backend = await bind_native(sys.argv[1], transport)
        try:
            try:
                await backend.complete(ARGUMENTS)
            except RuntimeError as error:
                assert str(error) == 'PROVIDER_REQUEST_OUTCOME_UNKNOWN'
            else:
                raise AssertionError('An uncertain native result was accepted')
            assert requests == 1 and len(backend.wire_requests) == 1
            assert backend.logical_calls == 1 and backend.responses == 0
            attempts.append(requests)
        finally:
            await backend.close()
    return {'mode': 'TEST_DOUBLE_ONLY', 'real_model_calls': 0, 'mock_attempts': attempts}

with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    evidence = asyncio.run(exercise())
print(json.dumps(evidence))
"""
    )
    result = isolated_python(tmp_path, script, config_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "mode": "TEST_DOUBLE_ONLY",
        "real_model_calls": 0,
        "mock_attempts": [1, 1, 1],
    }
    assert SECRET not in result.stdout + result.stderr
    assert SECRET[:12] not in result.stdout + result.stderr
    assert config_path.read_bytes() == before


CLI_NO_RUNTIME = """
import importlib.abc

class RejectAstrBot(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'astrbot' or fullname.startswith('astrbot.'):
            raise AssertionError('A non-executing command imported the AstrBot runtime')
        return None

sys.meta_path.insert(0, RejectAstrBot())
from experiments.daily_provider_eval.__main__ import main
raise SystemExit(main(sys.argv[1:]))
"""


@pytest.mark.parametrize(
    "mode", ["unconfigured", "check", "disabled_run", "bad_profile", "bad_argument"]
)
def test_cli_nonexecuting_commands_do_not_start_a_provider_or_echo_secrets(tmp_path, mode):
    config_path = save_json(tmp_path, astrbot_data())
    data = profile_data()
    if mode == "bad_profile":
        data["api_key"] = SECRET
    profile_path = save_json(tmp_path, data, "profile.json")
    output = tmp_path / "must-not-be-created"
    arguments = []
    if mode in {"check", "bad_profile"}:
        arguments = ["check", "--profile", profile_path, "--astrbot-config", config_path]
    elif mode == "disabled_run":
        arguments = [
            "run",
            "--profile",
            profile_path,
            "--astrbot-config",
            config_path,
            "--output",
            output,
            "--max-cases",
            "1",
        ]
    elif mode == "bad_argument":
        arguments = [SECRET]
    before = config_path.read_bytes()
    result = isolated_python(tmp_path, CLI_NO_RUNTIME, *arguments)
    assert result.returncode == (0 if mode in {"unconfigured", "check"} else 2)
    assert SECRET not in result.stdout + result.stderr
    assert SECRET[:12] not in result.stdout + result.stderr
    if mode != "bad_argument":
        report = json.loads(result.stdout)
        if mode == "unconfigured":
            assert report["status"] == "NOT_RUN_NO_PROVIDER_SELECTED"
            assert report["real_model_calls"] == 0 and report["cases"] == 12
        elif mode == "check":
            assert report["status"] == "CONFIGURATION_CHECKED_NOT_TESTED"
            assert report["real_model_calls"] == 0 and report["secret_values_exported"] is False
        else:
            assert report["status"] == "REFUSED"
    assert config_path.read_bytes() == before
    assert not output.exists() and not (tmp_path / "isolated-astrbot-root").exists()


def test_cli_prepare_uses_private_temporary_host_and_keeps_case_text_out_of_summary(tmp_path):
    output = tmp_path / "cli-prepared-output"
    script = """
from experiments.daily_provider_eval.__main__ import main
raise SystemExit(main(sys.argv[1:]))
"""
    result = isolated_python(tmp_path, script, "prepare", "--output", output, "--max-cases", "1")
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["status"] == "PREPARED_ONLY" and report["cases"] == 1
    assert report["real_model_status"] == "NOT_RUN" and report["real_model_calls"] == 0
    assert not (tmp_path / "isolated-astrbot-root").exists()
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert not {"records", "input", "raw_reply", "final_reply"} & summary.keys()
    assert summary["facts"] == summary["naturalness"] == "NOT_REVIEWED"
    record = json.loads(next(output.glob("case-*.json")).read_text(encoding="utf-8"))
    assert record["input"]["actual_llm_kwargs"] and record["input"]["read_receipt"]
    assert record["raw_reply"] is record["final_reply"] is None
    assert record["question"] not in result.stdout + (output / "summary.json").read_text(
        encoding="utf-8"
    )
    assert SECRET not in result.stdout + result.stderr
    assert output.stat().st_mode & 0o777 == 0o700
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in output.iterdir())


@pytest.mark.parametrize("destination", ["existing", "repository_symlink"])
def test_cli_output_refuses_previous_evidence_and_repository_symlink_destinations(
    tmp_path, destination
):
    existing = tmp_path / "previous-evidence"
    existing.mkdir()
    preserved = existing / "manifest.json"
    preserved.write_text("PREVIOUS-EVIDENCE-MUST-SURVIVE\n", encoding="utf-8")
    before = preserved.read_bytes()
    if destination == "existing":
        output = existing
    else:
        alias = tmp_path / "repository-alias"
        alias.symlink_to(ROOT, target_is_directory=True)
        output = alias / ("forbidden-provider-entry-output-" + tmp_path.name)
        assert not output.exists()
    result = isolated_python(
        tmp_path, CLI_NO_RUNTIME, "prepare", "--output", output, "--max-cases", "1"
    )
    assert result.returncode == 2
    report = json.loads(result.stdout)
    assert report["status"] == "REFUSED"
    assert report["reason"] == "FRESH_OUTPUT_OUTSIDE_REPOSITORY_REQUIRED"
    assert preserved.read_bytes() == before and list(existing.iterdir()) == [preserved]
    assert destination == "existing" or not output.exists()
    assert not (tmp_path / "isolated-astrbot-root").exists()


def test_connectivity_and_evaluation_authorizations_are_bound_to_distinct_purposes():
    assert Profile(**profile_data()).purpose == "evaluation"
    evaluation = authorized_profile()
    evaluation.require_authorized(CORPUS, purpose="evaluation")
    probe_corpus = "b" * 64
    connectivity = Profile(
        **profile_data(
            purpose="connectivity",
            allow_calls=True,
            approval_reference="synthetic-connectivity-approval",
            corpus_sha256=probe_corpus,
            max_calls=1,
            max_output_tokens=32,
        )
    )
    connectivity.require_authorized(probe_corpus, cases=1, purpose="connectivity")
    for profile, corpus, purpose in (
        (evaluation, CORPUS, "connectivity"),
        (connectivity, probe_corpus, "evaluation"),
    ):
        with pytest.raises(PermissionError) as error:
            profile.require_authorized(corpus, cases=1, purpose=purpose)
        assert str(error.value) == "MODEL_CALLS_NOT_AUTHORIZED"
    with pytest.raises(ValidationError):
        Profile(**profile_data(purpose="unqualified-purpose"))


def test_native_inspection_never_requests_or_grants_later_completion(tmp_path):
    config_path = save_json(tmp_path, astrbot_data())
    before = config_path.read_bytes()
    script = (
        NATIVE_MOCK_SETUP
        + """
async def exercise():
    import httpx
    from openai import AsyncOpenAI
    calls = 0
    profile = Profile(
        provider_id='selected-model', model='synthetic-model',
        api_base='http://127.0.0.1:1234/v1', deployment='local',
    )
    assert profile.allow_calls is False
    backend = NativeBackend(profile, resolve_config(sys.argv[1], profile))
    await backend.open(inspect_only=True)
    from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial
    assert type(backend.provider) is ProviderOpenAIOfficial
    assert backend.provider.get_model() == profile.model
    assert str(backend.provider.client.base_url).rstrip('/') == profile.api_base
    assert set(backend.manager.inst_map) == {'selected-model'}

    async def transport(request):
        nonlocal calls
        calls += 1
        raise AssertionError('Inspection reached an HTTP transport')

    await backend.provider.client.close()
    backend.provider.client = AsyncOpenAI(
        api_key='nq-synthetic-credential-never-log', base_url=profile.api_base,
        max_retries=0, http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(transport),
            event_hooks={'request': [backend.before_request]},
        ),
    )
    try:
        approved = Profile(**{
            **profile.model_dump(), 'allow_calls': True,
            'approval_reference': 'synthetic-evaluation-approval', 'corpus_sha256': corpus_sha256(),
        })
        for current_profile in (profile, approved):
            backend.profile = current_profile
            try:
                await backend.complete(ARGUMENTS)
            except PermissionError:
                pass
            else:
                raise AssertionError('Inspection mode allowed a later completion')
        assert calls == backend.logical_calls == backend.responses == 0
        assert backend.wire_requests == []
    finally:
        await backend.close()
    regular = await bind_native(sys.argv[1], transport)
    try:
        regular.profile = regular.profile.model_copy(update={'allow_calls': False})
        try:
            await regular.complete(ARGUMENTS)
        except PermissionError:
            pass
        else:
            raise AssertionError('A prior open bypassed the current authorization gate')
        assert calls == regular.logical_calls == regular.responses == 0
        assert regular.wire_requests == []
    finally:
        await regular.close()
    return {'mode': 'TEST_DOUBLE_ONLY', 'real_model_calls': 0, 'inspection_requests': calls}

with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    evidence = asyncio.run(exercise())
print(json.dumps(evidence))
"""
    )
    result = isolated_python(tmp_path, script, config_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "mode": "TEST_DOUBLE_ONLY",
        "real_model_calls": 0,
        "inspection_requests": 0,
    }
    assert config_path.read_bytes() == before
    assert SECRET not in result.stdout + result.stderr
    assert SECRET[:12] not in result.stdout + result.stderr
    profile_path = save_json(tmp_path, profile_data(), "startup-profile.json")
    startup_script = """
from experiments.daily_provider_eval.__main__ import main
raise SystemExit(main(sys.argv[1:]))
"""
    startup = isolated_python(
        tmp_path,
        startup_script,
        "startup-check",
        "--profile",
        profile_path,
        "--astrbot-config",
        config_path,
    )
    assert startup.returncode == 0, startup.stderr
    checked = json.loads(startup.stdout)
    assert checked["status"] == "NATIVE_BINDING_CHECKED_NO_REQUEST"
    assert checked["real_model_calls"] == 0 and checked["destination_matches"] is True
    assert checked["provider_id"] == "selected-model" and checked["model"] == "synthetic-model"
    assert checked["service_availability"] == "NOT_TESTED"
    assert json.loads(profile_path.read_text(encoding="utf-8")).get("allow_calls", False) is False
    assert config_path.read_bytes() == before
    assert SECRET not in startup.stdout + startup.stderr
    assert SECRET[:12] not in startup.stdout + startup.stderr


def test_deepseek_plan_is_sdk_free_and_separates_estimates_from_unmeasured_cost(tmp_path):
    from experiments.daily_provider_eval.cases import cases

    corpus = cases()
    assert len(corpus) == len({case.category for case in corpus}) == 12
    result = isolated_python(tmp_path, CLI_NO_RUNTIME, "plan")
    assert result.returncode == 0, result.stderr
    plan = json.loads(result.stdout)
    assert plan["status"] == "PLANNED_NOT_AUTHORIZED" and plan["real_model_calls"] == 0
    assert plan["preferred_model"] == "deepseek-flash"
    assert plan["comparison_model"] == "deepseek-v4-pro"
    assert plan["connectivity_calls"] == 1 and plan["evaluation_calls"] == 12
    assert plan["total_calls"] == 13
    assert plan["connectivity_output_tokens"] == 32
    assert plan["evaluation_output_tokens_per_call"] == 512
    assert plan["output_token_upper_bound"] == 6176
    assert plan["input_tokens"] is plan["actual_cost"] is None
    assert plan["usage_status"] == "NOT_MEASURED"
    assert plan["comparison_requires_separate_authorization"] is True
    assert plan["corpus_sha256"] != plan["connectivity_sha256"]
    assert not (tmp_path / "isolated-astrbot-root").exists()


def test_probe_and_run_refuse_unapproved_or_cross_purpose_grants_before_sdk_import(tmp_path):
    from experiments.daily_provider_eval.cases import connectivity_sha256, corpus_sha256

    config_path = save_json(tmp_path, astrbot_data())
    before = config_path.read_bytes()
    approved = {
        "allow_calls": True,
        "approval_reference": "synthetic-purpose-gate-only",
        "max_calls": 1,
        "max_output_tokens": 32,
    }
    specifications = (
        ("probe", {}),
        ("probe", {**approved, "purpose": "evaluation", "corpus_sha256": connectivity_sha256()}),
        ("run", {**approved, "purpose": "connectivity", "corpus_sha256": corpus_sha256()}),
        ("probe", {**approved, "purpose": "connectivity", "corpus_sha256": corpus_sha256()}),
        ("probe", {"purpose": "connectivity", "corpus_sha256": connectivity_sha256()}),
    )
    for index, (command, values) in enumerate(specifications):
        profile_path = save_json(tmp_path, profile_data(**values), f"purpose-{index}.json")
        output = tmp_path / f"unapproved-output-{index}"
        arguments = [
            command,
            "--profile",
            profile_path,
            "--astrbot-config",
            config_path,
            "--output",
            output,
        ]
        if command == "run":
            arguments.extend(("--max-cases", "1"))
        result = isolated_python(tmp_path, CLI_NO_RUNTIME, *arguments)
        assert result.returncode == 2
        assert json.loads(result.stdout) == {
            "status": "REFUSED",
            "reason": "MODEL_CALLS_NOT_AUTHORIZED",
        }
        assert not output.exists()
        assert SECRET not in result.stdout + result.stderr
    assert config_path.read_bytes() == before
    assert not (tmp_path / "isolated-astrbot-root").exists()

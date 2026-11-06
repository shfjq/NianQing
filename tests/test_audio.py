import asyncio
import base64
import io
import shutil
import wave
from types import SimpleNamespace

import pytest

from nianqing import audio
from nianqing.audio import AudioPolicy, AudioRejected, bounded_qq_audio_fetch, extract_audio


def wav_bytes(*, rate=16000, channels=1, width=2, seconds=0.1):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(width)
        writer.setframerate(rate)
        writer.writeframes(b"\x00" * int(rate * seconds) * channels * width)
    return stream.getvalue()


def record(content=None, **options):
    return SimpleNamespace(type="Record", file=content, **options)


def encoded(data):
    return "base64://" + base64.b64encode(data).decode()


@pytest.mark.parametrize("rate,channels,width", [(16000, 1, 2), (24000, 2, 2), (8000, 1, 1)])
async def test_real_wav_is_checked_and_normalized_without_source_leak(rate, channels, width):
    safe = await extract_audio(
        [record(encoded(wav_bytes(rate=rate, channels=channels, width=width)))],
        [],
        AudioPolicy(enabled=True),
    )
    with wave.open(io.BytesIO(safe.data), "rb") as reader:
        assert (reader.getframerate(), reader.getnchannels(), reader.getsampwidth()) == (
            16000,
            1,
            2,
        )
        assert reader.getnframes() / 16000 == safe.duration_seconds
    assert safe.input_format == safe.format == "wav"
    assert safe.source == "qq-audio:sha256:" + safe.sha256
    assert "RIFF" not in repr(safe) and "base64" not in repr(safe)


async def test_disabled_no_audio_and_record_count_are_bounded():
    part = record(encoded(wav_bytes()))
    assert await extract_audio([part], [], AudioPolicy()) is None
    assert await extract_audio([], [], AudioPolicy(enabled=True)) is None
    with pytest.raises(AudioRejected, match="audio_count_exceeded"):
        await extract_audio([part, part], [], AudioPolicy(enabled=True))
    with pytest.raises(AudioRejected, match="audio_source_missing"):
        await extract_audio([record()], [], AudioPolicy(enabled=True))


@pytest.mark.parametrize(
    "content,error",
    [
        ("base64://invalid!", "audio_encoding_denied"),
        ("data:audio/mpeg;base64,QUJD", "audio_encoding_denied"),
        (encoded(b"fake.wav ID3"), "audio_format_unsupported"),
        (encoded(b"RIFF\x00\x00\x00\x00WAVE"), "audio_invalid"),
        (encoded(wav_bytes()[:-1]), "audio_invalid"),
        (encoded(wav_bytes(rate=4000)), "audio_format_unsupported"),
        (encoded(wav_bytes(width=3)), "audio_format_unsupported"),
        (encoded(wav_bytes(seconds=0)), "audio_duration_exceeded"),
    ],
)
async def test_invalid_and_unsupported_audio_is_not_accepted_by_extension(content, error):
    with pytest.raises(AudioRejected, match=error) as caught:
        await extract_audio([record(content)], [], AudioPolicy(enabled=True))
    assert content not in str(caught.value)


async def test_duration_and_encoded_byte_limits():
    with pytest.raises(AudioRejected, match="audio_duration_exceeded"):
        await extract_audio(
            [record(encoded(wav_bytes(seconds=1.1)))],
            [],
            AudioPolicy(enabled=True, max_seconds=1),
        )
    with pytest.raises(AudioRejected, match="audio_too_large"):
        await extract_audio(
            [record(encoded(b"x" * 1025))], [], AudioPolicy(enabled=True, max_bytes=1024)
        )


async def test_local_access_uses_authorized_roots_and_rejects_symlink_traversal(tmp_path):
    approved = tmp_path / "approved"
    approved.mkdir()
    source = approved / "voice.data"
    source.write_bytes(wav_bytes())
    secret = tmp_path / "secret.wav"
    secret.write_bytes(wav_bytes())
    policy = AudioPolicy(enabled=True)
    safe = await extract_audio(
        [record(source.as_uri())], [tmp_path / "missing-default", approved], policy
    )
    assert safe.input_format == "wav" and str(source) not in repr(safe)
    alias = approved / "alias.wav"
    alias.symlink_to(secret)
    for path in (secret, alias, approved / ".." / "secret.wav"):
        with pytest.raises(AudioRejected, match="audio_path_denied") as caught:
            await extract_audio([record(str(path))], [approved], policy)
        assert str(path) not in str(caught.value)


@pytest.mark.parametrize(
    "url",
    [
        "http://multimedia.nt.qq.com.cn/a",
        "https://127.0.0.1/a",
        "https://grouptalk.c2c.qq.com.evil.test/a",
        "https://user:secret@grouptalk.c2c.qq.com/a",
        "https://grouptalk.c2c.qq.com:444/a",
        "https://grouptalk.c2c.qq.com/a#fragment",
    ],
)
async def test_remote_exact_hosts_https_credentials_and_ports_are_checked(url):
    with pytest.raises(AudioRejected, match="audio_url_denied"):
        await extract_audio([record(url)], [], AudioPolicy(enabled=True))


async def test_remote_fetch_is_explicit_bounded_and_failures_hide_private_url():
    url = "https://grouptalk.c2c.qq.com/audio?secret=token"
    policy = AudioPolicy(enabled=True)
    with pytest.raises(AudioRejected, match="audio_fetch_unavailable"):
        await extract_audio([record(url)], [], policy)
    calls = []

    async def fetch(reference, limit):
        calls.append((reference, limit))
        return wav_bytes()

    safe = await extract_audio([record(url)], [], policy, fetcher=fetch)
    assert calls == [(url, policy.max_bytes)] and "secret" not in repr(safe)

    async def failed(*args):
        raise RuntimeError(url)

    with pytest.raises(AudioRejected, match="audio_fetch_failed") as caught:
        await extract_audio([record(url)], [], policy, fetcher=failed)
    assert url not in str(caught.value)


@pytest.mark.parametrize(
    "status,length,body,error",
    [
        (200, None, b"valid", None),
        (302, None, b"", "audio_fetch_rejected"),
        (200, 50, b"", "audio_too_large"),
        (200, None, b"x" * 11, "audio_too_large"),
    ],
)
async def test_downloader_never_redirects_and_limits_stream(
    monkeypatch, status, length, body, error
):
    import aiohttp

    captured = {}

    class Content:
        async def iter_chunked(self, size):
            captured["chunk_size"] = size
            yield body

    class Response:
        content_length = length
        content = Content()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    response = Response()
    response.status = status

    class Session:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def get(self, url, **kwargs):
            captured.update(kwargs)
            return response

    monkeypatch.setattr(aiohttp, "ClientSession", Session)
    if error:
        with pytest.raises(AudioRejected, match=error):
            await bounded_qq_audio_fetch("https://multimedia.nt.qq.com.cn/a", 10)
    else:
        assert await bounded_qq_audio_fetch("https://multimedia.nt.qq.com.cn/a", 10) == body
    assert captured["allow_redirects"] is False and captured["ssl"] is True
    assert captured["trust_env"] is True and captured["timeout"].total == 10


async def test_optional_host_silk_codec_roundtrip_is_real_codec_not_stt():
    pysilk = pytest.importorskip("pysilk")
    output = io.BytesIO()
    pysilk.encode(io.BytesIO(b"\x00" * 3200), output, 16000, 16000, tencent=True)
    safe = await extract_audio([record(encoded(output.getvalue()))], [], AudioPolicy(enabled=True))
    assert safe.input_format == "silk" and 0 < safe.duration_seconds < 1


async def test_real_silk_decoder_output_bound():
    pysilk = pytest.importorskip("pysilk")
    output = io.BytesIO()
    pysilk.encode(io.BytesIO(b"\x00" * 64000), output, 16000, 16000, tencent=True)
    with pytest.raises(AudioRejected, match="audio_duration_exceeded"):
        await extract_audio(
            [record(encoded(output.getvalue()))], [], AudioPolicy(enabled=True, max_seconds=1)
        )


@pytest.mark.parametrize(
    "returncode,error", [(2, "audio_codec_unavailable"), (4, "audio_decode_failed")]
)
async def test_silk_worker_errors_are_fixed_categories(monkeypatch, returncode, error):
    class Process:
        async def wait(self):
            return returncode

    process = Process()
    process.returncode = returncode

    async def spawn(*args, **options):
        assert args[:3] == (audio.sys.executable, "-I", "-c")
        assert options["stdin"] == options["stderr"] == asyncio.subprocess.DEVNULL
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    with pytest.raises(AudioRejected, match=error):
        await extract_audio([record(encoded(b"#!SILK_V3fake"))], [], AudioPolicy(enabled=True))


async def test_silk_timeout_kills_and_reaps_worker(monkeypatch):
    class Process:
        returncode = None
        killed = False
        waits = 0

        async def wait(self):
            self.waits += 1
            if self.returncode is None:
                await asyncio.Event().wait()
            return self.returncode

        def kill(self):
            self.killed = True
            self.returncode = -9

    process = Process()

    async def spawn(*args, **options):
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(audio, "_CODEC_TIMEOUT", 0.01)
    with pytest.raises(AudioRejected, match="audio_decode_timeout"):
        await extract_audio([record(encoded(b"#!SILK_V3fake"))], [], AudioPolicy(enabled=True))
    assert process.killed and process.waits == 2


async def test_amr_missing_codec_does_not_mislabel_compressed_audio(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(AudioRejected, match="audio_codec_unavailable"):
        await extract_audio([record(encoded(b"#!AMR\nfake"))], [], AudioPolicy(enabled=True))


async def test_optional_host_ffmpeg_decodes_amr_without_network_or_models():
    if shutil.which("ffmpeg") is None:
        pytest.skip("Optional host ffmpeg unavailable")
    # AMR narrow-band 12.2kbps zero-valued frames: codec fixture, not synthesized speech.
    data = b"#!AMR\n" + (b"\x3c" + b"\x00" * 31) * 10
    safe = await extract_audio([record(encoded(data))], [], AudioPolicy(enabled=True))
    assert safe.input_format == "amr" and 0 < safe.duration_seconds <= 0.21


async def test_resampling_output_cannot_exceed_configured_byte_limit():
    # The compressed/low-rate input fits, but mono 16k PCM output does not.
    data = wav_bytes(rate=8000, width=1, seconds=0.1)
    assert len(data) <= 1024
    with pytest.raises(AudioRejected, match="audio_too_large"):
        await extract_audio([record(encoded(data))], [], AudioPolicy(enabled=True, max_bytes=1024))

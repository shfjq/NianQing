"""Bounded QQ voice intake using standard WAV and the host's existing codecs.

No provider receives a remote URL or original file path. Optional codec failures
remain unsupported/failed rather than silently relabeling compressed bytes WAV.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import io
import shutil
import sys
import tempfile
import wave
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from .images import ImageRejected, _local_bytes

QQ_AUDIO_HOSTS = frozenset({"multimedia.nt.qq.com.cn", "grouptalk.c2c.qq.com"})
_CODEC_TIMEOUT = 5

# Fixed worker code, never assembled from input. AstrBot's mature pysilk decoder
# runs outside the event loop/process, so timeout and cancellation can kill it.
_SILK_WORKER = """
import io
import sys
try:
    import pysilk
except ImportError:
    sys.exit(2)

class OutputLimit(Exception):
    pass

class BoundedPCM(io.BytesIO):
    def write(self, data):
        if self.tell() + len(data) > int(sys.argv[3]):
            raise OutputLimit()
        return super().write(data)

try:
    with open(sys.argv[1], 'rb') as source:
        data = source.read()
    output = BoundedPCM()
    pysilk.decode(io.BytesIO(data), output, 24000)
    with open(sys.argv[2], 'wb') as target:
        target.write(output.getvalue())
except OutputLimit:
    sys.exit(3)
except Exception:
    sys.exit(4)
"""


class AudioRejected(ValueError):
    """Fixed public failure category; no source URL, bytes or paths."""


class AudioPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    enabled: bool = False
    max_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=10 * 1024 * 1024)
    max_seconds: int = Field(default=60, ge=1, le=180)


class SafeAudio(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    sha256: str
    format: str = "wav"
    input_format: str
    data: bytes = Field(repr=False)
    source: str
    duration_seconds: float


def _qq_url(url):
    try:
        parsed = urlsplit(url)
        valid = (
            parsed.scheme == "https"
            and parsed.hostname in QQ_AUDIO_HOSTS
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
            and not parsed.fragment
        )
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise AudioRejected("audio_url_denied")
    return url


async def bounded_qq_audio_fetch(url, max_bytes):
    import aiohttp

    _qq_url(url)
    if type(max_bytes) is not int or not 0 < max_bytes <= 10 * 1024 * 1024:
        raise AudioRejected("audio_limit_invalid")
    try:
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=10), trust_env=True
        ) as session:
            async with session.get(url, allow_redirects=False, ssl=True) as response:
                if response.status != 200:
                    raise AudioRejected("audio_fetch_rejected")
                if response.content_length is not None and response.content_length > max_bytes:
                    raise AudioRejected("audio_too_large")
                data = bytearray()
                async for chunk in response.content.iter_chunked(min(65536, max_bytes + 1)):
                    if len(data) + len(chunk) > max_bytes:
                        raise AudioRejected("audio_too_large")
                    data.extend(chunk)
                return bytes(data)
    except AudioRejected:
        raise
    except asyncio.CancelledError:
        raise
    except Exception:
        raise AudioRejected("audio_fetch_failed") from None


def _decode(reference, limit):
    if reference.startswith("base64://"):
        payload = reference[9:]
    else:
        prefix, separator, payload = reference.partition(",")
        if not separator or prefix.casefold() not in {
            "data:audio/wav;base64",
            "data:audio/x-wav;base64",
            "data:audio/amr;base64",
            "data:audio/silk;base64",
            "data:application/octet-stream;base64",
        }:
            raise AudioRejected("audio_encoding_denied")
    if len(payload) > ((limit + 2) // 3) * 4:
        raise AudioRejected("audio_too_large")
    try:
        data = base64.b64decode(payload, validate=True)
    except (ValueError, binascii.Error):
        raise AudioRejected("audio_encoding_denied") from None
    if len(data) > limit:
        raise AudioRejected("audio_too_large")
    return data


def _wav_bytes(pcm, rate, channels=1, width=2):
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(width)
        writer.setframerate(rate)
        writer.writeframes(pcm)
    return output.getvalue()


def _normalize_wav(data, policy, input_format):
    import audioop

    try:
        if (
            len(data) < 44
            or data[:4] != b"RIFF"
            or data[8:12] != b"WAVE"
            or int.from_bytes(data[4:8], "little") + 8 != len(data)
        ):
            raise AudioRejected("audio_invalid")
        with wave.open(io.BytesIO(data), "rb") as reader:
            channels, width, rate, frames = (
                reader.getnchannels(),
                reader.getsampwidth(),
                reader.getframerate(),
                reader.getnframes(),
            )
            if (
                reader.getcomptype() != "NONE"
                or channels not in (1, 2)
                or width not in (1, 2)
                or not 8000 <= rate <= 48000
            ):
                raise AudioRejected("audio_format_unsupported")
            if not frames or frames / rate > policy.max_seconds:
                raise AudioRejected("audio_duration_exceeded")
            pcm = reader.readframes(frames + 1)
            if len(pcm) != frames * channels * width:
                raise AudioRejected("audio_invalid")
        if width == 1:
            pcm = audioop.bias(pcm, 1, -128)
            pcm = audioop.lin2lin(pcm, 1, 2)
        if channels == 2:
            pcm = audioop.tomono(pcm, 2, 0.5, 0.5)
        if rate != 16000:
            pcm, _ = audioop.ratecv(pcm, 2, 1, rate, 16000, None)
        result = _wav_bytes(pcm, 16000)
        if len(result) > policy.max_bytes:
            raise AudioRejected("audio_too_large")
        digest = hashlib.sha256(result).hexdigest()
        return SafeAudio(
            sha256=digest,
            input_format=input_format,
            data=result,
            source="qq-audio:sha256:" + digest,
            duration_seconds=len(pcm) / 32000.0,
        )
    except AudioRejected:
        raise
    except Exception:
        raise AudioRejected("audio_invalid") from None


async def validate_wav(data: bytes, policy: AudioPolicy) -> SafeAudio:
    """Reuse bounded WAV validation without a platform message or codec selection."""
    if not policy.enabled or not isinstance(data, bytes) or len(data) > policy.max_bytes:
        raise AudioRejected("audio_too_large_or_disabled")
    return await asyncio.to_thread(_normalize_wav, data, policy, "wav")


async def _silk_wav(data, policy):
    if data.startswith((b"\x02#!SILK_V3", b"\x03#!SILK_V3")):
        data = data[1:]
    limit = policy.max_seconds * 24000 * 2
    with tempfile.TemporaryDirectory(prefix="nianqing-audio-") as directory:
        source, output = Path(directory) / "source.silk", Path(directory) / "audio.pcm"
        source.touch(mode=0o600)
        source.write_bytes(data)
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-c",
                _SILK_WORKER,
                str(source),
                str(output),
                str(limit),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await _wait_codec(process)
            if process.returncode == 2:
                raise AudioRejected("audio_codec_unavailable")
            if process.returncode == 3:
                raise AudioRejected("audio_duration_exceeded")
            if process.returncode != 0 or not output.exists() or output.stat().st_size > limit:
                raise AudioRejected("audio_decode_failed")
            return _wav_bytes(output.read_bytes(), 24000)
        except (AudioRejected, asyncio.CancelledError):
            raise
        except TimeoutError:
            raise AudioRejected("audio_decode_timeout") from None
        except Exception:
            raise AudioRejected("audio_decode_failed") from None


async def _wait_codec(process):
    try:
        async with asyncio.timeout(_CODEC_TIMEOUT):
            await process.wait()
    except BaseException:
        if process.returncode is None:
            process.kill()
            await process.wait()
        raise


async def _amr_wav(data, policy):
    executable = shutil.which("ffmpeg")
    if executable is None:
        raise AudioRejected("audio_codec_unavailable")
    # No URL/playlist input or arbitrary ffmpeg args. Temp directory is private.
    with tempfile.TemporaryDirectory(prefix="nianqing-audio-") as directory:
        source, output = Path(directory) / "source.amr", Path(directory) / "audio.wav"
        source.touch(mode=0o600)
        source.write_bytes(data)
        try:
            process = await asyncio.create_subprocess_exec(
                executable,
                "-nostdin",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-f",
                "amr",
                "-i",
                str(source),
                "-t",
                str(policy.max_seconds + 0.1),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                "-fs",
                str((policy.max_seconds + 1) * 32000 + 4096),
                "-y",
                str(output),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await _wait_codec(process)
            if (
                process.returncode != 0
                or not output.exists()
                or output.stat().st_size > (policy.max_seconds + 1) * 32000 + 4096
            ):
                raise AudioRejected("audio_decode_failed")
            return output.read_bytes()
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            raise AudioRejected("audio_decode_timeout") from None
        except AudioRejected:
            raise
        except Exception:
            raise AudioRejected("audio_decode_failed") from None


def _read_local(reference, roots, limit):
    return _local_bytes(reference, [root for root in roots if Path(root).is_dir()], limit)


async def extract_audio(components, allowed_roots, policy: AudioPolicy, *, fetcher=None):
    if not policy.enabled:
        return None
    records = [
        part
        for part in components
        if getattr(getattr(part, "type", None), "value", getattr(part, "type", None)) == "Record"
    ]
    if not records:
        return None
    if len(records) != 1:
        raise AudioRejected("audio_count_exceeded")
    part = records[0]
    reference = (
        getattr(part, "path", None) or getattr(part, "url", None) or getattr(part, "file", None)
    )
    if not isinstance(reference, str) or not reference:
        raise AudioRejected("audio_source_missing")
    if reference.startswith(("base64://", "data:")):
        data = _decode(reference, policy.max_bytes)
    elif reference.startswith(("http://", "https://")):
        _qq_url(reference)
        if fetcher is None:
            raise AudioRejected("audio_fetch_unavailable")
        try:
            data = await fetcher(reference, policy.max_bytes)
        except (AudioRejected, asyncio.CancelledError):
            raise
        except Exception:
            raise AudioRejected("audio_fetch_failed") from None
        if not isinstance(data, bytes) or len(data) > policy.max_bytes:
            raise AudioRejected("audio_too_large")
    else:
        try:
            data = await asyncio.to_thread(
                _read_local,
                reference,
                allowed_roots,
                policy.max_bytes,
            )
        except ImageRejected as exc:
            raise AudioRejected(str(exc).replace("image", "audio")) from None
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        kind, wav = "wav", data
    elif data.startswith((b"#!SILK_V3", b"\x02#!SILK_V3", b"\x03#!SILK_V3")):
        kind, wav = "silk", await _silk_wav(data, policy)
    elif data.startswith((b"#!AMR\n", b"#!AMR-WB\n")):
        kind, wav = "amr", await _amr_wav(data, policy)
    else:
        raise AudioRejected("audio_format_unsupported")
    return await asyncio.to_thread(_normalize_wav, wav, policy, kind)

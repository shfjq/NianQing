"""The pinned AstrBot/OneBot Record conversion boundary, not an audio codec.

Only a bounded, local WAV handoff is accepted. The host still owns encoding and
protocol conversion; no URLs, uploads, clients or retry mechanisms are created.
"""

import asyncio
import hashlib
import re
from pathlib import Path

from .audio import AudioPolicy, AudioRejected, _decode, validate_wav
from .images import _local_bytes

MAX_RECORD_BYTES = 10 * 1024 * 1024


async def record_to_segment(path: str, *, expected_sha256: str = "") -> dict:
    if (
        not isinstance(path, str)
        or not Path(path).is_absolute()
        or Path(path).suffix.lower() != ".wav"
    ):
        raise AudioRejected("record_path_denied")
    source = Path(path)
    raw = await asyncio.to_thread(_local_bytes, path, [source.parent], MAX_RECORD_BYTES)
    if expected_sha256 and (
        re.fullmatch(r"[a-f0-9]{64}", expected_sha256) is None
        or hashlib.sha256(raw).hexdigest() != expected_sha256
    ):
        raise AudioRejected("record_digest_mismatch")
    await validate_wav(raw, AudioPolicy(enabled=True, max_bytes=MAX_RECORD_BYTES, max_seconds=180))

    # These SDK types never enter the business service or neutral audio contract.
    from astrbot.api.message_components import Record
    from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
        AiocqhttpMessageEvent,
    )

    segment = await AiocqhttpMessageEvent._from_segment_to_dict(Record.fromFileSystem(path))
    if (
        not isinstance(segment, dict)
        or set(segment) != {"type", "data"}
        or segment["type"] != "record"
        or not isinstance(segment["data"], dict)
        or set(segment["data"]) != {"file"}
        or not isinstance(segment["data"]["file"], str)
        or not segment["data"]["file"].startswith("base64://")
        or _decode(segment["data"]["file"], MAX_RECORD_BYTES) != raw
    ):
        raise AudioRejected("record_conversion_unverified")
    # Detect replacement during the asynchronous SDK read. TTS provenance and
    # the original expected digest are separately rechecked by the final guard.
    current = await asyncio.to_thread(_local_bytes, path, [source.parent], MAX_RECORD_BYTES)
    if current != raw:
        raise AudioRejected("record_file_changed")
    return {"type": "record", "data": {"file": segment["data"]["file"]}}

"""Bounded QQ image intake; providers receive verified bytes, never remote URLs."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import io
import os
import stat
import warnings
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ConfigDict, Field

QQ_IMAGE_HOSTS = frozenset({"gchat.qpic.cn", "c2cpicdw.qpic.cn", "multimedia.nt.qq.com.cn"})
FORMATS = {"PNG", "JPEG", "GIF", "WEBP"}


class ImageRejected(ValueError):
    """A fixed category only; never embed a private URL or file path."""


class ImagePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    enabled: bool = False
    max_images: int = Field(default=2, ge=1, le=4)
    max_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=10 * 1024 * 1024)
    max_pixels: int = Field(default=16_000_000, ge=1, le=32_000_000)


class SafeImage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    media_type: str
    sha256: str
    data_url: str = Field(repr=False)
    source: str


def _qq_url(url):
    try:
        parsed = urlsplit(url)
        valid = (
            parsed.scheme == "https"
            and parsed.hostname in QQ_IMAGE_HOSTS
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
            and not parsed.fragment
        )
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise ImageRejected("image_url_denied")
    return url


async def bounded_qq_fetch(url: str, max_bytes: int) -> bytes:
    """Use the host's aiohttp with no redirect, TLS downgrade or unbounded read."""
    import aiohttp

    _qq_url(url)
    if type(max_bytes) is not int or not 0 < max_bytes <= 10 * 1024 * 1024:
        raise ImageRejected("image_limit_invalid")
    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout, trust_env=True) as session:
            async with session.get(url, allow_redirects=False, ssl=True) as response:
                if response.status != 200:
                    raise ImageRejected("image_fetch_rejected")
                length = response.content_length
                if length is not None and length > max_bytes:
                    raise ImageRejected("image_too_large")
                data = bytearray()
                async for chunk in response.content.iter_chunked(min(65536, max_bytes + 1)):
                    if len(data) + len(chunk) > max_bytes:
                        raise ImageRejected("image_too_large")
                    data.extend(chunk)
                return bytes(data)
    except ImageRejected:
        raise
    except asyncio.CancelledError:
        raise
    except Exception:
        raise ImageRejected("image_fetch_failed") from None


def _local_bytes(reference, roots, max_bytes):
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        raise ImageRejected("local_image_platform_unsupported")
    parsed = urlsplit(reference)
    if parsed.scheme:
        if parsed.scheme != "file" or parsed.netloc or parsed.query or parsed.fragment:
            raise ImageRejected("image_path_denied")
        path = Path(unquote(parsed.path))
    else:
        path = Path(reference)
    if not path.is_absolute() or ".." in path.parts:
        raise ImageRejected("image_path_denied")
    try:
        # Reject every symlink, even when its current destination is inside a root.
        if any(part.is_symlink() for part in [path, *path.parents]):
            raise ImageRejected("image_path_denied")
        resolved = path.resolve(strict=True)
        allowed = [Path(root).resolve(strict=True) for root in roots]
        if (
            not any(root.is_dir() and resolved.is_relative_to(root) for root in allowed)
            or not resolved.is_file()
        ):
            raise ImageRejected("image_path_denied")
        root = next(root for root in allowed if root.is_dir() and resolved.is_relative_to(root))
        # Resolve each descendant through a no-follow directory descriptor so a
        # replacement symlink cannot race validation into reading another file.
        descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            parts = resolved.relative_to(root).parts
            for index, name in enumerate(parts):
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                if index < len(parts) - 1:
                    flags |= os.O_DIRECTORY
                child = os.open(name, flags, dir_fd=descriptor)
                os.close(descriptor)
                descriptor = child
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise ImageRejected("image_path_denied")
            with os.fdopen(descriptor, "rb", closefd=False) as stream:
                content = stream.read(max_bytes + 1)
        finally:
            os.close(descriptor)
    except ImageRejected:
        raise
    except (OSError, ValueError, TypeError):
        raise ImageRejected("image_path_denied") from None
    if len(content) > max_bytes:
        raise ImageRejected("image_too_large")
    return content


def _decode(reference, max_bytes):
    if reference.startswith("base64://"):
        payload = reference[len("base64://") :]
    else:
        prefix, separator, payload = reference.partition(",")
        if not separator or prefix.lower() not in {
            "data:image/png;base64",
            "data:image/jpeg;base64",
            "data:image/gif;base64",
            "data:image/webp;base64",
        }:
            raise ImageRejected("image_encoding_denied")
    if len(payload) > ((max_bytes + 2) // 3) * 4:
        raise ImageRejected("image_too_large")
    try:
        content = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        raise ImageRejected("image_encoding_denied") from None
    if len(content) > max_bytes:
        raise ImageRejected("image_too_large")
    return content


def _verify(content, policy):
    from PIL import Image

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content)) as image:
                if image.format not in FORMATS:
                    raise ImageRejected("image_format_denied")
                if image.width * image.height > policy.max_pixels:
                    raise ImageRejected("image_pixels_exceeded")
                image.verify()
            with Image.open(io.BytesIO(content)) as image:
                image.seek(0)
                # Copy only the first decoded frame; drop EXIF, comments and animation.
                first = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                first.info.clear()
                output = io.BytesIO()
                first.save(output, format="PNG")
                normalized = output.getvalue()
                if len(normalized) > policy.max_bytes:
                    raise ImageRejected("image_too_large")
    except ImageRejected:
        raise
    except Exception:
        raise ImageRejected("image_invalid") from None
    digest = hashlib.sha256(normalized).hexdigest()
    return SafeImage(
        media_type="image/png",
        sha256=digest,
        data_url="data:image/png;base64," + base64.b64encode(normalized).decode("ascii"),
        source="qq-image:sha256:" + digest,
    )


async def extract_images(components, allowed_roots, policy: ImagePolicy, *, fetcher=None):
    if not policy.enabled:
        return []
    candidates = [
        part
        for part in components
        if getattr(getattr(part, "type", None), "value", getattr(part, "type", None)) == "Image"
    ]
    if len(candidates) > policy.max_images:
        raise ImageRejected("image_count_exceeded")
    images = []
    for part in candidates:
        reference = (
            getattr(part, "path", None) or getattr(part, "url", None) or getattr(part, "file", None)
        )
        if not isinstance(reference, str) or not reference:
            raise ImageRejected("image_source_missing")
        if reference.startswith(("base64://", "data:")):
            content = _decode(reference, policy.max_bytes)
        elif reference.startswith(("http://", "https://")):
            _qq_url(reference)
            if fetcher is None:
                raise ImageRejected("remote_fetch_unavailable")
            content = await fetcher(reference, policy.max_bytes)
            if not isinstance(content, bytes) or len(content) > policy.max_bytes:
                raise ImageRejected("image_too_large")
        else:
            content = await asyncio.to_thread(
                _local_bytes, reference, allowed_roots, policy.max_bytes
            )
        safe = await asyncio.to_thread(_verify, content, policy)
        if safe.sha256 not in {image.sha256 for image in images}:
            images.append(safe)
    return images

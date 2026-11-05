import base64
import io
from types import SimpleNamespace

import pytest
from PIL import Image, PngImagePlugin

from nianqing.images import ImagePolicy, ImageRejected, bounded_qq_fetch, extract_images


def picture(format="PNG", size=(2, 2), **options):
    stream = io.BytesIO()
    Image.new("RGB", size, "red").save(stream, format=format, **options)
    return stream.getvalue()


def component(file=None, **values):
    return SimpleNamespace(type="Image", file=file, **values)


def encoded(content):
    return "base64://" + base64.b64encode(content).decode()


@pytest.mark.parametrize("format", ["PNG", "JPEG", "GIF", "WEBP"])
async def test_accepts_real_supported_bytes_and_normalizes_first_frame(format):
    safe = (
        await extract_images([component(encoded(picture(format)))], [], ImagePolicy(enabled=True))
    )[0]
    assert safe.media_type == "image/png" and safe.source == "qq-image:sha256:" + safe.sha256
    decoded = base64.b64decode(safe.data_url.partition(",")[2])
    with Image.open(io.BytesIO(decoded)) as result:
        assert result.format == "PNG" and result.size == (2, 2)
    assert "data:image" not in repr(safe)


async def test_default_disabled_and_repeated_images_are_bounded_and_deduplicated():
    image = component(encoded(picture()))
    assert await extract_images([image], [], ImagePolicy()) == []
    assert len(await extract_images([image, image], [], ImagePolicy(enabled=True))) == 1
    with pytest.raises(ImageRejected, match="image_count_exceeded"):
        await extract_images([image] * 3, [], ImagePolicy(enabled=True))


@pytest.mark.parametrize(
    "file",
    [
        "data:image/svg+xml;base64,PHN2Zz4=",
        "base64://invalid!",
        encoded(b"<svg></svg>"),
        "https://127.0.0.1/private",
        "http://gchat.qpic.cn/a",
        "https://gchat.qpic.cn.evil.test/a",
        "https://user:secret@gchat.qpic.cn/a",
        "https://gchat.qpic.cn:444/a",
    ],
)
async def test_rejects_unsafe_formats_and_remote_sources_without_leaking_reference(file):
    with pytest.raises(ImageRejected) as error:
        await extract_images([component(file)], [], ImagePolicy(enabled=True))
    assert file not in str(error.value)


async def test_local_image_requires_an_authorized_root_and_rejects_symlink_escape(tmp_path):
    approved = tmp_path / "approved"
    approved.mkdir()
    private = tmp_path / "secret.png"
    private.write_bytes(picture())
    local = approved / "allowed.png"
    local.write_bytes(picture())
    policy = ImagePolicy(enabled=True)
    assert len(await extract_images([component(local.as_uri())], [approved], policy)) == 1
    with pytest.raises(ImageRejected, match="image_path_denied"):
        await extract_images([component(str(private))], [approved], policy)
    (approved / "alias.png").symlink_to(private)
    with pytest.raises(ImageRejected, match="image_path_denied"):
        await extract_images([component(str(approved / "alias.png"))], [approved], policy)
    with pytest.raises(ImageRejected, match="image_path_denied"):
        await extract_images([component(str(approved / ".." / "secret.png"))], [approved], policy)


async def test_remote_fetcher_is_required_and_raw_url_is_never_returned():
    url = "https://multimedia.nt.qq.com.cn/download?token=private"
    with pytest.raises(ImageRejected, match="remote_fetch_unavailable"):
        await extract_images([component(url)], [], ImagePolicy(enabled=True))
    calls = []

    async def fetch(url, limit):
        calls.append((url, limit))
        return picture()

    safe = (await extract_images([component(url)], [], ImagePolicy(enabled=True), fetcher=fetch))[0]
    assert (
        calls and "private" not in safe.model_dump_json() and "qq.com" not in safe.model_dump_json()
    )


async def test_pixels_bytes_metadata_and_incomplete_images_are_checked():
    with pytest.raises(ImageRejected, match="image_pixels_exceeded"):
        await extract_images(
            [component(encoded(picture(size=(10, 10))))],
            [],
            ImagePolicy(enabled=True, max_pixels=10),
        )
    with pytest.raises(ImageRejected, match="image_too_large"):
        await extract_images(
            [component(encoded(b"x" * 1025))], [], ImagePolicy(enabled=True, max_bytes=1024)
        )
    with pytest.raises(ImageRejected, match="image_invalid"):
        await extract_images([component(encoded(picture()[:20]))], [], ImagePolicy(enabled=True))
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("private", "secret source")
    safe = (
        await extract_images(
            [component(encoded(picture(pnginfo=metadata)))], [], ImagePolicy(enabled=True)
        )
    )[0]
    assert b"secret source" not in base64.b64decode(safe.data_url.partition(",")[2])


@pytest.mark.parametrize(
    "status,length,body,error",
    [
        (200, None, b"valid", None),
        (302, None, b"", "image_fetch_rejected"),
        (200, 50, b"", "image_too_large"),
        (200, None, b"x" * 11, "image_too_large"),
    ],
)
async def test_bounded_fetch_uses_no_redirect_tls_proxy_timeout_and_stream_limit(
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
        with pytest.raises(ImageRejected, match=error):
            await bounded_qq_fetch("https://gchat.qpic.cn/a", 10)
    else:
        assert await bounded_qq_fetch("https://gchat.qpic.cn/a", 10) == body
    assert captured["allow_redirects"] is False and captured["ssl"] is True
    assert captured["trust_env"] is True and captured["timeout"].total == 10

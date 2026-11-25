"""Checks the actual Android delivery against the frozen public trial."""

import base64
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import pytest

from experiments.memory_m4b4.android_reviewer import compose
from experiments.memory_m4b4.android_reviewer.verify_result import verify

HERE = compose.HERE
APK = HERE / "release" / "NianQing-Memory-Reviewer-1.0.0-test2.apk"


def data(page):
    return json.loads(
        page.split('<script id="review-data" type="application/json">')[1].split("</script>")[0]
    )


def test_download_is_signed_package_with_frozen_content_and_no_test_payloads():
    checks = (HERE / "release/SHA256SUMS").read_text().splitlines()
    assert len(checks) == 2
    for version in ["test1", "test2"]:
        name = f"NianQing-Memory-Reviewer-1.0.0-{version}.apk"
        digest = hashlib.sha256((APK.parent / name).read_bytes()).hexdigest()
        assert f"{digest}  {name}" in checks
    assert b"APK Sig Block 42" in APK.read_bytes()
    with ZipFile(APK) as z:
        assert z.testzip() is None
        assert {n for n in z.namelist() if n.startswith("assets/")} == {"assets/review.html"}
        assert z.read("classes.dex").startswith(b"dex\n")
        page = z.read("assets/review.html").decode()
    assert page == compose.document()
    original = compose.V2.read_text()
    assert data(original) == data(page)
    files = data(page)["files"]
    assert {name: len(value.splitlines()) for name, value in files.items()} == {
        "cases.jsonl": 12,
        "evidence.jsonl": 34,
        "candidates.jsonl": 24,
    }


def test_scoring_and_raw_csv_encoder_are_exactly_preserved():
    page, original = compose.document(), compose.V2.read_text()
    for start, end in [
        ("function readSource(", "function download("),
        ("function envelope()", "function save()"),
        ("function checkDraft(", "function start()"),
    ]:
        section = original[original.index(start) : original.index(end)]
        assert section in page
    assert "localStorage." not in page
    assert "test_only" not in page.lower()
    assert "cases.every(isComplete)" in page


def test_document_allows_only_the_packaged_script():
    page = compose.document()
    script = page.rsplit("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in page
    for directive in (
        "connect-src 'none'",
        "frame-src 'none'",
        "base-uri 'none'",
        "form-action 'none'",
    ):
        assert directive in page
    assert not re.search(r"<(?:script|iframe)[^>]+src=", page, re.I)


def test_independent_manifest_has_no_permissions_and_only_scoped_result_provider():
    manifest = ET.parse(HERE / "AndroidManifest.xml")
    android = "{http://schemas.android.com/apk/res/android}"
    assert manifest.getroot().get("package") == "org.nianqing.reviewer"
    assert all("uses-permission" not in node.tag for node in manifest.iter())
    app = manifest.find("application")
    assert app.get(android + "allowBackup") == "false" and app.get(android + "debuggable") is None
    provider = app.find("provider")
    assert (
        provider.get(android + "exported") == "false"
        and provider.get(android + "grantUriPermissions") == "true"
    )


def test_invalid_result_bundle_rejected(tmp_path):
    archive = tmp_path / "result.zip"
    with ZipFile(archive, "w") as z:
        z.writestr("progress_backup.json", "{}")
    with pytest.raises(ValueError, match="inconsistent"):
        verify(archive)


def test_startup_routes_only_through_the_bundled_virtual_origin():
    java = HERE / "src/org/nianqing/reviewer"
    activity = (java / "ReviewActivity.java").read_text()
    assert "web.loadUrl(ReviewAssetClient.PAGE)" in activity
    assert "new ReviewAssetClient(getAssets())" in activity
    assert "loadData" not in activity
    assert "setBlockNetworkLoads(true)" in activity
    from html.parser import HTMLParser

    class AssetReferences(HTMLParser):
        def __init__(self):
            super().__init__()
            self.urls = []

        def handle_starttag(self, tag, attrs):
            self.urls.extend(
                value for key, value in attrs if key in {"src", "href", "srcset", "action"}
            )

    parser = AssetReferences()
    parser.feed(compose.document())
    assert set(parser.urls) == {"#history"}
    assert not re.search(
        r"url\s*\(|@import\b",
        compose.document().split("<style>", 1)[1].split("</style>", 1)[0],
        re.I,
    )


def test_same_package_version_increment_and_unmodified_test1():
    old = HERE / "release/NianQing-Memory-Reviewer-1.0.0-test1.apk"
    assert (
        hashlib.sha256(old.read_bytes()).hexdigest()
        == "cb861d60229611d852fbdefa2790d0a1cec45fd4a87dc14f2f5d5a225b2f52d5"
    )
    root = ET.parse(HERE / "AndroidManifest.xml").getroot()
    android = "{http://schemas.android.com/apk/res/android}"
    assert root.get(android + "versionCode") == "2"
    assert root.get(android + "versionName") == "1.0.0-test2"
    assert root.get("package") == "org.nianqing.reviewer"
    with ZipFile(old) as first, ZipFile(APK) as second:
        assert data(first.read("assets/review.html").decode()) == data(
            second.read("assets/review.html").decode()
        )

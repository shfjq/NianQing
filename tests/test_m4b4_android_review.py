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
APK = HERE / "release" / "NianQing-Memory-Reviewer-1.0.0-test1.apk"


def data(page):
    return json.loads(
        page.split('<script id="review-data" type="application/json">')[1].split("</script>")[0]
    )


def test_download_is_signed_package_with_frozen_content_and_no_test_payloads():
    assert (HERE / "release/SHA256SUMS").read_text().strip() == (
        hashlib.sha256(APK.read_bytes()).hexdigest() + "  " + APK.name
    )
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

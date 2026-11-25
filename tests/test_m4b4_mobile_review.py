"""Public mobile packaging and exact V3 compatibility. Synthetic materials only."""

import json
import re
from zipfile import ZipFile

from experiments.memory_m4b4.focused_review_v3.build import PINNED_CASES_SHA256
from experiments.memory_m4b4.mobile_review_v3 import build as mobile
from experiments.memory_m4b4.quality.lab import ANNOTATION_COLUMNS, QUERY_COLUMNS


def test_release_matches_allowlist_and_build_inputs():
    files = mobile.site_files()
    assert set(files) == {
        "index.html",
        "style.css",
        "app.js",
        "store.js",
        "contract.js",
        "jszip.min.js",
        "licenses.txt",
        "sw.js",
    }
    with ZipFile(mobile.HERE / "release" / mobile.ARCHIVE) as archive:
        assert archive.testzip() is None
        assert sorted(archive.namelist()) == sorted(files)
        assert all(archive.read(name) == body for name, body in files.items())
    expected_qr = (
        (mobile.HERE / "qr.template.html")
        .read_text()
        .replace("/*ENCODER*/", (mobile.HERE / "vendor/qr-encoder.js").read_text())
        .replace("/*NOTICE*/", (mobile.HERE / "vendor/qr-notices.txt").read_text())
    )
    assert (mobile.HERE / "release" / mobile.QR_PAGE).read_text() == expected_qr


def test_mobile_payload_is_the_exact_public_desktop_payload():
    js = mobile.contract().decode()
    payload = json.loads(js.splitlines()[0].removeprefix("export const pack = ").removesuffix(";"))
    desktop = (mobile.DESKTOP / "trial/index.html").read_text()
    original = json.loads(
        desktop.split('<script type="application/json" id="data">')[1].split("</script>")[0]
    )
    assert payload == original
    assert payload["questions"] == json.loads((mobile.DESKTOP / "scenarios.json").read_bytes())
    assert payload["edition"] == "focused-usability-v3"
    assert payload["case_sha256"] == PINNED_CASES_SHA256
    assert len(payload["questions"]) == 12
    assert sum(len(q["history"]) for q in payload["questions"]) == 22
    assert payload["annotations"] == list(ANNOTATION_COLUMNS)
    assert payload["queries"] == list(QUERY_COLUMNS)


def test_offline_manifest_commits_to_every_public_asset():
    files = mobile.site_files()
    worker = files.pop("sw.js").decode()
    manifest = json.loads(re.search(r"^const files = (.+);$", worker, re.M)[1])
    assert manifest == {name: mobile.sha(body) for name, body in files.items()}
    assert "connect-src 'none'" in files["index.html"].decode()
    assert not re.search(r"(?:src|href)=[\"'](?:https?:|//)", files["index.html"].decode())


def test_original_desktop_archive_untouched():
    assert mobile.sha((mobile.DESKTOP / "trial/念晴评审可用性试用-v3.zip").read_bytes()) == (
        "dc8b5c325b48a032474912bde2f3eeb0d2263ad5423b4912be35ed2195ca3048"
    )

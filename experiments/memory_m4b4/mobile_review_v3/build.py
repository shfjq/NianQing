"""Package only the public V3 usability materials into a separate static mobile site."""

import hashlib
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
DESKTOP = HERE.parent / "focused_review_v3"
ARCHIVE = "念晴手机试用-静态网站.zip"
QR_PAGE = "制作手机入口二维码.html"
DESKTOP_PAGE = "0f8edbb80f9382d5506cf2de3bd4d1b4aea22b5360504be629228376f0d4cc1d"
DESKTOP_JS = "5daf20d08b8dae6534f839789144748b2c7eef0099d92f5802a8b01a9982bec6"
JSZIP = "acc7e41455a80765b5fd9c7ee1b8078a6d160bbbca455aeae854de65c947d59e"


def sha(body):
    return hashlib.sha256(body).hexdigest()


def frozen(path, expected):
    body = path.read_bytes()
    if sha(body) != expected:
        raise ValueError(f"Frozen input changed: {path.name}")
    return body


def contract():
    """Use verbatim pure V3 functions without its desktop UI or localStorage handlers."""
    script = frozen(DESKTOP / "app.js", DESKTOP_JS).decode()
    functions = []
    for name in (
        "blank",
        "itemId",
        "evidenceId",
        "material",
        "recordError",
        "completed",
        "validateDraft",
        "tallies",
        "csv",
        "csvRows",
        "trace",
    ):
        # Frozen source uses a two-space function boundary or a single-line definition.
        match = re.search(
            rf"^  function {name}\([^\n]*?\) \{{(?:[^\n]*\}}$|.*?^  \}}$)", script, re.M | re.S
        )
        if not match:
            raise ValueError(f"Missing V3 contract function {name}")
        functions.append(match[0])
    page = frozen(DESKTOP / "trial/index.html", DESKTOP_PAGE).decode()
    data = json.loads(
        page.split('<script type="application/json" id="data">', 1)[1].split("</script>", 1)[0]
    )
    regex = next(
        line.strip()
        for line in script.splitlines()
        if line.startswith("  const reviewerPattern = ")
    )
    return (
        "export const pack = "
        + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        + ";\n"
        + "export "
        + regex
        + "\nexport function reviewContract(state) {\n"
        + "\n".join(functions)
        + "\nreturn {blank, evidenceId, recordError, completed, validateDraft, csvRows, trace};\n}\n"
    ).encode()


def site_files():
    files = {
        name: (HERE / "web" / name).read_bytes()
        for name in ("index.html", "style.css", "app.js", "store.js")
    }
    files["contract.js"] = contract()
    files["jszip.min.js"] = frozen(HERE / "vendor/jszip.min.js", JSZIP)
    files["licenses.txt"] = (
        b"NianQing mobile trial: AGPL-3.0-or-later.\n"
        + (HERE.parents[2] / "LICENSE").read_bytes()
        + b"\nThird-party notices for JSZip and pako\n"
        + (HERE / "vendor/jszip-notices.txt").read_bytes()
    )
    hashes = {name: sha(body) for name, body in files.items()}
    worker = (HERE / "worker.template.js").read_text()
    manifest = json.dumps(hashes, sort_keys=True)
    files["sw.js"] = (
        worker.replace("/*FILES*/null", manifest)
        .replace("/*VERSION*/''", repr(sha((manifest + worker).encode())[:24]))
        .encode()
    )
    return files


def build():
    output = HERE / "release"
    output.mkdir(exist_ok=True)
    with ZipFile(output / ARCHIVE, "w") as archive:
        for name, body in sorted(site_files().items()):
            entry = ZipInfo(name, (2026, 11, 25, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            entry.compress_type = ZIP_DEFLATED
            archive.writestr(entry, body)
    template = (HERE / "qr.template.html").read_text()
    page = template.replace("/*ENCODER*/", (HERE / "vendor/qr-encoder.js").read_text()).replace(
        "/*NOTICE*/", (HERE / "vendor/qr-notices.txt").read_text()
    )
    (output / QR_PAGE).write_text(page)


if __name__ == "__main__":
    build()

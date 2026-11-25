"""Build the independent APK with Android SDK 35 and a separately held PKCS12 key."""

import argparse
import os
import subprocess
import tempfile
import zipfile
from pathlib import Path

from compose import HERE, document


def run(*parts):
    subprocess.run([str(p) for p in parts], check=True)


def build(sdk, key, password, output, tests=False, fixture=None):
    platform = sdk / "platforms/android-35/android.jar"
    tools = sdk / "build-tools/35.0.0"
    source = HERE / "tests" if tests else HERE
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="nq-review-apk-") as tmp:
        work = Path(tmp)
        classes = work / "classes"
        dex = work / "dex"
        assets = work / "assets"
        for d in (classes, dex, assets):
            d.mkdir()
        if tests:
            if fixture is not None:
                import json

                if (
                    json.loads((fixture / "progress_backup.json").read_bytes())["reviewer"]
                    != "TEST_ONLY_UI"
                ):
                    raise ValueError("Requires synthetic browser output")
                for name in ("progress_backup.json", "annotations.csv", "query_reviews.csv"):
                    (assets / name).write_bytes((fixture / name).read_bytes())
            (assets / "drive.js").write_bytes((source / "drive.js").read_bytes())
        else:
            (assets / "review.html").write_text(document(), encoding="utf-8")
        run(
            "java",
            "-m",
            "jdk.compiler/com.sun.tools.javac.Main",
            "-encoding",
            "UTF-8",
            "-source",
            "8",
            "-target",
            "8",
            "-bootclasspath",
            str(platform) + os.pathsep + str(tools / "core-lambda-stubs.jar"),
            "-d",
            classes,
            *sorted((source / "src").rglob("*.java")),
        )
        with zipfile.ZipFile(work / "classes.jar", "w") as jar:
            for f in sorted(classes.rglob("*.class")):
                jar.write(f, f.relative_to(classes))
        run(
            "java",
            "-cp",
            tools / "lib/d8.jar",
            "com.android.tools.r8.D8",
            "--release",
            "--min-api",
            "26",
            "--lib",
            platform,
            "--output",
            dex,
            work / "classes.jar",
        )
        apk = work / "unsigned.apk"
        resources = []
        if not tests:
            run(tools / "aapt2", "compile", "--dir", HERE / "res", "-o", work / "resources.zip")
            resources = [work / "resources.zip"]
        run(
            tools / "aapt2",
            "link",
            "-I",
            platform,
            "--manifest",
            source / "AndroidManifest.xml",
            "-A",
            assets,
            "-o",
            apk,
            *resources,
        )
        with zipfile.ZipFile(apk, "a") as archive:
            archive.write(dex / "classes.dex", "classes.dex")
        aligned = work / "aligned.apk"
        run(tools / "zipalign", "-p", "4", apk, aligned)
        run(
            tools / "apksigner",
            "sign",
            "--ks",
            key,
            "--ks-key-alias",
            "review-test",
            "--ks-pass",
            "file:" + str(password),
            "--v4-signing-enabled",
            "false",
            "--out",
            output,
            aligned,
        )
        run(tools / "apksigner", "verify", "--verbose", "--print-certs", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sdk",
        type=Path,
        default=os.environ.get("ANDROID_HOME"),
        required="ANDROID_HOME" not in os.environ,
    )
    parser.add_argument("--keystore", type=Path, required=True)
    parser.add_argument("--password-file", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--test-apk", action="store_true")
    parser.add_argument("--synthetic-outputs", type=Path, help="Only for the separate test APK")
    args = parser.parse_args()
    if args.synthetic_outputs and not args.test_apk:
        parser.error("Synthetic fixtures are test-APK-only")
    build(
        args.sdk, args.keystore, args.password_file, args.out, args.test_apk, args.synthetic_outputs
    )

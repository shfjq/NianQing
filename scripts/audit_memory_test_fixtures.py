"""Read-only fixture inventory check, for complete clones and offline source copies.

This is a test-distribution diagnostic, never a runtime permission or recovery gate.
It does not repair a missing file by inventing an old report or new expected answer.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = "docs/memory-v2/baselines/M5/windows-audit/fixture-inventory.json"
MAX_FILE_BYTES = 16 * 1024 * 1024


def load_inventory(path):
    if Path(path).stat().st_size > 32_768:
        raise ValueError("fixture_inventory_invalid")
    inventory = json.loads(Path(path).read_text(encoding="utf-8"))
    if (
        not isinstance(inventory, dict)
        or set(inventory) != {"format", "source_commit", "purpose", "files"}
        or type(inventory["format"]) is not int
        or inventory["format"] != 1
        or not isinstance(inventory["source_commit"], str)
        or not re.fullmatch(r"[a-f0-9]{40}", inventory["source_commit"])
        or not isinstance(inventory["files"], list)
        or not 1 <= len(inventory["files"]) <= 128
    ):
        raise ValueError("fixture_inventory_invalid")
    seen = set()
    for row in inventory["files"]:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            raise ValueError("fixture_inventory_invalid")
        name = row.get("path", "")
        parts = PurePosixPath(name).parts
        if (
            set(row) != {"path", "sha256", "bytes"}
            or not isinstance(name, str)
            or not parts
            or PurePosixPath(name).is_absolute()
            or any(part in {".", ".."} for part in parts)
            or "\\" in name
            or ":" in name
            or "\x00" in name
            or name != PurePosixPath(name).as_posix()
            or name.casefold() in seen
            or not isinstance(row["sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])
            or type(row["bytes"]) is not int
            or not 0 <= row["bytes"] <= MAX_FILE_BYTES
        ):
            raise ValueError("fixture_inventory_invalid")
        seen.add(name.casefold())
    return inventory


def audit(repository, inventory):
    """Report selected immutable inputs, without changing a byte of the copy."""
    repository = Path(repository).resolve()
    rows = []
    for expected in inventory["files"]:
        path = repository
        unsafe = False
        for part in PurePosixPath(expected["path"]).parts:
            path /= part
            if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
                unsafe = True
                break
        row = {"path": expected["path"], "expected_sha256": expected["sha256"]}
        try:
            if unsafe:
                row["status"] = "UNSAFE_LINK"
            elif not path.exists():
                row["status"] = "MISSING"
            elif not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
                row["status"] = "NOT_A_BOUNDED_REGULAR_FILE"
            else:
                data = path.read_bytes()
                row["observed_sha256"] = hashlib.sha256(data).hexdigest()
                row["status"] = (
                    "MATCH"
                    if row["observed_sha256"] == expected["sha256"]
                    and len(data) == expected["bytes"]
                    else "CHANGED"
                )
        except OSError:
            row["status"] = "UNREADABLE"
        rows.append(row)
    complete = all(row["status"] == "MATCH" for row in rows)
    return {
        "format": 1,
        "inventory_source_commit": inventory["source_commit"],
        "status": "COMPLETE" if complete else "INCOMPLETE_OR_CHANGED",
        "files_checked": len(rows),
        "files": rows,
        "scope": "Only these known immutable test inputs; not every dynamic test dependency",
        "production_qualification": False,
        "real_windows_verified": False,
        "repairs_performed": 0,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    try:
        result = audit(args.repository, load_inventory(ROOT / INVENTORY))
    except (OSError, ValueError, TypeError, KeyError):
        print('{"status":"AUDIT_INPUT_UNAVAILABLE","production_qualification":false}')
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "COMPLETE" else 2


if __name__ == "__main__":
    raise SystemExit(main())

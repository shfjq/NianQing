"""Offline container/CSV consistency checks. Does not authenticate or score a reviewer."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

from experiments.memory_m4b4.natural_review_v1.package import PACKAGE, verify_package
from experiments.memory_m4b4.quality.lab import ANNOTATION_COLUMNS, QUERY_COLUMNS

SEAL = "1fba8f8d70857c3bfd6a9419cbd9ef0611fbb9fa8b0ed1740710360b61b1cd79"
FILES = {"annotations.csv", "query_reviews.csv", "progress_backup.json"}


def require(condition):
    if not condition:
        raise ValueError("Result ZIP or V2 record binding is inconsistent")


def verify(path):
    cases, _, candidates = verify_package(PACKAGE, SEAL)
    with ZipFile(path) as bundle:
        require(sorted(bundle.namelist()) == sorted(FILES | {"manifest.json"}))
        require(all(info.file_size <= 48 * 1024 * 1024 for info in bundle.infolist()))
        manifest = json.loads(bundle.read("manifest.json"))
        require(manifest["source_seal"] == SEAL and manifest["status"] == "complete")
        require(manifest["reviewer_confirmed"] is True and manifest["official_scoring"] is False)
        require(manifest["batch"] == "development" and set(manifest["sha256"]) == FILES)
        require(bool(manifest["started_at"]) and bool(manifest["completed_at"]))
        for name in FILES:
            require(hashlib.sha256(bundle.read(name)).hexdigest() == manifest["sha256"][name])
        backup = json.loads(bundle.read("progress_backup.json"))
        require(backup["sourceSeal"] == SEAL and backup["reviewer"] == manifest["reviewer_id"])
        require(set(backup["reviewed"]) == {item["case_id"] for item in cases})
        for name, columns, key, items in [
            ("annotations.csv", ANNOTATION_COLUMNS, "candidate_id", candidates),
            ("query_reviews.csv", QUERY_COLUMNS, "case_id", cases),
        ]:
            data = bundle.read(name)
            require(data.startswith(b"\xef\xbb\xbf"))
            reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
            require(reader.fieldnames == list(columns))
            rows = list(reader)
            require(len(rows) == len(items) and {r[key] for r in rows} == {i[key] for i in items})
            bindings = {item[key]: item["case_id"] for item in items}
            for row in rows:
                require(row["reviewer_id"] == backup["reviewer"] and row["split"] == "development")
                require(row["case_id"] == bindings[row[key]])
                require(row["reviewed_at"] == backup["reviewed"][row["case_id"]])
    return {"annotations": len(candidates), "query_reviews": len(cases), "official_scoring": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(verify(parser.parse_args().archive))

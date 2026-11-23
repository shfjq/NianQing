"""Default offline audit. There is deliberately no flag that invokes a model."""

import argparse
import asyncio
import hashlib
import json
import platform
import sys
from pathlib import Path

from nianqing.context_codec import decode

from .corpus import cases
from .harness import ARMS, build_arms, run_evaluation


def offline_report():
    report = asyncio.run(run_evaluation())
    report["stage"] = "M4-B4 Agent C isolated model evaluation readiness"
    report["cases"] = len(cases())
    report["domains"] = sorted({case.domain for case in cases()})
    report["arms"] = list(ARMS)
    report["runtime"] = {"python": platform.python_version(), "executable": sys.executable}
    report["baseline_commit"] = "beb0f61bfa0255d69e31f9e9d9d2f59e5a352f8e"
    report["arm_equivalence"] = []
    for case in cases():
        arms = build_arms(case)
        codecs = {
            arm: json.loads(messages[1]["content"].split("\n问题：")[0])["evidence"]["codec"]
            for arm, messages in arms.items()
        }
        report["arm_equivalence"].append(
            {
                "case": case.identifier,
                "codecs": codecs,
                "representation_changed_A_B": codecs["B_structured"] != "nq-context/raw1",
                "same_authoritative_document": all(
                    decode(json.loads(messages[1]["content"].split("\n问题：")[0])["evidence"])
                    == case.document
                    for messages in arms.values()
                ),
                "input_tokens": None,
                "output_tokens": None,
            }
        )
    report["packed_cases"] = sum(
        item["representation_changed_A_B"] for item in report["arm_equivalence"]
    )
    report["raw_fallback_cases"] = len(cases()) - report["packed_cases"]
    root = Path(__file__).resolve().parents[3]
    old_path = root / "docs/memory-v2/baselines/M4-B2-quality.json"
    old = json.loads(old_path.read_text())

    # Read the existing result without rewriting or reclassifying its success.
    def find_codec(value):
        if isinstance(value, dict):
            if "roundtrip_accuracy" in value:
                return value
            for child in value.values():
                result = find_codec(child)
                if result is not None:
                    return result
        return None

    codec = find_codec(old)
    report["legacy_audit"] = {
        "path": str(old_path.relative_to(root)),
        "sha256": hashlib.sha256(old_path.read_bytes()).hexdigest(),
        "roundtrip_accuracy": codec["roundtrip_accuracy"] if codec else None,
        "documents": len(codec["documents"]) if codec else None,
        "exact_roundtrips": sum(item["roundtrip_exact"] for item in codec["documents"])
        if codec
        else None,
        "legacy_real_model_status": codec["real_model_status"] if codec else None,
        "meaning": "Codec round trip only; real model understanding remains NOT_RUN.",
    }
    report["manifest"] = {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(Path(__file__).parent.glob("*.py"))
    }
    report["reused_dependencies"] = {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in (
            "nianqing/context_codec.py",
            "nianqing/memory_context.py",
            "nianqing/dialogue_reads.py",
            "nianqing/memory_recall.py",
            "uv.lock",
            "tests/test_m4b4_model_eval.py",
        )
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    text = json.dumps(offline_report(), ensure_ascii=False, indent=2) + "\n"
    if args.output:
        allowed = Path(__file__).parent.resolve()
        if not args.output.resolve().is_relative_to(allowed):
            parser.error("Output must remain inside the isolated model_eval directory")
        args.output.write_text(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()

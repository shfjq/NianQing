"""Second, separately named protocol run; previous artifacts are immutable."""

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from experiments.memory_m4b3 import benchmark  # noqa:E402
from experiments.memory_m4b3.raw_fts_lab import Connection  # noqa:E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 100000])
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument(
        "--output", type=Path, default=Path(__file__).parent / "results/formal-direct-31216.json"
    )
    args = p.parse_args()
    # Substitute only the experimental batch_join constructor in this isolated
    # process; original/B2 paths and the whole-input B2 qualification stay intact.
    benchmark.Connection = Connection
    original_save = benchmark.save

    def labeled_save(output, report):
        report["candidate_backend"] = "direct_FTS_CROSS_JOIN_without_hits_materialization"
        report["original_protocol_preserved"] = True
        original_save(output, report)

    benchmark.save = labeled_save
    asyncio.run(benchmark.run(args))


if __name__ == "__main__":
    main()

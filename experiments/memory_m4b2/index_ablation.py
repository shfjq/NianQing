"""Isolate each temporary index's effect. Synthetic ten-thousand corpus only."""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.memory_m4b2.performance import cases, query, seed, summary  # noqa:E402
from experiments.memory_m4b2.sql_lab import Connection  # noqa:E402


async def main():
    with tempfile.TemporaryDirectory(prefix="nianqing-m4b2-index-") as d:
        repo = await seed(Path(d) / "synthetic.sqlite3", 10000)
        original = repo.store._connect
        repo.store._connect = lambda: Connection(original(), "materialized")
        reference = None
        results = []
        for name, indices in [
            ("none", ()),
            ("reverse_only", ("reverse",)),
            ("head_only", ("head",)),
            ("both", ("reverse", "head")),
        ]:
            with original() as c:
                c.execute("DROP INDEX IF EXISTS lab_links_derived")
                c.execute("DROP INDEX IF EXISTS lab_meta_head")
                if "reverse" in indices:
                    c.execute(
                        "CREATE INDEX lab_links_derived ON memory_links(derived_id,source_id)"
                    )
                if "head" in indices:
                    c.execute(
                        "CREATE INDEX lab_meta_head ON memory_v2_meta(current_revision_id,memory_id)"
                    )
            records = []
            for _ in range(5):
                result, _ = await query(repo, cases(repo)[0])
                if reference is None:
                    reference = result["binding"]
                assert result["binding"] == reference
                records.append(result["ms"])
            results.append(
                {"variant": name, "latency": summary(records), "exact_reference_equal": True}
            )
        output = {
            "synthetic_size": 10000,
            "production_change": False,
            "results": results,
            "note": "Unobserved prepare, five repeats, original complete result and all gates retained; only temporary indexes differ.",
        }
        await asyncio.to_thread(
            Path("docs/memory-v2/baselines/M4-B2-index-ablation.json").write_text,
            json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        )


if __name__ == "__main__":
    asyncio.run(main())
